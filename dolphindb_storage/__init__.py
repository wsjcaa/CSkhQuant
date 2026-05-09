# -*- coding: utf-8 -*-
"""
DolphinDB 股票数据访问模块（与 duckdb_storage 包结构对齐）

提供 xtdata 风格适配器，供 khDataSource / 回测框架统一调用。
"""

from .config import DolphinDBConfig
from .manager import DolphinDBManager
from . import xtdata_adapter

__all__ = [
    "DolphinDBConfig",
    "DolphinDBManager",
    "xtdata_adapter",
]

__version__ = "1.0.0"
