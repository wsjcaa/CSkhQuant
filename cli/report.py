# coding: utf-8
"""HTML 回测报告生成器"""
import os
import json
import math
from cli.utils import ok, err, info, dim


def generate_report(backtest_dir, output_path=None):
    """生成单次回测 HTML 报告"""
    import pandas as pd

    config_path = os.path.join(backtest_dir, "config.csv")
    trades_path = os.path.join(backtest_dir, "trades.csv")
    daily_path = os.path.join(backtest_dir, "daily_stats.csv")
    benchmark_path = os.path.join(backtest_dir, "benchmark.csv")

    if not os.path.exists(config_path):
        err(f"缺少 config.csv: {backtest_dir}")
        return None

    # 读取数据
    cfg_df = pd.read_csv(config_path)
    cfg = cfg_df.iloc[0].to_dict() if len(cfg_df) > 0 else {}

    trades_df = pd.read_csv(trades_path) if os.path.exists(trades_path) else pd.DataFrame()
    daily_df = pd.read_csv(daily_path) if os.path.exists(daily_path) else pd.DataFrame()
    bench_df = pd.read_csv(benchmark_path) if os.path.exists(benchmark_path) else pd.DataFrame()

    strategy_name = os.path.splitext(os.path.basename(str(cfg.get("strategy_file", "未知"))))[0]
    start_time = str(cfg.get("start_time", ""))[:8]
    end_time = str(cfg.get("end_time", ""))[:8]
    init_capital = float(cfg.get("init_capital", 1000000))

    # 计算绩效指标
    metrics = _calc_metrics(daily_df, trades_df, bench_df, init_capital)

    # 生成图表数据
    chart_data = _build_chart_data(daily_df, trades_df, bench_df, init_capital)

    # 交易记录表
    trades_html = _build_trades_table(trades_df)

    # 日收益表
    daily_html = _build_daily_table(daily_df)

    # 个股分析
    stock_analysis = _build_stock_analysis(trades_df, daily_df)

    # 个股 K 线数据（日线+日内）
    stock_kline_data = _load_stock_kline_data(trades_df, start_time, end_time)

    # 月度收益数据
    monthly_data = _calc_monthly_returns(daily_df)

    # 收益分布数据
    dist_data = _calc_return_distribution(daily_df)

    # 渲染 HTML
    html = _render_html(
        strategy_name=strategy_name,
        period=f"{start_time} ~ {end_time}",
        metrics=metrics,
        chart_data=chart_data,
        trades_html=trades_html,
        daily_html=daily_html,
        stock_analysis=stock_analysis,
        monthly_data=monthly_data,
        dist_data=dist_data,
        stock_kline_data=stock_kline_data,
    )

    if not output_path:
        output_path = os.path.join(backtest_dir, "report.html")

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    return output_path


def generate_index(results_dir, output_path=None):
    """生成回测索引页"""
    import pandas as pd
    import glob
    from datetime import datetime

    dirs = [d for d in glob.glob(os.path.join(results_dir, "*")) if os.path.isdir(d)]
    dirs.sort(key=os.path.getmtime, reverse=True)

    rows = []
    for d in dirs:
        cfg_path = os.path.join(d, "config.csv")
        sum_path = os.path.join(d, "summary.csv")
        if not os.path.exists(cfg_path):
            continue
        try:
            cfg = pd.read_csv(cfg_path).iloc[0].to_dict()
            s = pd.read_csv(sum_path).iloc[0].to_dict() if os.path.exists(sum_path) else {}
        except Exception:
            continue

        report_path = os.path.join(d, "report.html")
        has_report = os.path.exists(report_path)
        mtime = datetime.fromtimestamp(os.path.getmtime(d)).strftime("%Y-%m-%d %H:%M")

        rows.append({
            "dir": os.path.basename(d),
            "strategy": os.path.splitext(os.path.basename(str(cfg.get("strategy_file", "?"))))[0],
            "period": f"{str(cfg.get('start_time', ''))[:8]} ~ {str(cfg.get('end_time', ''))[:8]}",
            "total_return": s.get("total_return", 0),
            "max_drawdown": s.get("max_drawdown", 0),
            "annual_return": s.get("annual_return", 0),
            "trade_days": s.get("trade_days", 0),
            "mtime": mtime,
            "report_link": f"{os.path.basename(d)}/report.html" if has_report else "",
        })

    html = _render_index_html(rows)
    if not output_path:
        output_path = os.path.join(results_dir, "index.html")
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)
    return output_path


def _find_col(df, candidates):
    """在 DataFrame 中查找第一个存在的列名"""
    if df is None or df.empty:
        return None
    for c in candidates:
        if c in df.columns:
            return c
    return None


def _split_benchmark(bench_df, daily_df):
    """将 benchmark.csv 拆分为 (base_price, 回测期间的 close 数组)。

    benchmark.csv 包含回测前一交易日的数据（用作基准起点），
    base_price = 前一交易日收盘价，bench_closes = 回测期间的收盘价序列。
    """
    if bench_df is None or bench_df.empty or "close" not in bench_df.columns:
        return None, []
    closes = bench_df["close"].dropna().values
    if len(closes) < 2:
        return (float(closes[0]) if len(closes) == 1 else None), list(closes)
    # 如果 benchmark.csv 比 daily_stats 多出前面的行，说明包含了前一交易日
    n_daily = len(daily_df) if daily_df is not None and not daily_df.empty else 0
    if len(closes) > n_daily and n_daily > 0:
        # 多出的前面几行是回测前的数据，取最后一行作为 base
        extra = len(closes) - n_daily
        base_price = float(closes[extra - 1])
        bench_closes = closes[extra:]
        return base_price, bench_closes
    # 旧格式（没有前一交易日数据），用首行作为 base
    return float(closes[0]), closes


def _calc_metrics(daily_df, trades_df, bench_df, init_capital):
    """计算绩效指标（算法与 GUI backtest_result_window 一致）"""
    import numpy as np
    m = {}
    if daily_df.empty:
        return m

    m["init_capital"] = init_capital
    assets = daily_df["total_asset"].values if "total_asset" in daily_df.columns else []
    if len(assets) == 0:
        return m

    m["final_capital"] = float(assets[-1])
    total_ret = (assets[-1] - init_capital) / init_capital * 100
    m["total_return"] = total_ret
    n_days = len(assets)
    m["trade_days"] = n_days

    if n_days > 1:
        ann_ret = (pow(1 + total_ret / 100, 250 / n_days) - 1) * 100
    else:
        ann_ret = 0
    m["annual_return"] = ann_ret

    # 最大回撤
    peak = assets[0]
    max_dd = 0
    for v in assets:
        if v > peak:
            peak = v
        dd = (peak - v) / peak * 100 if peak > 0 else 0
        if dd > max_dd:
            max_dd = dd
    m["max_drawdown"] = max_dd

    # 日收益率（daily_return 已经是小数形式，如 0.003 = 0.3%，不要再除100）
    if "daily_return" in daily_df.columns:
        daily_rets = daily_df["daily_return"].dropna().values
    else:
        daily_rets = np.array([(assets[i] - assets[i-1]) / assets[i-1] if assets[i-1] else 0
                               for i in range(1, len(assets))])

    rf = 0.03  # 无风险利率
    n = len(daily_rets)
    bench_daily = None
    base_price, bench_closes = _split_benchmark(bench_df, daily_df)
    if base_price and len(bench_closes) > 0:
        bench_closes_arr = np.array(bench_closes, dtype=float)
        first_ret = (bench_closes_arr[0] - base_price) / base_price
        rest_rets = np.diff(bench_closes_arr) / bench_closes_arr[:-1] if len(bench_closes_arr) > 1 else np.array([])
        bench_daily = np.concatenate([[first_ret], rest_rets])

    # 年化波动率 σp = √(250/n · Σ(r - r̄)²)（与 GUI calculate_volatility 一致）
    if n > 1:
        r_mean = daily_rets.mean()
        vol = float(np.sqrt((250 / n) * np.sum((daily_rets - r_mean) ** 2)))
        m["volatility"] = vol * 100

        # 夏普比率 = (年化收益率 - 无风险利率) / 年化波动率
        ann_ret_dec = ann_ret / 100
        m["sharpe"] = float((ann_ret_dec - rf) / vol) if vol > 0 else 0
    else:
        m["volatility"] = 0
        m["sharpe"] = 0

    # 索提诺比率（与 GUI calculate_sortino_ratio 一致）
    if n > 1:
        total_ret_dec = (1 + daily_rets).prod() - 1
        ann_ret_for_sort = pow(1 + total_ret_dec, 250 / n) - 1
        if bench_daily is not None and len(bench_daily) == len(daily_rets):
            diff_sq = np.where(daily_rets < bench_daily, (daily_rets - bench_daily) ** 2, 0)
        else:
            diff_sq = np.where(daily_rets < 0, daily_rets ** 2, 0)
        downside_risk = float(np.sqrt((250 / n) * np.sum(diff_sq)))
        m["sortino"] = float((ann_ret_for_sort - rf) / downside_risk) if downside_risk > 0 else 0
    else:
        m["sortino"] = 0

    # 胜率 / 盈亏比 / 最大单笔盈亏（成本法配对，与 GUI 一致）
    dir_col = _find_col(trades_df, ["direction", "action"])
    code_col = _find_col(trades_df, ["code", "stock_code"])
    m["total_trades"] = len(trades_df)
    win_count = loss_count = 0
    total_profit = total_loss = 0.0
    max_profit = 0.0
    max_loss = 0.0
    if not trades_df.empty and dir_col and code_col:
        for stock in trades_df[code_col].unique():
            st = trades_df[trades_df[code_col] == stock].sort_values(
                "datetime" if "datetime" in trades_df.columns else trades_df.columns[0])
            position = 0
            cost_basis = 0.0
            for _, row in st.iterrows():
                action = row.get(dir_col, "")
                vol = int(row.get("volume", 0))
                price = float(row.get("price", 0))
                if action in ("buy", "买入"):
                    new_pos = position + vol
                    cost_basis = (cost_basis * position + price * vol) / new_pos if new_pos > 0 else 0
                    position = new_pos
                elif action in ("sell", "卖出") and position > 0:
                    sell_vol = min(position, vol)
                    pnl = (price - cost_basis) * sell_vol
                    if pnl > 0:
                        win_count += 1
                        total_profit += pnl
                        max_profit = max(max_profit, pnl)
                    elif pnl < 0:
                        loss_count += 1
                        total_loss += abs(pnl)
                        max_loss = max(max_loss, abs(pnl))
                    position -= sell_vol
    sell_count = win_count + loss_count
    m["win_rate"] = (win_count / sell_count * 100) if sell_count > 0 else 0
    m["profit_ratio"] = (total_profit / total_loss) if total_loss > 0 else 0
    m["max_profit"] = max_profit
    m["max_loss"] = max_loss

    # 日均交易次数
    m["daily_trades"] = len(trades_df) / n_days if n_days > 0 else 0

    # 最大连续盈利/亏损天数
    max_win_streak = max_loss_streak = 0
    cur_streak = 0
    cur_sign = None
    for r in daily_rets:
        if r > 0:
            if cur_sign == 1:
                cur_streak += 1
            else:
                cur_streak = 1
                cur_sign = 1
            max_win_streak = max(max_win_streak, cur_streak)
        elif r < 0:
            if cur_sign == -1:
                cur_streak += 1
            else:
                cur_streak = 1
                cur_sign = -1
            max_loss_streak = max(max_loss_streak, cur_streak)
        else:
            cur_streak = 0
            cur_sign = None
    m["max_win_streak"] = max_win_streak
    m["max_loss_streak"] = max_loss_streak

    # 基准收益 & 基准年化
    if base_price and len(bench_closes) > 0:
        bench_ret = (bench_closes[-1] / base_price - 1) * 100
        m["bench_return"] = bench_ret
        if n_days > 1:
            m["bench_annual"] = (pow(1 + bench_ret / 100, 250 / n_days) - 1) * 100
        else:
            m["bench_annual"] = 0

    # 阿尔法 & 贝塔
    if bench_daily is not None and len(bench_daily) > 10 and n > 10:
        min_len = min(len(daily_rets), len(bench_daily))
        sr = daily_rets[:min_len]
        br = bench_daily[:min_len]
        cov = np.cov(sr, br)
        beta = float(cov[0, 1] / cov[1, 1]) if cov[1, 1] > 0 else 0
        m["beta"] = beta
        bench_ann = m.get("bench_annual", 0)
        alpha = (ann_ret - (rf * 100 + beta * (bench_ann - rf * 100))) / 100
        m["alpha"] = float(alpha)
    else:
        m["alpha"] = 0
        m["beta"] = 0

    return m


def _build_chart_data(daily_df, trades_df, bench_df, init_capital):
    """构建图表 JSON 数据"""
    data = {"dates": [], "nav": [], "benchmark": [], "drawdown": [], "daily_pnl": [], "buy_vol": [], "sell_vol": []}

    if daily_df.empty:
        return json.dumps(data, ensure_ascii=False)

    dates = daily_df["date"].astype(str).tolist() if "date" in daily_df.columns else list(range(len(daily_df)))
    assets = daily_df["total_asset"].values if "total_asset" in daily_df.columns else []

    data["dates"] = dates
    data["nav"] = [round(float(v / init_capital), 4) for v in assets]

    # 回撤
    peak = assets[0]
    for v in assets:
        if v > peak:
            peak = v
        dd = -((peak - v) / peak * 100) if peak > 0 else 0
        data["drawdown"].append(round(float(dd), 2))

    # 日盈亏
    for i in range(len(assets)):
        pnl = float(assets[i] - assets[i-1]) if i > 0 else 0
        data["daily_pnl"].append(round(pnl, 2))

    # 基准净值：benchmark.csv close / 前一交易日收盘价（与 GUI 一致）
    base_price, bench_closes = _split_benchmark(bench_df, daily_df)
    if base_price and len(bench_closes) > 0:
        data["benchmark"] = [round(float(v / base_price), 4) for v in bench_closes]

    # 买卖量（按日汇总）
    if not trades_df.empty:
        date_col = _find_col(trades_df, ["datetime", "time", "trade_time"])
        dir_col = _find_col(trades_df, ["action", "direction"])
        vol_col = _find_col(trades_df, ["volume", "traded_volume"])
        if date_col and dir_col and vol_col:
            buy_map = {}
            sell_map = {}
            for _, row in trades_df.iterrows():
                d = str(row[date_col])[:10]
                vol = float(row[vol_col])
                direction = str(row[dir_col])
                if direction in ("buy", "买入"):
                    buy_map[d] = buy_map.get(d, 0) + vol
                else:
                    sell_map[d] = sell_map.get(d, 0) + vol
            data["buy_vol"] = [buy_map.get(d[:10], 0) for d in dates]
            data["sell_vol"] = [-sell_map.get(d[:10], 0) for d in dates]

    return json.dumps(data, ensure_ascii=False)


def _build_trades_table(trades_df):
    """构建交易记录 HTML 表格"""
    if trades_df.empty:
        return "<p class='empty'>无交易记录</p>"

    cols = {
        "datetime": "交易时间", "time": "交易时间", "trade_time": "交易时间",
        "code": "证券代码", "stock_code": "证券代码",
        "action": "方向", "direction": "方向",
        "price": "成交价", "traded_price": "成交价",
        "volume": "数量", "traded_volume": "数量",
        "amount": "金额", "traded_amount": "金额",
        "commission": "手续费",
        "total_asset": "总资产",
    }
    avail_cols = [(c, cols[c]) for c in trades_df.columns if c in cols]
    if not avail_cols:
        return "<p class='empty'>无法解析交易记录</p>"

    rows_html = ""
    for _, row in trades_df.iterrows():
        cells = ""
        for col, _ in avail_cols:
            val = row[col]
            if col in ("direction", "action"):
                val = "买入" if str(val) in ("buy", "买入") else "卖出"
                cls = "buy" if val == "买入" else "sell"
                cells += f"<td class='{cls}'>{val}</td>"
            elif isinstance(val, float):
                cells += f"<td>{val:,.2f}</td>"
            else:
                cells += f"<td>{val}</td>"
        rows_html += f"<tr>{cells}</tr>\n"

    header = "".join(f"<th>{name}</th>" for _, name in avail_cols)
    return f"<table class='data-table'><thead><tr>{header}</tr></thead><tbody>{rows_html}</tbody></table>"


def _build_daily_table(daily_df):
    """构建日收益表格"""
    if daily_df.empty:
        return "<p class='empty'>无日收益数据</p>"

    cols = ["date", "total_asset", "market_value", "cash", "daily_return"]
    names = ["日期", "总资产", "持仓市值", "可用资金", "日收益率(%)"]
    avail = [(c, n) for c, n in zip(cols, names) if c in daily_df.columns]

    rows_html = ""
    for _, row in daily_df.iterrows():
        cells = ""
        for col, _ in avail:
            val = row[col]
            if col == "daily_return":
                cls = "pos" if float(val) >= 0 else "neg"
                cells += f"<td class='{cls}'>{float(val):+.2f}%</td>"
            elif isinstance(val, float):
                cells += f"<td>{val:,.2f}</td>"
            else:
                cells += f"<td>{val}</td>"
        rows_html += f"<tr>{cells}</tr>\n"

    header = "".join(f"<th>{n}</th>" for _, n in avail)
    return f"<table class='data-table'><thead><tr>{header}</tr></thead><tbody>{rows_html}</tbody></table>"


def _build_stock_analysis(trades_df, daily_df=None):
    """构建个股分析数据（成本法，与 GUI stock_analysis_window 一致）"""
    if trades_df.empty:
        return "[]"
    code_col = _find_col(trades_df, ["code", "stock_code"])
    dir_col = _find_col(trades_df, ["action", "direction"])
    if not code_col or not dir_col:
        return "[]"

    # 从 daily_stats 最后一天的 positions 提取各股票的最终市值
    final_market_values = {}
    if daily_df is not None and not daily_df.empty and "positions" in daily_df.columns:
        try:
            last_pos = daily_df["positions"].iloc[-1]
            if isinstance(last_pos, str) and last_pos.strip():
                import numpy as np
                pos_dict = eval(last_pos, {"np": np, "numpy": np})
            elif isinstance(last_pos, dict):
                pos_dict = last_pos
            else:
                pos_dict = {}
            for code, info in pos_dict.items():
                if isinstance(info, dict) and "market_value" in info:
                    final_market_values[code] = float(info["market_value"])
        except Exception:
            pass

    stocks = trades_df[code_col].unique().tolist()
    analysis = []
    for stock in stocks:
        st = trades_df[trades_df[code_col] == stock].sort_values(
            "datetime" if "datetime" in trades_df.columns else trades_df.columns[0])
        is_buy = st[dir_col].isin(["buy", "买入"])
        is_sell = st[dir_col].isin(["sell", "卖出"])
        buys = int(is_buy.sum())
        sells = int(is_sell.sum())
        buy_amount = st.loc[is_buy, "amount"].sum() if "amount" in st.columns else 0
        sell_amount = st.loc[is_sell, "amount"].sum() if "amount" in st.columns else 0
        # 成本法计算盈亏
        position = 0
        total_cost = 0.0
        cum_pnl = 0.0
        last_price = 0.0
        for _, row in st.iterrows():
            action = row.get(dir_col, "")
            volume = int(row.get("volume", 0))
            last_price = float(row.get("price", 0))
            amount = float(row.get("amount", 0))
            fee = sum(float(row.get(c, 0)) for c in ["commission", "stamp_tax", "transfer_fee", "flow_fee"])
            if action in ("buy", "买入"):
                position += volume
                total_cost += amount + fee
            elif action in ("sell", "卖出"):
                if position > 0 and total_cost > 0:
                    sell_cost = (total_cost / position) * volume
                    cum_pnl += amount - sell_cost - fee
                    total_cost -= sell_cost
                position = max(position - volume, 0)
                if position == 0:
                    total_cost = 0
        # 未平仓浮动盈亏：优先用 daily_stats 的真实市值，否则降级用最后成交价
        unrealized = 0.0
        if position > 0:
            if stock in final_market_values:
                unrealized = final_market_values[stock] - total_cost
            else:
                unrealized = position * last_price - total_cost
        net_pnl = cum_pnl + unrealized
        analysis.append({
            "code": str(stock), "buys": buys, "sells": sells,
            "buy_amount": round(float(buy_amount), 2),
            "sell_amount": round(float(sell_amount), 2),
            "net_pnl": round(float(net_pnl), 2),
        })

    return json.dumps(analysis, ensure_ascii=False)


def _load_stock_kline_data(trades_df, start_time, end_time):
    """加载个股 K 线数据（日线+交易日的日内线）"""
    if trades_df.empty:
        return "{}"

    code_col = _find_col(trades_df, ["code", "stock_code"])
    dir_col = _find_col(trades_df, ["action", "direction"])
    time_col = _find_col(trades_df, ["datetime", "time", "trade_time"])
    if not code_col:
        return "{}"

    try:
        from cli import settings
        cfg = settings.load()
        data_path = cfg.get("duckdb_data_path", "")
        if not data_path:
            return "{}"
        import sys
        from cli.utils import get_code_dir
        sys.path.insert(0, get_code_dir())
        from duckdb_storage.stock_db import StockDB
    except Exception:
        return "{}"

    stocks = trades_df[code_col].unique().tolist()
    result = {}

    for stock in stocks:
        try:
            db = StockDB(stock, data_path)
        except Exception:
            continue

        try:
            # 日线数据
            df = db.get_kline("1d", start_time, end_time)
            if df is None or len(df) == 0:
                continue

            dates = []
            ohlc = []
            volumes = []
            for _, row in df.iterrows():
                d = str(row["time"])[:10]
                dates.append(d)
                o = float(row.get("open_front", row["open"]))
                h = float(row.get("high_front", row["high"]))
                l = float(row.get("low_front", row["low"]))
                c = float(row.get("close_front", row["close"]))
                ohlc.append([round(o, 3), round(c, 3), round(l, 3), round(h, 3)])
                volumes.append(int(row.get("volume", 0)))

            # 该股票的交易记录
            st = trades_df[trades_df[code_col] == stock]
            trades = []
            trade_dates = set()
            for _, row in st.iterrows():
                td = str(row[time_col]) if time_col else ""
                action = str(row[dir_col]) if dir_col else ""
                price = float(row.get("price", 0))
                vol = int(row.get("volume", 0))
                trades.append({
                    "datetime": td, "date": td[:10],
                    "action": "buy" if action in ("buy", "买入") else "sell",
                    "price": round(price, 3), "volume": vol,
                })
                trade_dates.add(td[:10])

            # 日内数据（只加载有交易的日期，优先 5m，退而求 1m）
            intraday = {}
            for td in trade_dates:
                td_fmt = td.replace("-", "")
                for period in ["5m", "1m"]:
                    try:
                        idf = db.get_kline(period, td_fmt, td_fmt)
                        if idf is not None and len(idf) > 0:
                            times = []
                            iohlc = []
                            for _, ir in idf.iterrows():
                                t = str(ir["time"])[11:16]
                                io = float(ir.get("open_front", ir["open"]))
                                ih = float(ir.get("high_front", ir["high"]))
                                il = float(ir.get("low_front", ir["low"]))
                                ic = float(ir.get("close_front", ir["close"]))
                                times.append(t)
                                iohlc.append([round(io, 3), round(ic, 3), round(il, 3), round(ih, 3)])
                            intraday[td] = {"times": times, "ohlc": iohlc, "period": period}
                            break
                    except Exception:
                        continue

            result[stock] = {
                "dates": dates, "ohlc": ohlc, "volumes": volumes,
                "trades": trades, "intraday": intraday,
            }
        except Exception:
            pass
        finally:
            db.close()

    return json.dumps(result, ensure_ascii=False)


def _calc_monthly_returns(daily_df):
    """计算月度收益"""
    if daily_df.empty or "total_asset" not in daily_df.columns or "date" not in daily_df.columns:
        return "[]"

    import pandas as pd
    df = daily_df.copy()
    df["date"] = pd.to_datetime(df["date"].astype(str))
    df["ym"] = df["date"].dt.to_period("M")

    monthly = []
    for ym, group in df.groupby("ym"):
        assets = group["total_asset"].values
        if len(assets) > 1:
            ret = (assets[-1] - assets[0]) / assets[0] * 100
        elif len(assets) == 1:
            ret = 0
        else:
            continue
        monthly.append({"year": ym.year, "month": ym.month, "return": round(ret, 2)})

    return json.dumps(monthly, ensure_ascii=False)


def _calc_return_distribution(daily_df):
    """计算收益率分布"""
    if daily_df.empty:
        return "[]"
    if "daily_return" in daily_df.columns:
        rets = daily_df["daily_return"].dropna().tolist()
    elif "total_asset" in daily_df.columns:
        assets = daily_df["total_asset"].values
        rets = []
        for i in range(1, len(assets)):
            rets.append((assets[i] - assets[i-1]) / assets[i-1] * 100 if assets[i-1] else 0)
    else:
        return "[]"
    return json.dumps([round(r, 4) for r in rets], ensure_ascii=False)


def _load_icon_base64(size=None):
    """加载 logo 图标并转为 base64，可选缩放到指定尺寸"""
    import base64
    import io
    icon_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "icons", "stock_icon.png")
    try:
        if size:
            from PIL import Image
            img = Image.open(icon_path)
            img = img.resize((size, size), Image.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return base64.b64encode(buf.getvalue()).decode("ascii")
        else:
            with open(icon_path, "rb") as f:
                return base64.b64encode(f.read()).decode("ascii")
    except Exception:
        return ""


def _render_html(strategy_name, period, metrics, chart_data, trades_html, daily_html, stock_analysis, monthly_data, dist_data, stock_kline_data="{}"):
    from datetime import datetime as _dt
    m = metrics
    total_ret = m.get("total_return", 0)
    ret_cls = "pos" if total_ret >= 0 else "neg"
    bench_ret = m.get("bench_return", 0)
    bench_cls = "pos" if bench_ret >= 0 else "neg"
    bench_ann = m.get("bench_annual", 0)
    bench_ann_cls = "pos" if bench_ann >= 0 else "neg"
    alpha_v = m.get("alpha", 0)
    alpha_cls = "pos" if alpha_v >= 0 else "neg"
    sortino_v = m.get("sortino", 0)
    sortino_cls = "pos" if sortino_v >= 0 else "neg"
    report_time = _dt.now().strftime("%Y-%m-%d %H:%M:%S")
    icon_b64 = _load_icon_base64()
    favicon_b64 = _load_icon_base64(size=32) or icon_b64
    favicon_tag = f'<link rel="icon" type="image/png" href="data:image/png;base64,{favicon_b64}">' if favicon_b64 else ""
    logo_img = f'<img src="data:image/png;base64,{icon_b64}" class="logo-img" alt="KhQuant">' if icon_b64 else ""
    footer_logo = f'<img src="data:image/png;base64,{icon_b64}" class="footer-logo" alt="">' if icon_b64 else ""

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>回测报告 · {strategy_name} · KhQuant</title>
{favicon_tag}
<script src="https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js"></script>
<style>
:root {{ --bg: #1a1a2e; --card: #16213e; --border: #2a2a4a; --text: #e0e0e0; --dim: #888;
  --pos: #e74c3c; --neg: #2ecc71; --accent: #3498db; --card-hover: #1a2844; }}
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{ background: var(--bg); color: var(--text); font-family: -apple-system, "Microsoft YaHei", sans-serif; padding: 20px; position: relative; min-height: 100vh; }}
.wm-layer {{ position: fixed; inset: 0; pointer-events: none; z-index: 0; overflow: hidden; }}
.wm-layer span {{ position: absolute; color: rgba(255,255,255,0.07); font-size: 46px; font-weight: 700; letter-spacing: 2px; transform: rotate(-28deg); user-select: none; }}
.wm-layer span:nth-child(1) {{ top: 6%; left: 4%; }}
.wm-layer span:nth-child(2) {{ top: 10%; left: 42%; }}
.wm-layer span:nth-child(3) {{ top: 8%; left: 76%; }}
.wm-layer span:nth-child(4) {{ top: 36%; left: 10%; }}
.wm-layer span:nth-child(5) {{ top: 40%; left: 48%; }}
.wm-layer span:nth-child(6) {{ top: 34%; left: 80%; }}
.wm-layer span:nth-child(7) {{ top: 68%; left: 6%; }}
.wm-layer span:nth-child(8) {{ top: 72%; left: 44%; }}
.wm-layer span:nth-child(9) {{ top: 70%; left: 78%; }}
.container {{ max-width: 1400px; margin: 0 auto; position: relative; z-index: 1; }}
/* ── 头部品牌区 ── */
.header {{ display: flex; align-items: center; gap: 16px; padding-bottom: 20px; margin-bottom: 24px;
  border-bottom: 2px solid transparent; border-image: linear-gradient(90deg, var(--accent), transparent) 1; }}
.logo-img {{ width: 48px; height: 48px; border-radius: 10px; }}
.header-text h1 {{ font-size: 26px; letter-spacing: 1px; margin-bottom: 2px; }}
.header-text .subtitle {{ color: var(--dim); margin-bottom: 0; font-size: 13px; }}
/* ── 指标卡片 ── */
.cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin-bottom: 20px; }}
.card {{ background: var(--card); border-radius: 8px; padding: 16px; border: 1px solid var(--border);
  box-shadow: 0 2px 8px rgba(0,0,0,0.2); transition: transform .15s, box-shadow .15s; }}
.card:hover {{ transform: translateY(-2px); box-shadow: 0 4px 16px rgba(0,0,0,0.3); background: var(--card-hover); }}
.card .label {{ color: var(--dim); font-size: 12px; margin-bottom: 4px; }}
.card .value {{ font-size: 20px; font-weight: bold; font-family: "JetBrains Mono", "Consolas", monospace; }}
.card .value.pos {{ color: var(--pos); }}
.card .value.neg {{ color: var(--neg); }}
/* ── 图表区域 ── */
.chart-box {{ background: var(--card); border-radius: 10px; border: 1px solid var(--border); padding: 16px; margin-bottom: 20px;
  box-shadow: inset 0 1px 4px rgba(0,0,0,0.15); }}
.chart-row {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 20px; }}
@media (max-width: 900px) {{ .chart-row {{ grid-template-columns: 1fr; }} }}
/* ── Tab 标签 ── */
.tabs {{ display: flex; gap: 0; margin-bottom: 16px; flex-wrap: wrap; border-bottom: 1px solid var(--border); }}
.tab {{ background: transparent; border: none; color: var(--dim); padding: 10px 24px;
  cursor: pointer; font-size: 14px; border-bottom: 2px solid transparent; transition: color .15s, border-color .15s; }}
.tab:hover {{ color: var(--text); }}
.tab.active {{ color: var(--accent); border-bottom-color: var(--accent); font-weight: 600; }}
.tab-content {{ display: none; }}
.tab-content.active {{ display: block; }}
/* ── 数据表格 ── */
.data-table {{ width: 100%; border-collapse: collapse; font-size: 13px; font-family: "JetBrains Mono", "Consolas", monospace; }}
.data-table th {{ background: #1e2a45; padding: 10px 12px; text-align: left; position: sticky; top: 0;
  border-bottom: 2px solid var(--accent); cursor: pointer; font-family: -apple-system, "Microsoft YaHei", sans-serif;
  user-select: none; white-space: nowrap; }}
.data-table th:hover {{ background: #253050; }}
.data-table th::after {{ content: ' ⇅'; opacity: 0.3; font-size: 11px; }}
.data-table th[data-sort="asc"]::after {{ content: ' ↑'; opacity: 0.7; }}
.data-table th[data-sort="desc"]::after {{ content: ' ↓'; opacity: 0.7; }}
.data-table td {{ padding: 8px 12px; border-bottom: 1px solid var(--border); }}
.data-table tbody tr:nth-child(even) {{ background: rgba(255,255,255,0.02); }}
.data-table tbody tr:hover {{ background: rgba(52,152,219,0.12); }}
.data-table .buy {{ color: var(--pos); font-weight: bold; }}
.data-table .sell {{ color: var(--neg); font-weight: bold; }}
.data-table .pos {{ color: var(--pos); }}
.data-table .neg {{ color: var(--neg); }}
.table-wrap {{ max-height: 500px; overflow-y: auto; background: var(--card); border-radius: 10px;
  border: 1px solid var(--border); padding: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.15); }}
.empty {{ color: var(--dim); text-align: center; padding: 40px; }}
/* ── 个股选择 ── */
.stock-list {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }}
.stock-btn {{ background: var(--card); border: 1px solid var(--border); color: var(--text); padding: 6px 14px;
  border-radius: 4px; cursor: pointer; font-size: 13px; transition: all .15s; }}
.stock-btn:hover {{ border-color: var(--accent); color: var(--accent); }}
.stock-btn.active {{ background: var(--accent); border-color: var(--accent); color: #fff; }}
/* ── Footer ── */
.footer {{ text-align: center; color: var(--dim); font-size: 12px; padding: 24px 20px;
  border-top: 1px solid var(--border); margin-top: 20px; }}
.footer .footer-logo {{ width: 20px; height: 20px; vertical-align: middle; margin-right: 6px; opacity: 0.6; border-radius: 4px; }}
</style>
</head>
<body>
<div class="wm-layer" aria-hidden="true">
  <span>KhQuant</span><span>KhQuant</span><span>KhQuant</span>
  <span>KhQuant</span><span>KhQuant</span><span>KhQuant</span>
  <span>KhQuant</span><span>KhQuant</span><span>KhQuant</span>
</div>
<div class="container">
<div class="header">
  {logo_img}
  <div class="header-text">
    <h1>回测报告：{strategy_name}</h1>
    <div class="subtitle">{period} · KhQuant 看海量化回测平台 · 报告时间：{report_time}</div>
  </div>
</div>
<div class="cards">
  <div class="card"><div class="label">初始资金</div><div class="value">{m.get('init_capital',0):,.0f}</div></div>
  <div class="card"><div class="label">最终资金</div><div class="value">{m.get('final_capital',0):,.0f}</div></div>
  <div class="card"><div class="label">总收益率</div><div class="value {ret_cls}">{total_ret:+.2f}%</div></div>
  <div class="card"><div class="label">年化收益率</div><div class="value {ret_cls}">{m.get('annual_return',0):+.2f}%</div></div>
  <div class="card"><div class="label">基准收益率</div><div class="value {bench_cls}">{bench_ret:+.2f}%</div></div>
  <div class="card"><div class="label">基准年化收益率</div><div class="value {bench_ann_cls}">{bench_ann:+.2f}%</div></div>
  <div class="card"><div class="label">最大回撤</div><div class="value">{m.get('max_drawdown',0):.2f}%</div></div>
  <div class="card"><div class="label">夏普比率</div><div class="value">{m.get('sharpe',0):.2f}</div></div>
  <div class="card"><div class="label">索提诺比率</div><div class="value {sortino_cls}">{sortino_v:+.2f}</div></div>
  <div class="card"><div class="label">阿尔法</div><div class="value {alpha_cls}">{alpha_v:+.4f}</div></div>
  <div class="card"><div class="label">贝塔</div><div class="value">{m.get('beta',0):+.4f}</div></div>
  <div class="card"><div class="label">胜率</div><div class="value">{m.get('win_rate',0):.1f}%</div></div>
  <div class="card"><div class="label">盈亏比</div><div class="value">{m.get('profit_ratio',0):.2f}</div></div>
  <div class="card"><div class="label">日均交易次数</div><div class="value">{m.get('daily_trades',0):.2f}</div></div>
  <div class="card"><div class="label">最大连续盈利</div><div class="value">{m.get('max_win_streak',0)}天</div></div>
  <div class="card"><div class="label">最大连续亏损</div><div class="value">{m.get('max_loss_streak',0)}天</div></div>
  <div class="card"><div class="label">最大单笔盈利</div><div class="value pos">{m.get('max_profit',0):,.2f}</div></div>
  <div class="card"><div class="label">最大单笔亏损</div><div class="value neg">{m.get('max_loss',0):,.2f}</div></div>
  <div class="card"><div class="label">年化波动率</div><div class="value">{m.get('volatility',0):.2f}%</div></div>
  <div class="card"><div class="label">交易天数</div><div class="value">{m.get('trade_days',0)}</div></div>
</div>

<div class="chart-box"><div id="mainChart" style="height:520px"></div></div>

<div class="chart-row">
  <div class="chart-box"><div id="distChart" style="height:320px"></div></div>
  <div class="chart-box"><div id="monthlyChart" style="height:320px"></div></div>
</div>

<div class="tabs">
  <div class="tab active" onclick="switchTab('trades')">交易记录</div>
  <div class="tab" onclick="switchTab('daily')">日收益</div>
  <div class="tab" onclick="switchTab('stocks')">个股分析</div>
</div>

<div id="tab-trades" class="tab-content active"><div class="table-wrap">{trades_html}</div></div>
<div id="tab-daily" class="tab-content"><div class="table-wrap">{daily_html}</div></div>
<div id="tab-stocks" class="tab-content">
  <div id="stockSelector" class="stock-list"></div>
  <div class="chart-box"><div id="stockKlineChart" style="height:420px"></div></div>
  <div id="stockStats" style="margin:12px 0"></div>
  <div class="table-wrap" id="stockTradesTable"></div>
</div>

<!-- 日内 K 线弹窗 -->
<div id="intradayModal" style="display:none;position:fixed;top:0;left:0;width:100%;height:100%;background:rgba(0,0,0,0.6);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);z-index:1000;justify-content:center;align-items:center">
  <div style="background:var(--card);border-radius:12px;border:1px solid var(--border);width:90%;max-width:1100px;padding:20px;position:relative">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">
      <span id="intradayTitle" style="font-size:16px;font-weight:bold"></span>
      <span onclick="closeIntraday()" style="cursor:pointer;font-size:24px;color:var(--dim)">&times;</span>
    </div>
    <div id="intradayChart" style="height:380px"></div>
  </div>
</div>

<div class="footer">{footer_logo}KhQuant · 看海量化回测平台 · {report_time}</div>
</div>

<script>
const chartData = {chart_data};
const stockData = {stock_analysis};
const monthlyData = {monthly_data};
const distData = {dist_data};
const stockKline = {stock_kline_data};
let currentStock = null;
let stockChart = null;

// 主图：净值+回撤+日盈亏+买卖量
(function() {{
  const ch = echarts.init(document.getElementById('mainChart'));
  const d = chartData;
  const option = {{
    tooltip: {{ trigger: 'axis', axisPointer: {{ type: 'cross' }} }},
    legend: {{ data: ['策略净值', '基准净值', '回撤', '日盈亏'], top: 0, textStyle: {{ color: '#aaa' }} }},
    axisPointer: {{ link: [{{ xAxisIndex: 'all' }}] }},
    grid: [
      {{ left: 60, right: 30, top: 40, height: '35%' }},
      {{ left: 60, right: 30, top: '52%', height: '12%' }},
      {{ left: 60, right: 30, top: '68%', height: '12%' }},
      {{ left: 60, right: 30, top: '84%', height: '12%' }},
    ],
    xAxis: [
      {{ type: 'category', data: d.dates, gridIndex: 0, axisLabel: {{ show: false }} }},
      {{ type: 'category', data: d.dates, gridIndex: 1, axisLabel: {{ show: false }} }},
      {{ type: 'category', data: d.dates, gridIndex: 2, axisLabel: {{ show: false }} }},
      {{ type: 'category', data: d.dates, gridIndex: 3, axisLabel: {{ fontSize: 10, color: '#888' }} }},
    ],
    yAxis: [
      {{ gridIndex: 0, name: '净值', scale: true, splitLine: {{ lineStyle: {{ color: '#2a2a4a' }} }} }},
      {{ gridIndex: 1, name: '回撤%', splitLine: {{ lineStyle: {{ color: '#2a2a4a' }} }} }},
      {{ gridIndex: 2, name: '日盈亏', splitLine: {{ lineStyle: {{ color: '#2a2a4a' }} }} }},
      {{ gridIndex: 3, name: '成交量', splitLine: {{ lineStyle: {{ color: '#2a2a4a' }} }} }},
    ],
    graphic: [{{
      type: 'text', left: 'center', top: 'middle',
      style: {{ text: 'KhQuant', fontSize: 82, fontWeight: 'bold', fontFamily: 'Arial',
        fill: 'rgba(255,255,255,0.07)' }},
      silent: true, z: -1
    }}],
    series: [
      {{ name: '策略净值', type: 'line', data: d.nav, xAxisIndex: 0, yAxisIndex: 0,
        lineStyle: {{ color: '#e74c3c', width: 2 }}, itemStyle: {{ color: '#e74c3c' }}, symbol: 'none' }},
      {{ name: '基准净值', type: 'line', data: d.benchmark, xAxisIndex: 0, yAxisIndex: 0,
        lineStyle: {{ color: '#888', width: 1 }}, itemStyle: {{ color: '#888' }}, symbol: 'none' }},
      {{ name: '回撤', type: 'line', data: d.drawdown, xAxisIndex: 1, yAxisIndex: 1,
        areaStyle: {{ color: 'rgba(231,76,60,0.3)' }}, lineStyle: {{ color: '#e74c3c', width: 1 }}, symbol: 'none' }},
      {{ name: '日盈亏', type: 'bar', data: d.daily_pnl.map(v => ({{ value: v,
        itemStyle: {{ color: v >= 0 ? '#e74c3c' : '#2ecc71' }} }})), xAxisIndex: 2, yAxisIndex: 2 }},
      {{ name: '买入量', type: 'bar', data: d.buy_vol, xAxisIndex: 3, yAxisIndex: 3, stack: 'vol',
        itemStyle: {{ color: '#e74c3c' }} }},
      {{ name: '卖出量', type: 'bar', data: d.sell_vol, xAxisIndex: 3, yAxisIndex: 3, stack: 'vol',
        itemStyle: {{ color: '#2ecc71' }} }},
    ],
    dataZoom: [{{ type: 'inside', xAxisIndex: [0,1,2,3] }}, {{ type: 'slider', xAxisIndex: [0,1,2,3], bottom: 5, height: 16 }}],
    backgroundColor: 'transparent',
  }};
  ch.setOption(option);
  window.addEventListener('resize', () => ch.resize());
}})();

// 收益分布
(function() {{
  if (!distData.length) return;
  const ch = echarts.init(document.getElementById('distChart'));
  const min = Math.floor(Math.min(...distData));
  const max = Math.ceil(Math.max(...distData));
  const bins = 30;
  const step = (max - min) / bins || 1;
  const labels = []; const counts = [];
  for (let i = 0; i < bins; i++) {{
    const lo = min + i * step;
    labels.push(lo.toFixed(2) + '%');
    counts.push(distData.filter(v => v >= lo && v < lo + step).length);
  }}
  ch.setOption({{
    title: {{ text: '日收益率分布', textStyle: {{ color: '#ccc', fontSize: 14 }} }},
    tooltip: {{}},
    xAxis: {{ type: 'category', data: labels, axisLabel: {{ fontSize: 10, color: '#888', rotate: 45 }} }},
    yAxis: {{ splitLine: {{ lineStyle: {{ color: '#2a2a4a' }} }} }},
    graphic: [{{
      type: 'text', left: 'center', top: 'middle',
      style: {{ text: 'KhQuant', fontSize: 52, fontWeight: 'bold', fontFamily: 'Arial',
        fill: 'rgba(255,255,255,0.07)' }},
      silent: true, z: -1
    }}],
    series: [{{ type: 'bar', data: counts, itemStyle: {{ color: '#3498db' }} }}],
    backgroundColor: 'transparent',
  }});
  window.addEventListener('resize', () => ch.resize());
}})();

// 月度收益热力图
(function() {{
  if (!monthlyData.length) return;
  const ch = echarts.init(document.getElementById('monthlyChart'));
  const years = [...new Set(monthlyData.map(d => d.year))].sort();
  const data = monthlyData.map(d => [d.month - 1, years.indexOf(d.year), d.return]);
  const months = ['1月','2月','3月','4月','5月','6月','7月','8月','9月','10月','11月','12月'];
  ch.setOption({{
    title: {{ text: '月度收益热力图', textStyle: {{ color: '#ccc', fontSize: 14 }} }},
    tooltip: {{ formatter: p => p.data ? `${{years[p.data[1]]}}年${{months[p.data[0]]}}：${{p.data[2]}}%` : '' }},
    xAxis: {{ type: 'category', data: months, axisLabel: {{ color: '#888' }} }},
    yAxis: {{ type: 'category', data: years.map(String), axisLabel: {{ color: '#888' }} }},
    visualMap: {{ min: -10, max: 10, calculable: true, orient: 'horizontal', bottom: 0,
      inRange: {{ color: ['#2ecc71', '#1a1a2e', '#e74c3c'] }}, textStyle: {{ color: '#888' }} }},
    graphic: [{{
      type: 'text', left: 'center', top: 'middle',
      style: {{ text: 'KhQuant', fontSize: 52, fontWeight: 'bold', fontFamily: 'Arial',
        fill: 'rgba(255,255,255,0.07)' }},
      silent: true, z: -1
    }}],
    series: [{{ type: 'heatmap', data: data, label: {{ show: true, color: '#ddd', fontSize: 11,
      formatter: p => p.data[2].toFixed(1) + '%' }} }}],
    backgroundColor: 'transparent',
  }});
  window.addEventListener('resize', () => ch.resize());
}})();

// Tab 切换
function switchTab(name) {{
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.tab-content').forEach(t => t.classList.remove('active'));
  event.target.classList.add('active');
  document.getElementById('tab-' + name).classList.add('active');
  if (name === 'stocks') renderStockAnalysis();
}}

// 个股分析
function renderStockAnalysis() {{
  const sel = document.getElementById('stockSelector');
  const codes = Object.keys(stockKline);
  if (!codes.length) {{ sel.innerHTML = "<p class='empty'>无 K 线数据</p>"; return; }}
  sel.innerHTML = codes.map((c, i) =>
    `<div class="stock-btn ${{i===0?'active':''}}" onclick="selectStock('${{c}}',this)">${{c}}</div>`
  ).join('');
  selectStock(codes[0], sel.querySelector('.stock-btn'));
}}

function selectStock(code, el) {{
  document.querySelectorAll('#stockSelector .stock-btn').forEach(b => b.classList.remove('active'));
  if (el) el.classList.add('active');
  currentStock = code;
  drawStockKline(code);
  drawStockStats(code);
  drawStockTrades(code);
}}

function drawStockKline(code) {{
  const d = stockKline[code];
  if (!d) return;
  if (stockChart) stockChart.dispose();
  stockChart = echarts.init(document.getElementById('stockKlineChart'));

  const buyMarkers = d.trades.filter(t => t.action === 'buy').map(t => ({{
    coord: [t.date, t.price], value: 'B',
    symbol: 'arrow', symbolSize: 16,
    symbolOffset: [0, '50%'],
    itemStyle: {{ color: '#e74c3c' }},
    label: {{ show: true, position: 'bottom', color: '#e74c3c', fontSize: 10, fontWeight: 'bold',
      formatter: () => '买 ' + t.price, distance: 5 }}
  }}));
  const sellMarkers = d.trades.filter(t => t.action === 'sell').map(t => ({{
    coord: [t.date, t.price], value: 'S',
    symbol: 'arrow', symbolSize: 16, symbolRotate: 180,
    symbolOffset: [0, '-50%'],
    itemStyle: {{ color: '#2ecc71' }},
    label: {{ show: true, position: 'top', color: '#2ecc71', fontSize: 10, fontWeight: 'bold',
      formatter: () => '卖 ' + t.price, distance: 5 }}
  }}));

  const hasIntraday = Object.keys(d.intraday || {{}}).length > 0;

  stockChart.setOption({{
    tooltip: {{ trigger: 'axis', axisPointer: {{ type: 'cross' }} }},
    legend: {{ data: ['K线', '成交量'], top: 0, textStyle: {{ color: '#aaa' }} }},
    grid: [{{ left: 60, right: 30, top: 40, height: '55%' }}, {{ left: 60, right: 30, top: '72%', height: '18%' }}],
    xAxis: [
      {{ type: 'category', data: d.dates, gridIndex: 0, axisLabel: {{ show: false }}, axisTick: {{ show: false }} }},
      {{ type: 'category', data: d.dates, gridIndex: 1, axisLabel: {{ fontSize: 10, color: '#888' }} }},
    ],
    yAxis: [
      {{ gridIndex: 0, scale: true, splitLine: {{ lineStyle: {{ color: '#2a2a4a' }} }} }},
      {{ gridIndex: 1, scale: true, splitLine: {{ lineStyle: {{ color: '#2a2a4a' }} }} }},
    ],
    graphic: [{{
      type: 'text', left: 'center', top: 'middle',
      style: {{ text: 'KhQuant', fontSize: 60, fontWeight: 'bold', fontFamily: 'Arial',
        fill: 'rgba(255,255,255,0.07)' }},
      silent: true, z: -1
    }}],
    series: [
      {{
        name: 'K线', type: 'candlestick', data: d.ohlc, xAxisIndex: 0, yAxisIndex: 0,
        itemStyle: {{ color: '#e74c3c', color0: '#2ecc71', borderColor: '#e74c3c', borderColor0: '#2ecc71' }},
        markPoint: {{ data: buyMarkers.concat(sellMarkers) }},
      }},
      {{
        name: '成交量', type: 'bar', data: d.volumes.map((v, i) => ({{
          value: v, itemStyle: {{ color: d.ohlc[i][0] <= d.ohlc[i][1] ? '#e74c3c44' : '#2ecc7144' }}
        }})), xAxisIndex: 1, yAxisIndex: 1,
      }},
    ],
    dataZoom: [{{ type: 'inside', xAxisIndex: [0, 1] }}, {{ type: 'slider', xAxisIndex: [0, 1], bottom: 5, height: 16 }}],
    backgroundColor: 'transparent',
  }});

  if (hasIntraday) {{
    stockChart.on('click', function(params) {{
      if (params.componentType === 'series' && params.seriesType === 'candlestick') {{
        const date = d.dates[params.dataIndex];
        if (d.intraday[date]) showIntraday(code, date);
      }}
    }});
  }}
  window.addEventListener('resize', () => stockChart && stockChart.resize());
}}

function drawStockStats(code) {{
  const s = stockData.find(x => x.code === code);
  const el = document.getElementById('stockStats');
  if (!s) {{ el.innerHTML = ''; return; }}
  const pnlCls = (s.net_pnl||0) >= 0 ? 'pos' : 'neg';
  el.innerHTML = `<div class="cards" style="grid-template-columns:repeat(auto-fit,minmax(140px,1fr))">
    <div class="card"><div class="label">买入次数</div><div class="value buy">${{s.buys}}</div></div>
    <div class="card"><div class="label">卖出次数</div><div class="value sell">${{s.sells}}</div></div>
    <div class="card"><div class="label">买入金额</div><div class="value">${{(s.buy_amount||0).toLocaleString('zh',{{maximumFractionDigits:0}})}}</div></div>
    <div class="card"><div class="label">卖出金额</div><div class="value">${{(s.sell_amount||0).toLocaleString('zh',{{maximumFractionDigits:0}})}}</div></div>
    <div class="card"><div class="label">净盈亏</div><div class="value ${{pnlCls}}">${{(s.net_pnl||0)>=0?'+':''}}${{(s.net_pnl||0).toLocaleString('zh',{{minimumFractionDigits:2}})}}</div></div>
  </div>`;
}}

function drawStockTrades(code) {{
  const d = stockKline[code];
  const el = document.getElementById('stockTradesTable');
  if (!d || !d.trades.length) {{ el.innerHTML = "<p class='empty'>无交易</p>"; return; }}
  const hasIntraday = Object.keys(d.intraday || {{}}).length > 0;
  let html = "<table class='data-table'><thead><tr><th>时间</th><th>方向</th><th>价格</th><th>数量</th>";
  if (hasIntraday) html += "<th>日内K线</th>";
  html += "</tr></thead><tbody>";
  d.trades.forEach(t => {{
    const dir = t.action === 'buy' ? '买入' : '卖出';
    const cls = t.action === 'buy' ? 'buy' : 'sell';
    html += `<tr><td>${{t.datetime}}</td><td class='${{cls}}'>${{dir}}</td><td>${{t.price}}</td><td>${{t.volume.toLocaleString()}}</td>`;
    if (hasIntraday) {{
      if (d.intraday[t.date]) html += `<td><span style="color:#3498db;cursor:pointer;text-decoration:underline" onclick="showIntraday('${{code}}','${{t.date}}')">查看</span></td>`;
      else html += `<td style="color:#666">无数据</td>`;
    }}
    html += `</tr>`;
  }});
  html += "</tbody></table>";
  el.innerHTML = html;
}}

// 日内 K 线弹窗
function showIntraday(code, date) {{
  const d = stockKline[code];
  if (!d || !d.intraday[date]) return;
  const id = d.intraday[date];
  document.getElementById('intradayModal').style.display = 'flex';
  document.getElementById('intradayTitle').textContent = `${{code}} ${{date}} 日内${{id.period === '5m' ? '5分钟' : '1分钟'}}K线`;

  const ch = echarts.init(document.getElementById('intradayChart'));
  const trades = d.trades.filter(t => t.date === date);
  const markers = trades.map(t => {{
    let timeStr = t.datetime.length > 10 ? t.datetime.slice(11, 16) : '';
    // 若无具体时间，取开盘附近（第二根K线，避免集合竞价）
    if (!timeStr || !id.times.includes(timeStr)) {{
      timeStr = id.times.length > 1 ? id.times[1] : id.times[0];
    }}
    const isBuy = t.action === 'buy';
    return {{
      coord: [timeStr, t.price],
      symbol: 'arrow', symbolSize: 18,
      symbolRotate: isBuy ? 0 : 180,
      symbolOffset: isBuy ? [0, '50%'] : [0, '-50%'],
      itemStyle: {{ color: isBuy ? '#e74c3c' : '#2ecc71' }},
      label: {{ show: true, position: isBuy ? 'bottom' : 'top',
        color: isBuy ? '#e74c3c' : '#2ecc71', fontSize: 11, fontWeight: 'bold',
        formatter: () => (isBuy ? '买 ' : '卖 ') + t.price, distance: 5 }}
    }};
  }});

  ch.setOption({{
    tooltip: {{ trigger: 'axis', axisPointer: {{ type: 'cross' }} }},
    xAxis: {{ type: 'category', data: id.times, axisLabel: {{ fontSize: 10, color: '#888' }} }},
    yAxis: {{ scale: true, splitLine: {{ lineStyle: {{ color: '#2a2a4a' }} }} }},
    graphic: [{{
      type: 'text', left: 'center', top: 'middle',
      style: {{ text: 'KhQuant', fontSize: 56, fontWeight: 'bold', fontFamily: 'Arial',
        fill: 'rgba(255,255,255,0.08)' }},
      silent: true, z: -1
    }}],
    series: [{{
      type: 'candlestick', data: id.ohlc,
      itemStyle: {{ color: '#e74c3c', color0: '#2ecc71', borderColor: '#e74c3c', borderColor0: '#2ecc71' }},
      markPoint: {{ data: markers }},
    }}],
    dataZoom: [{{ type: 'inside' }}],
    backgroundColor: 'transparent',
  }});
  window._intradayChart = ch;
}}

function closeIntraday() {{
  document.getElementById('intradayModal').style.display = 'none';
  if (window._intradayChart) {{ window._intradayChart.dispose(); window._intradayChart = null; }}
}}

// 表格排序
document.querySelectorAll('.data-table th').forEach(th => {{
  th.addEventListener('click', function() {{
    const table = this.closest('table');
    const idx = Array.from(this.parentNode.children).indexOf(this);
    const rows = Array.from(table.querySelectorAll('tbody tr'));
    const asc = this.dataset.sort !== 'asc';
    this.dataset.sort = asc ? 'asc' : 'desc';
    rows.sort((a, b) => {{
      let av = a.children[idx]?.textContent || '';
      let bv = b.children[idx]?.textContent || '';
      const an = parseFloat(av.replace(/[,%]/g, ''));
      const bn = parseFloat(bv.replace(/[,%]/g, ''));
      if (!isNaN(an) && !isNaN(bn)) return asc ? an - bn : bn - an;
      return asc ? av.localeCompare(bv) : bv.localeCompare(av);
    }});
    const tbody = table.querySelector('tbody');
    rows.forEach(r => tbody.appendChild(r));
  }});
}});
</script>
</body>
</html>"""


def _render_index_html(rows):
    from datetime import datetime as _dt
    report_time = _dt.now().strftime("%Y-%m-%d %H:%M:%S")
    icon_b64 = _load_icon_base64()
    favicon_b64 = _load_icon_base64(size=32) or icon_b64
    favicon_tag = f'<link rel="icon" type="image/png" href="data:image/png;base64,{favicon_b64}">' if favicon_b64 else ""
    logo_img = f'<img src="data:image/png;base64,{icon_b64}" class="logo-img" alt="KhQuant">' if icon_b64 else ""
    footer_logo = f'<img src="data:image/png;base64,{icon_b64}" class="footer-logo" alt="">' if icon_b64 else ""

    rows_html = ""
    for i, r in enumerate(rows, 1):
        ret = r["total_return"]
        ret_cls = "pos" if ret >= 0 else "neg"
        link = f'<a href="{r["report_link"]}" style="color:#3498db">查看报告</a>' if r["report_link"] else '<span style="color:#666">未生成</span>'
        rows_html += f"""<tr>
  <td>{i}</td><td>{r['strategy']}</td><td>{r['period']}</td>
  <td class="{ret_cls}">{ret:+.2f}%</td><td>{r['max_drawdown']:.2f}%</td>
  <td>{r['annual_return']:+.2f}%</td><td>{r['trade_days']}</td>
  <td>{r['mtime']}</td><td>{link}</td>
</tr>"""

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8">
<title>回测历史 · KhQuant</title>
{favicon_tag}
<style>
:root {{ --bg: #1a1a2e; --card: #16213e; --border: #2a2a4a; --text: #e0e0e0; --dim: #888;
  --pos: #e74c3c; --neg: #2ecc71; --accent: #3498db; }}
* {{ margin:0; padding:0; box-sizing:border-box; }}
body {{ background:var(--bg); color:var(--text); font-family:-apple-system,"Microsoft YaHei",sans-serif; padding:30px; position:relative; min-height:100vh; }}
.wm-layer {{ position:fixed; inset:0; pointer-events:none; z-index:0; overflow:hidden; }}
.wm-layer span {{ position:absolute; color:rgba(255,255,255,0.07); font-size:42px; font-weight:700; transform:rotate(-28deg); user-select:none; }}
.wm-layer span:nth-child(1) {{ top:10%; left:8%; }}
.wm-layer span:nth-child(2) {{ top:14%; left:46%; }}
.wm-layer span:nth-child(3) {{ top:40%; left:20%; }}
.wm-layer span:nth-child(4) {{ top:44%; left:64%; }}
.wm-layer span:nth-child(5) {{ top:72%; left:34%; }}
.page {{ position:relative; z-index:1; }}
/* ── 头部品牌区 ── */
.header {{ display:flex; align-items:center; gap:16px; padding-bottom:20px; margin-bottom:24px;
  border-bottom:2px solid transparent; border-image:linear-gradient(90deg, var(--accent), transparent) 1; }}
.logo-img {{ width:48px; height:48px; border-radius:10px; }}
.header-text h1 {{ font-size:26px; letter-spacing:1px; margin-bottom:2px; }}
.header-text .subtitle {{ color:var(--dim); font-size:13px; }}
/* ── 表格 ── */
table {{ width:100%; border-collapse:collapse; background:var(--card); border-radius:10px; overflow:hidden;
  box-shadow:0 2px 8px rgba(0,0,0,0.2); }}
th {{ background:#1e2a45; padding:12px; text-align:left; border-bottom:2px solid var(--accent);
  font-size:13px; }}
td {{ padding:10px 12px; border-bottom:1px solid var(--border); font-family:"JetBrains Mono","Consolas",monospace; font-size:13px; }}
tbody tr:nth-child(even) {{ background:rgba(255,255,255,0.02); }}
tbody tr:hover {{ background:rgba(52,152,219,0.12); }}
.pos {{ color:var(--pos); }} .neg {{ color:var(--neg); }}
a {{ text-decoration:none; color:var(--accent); }} a:hover {{ text-decoration:underline; }}
/* ── Footer ── */
.footer {{ text-align:center; color:var(--dim); font-size:12px; padding:24px 20px;
  border-top:1px solid var(--border); margin-top:20px; }}
.footer-logo {{ width:20px; height:20px; vertical-align:middle; margin-right:6px; opacity:0.6; border-radius:4px; }}
</style></head><body>
<div class="wm-layer" aria-hidden="true">
  <span>KhQuant</span><span>KhQuant</span><span>KhQuant</span><span>KhQuant</span><span>KhQuant</span>
</div>
<div class="page">
<div class="header">
  {logo_img}
  <div class="header-text">
    <h1>回测历史</h1>
    <div class="subtitle">KhQuant 看海量化回测平台</div>
  </div>
</div>
<table><thead><tr>
<th>#</th><th>策略</th><th>区间</th><th>总收益</th><th>最大回撤</th><th>年化收益</th><th>交易天数</th><th>运行时间</th><th>操作</th>
</tr></thead><tbody>{rows_html}</tbody></table>
<div class="footer">{footer_logo}KhQuant · 看海量化回测平台 · {report_time}</div>
</div>
</body></html>"""
