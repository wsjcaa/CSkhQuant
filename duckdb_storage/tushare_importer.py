# -*- coding: utf-8 -*-
"""
Tushare 数据导入核心模块

功能：
- 封装 tushare API 调用，API 地址可由外部配置（默认官方地址）
- 支持可选代理（代理开关）
  不使用代理时自动设置 NO_PROXY 绕过系统代理，直连 tushare 域名
- 乘法前复权：前复权价 = 原始价 × (当日 adj_factor / 最新 adj_factor)
  注意：end_date 必须传最新实际交易日，否则前复权基准日不是今天，结果偏高

使用示例：
    importer = TushareImporter(token="your_token", use_proxy=False)
    ok, msg = importer.test_connection()
    if ok:
        df = importer.mul_qfq("000001.SZ", "20240101", "20241231", freq="D")
"""

from __future__ import annotations

import os
import datetime
import logging

import pandas as pd

logger = logging.getLogger(__name__)

# 默认 API 地址（可在软件设置中修改）
TUSHARE_DEFAULT_URL = "https://api.tushare.pro"

# 日线时间偏移（09:30:00，与 miniQMT 保持一致）
_DAILY_TIME_OFFSET = pd.Timedelta(hours=9, minutes=30)

# 各分钟频率每交易日 bar 数（上午 09:30-11:30 = 121根，下午 13:01-15:00 = 120根）
_BARS_PER_DAY: dict = {
    "1min": 241, "5min": 49, "15min": 17, "30min": 9, "60min": 5,
}


def _normalize_url_text(url: str) -> str:
    """将 URL 中误填的中文冒号规范化为英文冒号。"""
    if not isinstance(url, str):
        return ""
    return url.replace("：", ":").strip()


def _setup_proxy(use_proxy: bool, proxy_url: str = "") -> None:
    """配置或清除代理环境变量。"""
    if use_proxy and proxy_url:
        os.environ["HTTP_PROXY"]  = proxy_url
        os.environ["HTTPS_PROXY"] = proxy_url
        # 不绕过 tushare 域名
        os.environ.pop("NO_PROXY",  None)
        os.environ.pop("no_proxy",  None)
    else:
        # 不使用代理时清除之前可能设置的代理变量，防止残留
        os.environ.pop("HTTP_PROXY",  None)
        os.environ.pop("HTTPS_PROXY", None)
        # 确保 tushare 域名不走系统代理
        existing_domains = set(
            d.strip() for d in os.environ.get("NO_PROXY", "").split(",") if d.strip()
        )
        tushare_domains = {"api.tushare.pro", "tushare.pro", "tushare.xyz"}
        missing = tushare_domains - existing_domains
        if missing:
            all_domains = sorted(existing_domains | tushare_domains)
            os.environ["NO_PROXY"] = ",".join(all_domains)
            os.environ["no_proxy"] = os.environ["NO_PROXY"]


class TushareImporter:
    """
    Tushare 数据导入器

    支持：
    - 日线 / 分钟线原始数据下载
    - 乘法前复权（adj_factor 方式，与 tushare/Wind 一致）
    - 可选代理
    """

    def __init__(
        self,
        token:     str,
        use_proxy: bool = False,
        proxy_url: str  = "",
        api_url:   str  = "",
    ):
        """
        Args:
            token     : tushare token（在 https://tushare.pro 注册获取）
            use_proxy : 是否使用代理
            proxy_url : 代理地址，如 http://127.0.0.1:7890
            api_url   : API 地址，留空则使用默认值 https://api.tushare.pro
                        也可改为镜像站 http://tushare.xyz
        """
        self.token     = token
        self.use_proxy = use_proxy
        self.proxy_url = _normalize_url_text(proxy_url)
        
        # 处理可能的误填，去掉多余的路径
        raw_url = _normalize_url_text(api_url or TUSHARE_DEFAULT_URL).rstrip("/")
        if raw_url.endswith("/daily"):
            raw_url = raw_url[:-6]
            
        self.api_url   = raw_url
        self._pro      = None  # 延迟初始化
        self.request_count = 0
        self.request_times = []  # 记录最近的请求时间戳

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------

    def _get_pro(self):
        """初始化并返回 tushare pro_api 实例（延迟创建，只创建一次）。"""
        if self._pro is not None:
            return self._pro

        try:
            import tushare as ts
            import tushare.pro.client as client
        except ImportError as e:
            raise ImportError(f"未安装 tushare，请执行: pip install tushare  ({e})")

        _setup_proxy(self.use_proxy, self.proxy_url)
        
        base_url = self.api_url.rstrip('/')
        if "api.tushare.pro" in base_url:
            base_url = "http://api.waditu.com/dataapi"
        if not base_url.startswith("http"):
            base_url = "https://" + base_url
            
        client.DataApi._DataApi__http_url = base_url
        self._pro = ts.pro_api(self.token)
        logger.info(f"[TushareImporter] 使用 API 地址: {base_url}")
        return self._pro

    def _call(self, method_name: str, **kwargs) -> pd.DataFrame:
        """统一调用 pro 接口，处理异常，返回 DataFrame（可能为空）。"""
        self.request_count += 1
        import time
        now = time.time()
        self.request_times.append(now)
        # 清理一分钟前的记录
        self.request_times = [t for t in self.request_times if now - t <= 60]

        pro = self._get_pro()
        try:
            # 每次调用前临时确保 URL 正确，防止被其他使用 tushare 的代码篡改
            import tushare.pro.client as client
            base_url = self.api_url.rstrip('/')
            if "api.tushare.pro" in base_url:
                base_url = "http://api.waditu.com/dataapi"
            if not base_url.startswith("http"):
                base_url = "https://" + base_url
            client.DataApi._DataApi__http_url = base_url

            func = getattr(pro, method_name)
            df = func(**kwargs)
            # tushare 有时会返回空列表而不是None或空DataFrame
            if df is None:
                return pd.DataFrame()
            return df
        except Exception as e:
            err_str = str(e)
            if "权限" in err_str or "抱歉，您没有访问该接口的权限" in err_str:
                logger.warning(f"tushare [{method_name}] 调用失败: {e} (您的账号积分可能不足)")
            else:
                logger.warning(f"tushare [{method_name}] 调用失败: {e}")
            return pd.DataFrame()

    # ------------------------------------------------------------------
    # 公开接口
    # ------------------------------------------------------------------

    def test_connection(self) -> tuple[bool, str]:
        """
        验证 token 是否有效。每次调用都重新建立连接（确保测试最新配置）。

        Returns:
            (ok, message)
        """
        try:
            self._pro = None  # 强制重新初始化，确保使用最新 api_url
            pro = self._get_pro()
            # 注意：新注册的 tushare 用户调用 trade_cal 可能因为积分不足（需要120积分）而返回空或报错
            # 这里我们仍然使用 trade_cal 但只请求一天，且不限制返回结果必须非空
            # 如果 token 是错的，底层网络请求就会直接抛出 Exception
            df = pro.trade_cal(exchange="SSE", start_date="20240101", end_date="20240101")
            
            # 只要没有报 token 错误，就认为是连接成功的（即使因为积分问题返回 None 或空 DataFrame）
            return True, f"连接成功（{self.api_url}）"
            
        except Exception as e:
            err_msg = str(e)
            if "token不对" in err_msg or "token" in err_msg.lower():
                return False, f"连接失败: 您的token不正确，请确认。({e})"
            
            if "权限" in err_msg or "积分" in err_msg:
                return True, f"连接成功，但部分接口可能无权限: {err_msg}"
                
            return False, f"连接失败: {e}"

    def get_latest_trade_date(self, ts_code: str = "000001.SZ") -> str:
        """
        查询最近30天内最新实际交易日（tushare 不接受未来日期作为 end_date）。

        Returns:
            'YYYYMMDD' 格式字符串
        """
        today     = datetime.date.today().strftime("%Y%m%d")
        month_ago = (datetime.date.today() - datetime.timedelta(days=30)).strftime("%Y%m%d")
        
        method = "daily"
        if ts_code.endswith((".SH", ".SZ", ".BJ")):
            prefix = ts_code.split('.')[0]
            if prefix.startswith("5") or prefix.startswith("15"):
                method = "fund_daily"
                
        df = self._call(method, ts_code=ts_code, start_date=month_ago, end_date=today)
        if not df.empty and "trade_date" in df.columns:
            return df.sort_values("trade_date", ascending=False)["trade_date"].iloc[0]
        return today

    def download_adj_factor(self, ts_code: str) -> pd.DataFrame:
        """
        获取全量复权因子（不限日期，确保能取到最新一条）。

        Returns:
            DataFrame 含 trade_date, adj_factor（顺序由 API 返回决定，不保证排序）
        """
        method = "adj_factor"
        if ts_code.endswith((".SH", ".SZ", ".BJ")):
            prefix = ts_code.split('.')[0]
            if prefix.startswith("5") or prefix.startswith("15"):
                method = "fund_adj"
                
        return self._call(method, ts_code=ts_code)

    # ------------------------------------------------------------------
    # 分批辅助
    # ------------------------------------------------------------------

    @staticmethod
    def _batch_by_trade_days(
        d_start: "datetime.date",
        d_end:   "datetime.date",
        target_trade_days: int,
    ):
        """
        按"目标交易日数量"将 [d_start, d_end] 切成若干子区间，以自然日估算。

        A股每年约 245 个交易日（扣除周末+约15个法定假日），
        转换系数：1 交易日 ≈ 365/245 ≈ 1.49 自然日。
        保守取 1.55，确保每批自然日数能覆盖目标交易日数且留有余量。

        每批区间 [batch_start, batch_end] 前后不重叠：
          batch_start  = 上一批 batch_end + 1天
          batch_end    = min(batch_start + delta - 1天, d_end)
        这样即使 API 返回了 batch_end 当天的数据，下一批 start 是 batch_end+1，
        不会产生重复记录。
        """
        # 1 交易日 → 自然日，保守系数 1.55
        delta_days = max(1, int(target_trade_days * 1.55))
        delta      = datetime.timedelta(days=delta_days)
        one_day    = datetime.timedelta(days=1)

        batch_start = d_start
        while batch_start <= d_end:
            batch_end = min(batch_start + delta - one_day, d_end)
            yield batch_start, batch_end
            batch_start = batch_end + one_day

    @staticmethod
    def _batch_by_minutes(
        t_start: "datetime.datetime",
        t_end:   "datetime.datetime",
        target_trade_days: int,
    ):
        """
        按"目标交易日数量"将 [t_start, t_end] 切成子区间（分钟级）。

        以 t_start 为基准，每批整倍 delta 对齐，不累积秒数漂移：
          batch N : [t_start + N*delta,  t_start + (N+1)*delta]
        首尾重叠的那一秒由 _merge_chunks 去重处理，不会产生数据丢失或重复。
        """
        delta_days = max(1, int(target_trade_days * 1.55))
        delta      = datetime.timedelta(days=delta_days)

        n = 0
        while True:
            batch_start = t_start + n * delta
            if batch_start > t_end:
                break
            batch_end = min(t_start + (n + 1) * delta, t_end)
            yield batch_start, batch_end
            if batch_end >= t_end:
                break
            n += 1

    # ------------------------------------------------------------------
    # 下载日线
    # ------------------------------------------------------------------

    def download_daily(
        self,
        ts_code:    str,
        start_date: str,
        end_date:   str,
        adj:        str = "none",
    ) -> pd.DataFrame:
        """
        下载日线数据，自动分批（tushare 单次上限约 6000 条）。

        分批策略：以 4000 个交易日为目标，换算成自然日（× 1.55）≈ 6200 天 ≈ 17 年/批，
        远低于 6000 条上限，留有充足余量。

        Args:
            ts_code    : 如 '000001.SZ'
            start_date : 'YYYYMMDD'
            end_date   : 'YYYYMMDD'
            adj        : 'none'=不复权

        Returns:
            DataFrame 含 time(datetime64), open, high, low, close, volume, amount, preClose
            按 time 升序，重复行已去除
        """
        TARGET_TRADE_DAYS = 4000  # 安全上限，4000 交易日 ≈ 16.3 年

        method = "daily"
        if ts_code.endswith((".SH", ".SZ", ".BJ")):
            prefix = ts_code.split('.')[0]
            if prefix.startswith("5") or prefix.startswith("15"):
                method = "fund_daily"

        try:
            d_start = datetime.datetime.strptime(start_date, "%Y%m%d").date()
            d_end   = datetime.datetime.strptime(end_date,   "%Y%m%d").date()
        except ValueError:
            logger.warning(f"[download_daily] 日期格式错误: {start_date} ~ {end_date}，单次请求")
            return self._normalize_daily(
                self._call(method, ts_code=ts_code, start_date=start_date, end_date=end_date)
            )

        if d_start > d_end:
            logger.warning(f"[download_daily] {ts_code}: start_date ({start_date}) > end_date ({end_date})，返回空")
            return pd.DataFrame()

        chunks = []
        for b_start, b_end in self._batch_by_trade_days(d_start, d_end, TARGET_TRADE_DAYS):
            s = b_start.strftime("%Y%m%d")
            e = b_end.strftime("%Y%m%d")
            logger.debug(f"[download_daily] {ts_code} {s} ~ {e}")

            df_chunk = self._call(method, ts_code=ts_code, start_date=s, end_date=e)
            if df_chunk is not None and not df_chunk.empty:
                chunks.append(self._normalize_daily(df_chunk))

        return self._merge_chunks(chunks, time_col="time")

    def download_index_daily(
        self,
        ts_code: str,
        start_date: str,
        end_date: str,
    ) -> pd.DataFrame:
        """
        下载指数日线数据（如 000300.SH），自动分批并标准化为 DuckDB 格式。

        Returns:
            DataFrame 含 time(datetime64), open, high, low, close, volume, amount, preClose
            按 time 升序，重复行已去除
        """
        TARGET_TRADE_DAYS = 4000

        try:
            d_start = datetime.datetime.strptime(start_date, "%Y%m%d").date()
            d_end   = datetime.datetime.strptime(end_date,   "%Y%m%d").date()
        except ValueError:
            logger.warning(f"[download_index_daily] 日期格式错误: {start_date} ~ {end_date}，单次请求")
            return self._normalize_daily(
                self._call("index_daily", ts_code=ts_code, start_date=start_date, end_date=end_date)
            )

        if d_start > d_end:
            logger.warning(f"[download_index_daily] {ts_code}: start_date ({start_date}) > end_date ({end_date})，返回空")
            return pd.DataFrame()

        chunks = []
        for b_start, b_end in self._batch_by_trade_days(d_start, d_end, TARGET_TRADE_DAYS):
            s = b_start.strftime("%Y%m%d")
            e = b_end.strftime("%Y%m%d")
            logger.debug(f"[download_index_daily] {ts_code} {s} ~ {e}")

            df_chunk = self._call("index_daily", ts_code=ts_code, start_date=s, end_date=e)
            if df_chunk is not None and not df_chunk.empty:
                chunks.append(self._normalize_daily(df_chunk))

        return self._merge_chunks(chunks, time_col="time")

    # ------------------------------------------------------------------
    # 下载分钟线
    # ------------------------------------------------------------------

    def download_minutes(
        self,
        ts_code:    str,
        freq:       str,
        start_date: str,
        end_date:   str,
    ) -> pd.DataFrame:
        """
        下载分钟线原始数据，自动分批（tushare 单次上限 8000 条）。

        分批策略（以交易日为单位计算，再换算自然日）：
          A股每交易日 K 线根数见模块常量 _BARS_PER_DAY（1min=241, 5min=49, ...）
          目标交易日数 = floor(8000 / bars_per_day / 1.2 安全系数)
          换算自然日    = 目标交易日 × 1.55

        Args:
            ts_code    : 如 '000001.SZ'
            freq       : '1min' / '5min' / '15min' / '30min' / '60min'
            start_date : 'YYYY-MM-DD HH:MM:SS'
            end_date   : 'YYYY-MM-DD HH:MM:SS'

        Returns:
            DataFrame 含 time(datetime64), open, high, low, close, volume, amount
            按 time 升序，重复行已去除
        """
        bars_per_day = _BARS_PER_DAY.get(freq, 241)
        # 8000 条上限，× 1.2 安全余量，向下取整得目标交易日数
        target_trade_days = max(1, int(8000 / bars_per_day / 1.2))

        # tushare 对股票和 ETF 分钟线都使用 stk_mins 接口
        method = "stk_mins"

        try:
            t_start = datetime.datetime.strptime(start_date[:19], "%Y-%m-%d %H:%M:%S")
            t_end   = datetime.datetime.strptime(end_date[:19],   "%Y-%m-%d %H:%M:%S")
        except ValueError:
            logger.warning(f"[download_minutes] 日期格式错误: {start_date} ~ {end_date}，单次请求")
            # tushare 对股票和 ETF 分钟线都使用 stk_mins 接口
            method = "stk_mins"
            return self._normalize_minutes(
                self._call(method, ts_code=ts_code, freq=freq,
                           start_date=start_date, end_date=end_date)
            )

        if t_start > t_end:
            logger.warning(f"[download_minutes] {ts_code}: start > end，返回空")
            return pd.DataFrame()

        chunks = []
        # tushare 对股票和 ETF 分钟线都使用 stk_mins 接口
        method = "stk_mins"
                
        method = "stk_mins"
        for b_start, b_end in self._batch_by_minutes(t_start, t_end, target_trade_days):
            s = b_start.strftime("%Y-%m-%d %H:%M:%S")
            e = b_end.strftime("%Y-%m-%d %H:%M:%S")
            logger.debug(f"[download_minutes] {ts_code} {freq} {s} ~ {e}")
            df_chunk = self._call(method, ts_code=ts_code, freq=freq,
                                  start_date=s, end_date=e)
            if df_chunk is not None and not df_chunk.empty:
                chunks.append(self._normalize_minutes(df_chunk))

        return self._merge_chunks(chunks, time_col="time")

    @staticmethod
    def _merge_chunks(chunks: list, time_col: str = "time") -> pd.DataFrame:
        """合并多批 DataFrame，按 time_col 去重并升序排序。"""
        if not chunks:
            return pd.DataFrame()
        if len(chunks) == 1:
            # 单批无重复，_normalize_* 已保证升序，直接返回
            return chunks[0]
        df = pd.concat(chunks, ignore_index=True)
        if time_col in df.columns:
            df = df.drop_duplicates(subset=[time_col])
            df = df.sort_values(time_col).reset_index(drop=True)
        return df

    @staticmethod
    def _apply_both_adj(
        df: pd.DataFrame,
        df_factor: pd.DataFrame,
    ) -> "tuple[pd.DataFrame, pd.DataFrame]":
        """
        同时计算前复权和后复权，共享全部预处理步骤（排序、factor_map、strftime、map）。
        供 worker 在前/后复权都需要时调用，避免 _apply_adj 被调用两次的重复开销。

        Returns:
            (df_front, df_back)，任一失败时对应返回空 DataFrame
        """
        if df is None or df.empty or "time" not in df.columns:
            return pd.DataFrame(), pd.DataFrame()
        required = {"adj_factor", "trade_date"}
        if df_factor.empty or not required.issubset(df_factor.columns):
            return pd.DataFrame(), pd.DataFrame()

        df_factor = df_factor.sort_values("trade_date", ascending=False).reset_index(drop=True)
        factor_map = df_factor.set_index("trade_date")["adj_factor"].to_dict()

        try:
            latest_factor   = float(df_factor["adj_factor"].iloc[0])
            earliest_factor = float(df_factor["adj_factor"].iloc[-1])
        except (TypeError, ValueError):
            return pd.DataFrame(), pd.DataFrame()
        if (not latest_factor   or latest_factor   != latest_factor or
                not earliest_factor or earliest_factor != earliest_factor):
            return pd.DataFrame(), pd.DataFrame()

        # 只 copy 一次，共享 _d / _adj 列
        base = df.copy()
        base["_d"]   = base["time"].dt.strftime("%Y%m%d")
        base["_adj"] = base["_d"].map(factor_map)
        base["_adj"] = base["_adj"].ffill().bfill()

        price_cols = [c for c in ["open", "high", "low", "close"] if c in base.columns]
        for col in price_cols:
            base[f"{col}_front"] = (base[col] * base["_adj"] / latest_factor).round(3)
            base[f"{col}_back"]  = (base[col] * base["_adj"] / earliest_factor).round(3)
        base.drop(columns=["_d", "_adj"], inplace=True)

        # 拆分成两个独立 DataFrame（drop 是 O(列数)，不复制行数据）
        back_cols  = [f"{c}_back"  for c in price_cols]
        front_cols = [f"{c}_front" for c in price_cols]
        df_front = base.drop(columns=back_cols)
        df_back  = base.drop(columns=front_cols)
        return df_front, df_back

    @staticmethod
    def _apply_adj(df: pd.DataFrame, df_factor: pd.DataFrame, mode: str = "qfq") -> pd.DataFrame:
        """
        基于已有 df 和 df_factor 计算复权价（不重复下载）。

        供 worker 复用：下载一次 raw + 一次 adj_factor 后，可分别计算前/后复权。

        Args:
            df       : 含 time/open/high/low/close 的原始行情（会被 copy，不修改入参）
            df_factor: 含 trade_date/adj_factor 的复权因子
            mode     : 'qfq'=前复权  'hfq'=后复权

        Returns:
            新 DataFrame，含原始列 + open_front/high_front/... 或 open_back/...
        """
        if df is None or df.empty or "time" not in df.columns:
            return pd.DataFrame()
        required = {"adj_factor", "trade_date"}
        if df_factor.empty or not required.issubset(df_factor.columns):
            return pd.DataFrame()

        df = df.copy()
        df["_d"] = df["time"].dt.strftime("%Y%m%d")
        df_factor = df_factor.sort_values("trade_date", ascending=False).reset_index(drop=True)
        factor_map = df_factor.set_index("trade_date")["adj_factor"].to_dict()

        base_factor = df_factor["adj_factor"].iloc[0] if mode == "qfq" else df_factor["adj_factor"].iloc[-1]
        try:
            base_factor = float(base_factor)
        except (TypeError, ValueError):
            base_factor = 0.0
        if not base_factor or base_factor != base_factor:
            df.drop(columns=["_d"], inplace=True)
            return df

        df["_adj"] = df["_d"].map(factor_map)
        df["_adj"] = df["_adj"].ffill().bfill()

        suffix = "front" if mode == "qfq" else "back"
        for col in ["open", "high", "low", "close"]:
            if col in df.columns:
                df[f"{col}_{suffix}"] = (df[col] * df["_adj"] / base_factor).round(3)
        df.drop(columns=["_d", "_adj"], inplace=True)
        return df

    def mul_adj(
        self,
        ts_code:    str,
        start_date: str,
        end_date:   str,
        freq:       str  = "D",
        mode:       str  = "qfq",
    ) -> pd.DataFrame:
        """
        乘法复权（adj_factor 方式），同时支持前复权和后复权。

        公式：
          前复权(qfq)：复权价 = 原始价 × (当日 adj_factor / 最新 adj_factor)
            → 最近日期价格 ≈ 原始价，历史价格向下调整
          后复权(hfq)：复权价 = 原始价 × (当日 adj_factor / 最早 adj_factor)
            → 最早日期价格 ≈ 原始价，近期价格向上调整

        注意：adj_factor 接口需要约 2000 积分权限；结果保留 3 位小数。

        Args:
            ts_code    : 如 '000001.SZ'
            start_date : 日线传 'YYYYMMDD'，分钟线传 'YYYY-MM-DD HH:MM:SS'
            end_date   : 日线传 'YYYYMMDD'，分钟线传 'YYYY-MM-DD HH:MM:SS'
            freq       : 'D' / '1min' / '5min' / '15min' / '30min' / '60min'
            mode       : 'qfq'=前复权  'hfq'=后复权

        Returns:
            原始 DataFrame + 新增 open_front/high_front/low_front/close_front（前复权）
                               或   open_back/high_back/low_back/close_back（后复权）
        """
        # 1. 获取原始行情
        if freq == "D":
            df = self.download_daily(ts_code, start_date, end_date, adj="none")
        else:
            df = self.download_minutes(ts_code, freq, start_date, end_date)

        if df.empty:
            return df

        if "time" not in df.columns:
            logger.warning(f"[mul_adj] {ts_code} 下载数据缺少 time 列，无法计算复权")
            return df

        # 2. 获取全量复权因子
        df_factor = self.download_adj_factor(ts_code)
        required_cols = {"adj_factor", "trade_date"}
        if df_factor.empty or not required_cols.issubset(df_factor.columns):
            logger.warning(
                f"[mul_adj] {ts_code} adj_factor 接口无数据或缺少必要列"
                "（需要约 2000 积分，且返回需含 trade_date/adj_factor）"
            )
            return df

        # 3. 计算复权价（复用 _apply_adj，避免重复代码）
        return self._apply_adj(df, df_factor, mode=mode)

    def mul_qfq(
        self,
        ts_code:    str,
        start_date: str,
        end_date:   str,
        freq:       str = "D",
    ) -> pd.DataFrame:
        """乘法前复权（adj_factor 方式）的快捷调用，等价于 mul_adj(..., mode='qfq')。"""
        return self.mul_adj(ts_code, start_date, end_date, freq=freq, mode="qfq")

    def mul_hfq(
        self,
        ts_code:    str,
        start_date: str,
        end_date:   str,
        freq:       str = "D",
    ) -> pd.DataFrame:
        """乘法后复权（adj_factor 方式）的快捷调用，等价于 mul_adj(..., mode='hfq')。"""
        return self.mul_adj(ts_code, start_date, end_date, freq=freq, mode="hfq")

    # ------------------------------------------------------------------
    # 数据标准化（统一输出 time/open/high/low/close/volume/amount/preClose）
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_daily(df: pd.DataFrame) -> pd.DataFrame:
        """将 tushare daily 返回格式标准化为 DuckDB 存储格式。"""
        if df is None or df.empty:
            return pd.DataFrame()

        df = df.copy()

        # trade_date → time（datetime64，日线取 09:30:00 以与 miniQMT 一致）
        if "trade_date" in df.columns:
            df["time"] = pd.to_datetime(df["trade_date"], format="%Y%m%d", errors="coerce")
            df["time"] = df["time"] + _DAILY_TIME_OFFSET

        # pre_close → preClose
        if "pre_close" in df.columns and "preClose" not in df.columns:
            df["preClose"] = df["pre_close"]

        # vol → volume（tushare daily 用 vol 字段，单位手；转成股）
        if "vol" in df.columns and "volume" not in df.columns:
            df["volume"] = pd.to_numeric(df["vol"], errors="coerce") * 100

        # 确保数值列
        for col in ["open", "high", "low", "close", "volume", "preClose"]:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        # amount：tushare daily 单位为千元，转换为元（与分钟线及 miniQMT 保持一致）
        if "amount" in df.columns:
            df["amount"] = pd.to_numeric(df["amount"], errors="coerce") * 1000

        # 按时间升序（tushare 返回降序）
        if "time" not in df.columns:
            logger.warning("[_normalize_daily] 返回数据缺少 trade_date 列，无法生成 time")
            return pd.DataFrame()
        df = df.dropna(subset=["time"])
        if df.empty:
            return pd.DataFrame()
        df = df.sort_values("time").reset_index(drop=True)
        return df

    @staticmethod
    def _normalize_minutes(df: pd.DataFrame) -> pd.DataFrame:
        """将 tushare stk_mins 返回格式标准化为 DuckDB 存储格式。"""
        if df is None or df.empty:
            return pd.DataFrame()

        df = df.copy()

        # trade_time → time
        if "trade_time" in df.columns and "time" not in df.columns:
            df["time"] = pd.to_datetime(df["trade_time"], errors="coerce")

        if "time" not in df.columns:
            logger.warning("[_normalize_minutes] 返回数据缺少 trade_time 列，无法生成 time")
            return pd.DataFrame()

        # vol → volume（分钟线单位：股，不需乘 100；有些 ETF 分钟线也是用 vol）
        if "vol" in df.columns and "volume" not in df.columns:
            df["volume"] = pd.to_numeric(df["vol"], errors="coerce")

        for col in ["open", "high", "low", "close", "amount", "volume"]:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        df = df.dropna(subset=["time"])
        df = df.sort_values("time").reset_index(drop=True)
        return df
