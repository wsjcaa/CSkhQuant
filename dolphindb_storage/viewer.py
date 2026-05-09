# -*- coding: utf-8 -*-
"""DolphinDB 数据管理入口（独立窗口，与 DuckDB 无代码复用）。"""
from __future__ import annotations

from dataclasses import asdict
from typing import Any, Dict, Optional

from .config import DolphinDBConfig
from .viewer_window import DolphinDBDataViewer


def DolphinDBViewer(
    config: Optional[DolphinDBConfig] = None,
    parent=None,
    dolphindb_config: Optional[Dict[str, Any]] = None,
):
    flat = dolphindb_config
    if flat is None and config is not None:
        d = asdict(config)
        flat = {
            "dolphindb_host": d.get("host") or "",
            "dolphindb_port": d.get("port") or 8848,
            "dolphindb_userid": d.get("userid") or "admin",
            "dolphindb_password": d.get("password") or "",
            "dolphindb_database": d.get("database") or "dfs://khquant",
            "dolphindb_symbol_column": d.get("symbol_column") or "code",
            "dolphindb_time_column": d.get("time_column") or "bar_time",
            "dolphindb_table_1d": d.get("table_1d") or "kline_1d",
            "dolphindb_table_1m": d.get("table_1m") or "kline_1m",
            "dolphindb_table_5m": d.get("table_5m") or "kline_5m",
            "dolphindb_table_tick": d.get("table_tick") or "kline_tick",
        }
    return DolphinDBDataViewer(flat or {}, parent=parent)


def main():
    import sys
    from PyQt5.QtWidgets import QApplication

    app = QApplication(sys.argv)
    w = DolphinDBViewer(DolphinDBConfig())
    w.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
