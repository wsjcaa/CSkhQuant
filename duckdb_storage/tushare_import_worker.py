# -*- coding: utf-8 -*-
"""
Tushare 导入工作线程

负责在后台线程中执行 tushare 数据下载，并将结果存入 DuckDB。
信号接口与 BaoStockImportThread 保持一致，便于 viewer.py 统一处理。
"""

from __future__ import annotations

import bisect
import logging
import os
import sys
import time
import traceback
from datetime import datetime, timedelta
from typing import List, Dict, Any

from PyQt5.QtCore import QThread, pyqtSignal

from .tushare_importer import TushareImporter
from .manager import DuckDBManager

logger = logging.getLogger(__name__)

# 项目根目录（duckdb_storage 的上一级），供 khQTTools 导入使用
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TushareImportThread(QThread):
    """
    Tushare 数据下载线程

    下载完成后自动调用 DuckDBManager.save_kline_data() 存入本地库。

    Signals:
        progress(completed, total)  : 已完成/总任务数
        status(msg)                 : 当前状态文本（显示在状态标签）
        log(msg)                    : 日志行（追加到日志框）
        finished(ok, summary)       : 全部完成，ok=True/False，summary=摘要文本
    """

    _TS_FREQ_MAP = {"1d": "D", "1m": "1min", "5m": "5min"}

    progress = pyqtSignal(int, int, int, int)  # (已完成, 总数, 总请求数, 最近一分钟请求数)
    status   = pyqtSignal(str)            # 状态文本
    log      = pyqtSignal(str)            # 日志行
    finished = pyqtSignal(bool, str)      # (成功, 摘要)

    def __init__(
        self,
        token:           str,
        use_proxy:       bool,
        proxy_url:       str,
        stock_list:      List[str],
        periods:         List[Dict[str, Any]],
        manager:         DuckDBManager,
        api_url:         str = "",
        force_overwrite: bool = False,
        parent=None,
    ):
        """
        Args:
            token           : tushare token
            use_proxy       : 是否使用代理
            proxy_url       : 代理地址
            stock_list      : 股票代码列表，格式 ['000001.SZ', ...]
            periods         : 下载任务列表，每项形如：
                              {
                                'period':     '1d' / '1m' / '5m',
                                'start_date': 'YYYYMMDD'（日线）或 'YYYY-MM-DD HH:MM:SS'（分钟），
                                'end_date':   同上，
                                'adj_front':  bool  # 是否同时下载前复权
                                'adj_back':   bool  # 是否同时下载后复权
                              }
            manager         : DuckDBManager 实例（共享主线程连接缓存以防冲突）
            api_url         : API 地址，留空使用默认值
            force_overwrite : True = 强制覆写（跳过缺口检测，全量重新下载）
                              False = 增量模式（默认，仅下载缺失数据段）
        """
        super().__init__(parent)
        self.token           = token
        self.use_proxy       = use_proxy
        self.proxy_url       = proxy_url
        self.api_url         = api_url
        self.stock_list      = stock_list
        self.periods         = periods
        self.manager         = manager
        self.force_overwrite = force_overwrite
        self._stop_flag      = False

    def stop(self):
        """请求停止（线程检查此标志后会在下一个股票处退出）。"""
        self._stop_flag = True

    def _normalize_benchmark_dataframe(self, df):
        """指数没有复权，补齐前后复权列，避免基线读取时出现空值。"""
        if df is None or df.empty:
            return df

        df = df.copy()
        for suffix in ("front", "back", "front_ratio", "back_ratio"):
            for field in ("open", "high", "low", "close"):
                src = field
                dst = f"{field}_{suffix}"
                if src in df.columns and dst not in df.columns:
                    df[dst] = df[src]
        return df

    def _ensure_benchmark_data(
        self,
        importer: TushareImporter,
        mgr: DuckDBManager,
        latest_trade_date: str | None,
    ):
        """补充数据前确保 000300.SH 日线基准已存在。"""
        benchmark_code = "000300.SH"

        try:
            self.status.emit("检查基准指数 000300.SH 数据...")
            stocks_db = mgr.get_available_stocks(period="1d")
            if benchmark_code in stocks_db:
                self.log.emit("[基线] 000300.SH 日线数据已存在")
                return

            end_date = latest_trade_date or datetime.now().strftime("%Y%m%d")
            start_date = (datetime.now() - timedelta(days=365 * 20)).strftime("%Y%m%d")

            self.log.emit(
                f"[基线] 未找到 000300.SH 日线数据，正在通过 Tushare 下载 {start_date} ~ {end_date}"
            )
            df = importer.download_index_daily(benchmark_code, start_date, end_date)
            df = self._normalize_benchmark_dataframe(df)

            if df is None or df.empty:
                self.log.emit("[警告] 000300.SH 基线数据下载失败或返回为空，请稍后重试")
                return

            last_error = None
            for attempt in range(2):
                try:
                    if hasattr(mgr, "close_all_no_checkpoint"):
                        mgr.close_all_no_checkpoint()
                    elif hasattr(mgr, "close_all"):
                        mgr.close_all()

                    if attempt > 0:
                        self.log.emit(f"[基线] 正在重试写入 000300.SH（第 {attempt + 1} 次）")

                    records = mgr.save_kline_data(df, benchmark_code, "1d", "none")
                    if records > 0:
                        self.log.emit(f"[基线] 已成功补齐 000300.SH 日线数据，共 {records} 条记录")
                    else:
                        self.log.emit("[警告] 000300.SH 基线数据已下载，但写入记录数为 0")
                    return
                except Exception as save_err:
                    last_error = save_err
                    if "Cannot open file" not in str(save_err):
                        raise
                    time.sleep(0.6)

            raise last_error
        except Exception as e:
            self.log.emit(f"[警告] 检查/下载 000300.SH 基线数据失败: {e}")

    # ------------------------------------------------------------------
    # 主逻辑
    # ------------------------------------------------------------------

    def run(self):
        importer = TushareImporter(
            token=self.token,
            use_proxy=self.use_proxy,
            proxy_url=self.proxy_url,
            api_url=self.api_url,
        )

        # 验证连接
        self.status.emit("正在验证 token...")
        ok, msg = importer.test_connection()
        if not ok:
            self.log.emit(f"[错误] {msg}")
            self.finished.emit(False, f"token 验证失败: {msg}")
            return

        self.log.emit(f"[OK] {msg}")

        # 使用传入的 manager，避免"Database is already open"锁冲突
        mgr = self.manager

        # 预查最新交易日（供日线使用，避免传未来日期）
        self.status.emit("查询最新交易日...")
        try:
            latest_trade_date = importer.get_latest_trade_date()
            self.log.emit(f"最新交易日: {latest_trade_date}")
        except Exception as e:
            latest_trade_date = None
            self.log.emit(f"[警告] 获取最新交易日失败: {e}，将使用设定的 end_date")

        self._ensure_benchmark_data(importer, mgr, latest_trade_date)

        # 构建任务列表：(stock, period_info)
        tasks = [(s, p) for s in self.stock_list for p in self.periods]
        total     = len(tasks)
        completed = 0
        errors    = 0

        self.progress.emit(0, total, 0, 0)
        self.status.emit(f"开始下载，共 {total} 个任务...")

        for stock_code, period_info in tasks:
            if self._stop_flag:
                self.log.emit("用户已停止")
                break

            period     = period_info["period"]
            start_date = period_info["start_date"]
            end_date   = period_info.get("end_date", "")
            do_none    = period_info.get("adj_none",  True)
            do_front   = period_info.get("adj_front", period_info.get("adj", False))
            do_back    = period_info.get("adj_back",  False)

            # 日线 end_date：若用户指定日期超过最新交易日（如填了未来日期）则截断，否则保留用户设定
            if period == "1d" and latest_trade_date and end_date > latest_trade_date:
                end_date = latest_trade_date

            # 确定本次需要下载的时间区间列表
            if self.force_overwrite:
                # 强制覆写：使用完整时间范围
                download_ranges = [(start_date, end_date)]
            else:
                # 增量模式（默认）：扫描 DuckDB 中的缺失数据段，只补充缺失部分
                self.status.emit(f"[{completed + 1}/{total}] {stock_code} [{period}] 扫描缺失...")
                download_ranges = self._get_missing_ranges(
                    mgr, stock_code, period, start_date, end_date,
                )
                if not download_ranges:
                    self.log.emit(f"[{completed + 1}/{total}] [跳过] {stock_code} {period} 数据已是最新，无需补充")
                    completed += 1
                    self.progress.emit(completed, total, importer.request_count, len(importer.request_times))
                    continue
                if len(download_ranges) > 1:
                    self.log.emit(
                        f"[{completed + 1}/{total}] [扫描] {stock_code} {period} 发现 {len(download_ranges)} 段缺失数据"
                    )

            self.status.emit(f"[{completed + 1}/{total}] {stock_code} [{period}]...")

            try:
                adj_parts = [x for x, f in [("前复权", do_front), ("后复权", do_back)] if f]
                adj_note  = f"（含{'/'.join(adj_parts)}）" if adj_parts else ""
                total_saved = 0
                for r_start, r_end in download_ranges:
                    if self._stop_flag:
                        break
                    saved, _, _ = self._download_and_save_batch(
                        importer, mgr, stock_code, period, r_start, r_end,
                        do_none=do_none, do_front=do_front, do_back=do_back,
                    )
                    total_saved += saved
                self.log.emit(f"[{completed + 1}/{total}] [OK] {stock_code} {period}  共 {total_saved} 条{adj_note}")

            except Exception as e:
                errors += 1
                self.log.emit(f"[{completed + 1}/{total}] [错误] {stock_code} {period}: {e}")
                logger.debug(traceback.format_exc())

            completed += 1
            self.progress.emit(completed, total, importer.request_count, len(importer.request_times))

        # 汇总
        summary = (
            f"完成 {completed}/{total} 个任务"
            + (f"，其中 {errors} 个出错" if errors else "")
        )
        self.status.emit(summary)
        self.finished.emit(errors == 0, summary)

    # ------------------------------------------------------------------
    # 内部：每个 (stock, period) 只下载一次 raw、一次 adj_factor，再分别保存
    # ------------------------------------------------------------------

    def _download_and_save_batch(
        self,
        importer:   TushareImporter,
        mgr:        DuckDBManager,
        stock_code: str,
        period:     str,
        start_date: str,
        end_date:   str,
        do_none:    bool,
        do_front:   bool,
        do_back:    bool,
    ) -> tuple:
        """
        下载一次 raw、一次 adj_factor，将前/后复权列合并进同一行后只写库一次。

        表主键为 time（单列），同一时间戳只允许一行。所有复权类型通过不同的列
        （open_front/open_back 等）存在同一行里，而非用 dividend_type 区分多行。

        返回 (saved, saved if do_front else 0, saved if do_back else 0)。
        """
        freq = self._TS_FREQ_MAP.get(period, "D")

        # 1. 下载原始数据
        if period == "1d":
            df_raw = importer.download_daily(stock_code, start_date, end_date, adj="none")
        else:
            df_raw = importer.download_minutes(stock_code, freq, start_date, end_date)

        if df_raw is None or df_raw.empty:
            return 0, 0, 0

        # 2. 计算复权价，将结果列合并到 df_raw（单行包含全部数据）
        _front_cols = ["open_front", "high_front", "low_front", "close_front"]
        _back_cols  = ["open_back",  "high_back",  "low_back",  "close_back"]

        if do_front or do_back:
            # ETF不使用复权因子或者有专门的接口，我们复用下载模块的处理，这里直接下载即可，处理逻辑在内部
            df_factor = importer.download_adj_factor(stock_code)
            if not df_factor.empty and {"adj_factor", "trade_date"}.issubset(df_factor.columns):
                if do_front and do_back:
                    df_f, df_b = TushareImporter._apply_both_adj(df_raw, df_factor)
                    for col in _front_cols:
                        if not df_f.empty and col in df_f.columns:
                            df_raw[col] = df_f[col].values
                    for col in _back_cols:
                        if not df_b.empty and col in df_b.columns:
                            df_raw[col] = df_b[col].values
                elif do_front:
                    df_f = TushareImporter._apply_adj(df_raw, df_factor, mode="qfq")
                    for col in _front_cols:
                        if not df_f.empty and col in df_f.columns:
                            df_raw[col] = df_f[col].values
                else:
                    df_b = TushareImporter._apply_adj(df_raw, df_factor, mode="hfq")
                    for col in _back_cols:
                        if not df_b.empty and col in df_b.columns:
                            df_raw[col] = df_b[col].values

        # 3. 单次写库（所有复权列已合并在同一行，dividend_type='none' 标识原始数据）
        saved = mgr.save_kline_data(
            df=df_raw, stock_code=stock_code, period=period, dividend_type="none",
        )
        return saved, saved if do_front else 0, saved if do_back else 0

    # ------------------------------------------------------------------
    # 增量辅助：扫描 DuckDB 缺失数据，返回需要下载的区间列表
    # ------------------------------------------------------------------

    def _get_missing_ranges(
        self,
        mgr:        DuckDBManager,
        stock_code: str,
        period:     str,
        start_date: str,
        end_date:   str,
    ) -> list:
        """
        扫描 DuckDB 中 [start_date, end_date] 内缺失的交易日，
        按连续段分组，返回需要下载的 (start, end) 区间列表。

        日线格式：'YYYYMMDD'；分钟线格式：'YYYY-MM-DD HH:MM:SS'。
        发生异常时回退到 [(start_date, end_date)]（全量下载）。
        返回空列表表示数据已完整，无需下载。
        """
        is_daily = (period == "1d")

        # 统一转为 YYYYMMDD 做日级别检测
        def to_8(d: str) -> str:
            return d[:10].replace("-", "")[:8] if "-" in d else d[:8]

        start_8 = to_8(start_date)
        end_8   = to_8(end_date)

        try:
            # 1. 获取 DB 中已有日期（YYYYMMDD 字符串集合）
            existing_dict  = mgr.get_existing_dates_batch(stock_code, [period])
            existing_dates = existing_dict.get(period, set())

            # 自动扩展检测范围：如果数据库中已有数据，将其时间边界与用户设定范围合并
            # 以确保能检测并填补已有数据范围内的任何内部缺口，以及延伸到用户设定范围
            if existing_dates:
                db_min_date = min(existing_dates)
                db_max_date = max(existing_dates)
                if db_min_date < start_8:
                    start_8 = db_min_date
                if db_max_date > end_8:
                    end_8 = db_max_date

            # 2. 枚举目标范围内所有交易日
            if _PROJECT_ROOT not in sys.path:
                sys.path.insert(0, _PROJECT_ROOT)
            from khQTTools import is_trade_day
            start_dt = datetime.strptime(start_8, "%Y%m%d")
            end_dt   = datetime.strptime(end_8,   "%Y%m%d")
            all_trade_days = []
            cur = start_dt
            while cur <= end_dt:
                d = cur.strftime("%Y%m%d")
                if is_trade_day(d):
                    all_trade_days.append(d)
                cur += timedelta(days=1)

            # 3. 求缺失交易日
            missing = sorted(d for d in all_trade_days if d not in existing_dates)
            if not missing:
                return []

            # 4. 分组：若两个相邻缺失日之间存在已有数据，则拆分为两段
            sorted_existing = sorted(existing_dates)
            groups = []
            group_start = missing[0]
            for i in range(1, len(missing)):
                prev = missing[i - 1]
                curr = missing[i]
                # 检查 (prev, curr) 之间是否有已有数据
                idx = bisect.bisect_right(sorted_existing, prev)
                if idx < len(sorted_existing) and sorted_existing[idx] < curr:
                    groups.append((group_start, prev))
                    group_start = curr
            groups.append((group_start, missing[-1]))

            # 5. 转换为目标周期的日期字符串格式
            if is_daily:
                return groups  # ('YYYYMMDD', 'YYYYMMDD')
            else:
                def to_min(d8: str, sfx: str) -> str:
                    return f"{d8[:4]}-{d8[4:6]}-{d8[6:]} {sfx}"
                return [(to_min(s, "09:00:00"), to_min(e, "15:00:00")) for s, e in groups]

        except Exception as e:
            logger.debug(f"_get_missing_ranges failed for {stock_code} {period}: {e}, fallback to full range")
            return [(start_date, end_date)]
