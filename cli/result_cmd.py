# coding: utf-8
"""kh result - 回测结果管理"""
import os
import sys
import glob
import json as json_mod
import shutil
from cli.utils import ok, err, warn, info, bold, dim, green, red, yellow, print_table


RESULTS_DIR = "backtest_results"


def _get_all_results():
    """获取所有回测结果目录，按时间倒序"""
    if not os.path.exists(RESULTS_DIR):
        return []
    dirs = [d for d in glob.glob(os.path.join(RESULTS_DIR, "*")) if os.path.isdir(d)]
    dirs.sort(key=os.path.getmtime, reverse=True)
    return dirs


def _load_summary(result_dir):
    """加载回测摘要"""
    import pandas as pd
    summary_path = os.path.join(result_dir, "summary.csv")
    if not os.path.exists(summary_path):
        return None
    try:
        df = pd.read_csv(summary_path)
        return df.iloc[0].to_dict() if len(df) > 0 else None
    except Exception:
        return None


def _load_config(result_dir):
    """加载回测配置"""
    import pandas as pd
    config_path = os.path.join(result_dir, "config.csv")
    if not os.path.exists(config_path):
        return {}
    try:
        df = pd.read_csv(config_path)
        return df.iloc[0].to_dict() if len(df) > 0 else {}
    except Exception:
        return {}


def _resolve_result_dir(args):
    """从参数解析回测目录"""
    if hasattr(args, "dir") and args.dir:
        d = args.dir
        if not os.path.isdir(d):
            d = os.path.join(RESULTS_DIR, d)
        if os.path.isdir(d):
            return d
        err(f"目录不存在: {args.dir}")
        return None

    if hasattr(args, "id") and args.id:
        results = _get_all_results()
        try:
            idx = int(args.id) - 1
        except ValueError:
            err(f"无效序号: {args.id}，请输入数字")
            return None
        if 0 <= idx < len(results):
            return results[idx]
        err(f"序号 {args.id} 超出范围 (共 {len(results)} 个)")
        return None

    results = _get_all_results()
    if results:
        return results[0]
    err("无回测结果")
    return None


def list_results(args):
    """列出所有回测"""
    results = _get_all_results()
    if not results:
        warn("无回测结果")
        return

    limit = len(results) if args.all else 20
    import pandas as pd
    from datetime import datetime

    headers = ["#", "策略", "区间", "总收益", "最大回撤", "运行时间"]
    rows = []

    json_items = []
    idx = 0
    for d in results[:limit]:
        cfg = _load_config(d)
        summary = _load_summary(d)

        # --strategy 过滤
        if hasattr(args, 'strategy') and args.strategy:
            strategy_name = os.path.basename(cfg.get("strategy_file", ""))
            if args.strategy.lower() not in strategy_name.lower():
                continue

        strategy = os.path.basename(cfg.get("strategy_file", "?"))
        strategy = os.path.splitext(strategy)[0][:20]

        start = str(cfg.get("start_time", ""))[:8]
        end = str(cfg.get("end_time", ""))[:8]
        period = f"{start}~{end}" if start else "-"

        if summary:
            ret = summary.get("total_return", 0)
            ret_str = f"{ret:+.2f}%" if ret is not None else "-"
            dd = f"{summary.get('max_drawdown', 0):.2f}%"
        else:
            ret_str = "-"
            dd = "-"

        mtime = datetime.fromtimestamp(os.path.getmtime(d)).strftime("%m-%d %H:%M")
        idx += 1
        rows.append([str(idx), strategy, period, ret_str, dd, mtime])

        if hasattr(args, 'json') and args.json:
            json_items.append({
                "id": idx,
                "dir": os.path.basename(d),
                "strategy": strategy,
                "period": period,
                "total_return": ret_str,
                "max_drawdown": dd,
                "time": mtime,
            })

    if hasattr(args, 'json') and args.json:
        print(json_mod.dumps(json_items, ensure_ascii=False, indent=2))
        return

    print()
    print_table(headers, rows)
    if len(results) > limit:
        info(f"显示前 {limit} 个，共 {len(results)} 个 (使用 --all 查看全部)")
    print()


def show(args):
    """查看回测摘要"""
    result_dir = _resolve_result_dir(args)
    if not result_dir:
        return

    summary = _load_summary(result_dir)
    cfg = _load_config(result_dir)

    if not summary:
        err("无法读取回测摘要")
        return

    strategy = os.path.basename(cfg.get("strategy_file", "?"))
    start = str(cfg.get("start_time", ""))
    end = str(cfg.get("end_time", ""))
    total_ret = summary.get("total_return", 0)

    # --json 输出
    if hasattr(args, 'json') and args.json:
        out = dict(summary)
        out["strategy"] = strategy
        out["start"] = start
        out["end"] = end
        out["dir"] = os.path.basename(result_dir)
        print(json_mod.dumps(out, ensure_ascii=False, indent=2))
        return

    print()
    info(f"回测: {bold(os.path.basename(result_dir))}")
    info(f"策略: {bold(strategy)}")
    info(f"区间: {start} ~ {end}")
    print(f"\n  {'═'*46}")
    print(f"  {bold('绩效指标')}")
    print(f"  {'─'*46}")
    _kv("初始资金", f"{summary.get('init_capital', 0):>14,.2f}")
    _kv("最终资金", f"{summary.get('final_capital', 0):>14,.2f}")
    _kv("总收益率", f"{total_ret:+.2f}%", color=total_ret >= 0)
    annual_ret = summary.get('annual_return', 0)
    _kv("年化收益率", f"{annual_ret:+.2f}%", color=annual_ret >= 0)
    _kv("最大回撤", f"{summary.get('max_drawdown', 0):.2f}%")
    _kv("交易天数", f"{summary.get('trade_days', 0)} 天")
    print(f"  {'═'*46}")
    results = _get_all_results()
    idx = results.index(result_dir) + 1 if result_dir in results else 1
    print(f"  {dim(f'kh result report --id {idx}  生成 HTML 详细报告')}")
    print()


def report(args):
    """生成 HTML 报告"""
    if args.index:
        from cli.report import generate_index
        html_path = generate_index(RESULTS_DIR)
        if html_path:
            ok(f"索引页: {html_path}")
            if not args.no_open:
                import webbrowser
                webbrowser.open(html_path)
        return

    result_dir = _resolve_result_dir(args)
    if not result_dir:
        return

    from cli.report import generate_report
    output = args.output if hasattr(args, "output") and args.output else None
    html_path = generate_report(result_dir, output)
    if html_path:
        ok(f"HTML 报告: {html_path}")
        if not args.no_open:
            import webbrowser
            webbrowser.open(html_path)


def compare(args):
    """对比多次回测"""
    import pandas as pd
    results = _get_all_results()
    n = args.last or 3
    dirs = results[:n]

    if len(dirs) < 2:
        warn("至少需要 2 次回测结果才能对比")
        return

    headers = ["指标"] + [f"回测{i+1}" for i in range(len(dirs))]

    strategy_row = ["策略"]
    ret_row = ["总收益率"]
    ann_row = ["年化收益率"]
    dd_row = ["最大回撤"]
    days_row = ["交易天数"]

    for d in dirs:
        cfg = _load_config(d)
        s = _load_summary(d) or {}
        name = os.path.splitext(os.path.basename(cfg.get("strategy_file", "?")))[0][:12]
        strategy_row.append(name)
        ret_row.append(f"{s.get('total_return', 0):+.2f}%")
        ann_row.append(f"{s.get('annual_return', 0):+.2f}%")
        dd_row.append(f"{s.get('max_drawdown', 0):.2f}%")
        days_row.append(str(s.get('trade_days', 0)))

    print()
    print_table(headers, [strategy_row, ret_row, ann_row, dd_row, days_row])
    print()


def clean(args):
    """清理旧回测"""
    results = _get_all_results()
    keep = args.keep or 10

    if len(results) <= keep:
        info(f"当前 {len(results)} 个回测，无需清理 (保留 {keep} 个)")
        return

    to_delete = results[keep:]
    if args.dry_run:
        info(f"将删除 {len(to_delete)} 个回测 (dry-run):")
        for d in to_delete:
            print(f"    {dim(os.path.basename(d))}")
        return

    for d in to_delete:
        shutil.rmtree(d, ignore_errors=True)
    ok(f"已删除 {len(to_delete)} 个旧回测，保留最近 {keep} 个")


def _kv(key, value, color=None):
    # A 股配色：涨红跌绿（正收益红色，负收益绿色）
    if color is True:
        value = red(value)
    elif color is False:
        value = green(value)
    print(f"  {key + ':':<14} {value}")
