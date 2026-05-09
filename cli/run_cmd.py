# coding: utf-8
"""kh run - 执行回测"""
import os
import sys
import json
import glob
import logging
from cli import settings
from cli.utils import ok, err, warn, info, bold, dim, green, red, check_xtquant


def _force_exit(code=0):
    """强制退出进程 - xtquant 后台线程会阻止正常 sys.exit()"""
    os._exit(code)


def run(args):
    config_path = args.config
    if not os.path.exists(config_path):
        err(f"配置文件不存在: {config_path}")
        sys.exit(1)

    try:
        with open(config_path, "r", encoding="utf-8") as f:
            config = json.load(f)
    except json.JSONDecodeError as e:
        err(f"配置文件格式错误: {e}")
        if getattr(args, 'json', False):
            print(json.dumps({"error": f"配置文件格式错误: {e}"}))
        sys.exit(1)

    # 清理同一目录下的残留临时配置文件
    config_dir = os.path.dirname(os.path.abspath(config_path))
    for stray_tmp in glob.glob(os.path.join(config_dir, "_tmp_*.kh")):
        try:
            os.remove(stray_tmp)
        except Exception:
            pass

    # CLI 参数覆盖
    if args.strategy:
        config["strategy_file"] = args.strategy
    if args.start:
        config.setdefault("backtest", {})["start_time"] = args.start
    if args.end:
        config.setdefault("backtest", {})["end_time"] = args.end
    if args.capital:
        config.setdefault("backtest", {})["init_capital"] = float(args.capital)
    if args.stocks:
        config.setdefault("data", {})["stock_list"] = [s.strip() for s in args.stocks.split(",")]
    if args.period:
        config.setdefault("data", {})["kline_period"] = args.period

    # 如果覆盖了参数，写临时配置（使用原始文件名避免结果目录出现怪名）
    if any([args.strategy, args.start, args.end, args.capital, args.stocks, args.period]):
        base_name = os.path.basename(args.config)
        tmp_path = os.path.join(config_dir, f"_tmp_{base_name}")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
        config_path = tmp_path

    # --json 模式：静默正常输出，最终输出 JSON
    if getattr(args, 'json', False):
        args.quiet = True

    strategy_file = config.get("strategy_file", "")
    bt = config.get("backtest", {})
    data = config.get("data", {})
    stocks = data.get("stock_list", data.get("stock_pool", []))

    if not args.quiet:
        print()
        info(f"策略: {bold(os.path.basename(strategy_file))}")
        info(f"区间: {bt.get('start_time', '?')} ~ {bt.get('end_time', '?')}")
        info(f"资金: {bt.get('init_capital', 1000000):,.0f} | 股票: {len(stocks)} 只")
        print()

    log_level = logging.WARNING if args.quiet else (logging.DEBUG if args.verbose else logging.INFO)
    logging.basicConfig(level=log_level, format='%(asctime)s - %(levelname)s - %(message)s', datefmt='%H:%M:%S')

    # 构建 headless settings（与 GUI 传入 ui_settings 字段对齐，含 DolphinDB）
    cfg = settings.load()
    headless_settings = dict(cfg)
    headless_settings.update(
        {
            "init_data_enabled": False,
            "volume_limit_enabled": cfg.get("volume_limit_enabled", False),
            "participation_rate": cfg.get("participation_rate", 0.1),
            "allow_partial_fill": cfg.get("allow_partial_fill", True),
        }
    )

    # 仅 miniQMT(xtdata) 回测依赖 xtquant
    _src = (headless_settings.get("backtest_data_source") or "duckdb").lower()
    if _src not in ("duckdb", "dolphindb"):
        check_xtquant()

    tmp_config = config_path if os.path.basename(config_path).startswith("_tmp_") else None
    exit_code = 0
    try:
        from khFrame import KhQuantFramework, MyTraderCallback
        callback = MyTraderCallback(gui=None)
        framework = KhQuantFramework(config_path, strategy_file, trader_callback=callback, ui_settings=headless_settings)
        framework.run()
    except FileNotFoundError as e:
        err(f"文件未找到: {e}")
        exit_code = 1
    except json.JSONDecodeError as e:
        err(f"配置文件格式错误: {e}")
        exit_code = 1
    except ImportError as e:
        err(f"模块导入失败: {e}")
        exit_code = 1
    except Exception as e:
        err(f"回测执行失败: {e}")
        import traceback
        traceback.print_exc()
        exit_code = 1
    finally:
        if tmp_config and os.path.exists(tmp_config):
            os.remove(tmp_config)

    if exit_code:
        if getattr(args, 'json', False):
            print(json.dumps({"error": "回测执行失败"}))
        _force_exit(exit_code)

    # 打印结果摘要
    backtest_dir = _get_latest_backtest_dir()
    if backtest_dir and not args.quiet:
        _print_summary(backtest_dir)

    # --json 模式：输出 summary.csv 为 JSON
    if getattr(args, 'json', False) and backtest_dir:
        summary_path = os.path.join(backtest_dir, "summary.csv")
        if os.path.exists(summary_path):
            import csv
            with open(summary_path, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                rows = list(reader)
            if rows:
                print(json.dumps(rows[0], ensure_ascii=False))
            else:
                print(json.dumps({"error": "summary.csv 无数据"}))
        else:
            print(json.dumps({"error": "未找到 summary.csv"}))

    # 自动生成 HTML 报告（--report 参数 或 全局配置 auto_report）
    should_report = args.report or cfg.get("auto_report", False)
    if should_report and backtest_dir:
        from cli.report import generate_report
        html_path = generate_report(backtest_dir)
        if html_path:
            ok(f"HTML 报告: {html_path}")
            if not args.no_open:
                import webbrowser
                webbrowser.open(html_path)

    # xtquant 后台线程会阻止进程正常退出，强制终止
    _force_exit(0)


def _get_latest_backtest_dir(base_dir="backtest_results"):
    if not os.path.exists(base_dir):
        return None
    subdirs = [d for d in glob.glob(os.path.join(base_dir, "*")) if os.path.isdir(d)]
    if not subdirs:
        return None
    subdirs.sort(key=os.path.getmtime, reverse=True)
    return subdirs[0]


def _print_summary(backtest_dir):
    try:
        import pandas as pd
        summary_path = os.path.join(backtest_dir, "summary.csv")
        if not os.path.exists(summary_path):
            return
        df = pd.read_csv(summary_path)
        if len(df) == 0:
            return
        s = df.iloc[0].to_dict()

        total_ret = s.get('total_return', 0)

        print(f"\n  {'═'*46}")
        print(f"  {bold('回测结果')}")
        print(f"  {'─'*46}")
        print(f"  交易天数:    {s.get('trade_days', 0)} 天")
        print(f"  初始资金:    {s.get('init_capital', 0):>14,.2f}")
        print(f"  最终资金:    {s.get('final_capital', 0):>14,.2f}")
        total_str = f"{total_ret:+.2f}%"
        annual_ret = s.get('annual_return', 0)
        annual_str = f"{annual_ret:+.2f}%"
        # A 股常用配色：涨红跌绿（正红负绿）
        total_color = red if total_ret >= 0 else green
        annual_color = red if annual_ret >= 0 else green
        print(f"  总收益率:    {total_color(total_str)}")
        print(f"  年化收益率:  {annual_color(annual_str)}")
        print(f"  最大回撤:    {s.get('max_drawdown', 0):.2f}%")
        print(f"  {'═'*46}")
        print(f"  结果目录: {dim(os.path.basename(backtest_dir))}")
        print()
    except Exception:
        pass
