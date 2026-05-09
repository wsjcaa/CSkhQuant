# -*- coding: utf-8 -*-
"""
DuckDB 股票数据存储模块

按股票组织数据文件，每只股票一个独立的.db文件
支持自定义存储路径
"""

from .config import DuckDBConfig
from .stock_db import StockDB
from .manager import DuckDBManager
from . import xtdata_adapter

# miniQMT 数据导入功能
try:
    from .miniQMT_importer import MiniQMTImporter, import_from_miniQMT
    _IMPORTER_AVAILABLE = True
except ImportError:
    _IMPORTER_AVAILABLE = False
    MiniQMTImporter = None
    import_from_miniQMT = None

__all__ = [
    'DuckDBConfig',
    'StockDB',
    'DuckDBManager',
    'xtdata_adapter',
    'MiniQMTImporter',
    'import_from_miniQMT',
]

__version__ = '1.1.0'


def run_viewer(data_root: str = None):
    """
    启动DuckDB数据查看器

    Args:
        data_root: 数据目录路径，默认为None则打开空白界面
    """
    from .viewer import main, DuckDBViewer
    import sys
    from PyQt5.QtWidgets import QApplication

    app = QApplication(sys.argv)
    app.setStyle('Fusion')

    viewer = DuckDBViewer(data_root=data_root)
    viewer.show()

    sys.exit(app.exec_())

