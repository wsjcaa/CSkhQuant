# -*- coding: utf-8 -*-
"""
DolphinDB 数据管理器：与 duckdb_storage.manager 读路径对齐，
提供 get_kline_data / get_all_stocks 等供 xtdata_adapter 使用。
"""
from __future__ import annotations

import logging
import threading
from typing import Dict, List, Optional

import pandas as pd

from .config import DolphinDBConfig


class DolphinDBManager:
    """会话级连接 + 简单互斥，接口风格对齐 DuckDBManager 读侧。"""

    def __init__(self, config: DolphinDBConfig = None, max_connections: int = 100):
        self.config = config or DolphinDBConfig()
        self._max_connections = max_connections  # 保留参数以对齐 DuckDBManager 构造签名
        self._session = None
        self._run_lock = threading.Lock()
        self._schema_ensured = False
        self._table_columns_cache: Dict[str, List[str]] = {}
        self._table_types_cache: Dict[str, Dict[str, str]] = {}
        logging.info(
            f"DolphinDBManager: {self.config.host}:{self.config.port} db={self.config.database}"
        )

    def update_config(self, config: DolphinDBConfig) -> None:
        """热更新配置并重建连接。"""
        self.close_all()
        self.config = config
        self._schema_ensured = False
        self._table_columns_cache = {}
        self._table_types_cache = {}

    def _ensure_session(self):
        if self._session is not None:
            return
        try:
            import dolphindb as ddb
        except ImportError as e:
            raise ImportError("请安装 dolphindb 库: pip install dolphindb") from e
        s = ddb.session()
        s.connect(
            self.config.host,
            self.config.port,
            self.config.userid,
            self.config.password,
        )
        self._session = s
        self._ensure_database_and_tables()

    def close_all(self) -> None:
        with self._run_lock:
            if self._session is not None:
                try:
                    self._session.close()
                except Exception:
                    pass
                self._session = None
        self._schema_ensured = False
        self._table_columns_cache = {}
        self._table_types_cache = {}

    def close_all_no_checkpoint(self) -> None:
        """与 DuckDBManager.close_all_no_checkpoint 签名对齐。"""
        self.close_all()

    def _run_script(self, script: str) -> object:
        self._ensure_session()
        with self._run_lock:
            return self._session.run(script)

    def _ensure_database_and_tables(self) -> None:
        """确保 DFS 库及 1d/1m/5m/tick 表存在（不存在则自动创建）。"""
        if self._schema_ensured:
            return
        db = self.config.database.replace("\\", "/")
        sc = self.config.symbol_column
        tc = self.config.time_column
        t1d = self.config.table_1d
        t1m = self.config.table_1m
        t5m = self.config.table_5m
        ttick = self.config.table_tick

        # K线表采用统一宽表结构，便于与现有导入字段兼容。
        # 使用显式列表并在运行时校验，避免“字段数与类型数不一致”。
        kline_col_names = [
            sc,
            tc,
            "open",
            "high",
            "low",
            "close",
            "volume",
            "amount",
            "settelementPrice",
            "settlementPrice",
            "openInterest",
            "openInt",
            "preClose",
            "suspendFlag",
            "open_front",
            "high_front",
            "low_front",
            "close_front",
            "open_back",
            "high_back",
            "low_back",
            "close_back",
            "open_front_ratio",
            "high_front_ratio",
            "low_front_ratio",
            "close_front_ratio",
            "open_back_ratio",
            "high_back_ratio",
            "low_back_ratio",
            "close_back_ratio",
            "turn",
            "pctChg",
            "peTTM",
            "psTTM",
            "pcfNcfTTM",
            "pbMRQ",
            "isST",
        ]
        kline_type_names = [
            "SYMBOL",
            "TIMESTAMP",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "BOOL",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "BOOL",
        ]
        if len(kline_col_names) != len(kline_type_names):
            raise ValueError(
                f"K线建表字段数({len(kline_col_names)})与类型数({len(kline_type_names)})不一致"
            )
        kline_cols = "`" + "`".join(kline_col_names)
        kline_types = ",".join(kline_type_names)

        tick_col_names = [
            sc,
            tc,
            "lastPrice",
            "open",
            "high",
            "low",
            "lastClose",
            "amount",
            "volume",
            "pvolume",
            "stockStatus",
            "openInt",
            "lastSettlementPrice",
            "askPrice",
            "bidPrice",
            "askVol",
            "bidVol",
            "transactionNum",
        ]
        tick_type_names = [
            "SYMBOL",
            "TIMESTAMP",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "INT",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
            "DOUBLE",
        ]
        if len(tick_col_names) != len(tick_type_names):
            raise ValueError(
                f"Tick建表字段数({len(tick_col_names)})与类型数({len(tick_type_names)})不一致"
            )
        tick_cols = "`" + "`".join(tick_col_names)
        tick_types = ",".join(tick_type_names)

        ensure_script = f"""
dbPath="{db}";
if(!existsDatabase(dbPath)){{
    // 默认创建为按代码列 HASH 分区，适合证券代码场景
    database(directory=dbPath, partitionType=HASH, partitionScheme=[SYMBOL, 32]);
}}
dbObj=database(dbPath);
if(!existsTable(dbPath,`{t1d})) {{
    t=table(1:0,{kline_cols},[{kline_types}]);
    dbObj.createPartitionedTable(t,`{t1d},`{sc});
}}
if(!existsTable(dbPath,`{t1m})) {{
    t=table(1:0,{kline_cols},[{kline_types}]);
    dbObj.createPartitionedTable(t,`{t1m},`{sc});
}}
if(!existsTable(dbPath,`{t5m})) {{
    t=table(1:0,{kline_cols},[{kline_types}]);
    dbObj.createPartitionedTable(t,`{t5m},`{sc});
}}
if(!existsTable(dbPath,`{ttick})) {{
    t=table(1:0,{tick_cols},[{tick_types}]);
    dbObj.createPartitionedTable(t,`{ttick},`{sc});
}}
true
"""
        with self._run_lock:
            self._session.run(ensure_script)
        self._schema_ensured = True

    def _get_table_columns(self, period: str) -> List[str]:
        if period in self._table_columns_cache:
            return list(self._table_columns_cache[period])
        tbl = self.config.table_for_period(period)
        db = self.config.database.replace("\\", "/")
        script = f'tb=loadTable("{db}",`{tbl}); select * from tb limit 0'
        df = self._run_script(script)
        cols = list(df.columns) if isinstance(df, pd.DataFrame) else []
        self._table_columns_cache[period] = cols
        return cols

    def _get_table_types(self, period: str) -> Dict[str, str]:
        """读取表结构中的列类型，返回 {列名: 类型名(大写)}。"""
        if period in self._table_types_cache:
            return dict(self._table_types_cache[period])
        tbl = self.config.table_for_period(period)
        db = self.config.database.replace("\\", "/")
        script = f'''
tb = loadTable("{db}",`{tbl});
s = schema(tb).colDefs;
select name, typeString from s
'''
        out: Dict[str, str] = {}
        try:
            df = self._run_script(script)
            if isinstance(df, pd.DataFrame) and not df.empty:
                name_col = "name" if "name" in df.columns else df.columns[0]
                type_col = "typeString" if "typeString" in df.columns else (
                    df.columns[1] if len(df.columns) > 1 else None
                )
                if type_col is not None:
                    for _, r in df.iterrows():
                        c = str(r.get(name_col, "")).strip()
                        t = str(r.get(type_col, "")).strip().upper()
                        if c:
                            out[c] = t
        except Exception as e:
            logging.debug(f"DolphinDB 获取表类型失败 {tbl}: {e}")
        self._table_types_cache[period] = out
        return dict(out)

    @staticmethod
    def _normalize_ts(s: Optional[str], end_of_day: bool) -> str:
        if not s:
            return ""
        s = str(s).strip()
        # yyyy-MM-dd（如数据完整性对话框）
        if len(s) == 10 and s[4] == "-" and s[7] == "-":
            y, m, d = s[0:4], s[5:7], s[8:10]
            if end_of_day:
                return f"{y}.{m}.{d}T23:59:59.999"
            return f"{y}.{m}.{d}T00:00:00.000"
        # yyyy-MM-dd HH:MM:SS
        if len(s) >= 19 and s[4] == "-" and s[7] == "-" and s[10] == " ":
            y, mo, da = s[0:4], s[5:7], s[8:10]
            hh, mm, ss = s[11:13], s[14:16], s[17:19]
            frac = "999" if end_of_day else "000"
            return f"{y}.{mo}.{da}T{hh}:{mm}:{ss}.{frac}"
        if len(s) == 8:
            if end_of_day:
                return f"{s[:4]}.{s[4:6]}.{s[6:8]}T23:59:59.999"
            return f"{s[:4]}.{s[4:6]}.{s[6:8]}T00:00:00.000"
        if len(s) >= 14:
            return (
                f"{s[:4]}.{s[4:6]}.{s[6:8]}T{s[8:10]}:{s[10:12]}:{s[12:14]}"
                f".{'999' if end_of_day else '000'}"
            )
        return ""

    def count_rows(self, stock_code: str, period: str) -> int:
        """单只股票在某周期表中的行数（用于界面展示各周期条数）。"""
        tbl = self.config.table_for_period(period)
        db = self.config.database.replace("\\", "/")
        sym_col = self.config.symbol_column
        code_esc = stock_code.replace('"', '\\"')
        script = (
            f'tb = loadTable("{db}",`{tbl}); '
            f'select count(*) as cnt from tb where string({sym_col}) == "{code_esc}"'
        )
        try:
            df = self._run_script(script)
            if df is None:
                return 0
            if not isinstance(df, pd.DataFrame):
                df = pd.DataFrame(df)
            if df.empty:
                return 0
            v = df.iloc[0, 0]
            return int(v)
        except Exception as e:
            logging.debug(f"DolphinDB count_rows {stock_code} {period}: {e}")
            return 0

    def get_kline_data(
        self,
        stock_code: str,
        period: str,
        start_time: str = None,
        end_time: str = None,
        dividend_type: str = None,
        fields: List[str] = None,
    ) -> pd.DataFrame:
        """读取单只股票 K 线 / tick，返回含 time 列（由时间列重命名）。"""
        tbl = self.config.table_for_period(period)
        db = self.config.database.replace("\\", "/")
        sym_col = self.config.symbol_column
        time_col = self.config.time_column
        ts0 = self._normalize_ts(start_time, end_of_day=False) or "1970.01.01T00:00:00.000"
        ts1 = self._normalize_ts(end_time, end_of_day=True) or "2099.12.31T23:59:59.999"
        code_esc = stock_code.replace('"', '\\"')

        script = (
            f'tb = loadTable("{db}",`{tbl}); '
            f'select * from tb where string({sym_col}) == "{code_esc}" '
            f'and {time_col} >= {ts0} and {time_col} <= {ts1} '
            f'order by {time_col}'
        )
        try:
            df = self._run_script(script)
            if df is None:
                return pd.DataFrame()
            if not isinstance(df, pd.DataFrame):
                df = pd.DataFrame(df)
            if df.empty:
                return df
            # DolphinDB 返回列名可能是大小写混合
            rename_map = {}
            for c in list(df.columns):
                lc = c.lower()
                if lc == "time" and c != "time":
                    rename_map[c] = "time"
            if time_col in df.columns and time_col.lower() != "time":
                rename_map.setdefault(time_col, "time")
            if rename_map:
                df = df.rename(columns=rename_map)
            elif time_col in df.columns and time_col != "time":
                df = df.rename(columns={time_col: "time"})
            colmap = {}
            for c in df.columns:
                lc = c.lower()
                if lc != c and c != "time":
                    colmap[c] = lc
            if colmap:
                df = df.rename(columns=colmap)
            if fields:
                need = [f for f in fields if f != "time"]
                keep = ["time"] if "time" in df.columns else []
                keep.extend([c for c in need if c in df.columns])
                if keep:
                    df = df[keep]
            return df
        except Exception as e:
            logging.warning(f"DolphinDB 查询失败 {stock_code} {period}: {e}")
            return pd.DataFrame()

    def get_all_stocks(self) -> List[Dict]:
        """返回与 khDataSource.check_data_availability 兼容的结构。"""
        tbl = self.config.table_1d
        db = self.config.database.replace("\\", "/")
        sym_col = self.config.symbol_column
        script = (
            f'tb = loadTable("{db}",`{tbl}); '
            f'select distinct(string({sym_col})) as stock_code from tb'
        )
        try:
            df = self._run_script(script)
            if df is None or (isinstance(df, pd.DataFrame) and df.empty):
                return []
            if not isinstance(df, pd.DataFrame):
                df = pd.DataFrame(df)
            col = "stock_code" if "stock_code" in df.columns else df.columns[0]
            codes = df[col].astype(str).tolist()
            out = []
            for c in codes:
                if not c:
                    continue
                out.append(
                    {
                        "stock_code": c,
                        "has_1d": True,
                        "has_1m": True,
                        "has_5m": True,
                        "has_tick": True,
                    }
                )
            return out
        except Exception as e:
            logging.error(f"DolphinDB 获取股票列表失败: {e}")
            return []

    def ping(self) -> bool:
        try:
            self._run_script("1+1")
            return True
        except Exception:
            return False

    def _prepare_df_for_table(self, df: pd.DataFrame, stock_code: str) -> pd.DataFrame:
        """将导入侧 DataFrame 列名对齐到配置中的代码列、时间列。"""
        if df is None or df.empty:
            return pd.DataFrame()
        out = df.copy()
        tc = self.config.time_column
        sc = self.config.symbol_column
        if "time" in out.columns and tc != "time":
            out = out.rename(columns={"time": tc})
        if sc not in out.columns:
            out[sc] = stock_code
        return out

    def _align_df_to_existing_table(self, period: str, df: pd.DataFrame) -> pd.DataFrame:
        """将 DataFrame 对齐到现有表结构：补缺列并按表列顺序重排。"""
        target_cols = self._get_table_columns(period)
        if not target_cols:
            return df
        out = df.copy()
        # 大小写不一致时优先按列名忽略大小写对齐
        src_lc = {str(c).lower(): c for c in out.columns}
        rename_map = {}
        for c in target_cols:
            lc = str(c).lower()
            if c in out.columns:
                continue
            src = src_lc.get(lc)
            if src and src != c:
                rename_map[src] = c
        if rename_map:
            out = out.rename(columns=rename_map)
        for c in target_cols:
            if c not in out.columns:
                out[c] = None
        return out[target_cols]

    def _cast_df_for_table_types(self, period: str, df: pd.DataFrame) -> pd.DataFrame:
        """按 DolphinDB 目标表类型转换 DataFrame 列，避免 append! 类型冲突。"""
        type_map = self._get_table_types(period)
        if not type_map:
            return df
        out = df.copy()
        bool_true = {"1", "true", "t", "yes", "y", "on"}
        bool_false = {"0", "false", "f", "no", "n", "off"}
        for col in out.columns:
            t = str(type_map.get(col, "")).upper()
            if not t:
                continue
            s = out[col]
            try:
                if "TIMESTAMP" in t or t in {"DATE", "DATETIME", "TIME"}:
                    out[col] = pd.to_datetime(s, errors="coerce")
                elif t in {"DOUBLE", "FLOAT", "DECIMAL", "INT", "LONG", "SHORT"}:
                    # 统一先转数值，非法文本转 NaN（Dolphin 识别为 NULL）
                    out[col] = pd.to_numeric(s, errors="coerce")
                elif t in {"BOOL", "BOOLEAN"}:
                    def _to_bool(v):
                        if pd.isna(v):
                            return None
                        if isinstance(v, bool):
                            return v
                        if isinstance(v, (int, float)):
                            # 兼容 0/1、0.0/1.0
                            if float(v) == 1.0:
                                return True
                            if float(v) == 0.0:
                                return False
                            return None
                        sv = str(v).strip().lower()
                        # 兼容常见的布尔文本表示
                        if sv.endswith(".0"):
                            sv = sv[:-2]
                        if sv in bool_true:
                            return True
                        if sv in bool_false:
                            return False
                        return None
                    # 强制为 pandas 可空布尔，避免 object 列被上传成 STRING
                    out[col] = s.map(_to_bool).astype("boolean")
                elif t in {"SYMBOL", "STRING", "CHAR"}:
                    out[col] = s.where(s.isna(), s.astype(str))
            except Exception as e:
                logging.debug(f"DolphinDB 列类型转换失败 {col}/{t}: {e}")
        return out

    def append_dataframe(self, period: str, df: pd.DataFrame, stock_code: str) -> int:
        """将 K 线 / tick 数据追加到对应周期 DFS 表，返回写入行数。"""
        if df is None or df.empty:
            return 0
        prep = self._prepare_df_for_table(df, stock_code)
        prep = self._align_df_to_existing_table(period, prep)
        prep = self._cast_df_for_table_types(period, prep)
        if prep.empty:
            return 0
        tbl = self.config.table_for_period(period)
        db = self.config.database.replace("\\", "/")
        buf = "khUploadBuf"
        self._ensure_session()
        with self._run_lock:
            try:
                self._session.upload({buf: prep})
            except Exception as e:
                logging.error(f"DolphinDB upload 失败: {e}")
                raise
            try:
                self._session.run(f't=loadTable("{db}",`{tbl});append!(t, {buf});true')
            except Exception as e:
                logging.error(f"DolphinDB append! 失败 {period} {stock_code}: {e}")
                raise
        return len(prep)

    def run_script_as_table(self, script: str) -> pd.DataFrame:
        """执行 Dolphin 脚本，期望返回表；否则包装为单列结果。"""
        try:
            r = self._run_script(script)
            if r is None:
                return pd.DataFrame()
            if isinstance(r, pd.DataFrame):
                return r
            return pd.DataFrame([{"result": r}])
        except Exception as e:
            logging.warning(f"DolphinDB run_script_as_table: {e}")
            raise

    def delete_symbol_rows(self, stock_code: str, period: str) -> None:
        """从指定周期表中删除该代码的全部行（尽力而为，DFS 表语法因版本而异）。"""
        tbl = self.config.table_for_period(period)
        db = self.config.database.replace("\\", "/")
        sc = self.config.symbol_column
        code_esc = stock_code.replace('"', '\\"')
        script = (
            f't=loadTable("{db}",`{tbl}); '
            f'delete from t where string({sc})=="{code_esc}"'
        )
        try:
            self._run_script(script)
        except Exception as e:
            logging.warning(f"DolphinDB delete_symbol_rows {stock_code} {period}: {e}")
