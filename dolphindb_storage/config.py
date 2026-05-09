# -*- coding: utf-8 -*-
"""DolphinDB 数据源配置（与 duckdb_storage.config 职责对应）"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, asdict
from typing import Dict, Optional


@dataclass
class DolphinDBConfig:
    """连接参数与 DFS 表映射。

    约定：各周期 K 线表需至少包含列：
    - 代码列（默认 code）：如 000001.SZ
    - 时间列（默认 bar_time）：DolphinDB TIMESTAMP / NANOTIMESTAMP
    - open, high, low, close, volume, amount（可选）
    - 若需复权，可含 open_front 等列（与 DuckDB 导入结构一致）
    """

    host: str = "127.0.0.1"
    port: int = 8848
    userid: str = "admin"
    password: str = ""
    database: str = "dfs://khquant"
    symbol_column: str = "code"
    time_column: str = "bar_time"
    # 各周期表名（loadTable 的第二参数）
    table_1d: str = "kline_1d"
    table_1m: str = "kline_1m"
    table_5m: str = "kline_5m"
    table_tick: str = "kline_tick"

    @classmethod
    def from_dict(cls, d: Optional[dict]) -> "DolphinDBConfig":
        if not d:
            return cls()
        kw = {}
        for k, v in asdict(cls()).items():
            if k in d and d[k] is not None and d[k] != "":
                if k == "port":
                    try:
                        kw[k] = int(d[k])
                    except (TypeError, ValueError):
                        kw[k] = v
                else:
                    kw[k] = d[k]
        return cls(**{**asdict(cls()), **kw})

    def table_for_period(self, period: str) -> str:
        m = {
            "1d": self.table_1d,
            "1m": self.table_1m,
            "5m": self.table_5m,
            "tick": self.table_tick,
        }
        return m.get(period, self.table_1d)

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, s: str) -> "DolphinDBConfig":
        if not s or not str(s).strip():
            return cls()
        try:
            return cls.from_dict(json.loads(s))
        except Exception:
            return cls()

    def persist_path(self, path: Optional[str] = None) -> str:
        """可选：将当前配置写入本地文件（调试用）。"""
        p = path or os.path.join(os.path.expanduser("~"), ".khquant", "dolphindb_config.json")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(self.to_json())
        return p
