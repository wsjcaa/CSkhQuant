# -*- coding: utf-8 -*-
"""
DolphinDB 数据管理器：与 DuckDBManager 接口对齐，供导入对话框、定时补充、数据管理窗口使用。
逻辑独立于 duckdb_storage（仅复用 DuckDBConfig 占位以兼容 get_db_path 等调用）。
"""
from __future__ import annotations

import logging
import os
import tempfile
from typing import Any, Callable, Dict, List, Optional, Set

import pandas as pd

from dolphindb_storage.config import DolphinDBConfig
from dolphindb_storage.manager import DolphinDBManager
from duckdb_storage.config import DuckDBConfig

logger = logging.getLogger(__name__)


class DolphinStockDBBridge:
    """单股逻辑门面：对齐 StockDB 的 save / 计数 / 日期 接口。"""

    def __init__(self, owner: "DolphinDataManager", stock_code: str):
        self._owner = owner
        self.stock_code = stock_code
        try:
            from duckdb_storage.stock_db import StockDB

            self.PERIOD_TABLE_MAP = getattr(StockDB, "PERIOD_TABLE_MAP", {})
        except Exception:
            self.PERIOD_TABLE_MAP = {}

    def get_all_counts(self) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for p in ("1d", "1m", "5m", "tick"):
            try:
                out[p] = int(self._owner._ddb.count_rows(self.stock_code, p))
            except Exception:
                out[p] = 0
        return out

    def get_existing_dates(self, period: str) -> Set[str]:
        batch = self._owner.get_existing_dates_batch(self.stock_code, [period])
        return batch.get(period, set())

    def save_kline(
        self, df: pd.DataFrame, period: str, dividend_type: str = "none"
    ) -> int:
        return self._owner.save_kline_data(
            df, self.stock_code, period, dividend_type, skip_metadata=True
        )

    def save_tick(self, df: pd.DataFrame) -> int:
        return self._owner.save_tick_data(df, self.stock_code)

    def execute_sql(self, sql: str) -> pd.DataFrame:
        return self._owner.execute_sql_on_stock(self.stock_code, sql)

    @property
    def conn(self):
        raise RuntimeError("DolphinDB 无单股本地 DuckDB 连接，请使用 Dolphin 脚本/SQL 查询 Tab。")

    def close(self, skip_checkpoint: bool = False):
        return


class DolphinDataManager:
    """与 DuckDBManager 方法名对齐的 DolphinDB 存储后端。"""

    bargain_chip_integration_enabled = False
    bargain_chip_capital_source_toggle_ready = False

    _singleton = None

    def __init__(self, dolphindb_flat: Dict[str, Any] = None, data_root: str = None):
        from khDataSource import build_dolphindb_config_from_ui

        self._flat = dict(dolphindb_flat or {})
        self._ddb_cfg = DolphinDBConfig.from_dict(
            build_dolphindb_config_from_ui(self._flat)
        )
        self._ddb = DolphinDBManager(self._ddb_cfg)
        if data_root:
            self.data_root = data_root
        else:
            self.data_root = os.path.join(
                tempfile.gettempdir(), "khquant_dolphin_workspace"
            )
        os.makedirs(self.data_root, exist_ok=True)
        self.config = DuckDBConfig(data_root=self.data_root)
        self._metadata_conn = None
        self._stock_dbs: Dict[str, DolphinStockDBBridge] = {}

    def set_workspace_root(self, path: str) -> None:
        """更改本地工作目录（进度文件等），不影响 Dolphin 连接。"""
        if path:
            self.data_root = path
            os.makedirs(self.data_root, exist_ok=True)
            self.config = DuckDBConfig(data_root=self.data_root)

    @classmethod
    def reset_instance(cls):
        """与 DuckDBManager.reset_instance 对齐（Dolphin 无进程级单例）。"""
        cls._singleton = None

    def display_uri(self) -> str:
        return f"{self._ddb_cfg.host}:{self._ddb_cfg.port} / {self._ddb_cfg.database}"

    @staticmethod
    def _infer_market(code: str) -> Optional[str]:
        if "." not in code:
            return None
        suf = code.rsplit(".", 1)[-1].upper()
        if suf in ("SH", "SZ", "BJ"):
            return suf
        return None

    def get_available_stocks(
        self, period: str = None, market: str = None
    ) -> List[str]:
        rows = self._ddb.get_all_stocks()
        out: List[str] = []
        for r in rows:
            code = str(r.get("stock_code") or "").strip()
            if not code:
                continue
            mkt = self._infer_market(code)
            if market and mkt != market:
                continue
            if period:
                if not r.get(f"has_{period}", True):
                    continue
            out.append(code)
        return sorted(set(out))

    def get_all_stocks(self) -> List[Dict]:
        return self._ddb.get_all_stocks()

    def get_stock_db(self, stock_code: str) -> DolphinStockDBBridge:
        if stock_code not in self._stock_dbs:
            self._stock_dbs[stock_code] = DolphinStockDBBridge(self, stock_code)
        return self._stock_dbs[stock_code]

    def get_kline_data(
        self,
        stock_code: str,
        period: str,
        start_time: str = None,
        end_time: str = None,
        dividend_type: str = None,
        fields: List[str] = None,
    ) -> pd.DataFrame:
        return self._ddb.get_kline_data(
            stock_code, period, start_time, end_time, dividend_type, fields
        )

    def get_existing_dates_batch(
        self, stock_code: str, periods: List[str]
    ) -> Dict[str, Set[str]]:
        result: Dict[str, Set[str]] = {p: set() for p in periods}
        for p in periods:
            try:
                df = self.get_kline_data(
                    stock_code,
                    p,
                    start_time="19700101",
                    end_time="20991231",
                    fields=["time"],
                )
                if df is None or df.empty or "time" not in df.columns:
                    continue
                ts = pd.to_datetime(df["time"], errors="coerce")
                result[p] = set(ts.dt.strftime("%Y%m%d").dropna().unique())
            except Exception as e:
                logger.debug(f"get_existing_dates_batch {stock_code} {p}: {e}")
        return result

    def save_kline_data(
        self,
        df: pd.DataFrame,
        stock_code: str,
        period: str,
        dividend_type: str = "none",
        skip_metadata: bool = False,
    ) -> int:
        if df is None or df.empty:
            return 0
        try:
            return int(self._ddb.append_dataframe(period, df, stock_code))
        except Exception as e:
            logger.error(f"Dolphin save_kline_data {stock_code} {period}: {e}")
            return 0

    def save_tick_data(self, df: pd.DataFrame, stock_code: str) -> int:
        return self.save_kline_data(
            df, stock_code, "tick", dividend_type="none", skip_metadata=True
        )

    def batch_save_kline(
        self,
        data_dict: Dict[str, pd.DataFrame],
        period: str,
        dividend_type: str = "none",
        progress_callback: Callable[[int], None] = None,
    ) -> Dict[str, int]:
        results: Dict[str, int] = {}
        total = len(data_dict) or 1
        for i, (code, df) in enumerate(data_dict.items()):
            try:
                results[code] = self.save_kline_data(
                    df, code, period, dividend_type, skip_metadata=True
                )
            except Exception as e:
                logger.error(f"batch_save_kline {code}: {e}")
                results[code] = -1
            if progress_callback:
                progress_callback(int((i + 1) / total * 100))
        return results

    def batch_update_metadata(self, stock_period_pairs: list):
        """Dolphin 无本地 stock_list 元数据表，导入后依赖服务端表本身。"""
        return

    def scan_and_update_metadata(self, progress_callback: Callable = None):
        if progress_callback:
            try:
                progress_callback(100)
            except Exception:
                pass

    def _init_metadata_db(self):
        return

    def delete_stock_metadata(self, stock_code: str):
        return

    def purge_stock(self, stock_code: str):
        """删除各周期表中该股票的全部数据。"""
        for p in ("1d", "1m", "5m", "tick"):
            try:
                self._ddb.delete_symbol_rows(stock_code, p)
            except Exception as e:
                logger.warning(f"purge_stock {stock_code} {p}: {e}")
        if stock_code in self._stock_dbs:
            del self._stock_dbs[stock_code]

    def get_statistics(self) -> Dict:
        rows = self._ddb.get_all_stocks()
        n = len(rows)
        mk = {"SH": 0, "SZ": 0, "BJ": 0}
        for r in rows:
            code = str(r.get("stock_code") or "")
            m = self._infer_market(code)
            if m in mk:
                mk[m] += 1
        markets = {k: {"stocks": v, "size_mb": 0.0} for k, v in mk.items()}
        return {
            "data_root": f"DolphinDB ({self.display_uri()})",
            "total_stocks": n,
            "total_size_mb": 0.0,
            "markets": markets,
            "by_period": {"1d": n, "1m": n, "5m": n, "tick": n},
        }

    def execute_sql_on_stock(self, stock_code: str, sql: str) -> pd.DataFrame:
        """将 {STOCK}、{CODE} 占位符替换为当前股票后执行 Dolphin 脚本。"""
        s = sql.strip()
        if not s:
            return pd.DataFrame()
        s = s.replace("{STOCK}", stock_code).replace("{CODE}", stock_code)
        return self._ddb.run_script_as_table(s)

    def cleanup_connections_aggressive(self):
        return

    def close_all(self):
        try:
            self._ddb.close_all()
        except Exception:
            logger.debug("Dolphin close_all", exc_info=True)
        self._stock_dbs.clear()

    def close_all_no_checkpoint(self):
        self.close_all()
