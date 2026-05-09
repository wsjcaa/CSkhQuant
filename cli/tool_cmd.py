# coding: utf-8
"""kh tool - 小工具"""
import os
import sys
import time
from cli.utils import ok, err, info, bold, dim, print_table, POOL_MAP, get_code_dir, _read_stock_csv


def trade_day(args):
    """查询交易日"""
    sys.path.insert(0, get_code_dir())

    if args.range_start and args.range_end:
        _list_trade_days(args.range_start, args.range_end)
        return

    date_str = args.date or time.strftime("%Y%m%d")
    # 标准化日期格式
    date_str = date_str.replace("-", "")

    try:
        import holidays
        from datetime import datetime
        dt = datetime.strptime(date_str, "%Y%m%d")
        cn_holidays = holidays.China(years=dt.year)
        is_weekend = dt.weekday() >= 5
        is_holiday = dt in cn_holidays

        if is_weekend:
            err(f"{date_str} ({_weekday(dt)}) 非交易日 (周末)")
        elif is_holiday:
            err(f"{date_str} ({_weekday(dt)}) 非交易日 (节假日)")
        else:
            ok(f"{date_str} ({_weekday(dt)}) 是交易日")
    except ImportError:
        err("需要 holidays 库: pip install holidays")
    except Exception as e:
        err(f"查询失败: {e}")


def _list_trade_days(start, end):
    """列出区间内的交易日"""
    try:
        import holidays
        from datetime import datetime, timedelta
        start_dt = datetime.strptime(start.replace("-", ""), "%Y%m%d")
        end_dt = datetime.strptime(end.replace("-", ""), "%Y%m%d")
        cn_holidays = holidays.China(years=range(start_dt.year, end_dt.year + 1))

        days = []
        dt = start_dt
        while dt <= end_dt:
            if dt.weekday() < 5 and dt not in cn_holidays:
                days.append(dt.strftime("%Y-%m-%d") + f" ({_weekday(dt)})")
            dt += timedelta(days=1)

        print()
        info(f"交易日: {start} ~ {end} (共 {bold(str(len(days)))} 天)")
        for d in days:
            print(f"    {d}")
        print()
    except ImportError:
        err("需要 holidays 库: pip install holidays")


def pool(args):
    """查看预设股票池"""
    if args.all or not args.name:
        print()
        info("可用预设股票池:")
        headers = ["名称", "描述", "CSV文件"]
        rows = [[k, v[0], v[1]] for k, v in POOL_MAP.items()]
        print_table(headers, rows)
        print()
        return

    name = args.name.lower()
    if name not in POOL_MAP:
        err(f"未知股票池: {name}")
        info(f"可用: {', '.join(POOL_MAP.keys())}")
        return

    desc, csv_name = POOL_MAP[name]
    code_dir = get_code_dir()
    csv_path = os.path.join(code_dir, "data", csv_name)
    if not os.path.exists(csv_path):
        csv_path = os.path.join(code_dir, "data", "stock_lists", csv_name)

    if not os.path.exists(csv_path):
        err(f"股票池文件不存在: {csv_name}")
        err(f"请先运行: kh data update-pool")
        return

    codes = _read_stock_csv(csv_path)
    print()
    info(f"股票池: {bold(desc)} ({len(codes)} 只)")
    # 每行显示 6 只
    for i in range(0, len(codes), 6):
        chunk = codes[i:i+6]
        print(f"    {'  '.join(chunk)}")
    print()


def _weekday(dt):
    names = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    return names[dt.weekday()]
