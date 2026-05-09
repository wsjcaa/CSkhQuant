# coding: utf-8
"""kh data - 数据库管理"""
import os
import sys
import time
from cli import settings
from cli.utils import (ok, err, warn, info, bold, dim, green, red, yellow,
                       print_table, progress_bar, resolve_stock_list, POOL_MAP, get_code_dir,
                       check_xtquant, handle_duckdb_locked)


def _retry(func, max_retries=3, delay=2, desc=""):
    """带指数退避的重试包装"""
    import time as _time
    for attempt in range(max_retries):
        try:
            return func()
        except Exception as e:
            if attempt < max_retries - 1:
                wait = delay * (2 ** attempt)
                warn(f"{desc} 失败 (第 {attempt+1} 次)，{wait}s 后重试: {e}")
                _time.sleep(wait)
            else:
                raise


def _validate_source(source):
    """校验数据源是否可用，返回 (可用, 错误信息)"""
    if source == "xtdata":
        try:
            import xtquant
            return True, ""
        except ImportError:
            return False, "xtquant 未安装，请安装 xtquant 或选择其他数据源"
    elif source == "tushare":
        cfg = settings.load()
        if not cfg.get("tushare_token"):
            return False, "Tushare Token 未配置，请运行: kh config set tushare_token <token>"
        return True, ""
    elif source == "baostock":
        try:
            import baostock
            return True, ""
        except ImportError:
            return False, "baostock 未安装，请运行: pip install baostock"
    return False, f"未知数据源: {source}"


def _get_manager():
    """获取 DuckDBManager 实例"""
    cfg = settings.load()
    data_path = cfg.get("duckdb_data_path", "")
    if not data_path:
        err("DuckDB 数据路径未配置，请运行: kh config set duckdb_data_path <路径>")
        sys.exit(1)
    sys.path.insert(0, get_code_dir())
    from duckdb_storage.manager import DuckDBManager
    try:
        return DuckDBManager(data_root=data_path)
    except Exception as e:
        if handle_duckdb_locked(e):
            sys.exit(1)
        raise


def list_data(args):
    """列出数据库中的股票"""
    manager = _get_manager()
    market_filter = args.market.upper() if args.market else None
    period_filter = args.period if args.period else None

    try:
        print("  正在扫描数据库...", end="\r")
        stocks = manager.get_available_stocks(period=period_filter, market=market_filter)
        print(" " * 50, end="\r")
    except Exception as e:
        print(" " * 50, end="\r")
        err(f"读取失败: {e}")
        return

    if not stocks:
        warn("数据库中无股票数据")
        return

    # stocks 是代码字符串列表
    headers = ["#", "代码", "市场"]
    rows = []
    for i, code in enumerate(sorted(stocks), 1):
        market = "SH" if code.endswith(".SH") else ("SZ" if code.endswith(".SZ") else "BJ")
        rows.append([str(i), code, market])

    print()
    info(f"DuckDB 数据目录: {bold(settings.get('duckdb_data_path'))}")
    if market_filter:
        info(f"市场过滤: {market_filter}")
    if period_filter:
        info(f"周期过滤: {period_filter}")
    print_table(headers, rows)
    info(f"共 {len(rows)} 只股票")
    print()


def stats(args):
    """数据库统计概览"""
    cfg = settings.load()
    data_path = cfg.get("duckdb_data_path", "")
    if not data_path or not os.path.isdir(data_path):
        err(f"DuckDB 数据目录无效: {data_path}")
        return

    markets = {"SH": {}, "SZ": {}, "BJ": {}}
    total_size = 0

    print("  正在统计数据库...", end="\r")
    for market in markets:
        market_dir = os.path.join(data_path, market)
        if not os.path.isdir(market_dir):
            continue
        db_files = [f for f in os.listdir(market_dir) if f.endswith(".db") and f != "metadata.db"]
        markets[market]["count"] = len(db_files)
        size = sum(os.path.getsize(os.path.join(market_dir, f)) for f in db_files)
        markets[market]["size"] = size
        total_size += size
    print(" " * 50, end="\r")

    total_count = sum(m.get("count", 0) for m in markets.values())

    print()
    info(f"DuckDB 数据目录: {bold(data_path)}")
    print(f"  {'═'*46}")
    headers = ["市场", "股票数", "磁盘占用"]
    rows = []
    for m in ("SH", "SZ", "BJ"):
        c = markets[m].get("count", 0)
        s = markets[m].get("size", 0)
        if c > 0:
            rows.append([m, str(c), _format_size(s)])
    print_table(headers, rows)
    print(f"  合计: {bold(str(total_count))} 只 | 磁盘: {bold(_format_size(total_size))}")

    # 最后修改时间
    latest = 0
    for market in ("SH", "SZ", "BJ"):
        market_dir = os.path.join(data_path, market)
        if os.path.isdir(market_dir):
            for f in os.listdir(market_dir):
                fp = os.path.join(market_dir, f)
                if f.endswith(".db"):
                    t = os.path.getmtime(fp)
                    if t > latest:
                        latest = t
    if latest:
        from datetime import datetime
        info(f"最后更新: {datetime.fromtimestamp(latest).strftime('%Y-%m-%d %H:%M')}")
    print()


def info_cmd(args):
    """查看单只股票数据详情"""
    code = args.code
    manager = _get_manager()
    try:
        stock_info = manager.get_stock_info(code)
    except Exception:
        stock_info = None

    cfg = settings.load()
    data_path = cfg.get("duckdb_data_path", "")

    # 确定 db 文件路径（文件名不含市场后缀）
    market = "SH" if code.endswith(".SH") else ("SZ" if code.endswith(".SZ") else "BJ")
    code_num = code.split(".")[0]
    db_path = os.path.join(data_path, market, f"{code_num}.db")
    if not os.path.exists(db_path):
        db_path = os.path.join(data_path, market, f"{code}.db")

    if not os.path.exists(db_path):
        err(f"数据文件不存在: {db_path}")
        return

    print()
    info(f"股票: {bold(code)}")
    info(f"文件: {dim(db_path)} ({_format_size(os.path.getsize(db_path))})")

    sys.path.insert(0, get_code_dir())
    from duckdb_storage.stock_db import StockDB
    db = StockDB(code, data_path)
    try:
        headers = ["周期", "记录数", "开始日期", "结束日期"]
        rows = []
        for period in ["1d", "1m", "5m", "tick"]:
            try:
                count = db.get_record_count(period)
                if count > 0:
                    dr = db.get_data_range(period)
                    rows.append([period, str(count), str(dr[0]) if dr else "-", str(dr[1]) if dr else "-"])
                else:
                    rows.append([period, "0", "-", "-"])
            except Exception:
                rows.append([period, "-", "-", "-"])
        print_table(headers, rows)
    finally:
        db.close()
    print()


def _ensure_benchmark_data(source, args):
    """确保 000300.SH 基准数据存在（2010年至今的日线）

    每次 download 时自动检查，缺失或不完整则自动补充。
    """
    BENCHMARK = "000300.SH"
    BENCHMARK_START = "20100101"

    try:
        manager = _get_manager()
    except SystemExit:
        return

    need_download = False
    stock_info = manager.get_stock_info(BENCHMARK)
    if not stock_info or not stock_info.get("has_1d"):
        need_download = True
    else:
        try:
            db = manager.get_stock_db(BENCHMARK)
            data_range = db.get_data_range("1d")
            if data_range and data_range[0]:
                min_date = data_range[0]
                min_year = min_date.year if hasattr(min_date, 'year') else int(str(min_date)[:4])
                if min_year > 2010:
                    need_download = True
            else:
                need_download = True
        except Exception:
            need_download = True

    if not need_download:
        return

    end_date = time.strftime("%Y%m%d")
    info(f"检测到 {BENCHMARK} 基准数据缺失或不完整，自动补充 {BENCHMARK_START} ~ {end_date} 的日线...")

    from types import SimpleNamespace
    temp_args = SimpleNamespace(
        start=BENCHMARK_START,
        end=end_date,
        force=True,
        workers=1,
    )

    try:
        if source == "xtdata":
            _download_xtdata([BENCHMARK], ["1d"], ["front"], temp_args)
        elif source == "baostock":
            _download_baostock([BENCHMARK], ["1d"], temp_args)
        elif source == "tushare":
            _download_tushare([BENCHMARK], ["1d"], ["front"], temp_args)
        ok(f"{BENCHMARK} 基准数据补充完成")
    except Exception as e:
        warn(f"{BENCHMARK} 基准数据补充失败: {e}")

    print()


def download(args):
    """从指定数据源下载数据"""
    source = args.source
    stocks = resolve_stock_list(args.stocks, args.pool, args.file)
    if not stocks:
        err("未指定股票，请使用 --stocks, --pool 或 --file")
        return

    periods = [p.strip() for p in args.period.split(",")] if args.period else ["1d"]
    adj_types = [a.strip() for a in args.adj.split(",")] if args.adj else ["front"]

    # 校验数据源与周期兼容性
    source_caps = {
        "xtdata":   {"periods": ["1d", "1m", "5m", "tick"], "adj": ["none", "front", "back", "front_ratio", "back_ratio"]},
        "baostock": {"periods": ["1d", "5m"], "adj": ["none", "front", "back"]},
        "tushare":  {"periods": ["1d", "1m", "5m"], "adj": ["none", "front", "back"]},
    }
    if source not in source_caps:
        err(f"未知数据源: {source}，可选: xtdata, baostock, tushare")
        return
    caps = source_caps[source]
    for p in periods:
        if p not in caps["periods"]:
            err(f"{source} 不支持 {p} 周期，可用: {', '.join(caps['periods'])}")
            return
    for a in adj_types:
        if a not in caps["adj"]:
            err(f"{source} 不支持 {a} 复权，可用: {', '.join(caps['adj'])}")
            return

    print()
    info(f"数据源: {bold(source)} | 股票: {len(stocks)} 只 | 周期: {', '.join(periods)}")
    info(f"复权: {', '.join(adj_types)} | 覆写: {'是' if args.force else '否'}")
    if args.start:
        info(f"区间: {args.start} ~ {args.end or '至今'}")
    print()

    sys.path.insert(0, get_code_dir())

    # 确保基准数据 000300.SH 存在
    _ensure_benchmark_data(source, args)

    try:
        if source == "xtdata":
            _download_xtdata(stocks, periods, adj_types, args)
        elif source == "baostock":
            _download_baostock(stocks, periods, args)
        elif source == "tushare":
            _download_tushare(stocks, periods, adj_types, args)
    except KeyboardInterrupt:
        print()
        warn("下载已停止（Ctrl+C）")


def _download_xtdata(stocks, periods, adj_types, args):
    """通过 xtdata (miniQMT) 下载"""
    check_xtquant()
    from duckdb_storage.import_worker import MultiProcessImporter, dict_to_dataframe
    manager = _get_manager()
    workers = getattr(args, "workers", 2) or 2

    dividend_types = [a for a in adj_types if a != "none"]

    imp = MultiProcessImporter(num_workers=workers)
    imp.start()

    total = len(stocks) * len(periods)
    completed = 0
    failed = 0

    interrupted = False
    try:
        for stock in stocks:
            for period in periods:
                imp.add_task(stock, period,
                             args.start or "20200101",
                             args.end or time.strftime("%Y%m%d"),
                             dividend_types=dividend_types or None)

        while True:
            try:
                result = imp.get_result(timeout=0.5)
                if result is None:
                    if imp.is_done():
                        break
                    continue
                completed += 1
                stock = result.get("stock", "")
                period = result.get("period", "")
                if result.get("success") and result.get("df_dict"):
                    df = dict_to_dataframe(result["df_dict"])
                    if df is not None and len(df) > 0:
                        manager.save_kline_data(df, stock, period)
                else:
                    failed += 1

                progress_bar(completed, total, prefix=f"{stock} ", suffix="")
            except Exception:
                if imp.is_done():
                    break
    except KeyboardInterrupt:
        interrupted = True
        print()
        warn("收到 Ctrl+C，正在停止下载任务...")

    finally:
        imp.stop()

    print()
    if interrupted:
        warn(f"下载已中断: 已完成 {completed}/{total}，成功 {completed - failed}，失败 {failed}")
    else:
        ok(f"下载完成: 成功 {completed - failed}/{total}" + (f"，失败 {failed}" if failed else ""))


def _download_baostock(stocks, periods, args):
    """通过 BaoStock 下载"""
    manager = _get_manager()

    try:
        from duckdb_storage.baostock_import_worker import MultiProcessBaoStockImporter
    except ImportError:
        err("baostock 未安装，请运行: pip install baostock")
        return

    workers = getattr(args, "workers", 2) or 2
    imp = MultiProcessBaoStockImporter(num_workers=workers)
    imp.start()

    total = len(stocks) * len(periods)
    completed = 0
    failed = 0

    interrupted = False
    try:
        start_d = _to_dash_date(args.start) if args.start else "2020-01-01"
        end_d = _to_dash_date(args.end) if args.end else time.strftime("%Y-%m-%d")
        for stock in stocks:
            bs_code = _to_bs_code(stock)
            for period in periods:
                imp.add_task(stock, bs_code, period, start_d, end_d)

        while True:
            try:
                result = imp.get_result(timeout=0.5)
                if result is None:
                    if imp.is_done():
                        break
                    continue
                completed += 1
                stock = result.get("stock_code", result.get("stock", ""))
                if result.get("success") and result.get("df_dict"):
                    from duckdb_storage.import_worker import dict_to_dataframe
                    df = dict_to_dataframe(result["df_dict"])
                    if df is not None and len(df) > 0:
                        manager.save_kline_data(df, stock, result.get("period", "1d"))
                else:
                    failed += 1

                progress_bar(completed, total, prefix=f"{stock} ")
            except Exception:
                if imp.is_done():
                    break
    except KeyboardInterrupt:
        interrupted = True
        print()
        warn("收到 Ctrl+C，正在停止下载任务...")
    finally:
        imp.stop()

    print()
    if interrupted:
        warn(f"下载已中断: 已完成 {completed}/{total}，成功 {completed - failed}，失败 {failed}")
    else:
        ok(f"下载完成: 成功 {completed - failed}/{total}" + (f"，失败 {failed}" if failed else ""))


def _download_tushare(stocks, periods, adj_types, args):
    """通过 Tushare 下载"""
    import base64
    cfg = settings.load()
    token_b64 = cfg.get("tushare_token", "")
    if not token_b64:
        err("Tushare Token 未配置，请运行: kh config set tushare_token <token>")
        return

    try:
        token = base64.b64decode(token_b64).decode()
    except Exception:
        token = token_b64

    from duckdb_storage.tushare_importer import TushareImporter
    manager = _get_manager()

    imp = TushareImporter(
        token=token,
        use_proxy=cfg.get("tushare_use_proxy", False),
        proxy_url=cfg.get("tushare_proxy_url", ""),
        api_url=cfg.get("tushare_api_url", ""),
    )

    if not imp.test_connection():
        err("Tushare 连接失败，请检查 Token 和网络")
        return

    freq_map = {"1d": "D", "1m": "1min", "5m": "5min"}
    want_front = "front" in adj_types
    want_back = "back" in adj_types
    start = args.start or "20200101"
    end = args.end or time.strftime("%Y%m%d")

    total = len(stocks) * len(periods)
    completed = 0
    failed = 0

    interrupted = False
    try:
        for stock in stocks:
            ts_code = stock
            for period in periods:
                completed += 1
                progress_bar(completed, total, prefix=f"{stock} {period} ")
                try:
                    freq = freq_map.get(period, "D")
                    if freq == "D":
                        df = _retry(lambda: imp.download_daily(ts_code, start, end),
                                    desc=f"{stock} {period}")
                    else:
                        start_dt = f"{start[:4]}-{start[4:6]}-{start[6:8]} 09:00:00"
                        end_dt = f"{end[:4]}-{end[4:6]}-{end[6:8]} 15:00:00"
                        df = _retry(lambda: imp.download_minutes(ts_code, freq, start_dt, end_dt),
                                    desc=f"{stock} {period}")

                    if df is None or len(df) == 0:
                        failed += 1
                        continue

                    # 复权处理
                    if want_front or want_back:
                        try:
                            adj_df = imp.download_adj_factor(ts_code, start, end)
                            if adj_df is not None and len(adj_df) > 0:
                                if want_front:
                                    df = imp.mul_qfq(df, adj_df)
                                if want_back:
                                    df = imp.mul_hfq(df, adj_df)
                        except Exception:
                            pass

                    manager.save_kline_data(df, stock, period)
                except Exception:
                    failed += 1
    except KeyboardInterrupt:
        interrupted = True
        print()
        warn("收到 Ctrl+C，正在停止下载任务...")

    print()
    if interrupted:
        warn(f"下载已中断: 已完成 {completed}/{total}，成功 {completed - failed}，失败 {failed}")
    else:
        ok(f"下载完成: 成功 {completed - failed}/{total}" + (f"，失败 {failed}" if failed else ""))


def scan(args):
    """扫描数据缺口"""
    manager = _get_manager()
    period = args.period or "1d"

    try:
        print("  正在读取股票列表...", end="\r")
        stocks = manager.get_available_stocks()
        print(" " * 50, end="\r")
    except Exception as e:
        print(" " * 50, end="\r")
        err(f"读取失败: {e}")
        return

    print()
    info(f"扫描 {bold(period)} 数据完整性...")

    target_stocks = None
    if args.stocks:
        target_stocks = set(resolve_stock_list(args.stocks, None, None))

    incomplete = []
    complete = 0

    for code in stocks:
        if target_stocks is not None and code not in target_stocks:
            continue
        try:
            missing = manager.get_missing_dates(code, period,
                                                 args.start or "20200101",
                                                 args.end or time.strftime("%Y%m%d"))
            if missing and len(missing) > 0:
                incomplete.append((code, missing))
            else:
                complete += 1
        except Exception:
            complete += 1

    if incomplete:
        for code, missing in incomplete[:20]:
            n = len(missing) if isinstance(missing, list) else missing
            warn(f"{code}  缺失 {n} 个交易日")
        if len(incomplete) > 20:
            warn(f"... 还有 {len(incomplete) - 20} 只")
    print()
    info(f"完整: {green(str(complete))} | 有缺口: {yellow(str(len(incomplete)))}")

    if args.fix and incomplete:
        fix_source = args.source or _default_source()
        available, fix_err_msg = _validate_source(fix_source)
        if not available:
            err(f"数据源 {fix_source} 不可用: {fix_err_msg}")
            return
        print()
        info("开始补充缺失数据...")
        # 复用 download 逻辑
        fix_stocks = [code for code, _ in incomplete]
        class FakeArgs:
            pass
        fa = FakeArgs()
        fa.stocks = ",".join(fix_stocks)
        fa.pool = None
        fa.file = None
        fa.period = period
        fa.adj = "front"
        fa.start = args.start or "20200101"
        fa.end = args.end or time.strftime("%Y%m%d")
        fa.force = False
        fa.workers = 2
        fa.source = args.source or _default_source()
        download(fa)
    elif incomplete:
        print(f"  使用 {dim('--fix')} 自动补充缺失数据")
    print()


def export(args):
    """导出为 CSV"""
    code = args.code
    period = args.period or "1d"
    manager = _get_manager()

    sys.path.insert(0, get_code_dir())
    from duckdb_storage.stock_db import StockDB

    cfg = settings.load()
    data_path = cfg.get("duckdb_data_path", "")
    market = "SH" if code.endswith(".SH") else ("SZ" if code.endswith(".SZ") else "BJ")
    code_num = code.split(".")[0]
    db_path = os.path.join(data_path, market, f"{code_num}.db")
    if not os.path.exists(db_path):
        db_path = os.path.join(data_path, market, f"{code}.db")

    if not os.path.exists(db_path):
        err(f"数据文件不存在: {db_path}")
        return

    db = StockDB(code, data_path)
    try:
        df = db.get_kline(period, args.start, args.end)
        if df is None or len(df) == 0:
            warn(f"{code} 无 {period} 数据")
            return
        output = args.output or f"{code}_{period}.csv"
        df.to_csv(output, index=True, encoding="utf-8-sig")
        ok(f"已导出: {output} ({len(df)} 条)")
    finally:
        db.close()


def repair(args):
    """WAL 修复"""
    sys.path.insert(0, get_code_dir())
    from duckdb_storage.wal_repair import repair_data_root
    cfg = settings.load()
    data_path = args.db_path or cfg.get("duckdb_data_path", "")
    if not data_path:
        err("请指定数据路径")
        return
    print()
    info(f"修复 DuckDB 数据: {data_path}")
    repair_data_root(data_path, memory_limit=args.memory_limit or "256MB")
    ok("修复完成")
    print()


def update_pool(args):
    """更新预设板块成分股列表"""
    check_xtquant()
    code_dir = get_code_dir()
    sys.path.insert(0, code_dir)
    output_dir = os.path.join(code_dir, "data")
    try:
        from khQTTools import get_stock_list, save_stock_list_to_csv
        info("正在更新成分股列表...")
        stock_dict = get_stock_list()
        if not stock_dict:
            err("获取股票列表失败，请确认 miniQMT 已启动并登录")
            return
        save_stock_list_to_csv(stock_dict, output_dir)
        # 统计已写入的板块
        total = sum(len(v) for v in stock_dict.values() if isinstance(v, list))
        ok(f"成分股列表更新完成，共 {len(stock_dict)} 个板块 / {total} 条记录")
        info(f"输出目录: {output_dir}")
    except Exception as e:
        err(f"更新失败: {e}")
        err("此功能需要 xtquant (miniQMT) 支持")


def sync(args):
    """同步当日数据"""
    cfg = settings.load()
    source = _default_source()

    if args.schedule:
        _run_scheduled_sync(args.schedule, args)
        return

    info("同步当日数据...")
    sys.path.insert(0, get_code_dir())
    try:
        from khQTTools import KhQuTools
        tools = KhQuTools()
        if not tools.is_trade_day(time.strftime("%Y%m%d")):
            warn("今天不是交易日，跳过同步")
            return
    except Exception as e:
        warn(f"判断交易日失败: {e}，将强制执行同步")

    manager = _get_manager()
    try:
        print("  正在读取股票列表...", end="\r")
        stock_codes = manager.get_available_stocks()
        print(" " * 50, end="\r")
    except Exception:
        print(" " * 50, end="\r")
        err("无法获取股票列表")
        return

    if not stock_codes:
        warn("数据库中无股票，请先用 kh data download 下载数据")
        return

    period_str = args.period if hasattr(args, "period") and args.period else "1d"
    periods = [p.strip() for p in period_str.split(",")]
    info(f"同步 {len(stock_codes)} 只股票的 {', '.join(periods)} 数据")

    class FakeArgs:
        pass
    fa = FakeArgs()
    fa.stocks = ",".join(stock_codes)
    fa.pool = None
    fa.file = None
    fa.period = ",".join(periods)
    fa.adj = "front"
    fa.start = time.strftime("%Y%m%d")
    fa.end = time.strftime("%Y%m%d")
    fa.force = False
    fa.workers = 2
    fa.source = source
    download(fa)


def _run_scheduled_sync(schedule_time, args):
    """定时同步模式"""
    try:
        import schedule as sched_lib
    except ImportError:
        err("定时同步需要 schedule 库: pip install schedule")
        return
    info(f"定时同步模式: 每个交易日 {schedule_time} 执行")
    info("按 Ctrl+C 退出")

    import copy
    def job():
        sync_args = copy.deepcopy(args)
        sync_args.schedule = None
        sync(sync_args)

    sched_lib.every().monday.at(schedule_time).do(job)
    sched_lib.every().tuesday.at(schedule_time).do(job)
    sched_lib.every().wednesday.at(schedule_time).do(job)
    sched_lib.every().thursday.at(schedule_time).do(job)
    sched_lib.every().friday.at(schedule_time).do(job)

    try:
        while True:
            sched_lib.run_pending()
            time.sleep(30)
    except KeyboardInterrupt:
        print()
        ok("定时同步已停止")


def _to_dash_date(d):
    """YYYYMMDD -> YYYY-MM-DD"""
    d = d.replace("-", "")
    if len(d) == 8:
        return f"{d[:4]}-{d[4:6]}-{d[6:8]}"
    return d


def _to_bs_code(code):
    """转换为 BaoStock 代码格式"""
    if code.endswith(".SH"):
        return "sh." + code[:6]
    elif code.endswith(".SZ"):
        return "sz." + code[:6]
    return code


def _default_source():
    """根据配置推断默认数据源"""
    cfg = settings.load()
    if cfg.get("tushare_token"):
        return "tushare"
    if cfg.get("baostock_enabled"):
        return "baostock"
    return "xtdata"


def _format_size(size_bytes):
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 ** 2:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 ** 3:
        return f"{size_bytes / 1024**2:.1f} MB"
    else:
        return f"{size_bytes / 1024**3:.2f} GB"
