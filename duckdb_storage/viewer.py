# -*- coding: utf-8 -*-
"""
DuckDB数据查看器 - 图形界面

提供数据浏览、查询、统计和从MiniQMT导入数据功能
"""

import os
import sys
import json
import logging
from threading import Lock
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Tuple

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QSplitter, QTreeWidget, QTreeWidgetItem, QTableView, QGroupBox,
    QLabel, QLineEdit, QPushButton, QComboBox, QDateEdit, QTextEdit,
    QFileDialog, QMessageBox, QProgressBar, QStatusBar, QTabWidget,
    QHeaderView, QAbstractItemView, QMenu, QAction, QToolBar,
    QFrame, QGridLayout, QSpinBox, QCheckBox, QDialog, QListWidget,
    QListWidgetItem, QDialogButtonBox, QRadioButton, QButtonGroup,
    QDesktopWidget
)
from PyQt5.QtCore import Qt, QDate, QSize, QAbstractTableModel, QModelIndex, QThread, pyqtSignal, QTimer, QMutex, QWaitCondition, QSettings
from PyQt5.QtGui import QFont, QIcon, QColor, QPixmap, QPainter, QFontMetrics, QPalette
from khUiScale import get_ui_font_scale

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
import matplotlib.font_manager as fm

# 设置matplotlib中文字体
plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'Arial Unicode MS', 'DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False  # 解决负号显示问题

# 尝试导入DuckDB模块
try:
    from .manager import DuckDBManager
    from .config import DuckDBConfig
    from .import_worker import MultiProcessImporter, dict_to_dataframe
except ImportError as e:
    try:
        from manager import DuckDBManager
        from config import DuckDBConfig
        from import_worker import MultiProcessImporter, dict_to_dataframe
    except ImportError:
        pass

try:
    from .wal_repair import repair_data_root
except ImportError:
    try:
        from wal_repair import repair_data_root
    except ImportError:
        def repair_data_root(*args, **kwargs):
            logging.warning("wal_repair module not found")
            return []

# 尝试导入khQTTools
try:
    import khQTTools
except ImportError:
    try:
        import sys
        import os
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        import khQTTools
    except ImportError:
        khQTTools = None


class PandasModel(QAbstractTableModel):
    """Pandas DataFrame的Qt模型"""
    
    def __init__(self, df: pd.DataFrame = None):
        super().__init__()
        self._df = df if df is not None else pd.DataFrame()
        self._header_map = {
            'time': '时间',
            'open': '开盘价',
            'high': '最高价',
            'low': '最低价',
            'close': '收盘价',
            'volume': '成交量',
            'amount': '成交额',
            'settelementPrice': '今结算',
            'settlementPrice': '今结算',
            'openInterest': '持仓量',
            'openInt': '持仓量',
            'preClose': '前收价',
            'suspendFlag': '停牌标记',
            'open_front': '前复权开盘',
            'high_front': '前复权最高',
            'low_front': '前复权最低',
            'close_front': '前复权收盘',
            'open_back': '后复权开盘',
            'high_back': '后复权最高',
            'low_back': '后复权最低',
            'close_back': '后复权收盘',
            'open_front_ratio': '等比前复权开盘',
            'high_front_ratio': '等比前复权最高',
            'low_front_ratio': '等比前复权最低',
            'close_front_ratio': '等比前复权收盘',
            'open_back_ratio': '等比后复权开盘',
            'high_back_ratio': '等比后复权最高',
            'low_back_ratio': '等比后复权最低',
            'close_back_ratio': '等比后复权收盘',
            'turn': '换手率',
            'pctChg': '涨跌幅',
            'peTTM': '滚动市盈率',
            'psTTM': '滚动市销率',
            'pcfNcfTTM': '滚动市现率',
            'pbMRQ': '市净率',
            'isST': '是否ST',
            'lastPrice': '最新价',
            'lastClose': '昨收',
            'pvolume': '现量',
            'stockStatus': '状态',
            'lastSettlementPrice': '昨结算',
            'askPrice1': '卖一价',
            'askPrice2': '卖二价',
            'askPrice3': '卖三价',
            'askPrice4': '卖四价',
            'askPrice5': '卖五价',
            'bidPrice1': '买一价',
            'bidPrice2': '买二价',
            'bidPrice3': '买三价',
            'bidPrice4': '买四价',
            'bidPrice5': '买五价',
            'askVol1': '卖一量',
            'askVol2': '卖二量',
            'askVol3': '卖三量',
            'askVol4': '卖四量',
            'askVol5': '卖五量',
            'bidVol1': '买一量',
            'bidVol2': '买二量',
            'bidVol3': '买三量',
            'bidVol4': '买四量',
            'bidVol5': '买五量',
            'transactionNum': '成交笔数'
        }
        self._header_map_lower = {k.lower(): v for k, v in self._header_map.items()}
    
    def rowCount(self, parent=None):
        return len(self._df)
    
    def columnCount(self, parent=None):
        return len(self._df.columns)
    
    def data(self, index: QModelIndex, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        
        if role == Qt.DisplayRole:
            value = self._df.iloc[index.row(), index.column()]
            # 格式化显示
            if isinstance(value, float):
                return f"{value:.4f}"
            elif isinstance(value, (datetime, pd.Timestamp)):
                return value.strftime("%Y-%m-%d %H:%M:%S")
            return str(value)
        
        elif role == Qt.TextAlignmentRole:
            return Qt.AlignCenter
        
        return None
    
    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole:
            if orientation == Qt.Horizontal:
                field = str(self._df.columns[section])
                normalized = field.strip()
                cn_name = self._header_map.get(normalized)
                if not cn_name:
                    cn_name = self._header_map_lower.get(normalized.lower())
                if cn_name:
                    return f"{normalized}({cn_name})"
                return field
            else:
                return str(section + 1)
        return None
    
    def update_data(self, df: pd.DataFrame):
        """更新数据"""
        self.beginResetModel()
        self._df = df if df is not None else pd.DataFrame()
        self.endResetModel()


class DataLoadThread(QThread):
    """数据加载线程"""
    finished = pyqtSignal(object)  # 返回DataFrame
    error = pyqtSignal(str)
    progress = pyqtSignal(int)
    
    def __init__(self, manager: DuckDBManager, stock_code: str, period: str,
                 start_time: str = None, end_time: str = None):
        super().__init__()
        self.manager = manager
        self.stock_code = stock_code
        self.period = period
        self.start_time = start_time
        self.end_time = end_time
    
    def run(self):
        try:
            self.progress.emit(50)
            df = self.manager.get_kline_data(
                self.stock_code, self.period,
                self.start_time, self.end_time
            )
            self.progress.emit(100)
            self.finished.emit(df)
        except Exception as e:
            self.error.emit(str(e))


class ScanThread(QThread):
    """扫描数据目录线程"""
    finished = pyqtSignal()
    error = pyqtSignal(str)
    progress = pyqtSignal(int)
    
    def __init__(self, manager: DuckDBManager):
        super().__init__()
        self.manager = manager
    
    def run(self):
        try:
            self.manager.scan_and_update_metadata(self.progress.emit)
            self.finished.emit()
        except Exception as e:
            self.error.emit(str(e))


class WalRepairThread(QThread):
    finished = pyqtSignal(object)
    error = pyqtSignal(str)

    def __init__(self, data_root: str, memory_limit: str = "256MB"):
        super().__init__()
        self.data_root = data_root
        self.memory_limit = memory_limit

    def run(self):
        try:
            result = repair_data_root(self.data_root, self.memory_limit)
            if result is None:
                self.error.emit("修复失败：无效的数据目录")
                return
            self.finished.emit(result)
        except Exception as e:
            self.error.emit(str(e))


class WrapHeaderView(QHeaderView):
    def __init__(self, orientation, parent=None):
        super().__init__(orientation, parent)
        self.setDefaultAlignment(Qt.AlignCenter)
        self.setMinimumHeight(48)

    def _wrap_text(self, text: str) -> str:
        try:
            import re
            s = str(text)
            if "(" in s:
                return s.replace("(", "\n(")
            s = s.replace("_", "\n")
            s = re.sub(r'([a-z])([A-Z])', r'\1\n\2', s)
            return s
        except Exception:
            return str(text)

    def paintSection(self, painter, rect, logicalIndex):
        if not rect.isValid():
            return
        painter.save()
        bg_color = self.palette().color(QPalette.Button)
        border_color = self.palette().color(QPalette.Dark)
        painter.fillRect(rect, bg_color)
        painter.setPen(border_color)
        painter.drawRect(rect.adjusted(0, 0, -1, -1))
        model = self.model()
        if model is not None:
            text = model.headerData(logicalIndex, self.orientation(), Qt.DisplayRole)
        else:
            text = None
        if text is not None:
            display_text = self._wrap_text(text)
            painter.setFont(self.font())
            painter.setPen(self.palette().color(QPalette.ButtonText))
            painter.drawText(
                rect.adjusted(4, 2, -4, -2),
                Qt.AlignCenter | Qt.TextWordWrap,
                display_text
            )
        painter.restore()

    def sectionSizeFromContents(self, logicalIndex):
        size = super().sectionSizeFromContents(logicalIndex)
        text = self.model().headerData(logicalIndex, self.orientation(), Qt.DisplayRole)
        if text is None:
            return size
        display_text = self._wrap_text(text)
        fm = QFontMetrics(self.font())
        lines = display_text.split("\n")
        max_line_w = max((fm.horizontalAdvance(line) for line in lines), default=size.width())
        height = max(size.height(), fm.height() * len(lines) + 8)
        width = max(size.width(), max_line_w + 8)
        return QSize(width, height)


class DuckDBViewer(QMainWindow):
    """DuckDB数据查看器主窗口"""

    def __init__(self, data_root: str = None, parent=None):
        super().__init__(parent)

        # 设置窗口为非模态，确保主界面可以继续操作
        self.setWindowFlags(Qt.Window)
        self.setAttribute(Qt.WA_DeleteOnClose)

        self.data_root = data_root
        self.manager: Optional[DuckDBManager] = None
        self.current_stock = None
        self.current_period = '1d'
        self.import_dialog = None  # 保存导入对话框引用
        self.baostock_import_dialog = None
        self.tushare_import_dialog = None
        self._pending_close_after_tushare_stop = False
        self.font_scale = get_ui_font_scale()
        self._base_style_raw = None
        self.wal_repair_thread = None

        self.init_ui()

        # 设置Windows暗色标题栏
        self._set_dark_titlebar()

        # 若指定了数据目录，自动加载
        if data_root and os.path.exists(data_root):
            self.load_data_root(data_root)

    def _set_dark_titlebar(self):
        """设置Windows暗色标题栏"""
        try:
            import platform
            if platform.system() == "Windows":
                from ctypes import windll, c_int, byref, sizeof
                from ctypes.wintypes import DWORD
                DWMWA_USE_IMMERSIVE_DARK_MODE = 20
                DWMWA_CAPTION_COLOR = 35
                windll.dwmapi.DwmSetWindowAttribute(
                    int(self.winId()),
                    DWMWA_USE_IMMERSIVE_DARK_MODE,
                    byref(c_int(2)),
                    sizeof(c_int)
                )
                caption_color = DWORD(0x333333)  # 与主界面背景色一致
                windll.dwmapi.DwmSetWindowAttribute(
                    int(self.winId()),
                    DWMWA_CAPTION_COLOR,
                    byref(caption_color),
                    sizeof(caption_color)
                )
        except Exception as e:
            import logging
            logging.debug(f"设置暗色标题栏失败: {str(e)}")

    def _scale_stylesheet(self, style: str, scale: float) -> str:
        if not style:
            return style
        import re

        def repl(match):
            value = float(match.group(1))
            unit = match.group(2)
            scaled = max(6, int(round(value * float(scale))))
            return f"font-size: {scaled}{unit}"

        return re.sub(
            r"font-size\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*(px|pt)",
            repl,
            style,
            flags=re.IGNORECASE
        )

    def _set_scaled_stylesheet(self, widget: QWidget, style: str):
        widget.setProperty("ui_base_stylesheet", style)
        widget.setStyleSheet(self._scale_stylesheet(style, self.font_scale))

    def _set_scaled_font(self, widget: QWidget, base_pt: int):
        widget.setProperty("ui_base_font_pt", base_pt)
        font = widget.font()
        font.setPointSize(max(6, int(round(base_pt * self.font_scale))))
        widget.setFont(font)

    def apply_ui_scale(self, scale=None):
        if scale is None:
            scale = get_ui_font_scale()
        self.font_scale = scale
        if self._base_style_raw:
            self.setStyleSheet(self._scale_stylesheet(self._base_style_raw, self.font_scale))
        try:
            for child in self.findChildren(QWidget):
                base_ss = child.property("ui_base_stylesheet")
                if base_ss:
                    child.setStyleSheet(self._scale_stylesheet(base_ss, self.font_scale))
                base_pt = child.property("ui_base_font_pt")
                if base_pt:
                    font = child.font()
                    font.setPointSize(max(6, int(round(float(base_pt) * self.font_scale))))
                    child.setFont(font)
        except Exception:
            pass

    def _scale_stylesheet(self, style: str, scale: float) -> str:
        """按倍率缩放样式表中的 font-size"""
        if not style:
            return style
        import re

        def repl(match):
            value = float(match.group(1))
            unit = match.group(2)
            scaled = max(6, int(round(value * float(scale))))
            return f"font-size: {scaled}{unit}"

        return re.sub(
            r"font-size\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*(px|pt)",
            repl,
            style,
            flags=re.IGNORECASE
        )

    def _set_scaled_stylesheet(self, widget: QWidget, style: str):
        """设置并记录可缩放样式表"""
        widget.setProperty("ui_base_stylesheet", style)
        widget.setStyleSheet(self._scale_stylesheet(style, self.font_scale))

    def _set_scaled_font(self, widget: QWidget, base_pt: int):
        """设置并记录可缩放字体"""
        widget.setProperty("ui_base_font_pt", base_pt)
        font = widget.font()
        font.setPointSize(max(6, int(round(base_pt * self.font_scale))))
        widget.setFont(font)

    def apply_ui_scale(self, scale=None):
        """应用界面字号倍率到当前窗口"""
        if scale is None:
            scale = get_ui_font_scale()
        self.font_scale = scale
        if self._base_style_raw:
            self.setStyleSheet(self._scale_stylesheet(self._base_style_raw, self.font_scale))
        try:
            for child in self.findChildren(QWidget):
                base_ss = child.property("ui_base_stylesheet")
                if base_ss:
                    child.setStyleSheet(self._scale_stylesheet(base_ss, self.font_scale))
                base_pt = child.property("ui_base_font_pt")
                if base_pt:
                    font = child.font()
                    font.setPointSize(max(6, int(round(float(base_pt) * self.font_scale))))
                    child.setFont(font)
        except Exception:
            pass

    def _get_icon_path(self, icon_name):
        """获取图标文件的正确路径"""
        # 源码环境
        return os.path.join(os.path.dirname(os.path.dirname(__file__)), 'icons', icon_name)

    def _scale_stylesheet(self, style: str, scale: float) -> str:
        """按倍率缩放样式表中的 font-size"""
        if not style:
            return style
        import re

        def repl(match):
            value = float(match.group(1))
            unit = match.group(2)
            scaled = max(6, int(round(value * float(scale))))
            return f"font-size: {scaled}{unit}"

        return re.sub(
            r"font-size\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*(px|pt)",
            repl,
            style,
            flags=re.IGNORECASE
        )

    def apply_ui_scale(self, scale=None):
        """应用界面字号倍率到当前窗口"""
        if scale is None:
            scale = get_ui_font_scale()
        self.font_scale = scale

        # 1) 缩放子控件样式中的 font-size
        try:
            for child in self.findChildren(QWidget):
                ss = child.styleSheet() or ''
                if ss:
                    base_ss = child.property("ui_base_stylesheet")
                    if base_ss is None:
                        base_ss = ss
                        child.setProperty("ui_base_stylesheet", base_ss)
                    scaled_ss = self._scale_stylesheet(base_ss, self.font_scale)
                    if scaled_ss != ss:
                        child.setStyleSheet(scaled_ss)
        except Exception:
            pass

        # 2) 统一缩放显式设置过字体的控件
        try:
            for child in self.findChildren(QWidget):
                font = child.font()
                base_pt = child.property("ui_base_font_pt")
                if base_pt is None and font.pointSize() > 0:
                    base_pt = font.pointSize()
                    child.setProperty("ui_base_font_pt", base_pt)
                if base_pt:
                    new_pt = max(6, int(round(float(base_pt) * self.font_scale)))
                    if font.pointSize() != new_pt:
                        font.setPointSize(new_pt)
                        child.setFont(font)
        except Exception:
            pass

        # 3) 应用缩放后的基础样式
        base_style = self._base_style_raw or ""
        self.setStyleSheet(self._scale_stylesheet(base_style, self.font_scale))

        # 4) 同步定时补充窗口的字体缩放
        try:
            if hasattr(self, "scheduled_sync_window") and self.scheduled_sync_window:
                if hasattr(self.scheduled_sync_window, "apply_ui_scale"):
                    self.scheduled_sync_window.apply_ui_scale(self.font_scale)
        except Exception:
            pass

        # 5) 同步MiniQMT导入对话框的字体缩放
        try:
            if hasattr(self, "import_dialog") and self.import_dialog:
                if hasattr(self.import_dialog, "apply_ui_scale"):
                    self.import_dialog.apply_ui_scale(self.font_scale)
        except Exception:
            pass
        try:
            if hasattr(self, "baostock_import_dialog") and self.baostock_import_dialog:
                if hasattr(self.baostock_import_dialog, "apply_ui_scale"):
                    self.baostock_import_dialog.apply_ui_scale(self.font_scale)
        except Exception:
            pass
    
    def init_ui(self):
        """初始化UI"""
        self.setWindowTitle("看海数据管理模块")

        # 根据屏幕分辨率设置窗口大小（屏幕的2/3）
        desktop = QDesktopWidget()
        screen_rect = desktop.availableGeometry(desktop.primaryScreen())
        window_width = int(screen_rect.width() * 2 / 3)
        window_height = int(screen_rect.height() * 2 / 3)
        # 居中显示
        x = (screen_rect.width() - window_width) // 2
        y = (screen_rect.height() - window_height) // 2
        self.setGeometry(x, y, window_width, window_height)

        # 设置窗口图标（与主界面一致）
        icon_path = self._get_icon_path("stock_icon.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        else:
            # 尝试png格式
            icon_path_png = self._get_icon_path("stock_icon.png")
            if os.path.exists(icon_path_png):
                self.setWindowIcon(QIcon(icon_path_png))

        # 设置主题样式（与主界面一致的暗色主题）
        self._base_style_raw = """
            QMainWindow, QWidget {
                background-color: #333333;
                color: #e8e8e8;
                font-size: 14px;
            }
            QLabel {
                color: #e8e8e8;
                font-size: 14px;
            }
            QLineEdit, QTextEdit {
                background-color: #404040;
                color: #e8e8e8;
                border: 1px solid #4d4d4d;
                border-radius: 4px;
                padding: 5px;
                font-size: 14px;
            }
            QPushButton {
                background-color: #0078d4;
                color: white;
                border: none;
                border-radius: 4px;
                padding: 8px 16px;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #106ebe;
            }
            QPushButton:pressed {
                background-color: #005a9e;
            }
            QPushButton:disabled {
                background-color: #555555;
                color: #888888;
            }
            QComboBox {
                background-color: #404040;
                color: #e8e8e8;
                border: 1px solid #4d4d4d;
                border-radius: 4px;
                padding: 5px;
                font-size: 14px;
            }
            QComboBox::drop-down {
                border: none;
            }
            QComboBox::down-arrow {
                image: none;
                border-left: 5px solid transparent;
                border-right: 5px solid transparent;
                border-top: 5px solid #e8e8e8;
                margin-right: 5px;
            }
            QComboBox QAbstractItemView {
                background-color: #404040;
                color: #e8e8e8;
                selection-background-color: #0078d4;
                font-size: 14px;
            }
            QTreeWidget, QTableView {
                background-color: #333333;
                alternate-background-color: #383838;
                color: #e8e8e8;
                border: 1px solid #404040;
                gridline-color: #404040;
                font-size: 14px;
            }
            QTreeWidget::item:selected, QTableView::item:selected {
                background-color: #505050;
                color: #ffffff;
            }
            QTreeWidget::item:hover, QTableView::item:hover {
                background-color: #404040;
            }
            QHeaderView::section {
                background-color: #404040;
                color: #e8e8e8;
                border: none;
                border-right: 1px solid #4d4d4d;
                border-bottom: 1px solid #4d4d4d;
                padding: 8px;
                font-weight: bold;
                font-size: 14px;
            }
            QGroupBox {
                background-color: #333333;
                border: 1px solid #404040;
                border-radius: 6px;
                margin-top: 1em;
                padding-top: 1em;
                color: #e8e8e8;
                font-size: 14px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px;
                color: #e8e8e8;
                font-weight: bold;
                background-color: #333333;
            }
            QProgressBar {
                background-color: #404040;
                border: 1px solid #4d4d4d;
                border-radius: 4px;
                text-align: center;
                color: #e8e8e8;
                font-size: 14px;
            }
            QProgressBar::chunk {
                background-color: #0078d4;
            }
            QStatusBar {
                background-color: #333333;
                color: #e8e8e8;
                border-top: 1px solid #404040;
                font-size: 14px;
            }
            QStatusBar QLabel {
                color: #e8e8e8;
            }
            QToolBar {
                background-color: #333333;
                border: none;
                border-bottom: 1px solid #404040;
                spacing: 3px;
                padding: 5px;
            }
            QToolBar::separator {
                background-color: #404040;
                width: 1px;
                margin: 8px 5px;
            }
            QToolButton {
                background-color: #505050;
                color: #e8e8e8;
                border: none;
                border-radius: 4px;
                padding: 8px 16px;
                margin: 2px;
                font-weight: bold;
                font-size: 14px;
            }
            QToolButton:hover {
                background-color: #606060;
            }
            QToolButton:pressed {
                background-color: #454545;
            }
            QToolButton:disabled {
                background-color: #404040;
                color: #808080;
            }
            QSpinBox, QDateEdit {
                background-color: #404040;
                color: #e8e8e8;
                border: 1px solid #4d4d4d;
                border-radius: 4px;
                padding: 5px;
                font-size: 14px;
            }
            QSpinBox::up-button, QDateEdit::up-button {
                background-color: #555555;
                border: none;
            }
            QSpinBox::down-button, QDateEdit::down-button {
                background-color: #555555;
                border: none;
            }
            QTabWidget::pane {
                border: 1px solid #404040;
                background-color: #333333;
            }
            QTabBar::tab {
                background-color: #404040;
                color: #e8e8e8;
                padding: 8px 16px;
                margin-right: 2px;
                border-top-left-radius: 4px;
                border-top-right-radius: 4px;
                font-size: 14px;
            }
            QTabBar::tab:selected {
                background-color: #333333;
                border-bottom: 2px solid #007acc;
            }
            QTabBar::tab:hover {
                background-color: #505050;
            }
            QScrollBar:vertical {
                background-color: #333333;
                width: 12px;
            }
            QScrollBar::handle:vertical {
                background-color: #555555;
                border-radius: 6px;
            }
            QScrollBar::handle:vertical:hover {
                background-color: #666666;
            }
            QScrollBar:horizontal {
                background-color: #333333;
                height: 12px;
            }
            QScrollBar::handle:horizontal {
                background-color: #555555;
                border-radius: 6px;
            }
            QScrollBar::handle:horizontal:hover {
                background-color: #666666;
            }
            QMenu {
                background-color: #333333;
                color: #e8e8e8;
                border: 1px solid #404040;
                font-size: 14px;
            }
            QMenu::item {
                padding: 6px 20px;
                background-color: transparent;
            }
            QMenu::item:selected {
                background-color: #505050;
            }
            QMenu::separator {
                height: 1px;
                background-color: #404040;
                margin: 2px 0px;
            }
            QToolTip {
                background-color: #555555;
                color: #e8e8e8;
                border: 1px solid #666666;
                padding: 4px;
                border-radius: 3px;
                font-size: 12px;
            }
        """
        self.setStyleSheet(self._base_style_raw)

        # 创建中央部件
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        # 主布局
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(5, 5, 5, 5)

        # ========== 工具栏 ==========
        self._create_toolbar()

        # ========== 顶部：数据目录选择 ==========
        top_layout = QHBoxLayout()
        top_layout.addWidget(QLabel("数据目录:"))

        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("选择或输入DuckDB数据存储目录...")
        self.path_edit.setReadOnly(True)  # 只读，通过浏览按钮选择
        top_layout.addWidget(self.path_edit, 1)

        self.browse_btn = QPushButton("浏览...")
        self.browse_btn.clicked.connect(self.browse_data_root)
        top_layout.addWidget(self.browse_btn)

        main_layout.addLayout(top_layout)

        # ========== 主要内容区域 ==========
        splitter = QSplitter(Qt.Horizontal)

        # 左侧：股票列表树
        left_panel = self._create_left_panel()
        splitter.addWidget(left_panel)

        # 右侧：数据展示
        right_panel = self._create_right_panel()
        splitter.addWidget(right_panel)

        splitter.setSizes([300, 1100])
        main_layout.addWidget(splitter, 1)

        # ========== 状态栏 ==========
        self.statusBar = QStatusBar()
        self.setStatusBar(self.statusBar)

        self.progress_bar = QProgressBar()
        self.progress_bar.setMaximumWidth(200)
        self.progress_bar.setVisible(False)
        self.statusBar.addPermanentWidget(self.progress_bar)

        self.statusBar.showMessage("就绪")

        # 在界面构建完成后统一应用缩放，避免后续样式覆盖字号设置
        QTimer.singleShot(0, lambda: self.apply_ui_scale(self.font_scale))

    def _create_toolbar(self):
        """创建工具栏"""
        toolbar = QToolBar("工具栏")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)

        import_action = QAction("从MiniQMT导入数据", self)
        import_action.triggered.connect(self.show_import_dialog)
        toolbar.addAction(import_action)

        baostock_action = QAction("从BaoStock导入数据", self)
        baostock_action.triggered.connect(self.show_baostock_import_dialog)
        toolbar.addAction(baostock_action)

        tushare_action = QAction("从Tushare导入数据", self)
        tushare_action.setToolTip("使用Tushare接口下载股票行情（需在软件设置中配置Token）")
        tushare_action.triggered.connect(self.show_tushare_import_dialog)
        toolbar.addAction(tushare_action)

        toolbar.addSeparator()

        # 定时补充 - 使用橙色样式突出显示（股票软件避免使用绿色）
        self.schedule_action = QAction("定时补充", self)
        self.schedule_action.setToolTip("打开定时数据补充模块")
        self.schedule_action.triggered.connect(self.open_scheduled_sync)
        toolbar.addAction(self.schedule_action)

        # 获取定时补充按钮并设置突出样式（橙色）
        schedule_btn = toolbar.widgetForAction(self.schedule_action)
        if schedule_btn:
            schedule_btn.setStyleSheet("""
                QToolButton {
                    background-color: #e67e22;
                    color: white;
                    border: none;
                    border-radius: 4px;
                    padding: 8px 16px;
                    margin: 2px;
                    font-weight: bold;
                    font-size: 14px;
                }
                QToolButton:hover {
                    background-color: #f39c12;
                }
                QToolButton:pressed {
                    background-color: #d35400;
                }
            """)

        toolbar.addSeparator()

        # 统计
        stats_action = QAction("统计信息", self)
        stats_action.triggered.connect(self.show_statistics)
        toolbar.addAction(stats_action)

        wal_repair_action = QAction("WAL修复", self)
        wal_repair_action.setToolTip("检测并修复本地数据库WAL错误")
        wal_repair_action.triggered.connect(self.run_wal_repair)
        toolbar.addAction(wal_repair_action)

    def _create_left_panel(self) -> QWidget:
        """创建左侧面板：股票列表"""
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)

        # 搜索框
        search_layout = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索股票代码...")
        self.search_edit.textChanged.connect(self.filter_stock_list)
        search_layout.addWidget(self.search_edit)
        layout.addLayout(search_layout)

        # 市场筛选
        filter_layout = QHBoxLayout()
        filter_layout.addWidget(QLabel("市场:"))
        self.market_combo = QComboBox()
        self.market_combo.addItems(["全部", "SH", "SZ", "BJ"])
        self.market_combo.currentTextChanged.connect(self.refresh_stock_list)
        filter_layout.addWidget(self.market_combo)

        filter_layout.addWidget(QLabel("周期:"))
        self.filter_period_combo = QComboBox()
        self.filter_period_combo.addItems(["全部", "1d", "1m", "5m", "tick"])
        self.filter_period_combo.currentTextChanged.connect(self.refresh_stock_list)
        filter_layout.addWidget(self.filter_period_combo)
        layout.addLayout(filter_layout)

        # 股票树
        self.stock_tree = QTreeWidget()
        self.stock_tree.setHeaderLabels(["股票/市场", "记录数"])
        self.stock_tree.setColumnWidth(0, 200)  # 增加宽度以显示股票名称
        self.stock_tree.itemClicked.connect(self.on_stock_selected)
        self.stock_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.stock_tree.customContextMenuRequested.connect(self.show_tree_context_menu)
        layout.addWidget(self.stock_tree)

        # 统计标签
        self.stats_label = QLabel("股票数: 0")
        layout.addWidget(self.stats_label)

        return panel

    def _create_right_panel(self) -> QWidget:
        """创建右侧面板：数据展示"""
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)

        # 查询条件
        query_group = QGroupBox("查询条件")
        query_layout = QGridLayout(query_group)

        # 股票代码
        query_layout.addWidget(QLabel("股票代码:"), 0, 0)
        self.stock_code_label = QLabel("-")
        self.stock_code_label.setFont(QFont("Arial", 12, QFont.Bold))
        query_layout.addWidget(self.stock_code_label, 0, 1)

        # 周期选择
        query_layout.addWidget(QLabel("周期:"), 0, 2)
        self.period_combo = QComboBox()
        self.period_combo.addItems(["1d", "1m", "5m", "tick"])
        self.period_combo.currentTextChanged.connect(self.on_period_changed)
        query_layout.addWidget(self.period_combo, 0, 3)

        # 开始日期
        query_layout.addWidget(QLabel("开始日期:"), 1, 0)
        self.start_date = QDateEdit()
        self.start_date.setCalendarPopup(True)
        self.start_date.setDate(QDate.currentDate().addYears(-1))
        query_layout.addWidget(self.start_date, 1, 1)

        # 结束日期
        query_layout.addWidget(QLabel("结束日期:"), 1, 2)
        self.end_date = QDateEdit()
        self.end_date.setCalendarPopup(True)
        self.end_date.setDate(QDate.currentDate())
        query_layout.addWidget(self.end_date, 1, 3)

        # 查询按钮
        self.query_btn = QPushButton("查询")
        self.query_btn.clicked.connect(self.query_data)
        query_layout.addWidget(self.query_btn, 1, 4)

        # 数据完整性检查按钮
        self.integrity_btn = QPushButton("数据完整性检查")
        self.integrity_btn.clicked.connect(self.check_data_integrity)
        query_layout.addWidget(self.integrity_btn, 1, 5)

        # 导出CSV按钮
        self.export_btn = QPushButton("导出CSV")
        self.export_btn.clicked.connect(self.export_to_csv)
        query_layout.addWidget(self.export_btn, 1, 6)

        # 限制条数
        query_layout.addWidget(QLabel("限制:"), 0, 4)
        self.limit_spin = QSpinBox()
        self.limit_spin.setRange(100, 10000000)
        self.limit_spin.setValue(10000)
        self.limit_spin.setSingleStep(1000)
        query_layout.addWidget(self.limit_spin, 0, 5, 1, 2)  # 跨2列

        layout.addWidget(query_group)

        # Tab页
        self.tab_widget = QTabWidget()

        # 数据表格Tab
        table_tab = QWidget()
        table_layout = QVBoxLayout(table_tab)

        self.data_table = QTableView()
        self.data_model = PandasModel()
        self.data_table.setModel(self.data_model)
        self.data_table.setAlternatingRowColors(True)
        self.data_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.data_table.setHorizontalHeader(WrapHeaderView(Qt.Horizontal, self.data_table))
        self.data_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        table_layout.addWidget(self.data_table)

        # 数据信息
        self.data_info_label = QLabel("加载数据后显示信息")
        table_layout.addWidget(self.data_info_label)

        self.tab_widget.addTab(table_tab, "数据表格")

        # SQL查询Tab
        sql_tab = self._create_sql_tab()
        self.tab_widget.addTab(sql_tab, "SQL查询")

        layout.addWidget(self.tab_widget, 1)

        return panel

    def _create_sql_tab(self) -> QWidget:
        """创建SQL查询Tab"""
        tab = QWidget()
        layout = QVBoxLayout(tab)

        # SQL输入框
        layout.addWidget(QLabel("SQL查询 (针对当前选中股票的数据库):"))
        self.sql_edit = QTextEdit()
        self.sql_edit.setMaximumHeight(100)
        self.sql_edit.setPlaceholderText(
            "输入SQL语句，例如:\n"
            "SELECT * FROM kline_1d WHERE close > 10 ORDER BY time DESC LIMIT 100\n"
            "SELECT AVG(close) as avg_price, MAX(high) as max_high FROM kline_1d"
        )
        layout.addWidget(self.sql_edit)

        # 执行按钮
        btn_layout = QHBoxLayout()
        self.exec_sql_btn = QPushButton("执行SQL")
        self.exec_sql_btn.clicked.connect(self.execute_sql)
        btn_layout.addWidget(self.exec_sql_btn)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)

        # SQL结果表格
        self.sql_table = QTableView()
        self.sql_model = PandasModel()
        self.sql_table.setModel(self.sql_model)
        self.sql_table.setAlternatingRowColors(True)
        self.sql_table.setHorizontalHeader(WrapHeaderView(Qt.Horizontal, self.sql_table))
        self.sql_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        layout.addWidget(self.sql_table, 1)

        # SQL结果信息
        self.sql_info_label = QLabel("")
        layout.addWidget(self.sql_info_label)

        return tab

    # ============ 事件处理 ============

    def browse_data_root(self):
        """浏览选择数据目录"""
        path = QFileDialog.getExistingDirectory(
            self, "选择DuckDB数据目录",
            self.path_edit.text() or os.path.expanduser("~")
        )
        if path:
            self.path_edit.setText(path)
            # 自动加载数据目录
            self.load_data_root(path)

    def on_refresh_clicked(self):
        """刷新按钮点击"""
        if not self.manager:
            QMessageBox.warning(self, "提示", "请先加载数据目录")
            return

        try:
            # 强制重新初始化元数据库连接
            if self.manager._metadata_conn:
                self.manager._metadata_conn.close()
                self.manager._metadata_conn = None

            # 重新连接
            self.manager._init_metadata_db()

            # 刷新股票列表
            self.refresh_stock_list()

            self.statusBar.showMessage("股票列表已刷新")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"刷新失败:\n{e}")
            import traceback
            traceback.print_exc()

    def load_data_root(self, path: str):
        """加载数据目录"""
        if not os.path.exists(path):
            QMessageBox.warning(self, "错误", f"目录不存在: {path}")
            return

        self.data_root = path
        self.path_edit.setText(path)

        # 先关闭旧的管理器
        if self.manager:
            try:
                self.manager.close_all()
            except Exception as e:
                print(f"关闭旧管理器时出错: {e}")

        # 重置单例
        DuckDBManager.reset_instance()

        # 等待一小段时间确保文件句柄被释放
        import time
        time.sleep(0.1)

        # 创建新的管理器
        try:
            self.manager = DuckDBManager(data_root=path)

            # 刷新股票列表
            self.refresh_stock_list()

            self.statusBar.showMessage(f"已加载数据目录: {path}")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"加载数据目录失败:\n{e}")
            self.manager = None

    def refresh_stock_list(self):
        """刷新股票列表（优化版本：延迟加载记录数）"""
        if not self.manager:
            return

        self.stock_tree.clear()

        # 获取筛选条件
        market_filter = self.market_combo.currentText()
        period_filter = self.filter_period_combo.currentText()

        market = None if market_filter == "全部" else market_filter
        period = None if period_filter == "全部" else period_filter

        # 获取股票列表（从元数据库获取）
        stocks = self.manager.get_available_stocks(period=period, market=market)

        # 尝试导入 khQTTools 获取股票名称
        get_stock_name_func = None
        try:
            import sys
            import os
            parent_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            if parent_dir not in sys.path:
                sys.path.insert(0, parent_dir)
            import khQTTools
            get_stock_name_func = khQTTools.get_stock_name
        except Exception:
            pass

        # 按市场分组
        market_groups = {'SH': [], 'SZ': [], 'BJ': []}
        for stock in stocks:
            if '.' in stock:
                _, m = stock.split('.')
                if m in market_groups:
                    market_groups[m].append(stock)

        # 填充树
        search_text = self.search_edit.text().strip().upper()
        total_count = 0

        for market_name, stock_list in market_groups.items():
            if market != None and market != market_name:
                continue

            if not stock_list:
                continue

            # 过滤搜索（搜索股票代码和名称）
            if search_text:
                filtered_list = []
                for s in stock_list:
                    if search_text in s.upper():
                        filtered_list.append(s)
                    elif get_stock_name_func:
                        name = get_stock_name_func(s)
                        if name and search_text in name.upper():
                            filtered_list.append(s)
                stock_list = filtered_list

            if not stock_list:
                continue

            market_item = QTreeWidgetItem([f"{market_name} ({len(stock_list)}只)", ""])
            market_item.setExpanded(True)

            for stock_code in sorted(stock_list):
                # 获取股票名称
                stock_name = get_stock_name_func(stock_code) if get_stock_name_func else ''
                # 显示格式: 股票代码 名称
                display_text = f"{stock_code} {stock_name}" if stock_name else stock_code
                stock_item = QTreeWidgetItem([display_text, "点击查看"])
                stock_item.setData(0, Qt.UserRole, stock_code)
                market_item.addChild(stock_item)
                total_count += 1

            self.stock_tree.addTopLevelItem(market_item)

        self.stats_label.setText(f"股票数: {total_count}")

    def filter_stock_list(self):
        """筛选股票列表"""
        self.refresh_stock_list()

    def on_stock_selected(self, item: QTreeWidgetItem, column: int):
        """股票选中事件"""
        stock_code = item.data(0, Qt.UserRole)
        if stock_code:
            self.current_stock = stock_code
            # 尝试显示股票名称（形如: 110074.SH (某ETF)），若失败则回退显示代码
            try:
                import khQTTools
                display_text = khQTTools.get_stock_display(stock_code)
            except Exception:
                display_text = stock_code
            self.stock_code_label.setText(display_text)

            # 延迟加载：选中时更新该股票的记录数
            try:
                stock_db = self.manager.get_stock_db(stock_code)
                counts = stock_db.get_all_counts()
                count_str = f"1d:{counts.get('1d', 0)} 1m:{counts.get('1m', 0)} 5m:{counts.get('5m', 0)}"
                item.setText(1, count_str)
            except Exception:
                item.setText(1, "加载失败")

            self.query_data()

    def on_period_changed(self, period: str):
        """周期改变"""
        self.current_period = period
        if self.current_stock:
            self.query_data()

    def query_data(self):
        """查询数据"""
        if not self.manager or not self.current_stock:
            return

        start = self.start_date.date().toString("yyyyMMdd")
        end = self.end_date.date().toString("yyyyMMdd")
        period = self.period_combo.currentText()

        # 在状态栏也显示带名称的显示文本（若可用）
        try:
            import khQTTools
            display_text = khQTTools.get_stock_display(self.current_stock)
        except Exception:
            display_text = self.current_stock
        self.statusBar.showMessage(f"正在查询 {display_text} {period} 数据...")
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)

        # 使用线程加载数据
        self.load_thread = DataLoadThread(
            self.manager, self.current_stock, period, start, end
        )
        self.load_thread.finished.connect(self.on_data_loaded)
        self.load_thread.error.connect(self.on_load_error)
        self.load_thread.progress.connect(self.progress_bar.setValue)
        self.load_thread.start()

    def on_data_loaded(self, df: pd.DataFrame):
        """数据加载完成"""
        self.progress_bar.setVisible(False)

        # 限制显示条数
        limit = self.limit_spin.value()
        display_df = df.tail(limit) if len(df) > limit else df

        self.data_model.update_data(display_df)

        # 更新信息
        info = f"共 {len(df)} 条记录"
        if len(df) > limit:
            info += f" (显示最近 {limit} 条)"

        if len(df) > 0:
            info += f" | 时间范围: {df['time'].min()} ~ {df['time'].max()}"

        self.data_info_label.setText(info)
        self.statusBar.showMessage(f"查询完成: {len(df)} 条记录")

    def on_load_error(self, error: str):
        """数据加载错误"""
        self.progress_bar.setVisible(False)
        QMessageBox.warning(self, "查询错误", error)
        self.statusBar.showMessage(f"查询失败: {error}")

    def check_data_integrity(self):
        """检查数据完整性"""
        if not self.manager or not self.current_stock:
            QMessageBox.warning(self, "提示", "请先选择股票并查询数据")
            return
        
        start = self.start_date.date().toString("yyyyMMdd")
        end = self.end_date.date().toString("yyyyMMdd")
        period = self.period_combo.currentText()
        
        # 转换日期格式为YYYY-MM-DD
        start_date_str = self.start_date.date().toString("yyyy-MM-dd")
        end_date_str = self.end_date.date().toString("yyyy-MM-dd")
        
        # 打开数据完整性检查对话框
        dialog = DataIntegrityDialog(
            self.manager, self.current_stock, period,
            start_date_str, end_date_str, self
        )
        dialog.exec_()

    def execute_sql(self):
        """执行SQL查询"""
        if not self.manager or not self.current_stock:
            QMessageBox.warning(self, "提示", "请先选择一只股票")
            return

        sql = self.sql_edit.toPlainText().strip()
        if not sql:
            return

        try:
            stock_db = self.manager.get_stock_db(self.current_stock)
            df = stock_db.execute_sql(sql)

            self.sql_model.update_data(df)
            self.sql_info_label.setText(f"查询结果: {len(df)} 行, {len(df.columns)} 列")

        except Exception as e:
            QMessageBox.warning(self, "SQL执行错误", str(e))
            self.sql_info_label.setText(f"错误: {e}")

    def show_tree_context_menu(self, pos):
        """显示右键菜单"""
        item = self.stock_tree.itemAt(pos)
        if not item:
            return

        stock_code = item.data(0, Qt.UserRole)
        if not stock_code:
            return

        menu = QMenu(self)

        # 查看详情
        view_action = menu.addAction("查看数据")
        view_action.triggered.connect(lambda: self.on_stock_selected(item, 0))

        # 导出
        export_action = menu.addAction("导出CSV")
        export_action.triggered.connect(lambda: self.export_stock_data(stock_code))

        menu.addSeparator()

        # 删除（谨慎操作）
        delete_action = menu.addAction("删除数据")
        delete_action.triggered.connect(lambda: self.delete_stock_data(stock_code))

        menu.exec_(self.stock_tree.mapToGlobal(pos))

    def export_stock_data(self, stock_code: str):
        """导出单只股票数据"""
        if not self.manager:
            return

        period = self.period_combo.currentText()

        file_path, _ = QFileDialog.getSaveFileName(
            self, "导出CSV",
            f"{stock_code}_{period}.csv",
            "CSV文件 (*.csv)"
        )

        if file_path:
            df = self.manager.get_kline_data(stock_code, period)
            df.to_csv(file_path, index=False, encoding='utf-8-sig')
            QMessageBox.information(self, "导出成功", f"已导出 {len(df)} 条记录到:\n{file_path}")

    def export_to_csv(self):
        """导出当前显示的数据"""
        if self.data_model._df is None or len(self.data_model._df) == 0:
            QMessageBox.warning(self, "提示", "没有数据可导出")
            return

        file_path, _ = QFileDialog.getSaveFileName(
            self, "导出CSV",
            f"{self.current_stock}_{self.current_period}.csv",
            "CSV文件 (*.csv)"
        )

        if file_path:
            self.data_model._df.to_csv(file_path, index=False, encoding='utf-8-sig')
            QMessageBox.information(self, "导出成功",
                                   f"已导出 {len(self.data_model._df)} 条记录到:\n{file_path}")

    def delete_stock_data(self, stock_code: str):
        """删除股票数据"""
        reply = QMessageBox.question(
            self, "确认删除",
            f"确定要删除 {stock_code} 的所有数据吗?\n此操作不可恢复!",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            try:
                # 获取数据库路径并删除文件
                config = self.manager.config
                db_path = config.get_db_path(stock_code)

                if os.path.exists(db_path):
                    # 先关闭连接
                    if stock_code in self.manager._stock_dbs:
                        self.manager._stock_dbs[stock_code].close()
                        del self.manager._stock_dbs[stock_code]

                    # 删除数据库文件
                    os.remove(db_path)

                # 删除元数据库中的记录
                self.manager.delete_stock_metadata(stock_code)

                # 从树形列表中移除该项
                self._remove_stock_from_tree(stock_code)

                QMessageBox.information(self, "删除成功", f"已删除 {stock_code} 的数据")

            except Exception as e:
                QMessageBox.warning(self, "删除失败", str(e))
                import traceback
                traceback.print_exc()

    def _remove_stock_from_tree(self, stock_code: str):
        """从树形列表中移除股票项

        Args:
            stock_code: 股票代码
        """
        # 遍历所有市场节点
        for i in range(self.stock_tree.topLevelItemCount()):
            market_item = self.stock_tree.topLevelItem(i)

            # 遍历市场节点下的所有股票
            for j in range(market_item.childCount()):
                stock_item = market_item.child(j)
                item_code = stock_item.data(0, Qt.UserRole)

                if item_code == stock_code:
                    # 找到了，删除该项
                    market_item.removeChild(stock_item)

                    # 如果市场节点下没有股票了，更新显示
                    if market_item.childCount() == 0:
                        market_item.setText(0, f"{market_item.text(0).split('(')[0]} (0)")
                    else:
                        # 更新市场节点的计数
                        market_name = market_item.text(0).split('(')[0].strip()
                        market_item.setText(0, f"{market_name} ({market_item.childCount()})")

                    return

    def scan_data_directory(self):
        """扫描数据目录更新元数据"""
        if not self.manager:
            QMessageBox.warning(self, "提示", "请先加载数据目录")
            return

        self.statusBar.showMessage("正在扫描数据目录...")
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)

        self.scan_thread = ScanThread(self.manager)
        self.scan_thread.finished.connect(self.on_scan_finished)
        self.scan_thread.error.connect(self.on_scan_error)
        self.scan_thread.progress.connect(self.progress_bar.setValue)
        self.scan_thread.start()

    def on_scan_finished(self):
        """扫描完成"""
        self.progress_bar.setVisible(False)
        self.refresh_stock_list()
        self.statusBar.showMessage("扫描完成")

    def on_scan_error(self, error: str):
        """扫描错误"""
        self.progress_bar.setVisible(False)
        QMessageBox.warning(self, "扫描错误", error)

    def show_statistics(self):
        """显示统计信息"""
        if not self.manager:
            QMessageBox.warning(self, "提示", "请先加载数据目录")
            return

        stats = self.manager.get_statistics()

        msg = f"""数据目录统计信息

数据路径: {stats['data_root']}
总股票数: {stats['total_stocks']}
总大小: {stats['total_size_mb']} MB

各市场:
"""
        for market, info in stats['markets'].items():
            msg += f"  {market}: {info['stocks']} 只, {info['size_mb']} MB\n"

        msg += f"""
各周期股票数:
  日线(1d): {stats['by_period']['1d']}
  1分钟(1m): {stats['by_period']['1m']}
  5分钟(5m): {stats['by_period']['5m']}
  Tick: {stats['by_period']['tick']}
"""

        QMessageBox.information(self, "统计信息", msg)

    def run_wal_repair(self):
        if not self.manager:
            QMessageBox.warning(self, "提示", "请先加载数据目录")
            return

        confirm = QMessageBox.question(
            self,
            "确认修复",
            "将检测并修复全部数据库的WAL错误，是否继续？",
            QMessageBox.Yes | QMessageBox.No
        )
        if confirm != QMessageBox.Yes:
            return

        if self.wal_repair_thread:
            try:
                if self.wal_repair_thread.isRunning():
                    QMessageBox.information(self, "提示", "修复任务正在进行")
                    return
            except Exception:
                pass

        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        self.statusBar.showMessage("正在执行WAL修复...")

        self.wal_repair_thread = WalRepairThread(self.manager.data_root)
        self.wal_repair_thread.finished.connect(self._on_wal_repair_finished)
        self.wal_repair_thread.error.connect(self._on_wal_repair_error)
        self.wal_repair_thread.start()

    def _on_wal_repair_finished(self, result: dict):
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setVisible(False)
        self.statusBar.showMessage("WAL修复完成")

        msg = (
            f"总计: {result.get('total', 0)}\n"
            f"正常: {result.get('ok', 0)}\n"
            f"修复: {result.get('fixed', 0)}\n"
            f"重建: {result.get('rebuilt', 0)}\n"
            f"失败: {len(result.get('failed', []))}\n"
            f"删除WAL/SHM: {result.get('removed_sidecars', 0)}"
        )

        if result.get("rebuilt", 0) > 0:
            msg += f"\n隔离目录: {result.get('quarantine_root', '')}"

        QMessageBox.information(self, "WAL修复结果", msg)

    def _on_wal_repair_error(self, error: str):
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setVisible(False)
        self.statusBar.showMessage("WAL修复失败")
        QMessageBox.warning(self, "WAL修复失败", error)

    def open_scheduled_sync(self):
        """打开定时数据补充窗口"""
        try:
            # 尝试导入定时补充模块
            try:
                import sys
                import os
                parent_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                if parent_dir not in sys.path:
                    sys.path.insert(0, parent_dir)
                from GUIScheduledDataSync import ScheduledDataSyncWindow
            except ImportError as e:
                QMessageBox.warning(self, "错误", f"无法导入定时补充模块: {e}")
                return

            # 获取数据目录和manager
            data_root = self.manager.data_root if self.manager else None

            # 创建并显示窗口 - 传入manager确保使用同一个实例，传入parent确保关闭时不退出整个程序
            self.scheduled_sync_window = ScheduledDataSyncWindow(
                data_root=data_root,
                manager=self.manager,
                parent=self
            )
            if hasattr(self.scheduled_sync_window, "apply_ui_scale"):
                self.scheduled_sync_window.apply_ui_scale(get_ui_font_scale())
            self.scheduled_sync_window.show()

        except Exception as e:
            import traceback
            QMessageBox.critical(self, "错误", f"打开定时补充窗口失败:\n{e}\n{traceback.format_exc()}")

    def show_import_dialog(self):
        """显示MiniQMT导入对话框"""
        if not self.manager:
            QMessageBox.warning(self, "提示", "请先加载数据目录")
            return

        # 如果对话框已存在且可见，激活它
        if self.import_dialog:
            try:
                if self.import_dialog.isVisible():
                    self.import_dialog.raise_()
                    self.import_dialog.activateWindow()
                    return
            except RuntimeError:
                # 对话框已被删除，清除引用
                self.import_dialog = None

        # 创建新的导入对话框
        self.import_dialog = MiniQMTImportDialog(self.manager, self)
        # 连接destroyed信号，在对话框被删除时清除引用
        self.import_dialog.destroyed.connect(lambda: setattr(self, 'import_dialog', None))
        if hasattr(self.import_dialog, "apply_ui_scale"):
            self.import_dialog.apply_ui_scale(get_ui_font_scale())
        self.import_dialog.show()

        # 导入完成后会自动刷新列表（在对话框的finished信号中处理）

    def show_baostock_import_dialog(self):
        if not self.manager:
            QMessageBox.warning(self, "提示", "请先加载数据目录")
            return

        if self.baostock_import_dialog:
            try:
                if self.baostock_import_dialog.isVisible():
                    self.baostock_import_dialog.raise_()
                    self.baostock_import_dialog.activateWindow()
                    return
            except RuntimeError:
                self.baostock_import_dialog = None

        self.baostock_import_dialog = BaoStockImportDialog(self.manager, self)
        self.baostock_import_dialog.destroyed.connect(lambda: setattr(self, 'baostock_import_dialog', None))
        if hasattr(self.baostock_import_dialog, "apply_ui_scale"):
            self.baostock_import_dialog.apply_ui_scale(get_ui_font_scale())
        self.baostock_import_dialog.show()

    def show_tushare_import_dialog(self):
        """显示Tushare导入对话框"""
        if not self.manager:
            QMessageBox.warning(self, "提示", "请先加载数据目录")
            return

        # 检查 token 是否已配置
        from PyQt5.QtCore import QSettings
        settings = QSettings('KHQuant', 'StockAnalyzer')
        token_b64 = settings.value('tushare_token', '')
        if not token_b64:
            QMessageBox.warning(
                self, "未配置Token",
                "请先在【软件设置 → Tushare设置】中填写 Tushare Token，然后再使用此功能。"
            )
            return

        if self.tushare_import_dialog:
            try:
                if self.tushare_import_dialog.isVisible():
                    self.tushare_import_dialog.raise_()
                    self.tushare_import_dialog.activateWindow()
                    return
            except RuntimeError:
                self.tushare_import_dialog = None

        self.tushare_import_dialog = TushareImportDialog(self.manager, self)
        self.tushare_import_dialog.destroyed.connect(
            lambda: setattr(self, 'tushare_import_dialog', None)
        )
        if hasattr(self.tushare_import_dialog, "apply_ui_scale"):
            self.tushare_import_dialog.apply_ui_scale(get_ui_font_scale())
        self.tushare_import_dialog.show()

    def closeEvent(self, event):
        """窗口关闭事件"""
        if self.tushare_import_dialog:
            try:
                if self.tushare_import_dialog.is_import_running():
                    if self._pending_close_after_tushare_stop:
                        event.ignore()
                        return

                    reply = QMessageBox.question(
                        self,
                        "确认关闭",
                        "Tushare 数据下载正在进行中，确定要关闭数据管理模块吗？\n"
                        "关闭后会先停止下载，待线程安全退出后再关闭当前窗口。",
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.No
                    )
                    if reply == QMessageBox.Yes:
                        self._pending_close_after_tushare_stop = True
                        self.tushare_import_dialog.request_close_after_stop()
                        self.tushare_import_dialog.destroyed.connect(self._finish_close_after_tushare_stop)
                        event.ignore()
                        return

                    event.ignore()
                    return
            except RuntimeError:
                self.tushare_import_dialog = None

        if self.manager:
            self.manager.close_all()
        event.accept()

    def _finish_close_after_tushare_stop(self):
        """等待 Tushare 下载线程安全退出后，再关闭主窗口。"""
        self._pending_close_after_tushare_stop = False
        self.close()


# ============================================================
# MiniQMT数据导入对话框
# ============================================================

class ImportThread(QThread):
    """数据导入线程"""
    progress = pyqtSignal(int, int, int)  # (百分比, 已完成数, 总数)
    status = pyqtSignal(str)
    finished = pyqtSignal(dict)  # 返回结果统计
    error = pyqtSignal(str)

    # K线数据字段（完整）
    KLINE_FIELDS = [
        'time', 'open', 'high', 'low', 'close', 'volume', 'amount',
        'settelementPrice', 'openInterest', 'preClose', 'suspendFlag'
    ]

    # Tick数据字段（完整）
    TICK_FIELDS = [
        'time', 'lastPrice', 'open', 'high', 'low', 'lastClose',
        'amount', 'volume', 'pvolume', 'stockStatus', 'openInt',
        'lastSettlementPrice', 'askPrice', 'bidPrice', 'askVol', 'bidVol',
        'transactionNum'
    ]

    def __init__(self, manager: DuckDBManager, stocks: List[str], periods: List[str],
                 start_date: str, end_date: str, dividend_types: Optional[List[str]] = None):
        super().__init__()
        self.manager = manager
        self.stocks = stocks
        self.periods = periods  # 改为列表，支持多周期
        self.start_date = start_date
        self.end_date = end_date
        self.dividend_types = dividend_types
        self._is_running = True

    def stop(self):
        self._is_running = False

    def run(self):
        # 在方法开头导入 datetime，避免作用域问题
        from datetime import datetime, timedelta

        results = {'success': 0, 'failed': 0, 'empty': 0, 'total_records': 0}

        try:
            # 尝试导入xtquant
            from xtquant import xtdata
        except ImportError:
            self.error.emit("无法导入xtquant模块，请确保已安装MiniQMT")
            return

        # ========== 新增：检查并下载 000300.SH 数据 ==========
        try:
            self.status.emit("检查基准指数 000300.SH 数据...")

            # 检查是否已有 000300.SH 数据
            benchmark_code = '000300.SH'
            has_benchmark = False

            try:
                # 查询数据库中是否有 000300.SH 的数据
                stocks = self.manager.get_available_stocks()
                has_benchmark = benchmark_code in stocks  # 修复：stocks 是字符串列表
                self.status.emit(f"当前数据库中有 {len(stocks)} 只股票")
            except Exception as e:
                self.status.emit(f"查询数据库失败: {e}")
                import traceback
                traceback.print_exc()

            if not has_benchmark:
                self.status.emit("未找到基准指数数据，正在下载 000300.SH 近20年日线数据...")

                # 计算20年前的日期
                end_date = datetime.now()
                start_date = end_date - timedelta(days=365*20)

                start_str = start_date.strftime("%Y%m%d")
                end_str = end_date.strftime("%Y%m%d")

                # 下载数据
                xtdata.download_history_data(
                    benchmark_code,
                    period='1d',
                    start_time=start_str,
                    end_time=end_str,
                    incrementally=True
                )

                # 获取不复权数据
                data_none = xtdata.get_market_data_ex(
                    field_list=[],
                    stock_list=[benchmark_code],
                    period='1d',
                    start_time=start_str,
                    end_time=end_str,
                    dividend_type='none',
                    fill_data=True
                )

                if benchmark_code in data_none and data_none[benchmark_code] is not None and len(data_none[benchmark_code]) > 0:
                    df = data_none[benchmark_code].copy()

                    dividend_types = self.dividend_types
                    if dividend_types is None:
                        dividend_types = ['front', 'back', 'front_ratio', 'back_ratio']

                    for div_type in dividend_types:
                        try:
                            data_adj = xtdata.get_market_data_ex(
                                field_list=['time', 'open', 'high', 'low', 'close'],
                                stock_list=[benchmark_code],
                                period='1d',
                                start_time=start_str,
                                end_time=end_str,
                                dividend_type=div_type,
                                fill_data=True
                            )

                            if benchmark_code in data_adj and data_adj[benchmark_code] is not None:
                                df_adj = data_adj[benchmark_code]

                                # 重命名复权字段
                                suffix = div_type
                                rename_map = {
                                    'open': f'open_{suffix}',
                                    'high': f'high_{suffix}',
                                    'low': f'low_{suffix}',
                                    'close': f'close_{suffix}'
                                }
                                df_adj = df_adj.rename(columns=rename_map)
                                adj_columns = list(rename_map.values())
                                if df_adj.empty:
                                    df_adj = pd.DataFrame(index=df.index, columns=adj_columns)
                                else:
                                    df_adj = df_adj[adj_columns]

                                # 合并到主 DataFrame
                                df = df.merge(df_adj, left_index=True, right_index=True, how='left')

                                del data_adj, df_adj
                        except Exception as e:
                            self.status.emit(f"获取 000300.SH {div_type} 复权数据失败: {e}")

                    # 保存到DuckDB
                    records = self.manager.save_kline_data(df, benchmark_code, '1d', 'none')
                    self.status.emit(f"已成功下载并保存 000300.SH 数据，共 {records} 条记录")

                    del df, data_none
                else:
                    self.status.emit("警告：000300.SH 数据下载失败，请手动补充")
            else:
                self.status.emit("基准指数 000300.SH 数据已存在")

        except Exception as e:
            self.status.emit(f"检查/下载 000300.SH 数据时出错: {e}")
            import traceback
            traceback.print_exc()
        # ========== 基准指数检查结束 ==========

        total_stocks = len(self.stocks)
        total_tasks = total_stocks * len(self.periods)  # 总任务数 = 股票数 × 周期数
        completed_tasks = 0

        # 遍历每个周期
        for period in self.periods:
            if not self._is_running:
                self.status.emit("导入已取消")
                break

            self.status.emit(f"开始导入 {period} 周期数据...")

            # 根据周期选择字段列表
            if period == 'tick':
                field_list = self.TICK_FIELDS
            else:
                field_list = self.KLINE_FIELDS

            # 遍历每只股票
            for i, stock in enumerate(self.stocks):
                if not self._is_running:
                    self.status.emit("导入已取消")
                    break

                try:
                    # 下载数据到本地
                    xtdata.download_history_data(
                        stock,
                        period=period,
                        start_time=self.start_date,
                        end_time=self.end_date,
                        incrementally=True
                    )

                    # 获取不复权数据（基础数据）
                    data_none = xtdata.get_market_data_ex(
                        field_list=[],  # 空列表表示获取所有字段
                        stock_list=[stock],
                        period=period,
                        start_time=self.start_date,
                        end_time=self.end_date,
                        dividend_type='none',
                        fill_data=True
                    )

                    if stock in data_none and data_none[stock] is not None and len(data_none[stock]) > 0:
                        df = data_none[stock].copy()

                        dividend_types = self.dividend_types
                        if dividend_types is None:
                            dividend_types = ['front', 'back', 'front_ratio', 'back_ratio']

                        for div_type in dividend_types:
                            try:
                                data_adj = xtdata.get_market_data_ex(
                                    field_list=['time', 'open', 'high', 'low', 'close'],
                                    stock_list=[stock],
                                    period=period,
                                    start_time=self.start_date,
                                    end_time=self.end_date,
                                    dividend_type=div_type,
                                    fill_data=True
                                )

                                if stock in data_adj and data_adj[stock] is not None:
                                    df_adj = data_adj[stock]

                                    # 重命名复权字段
                                    suffix = div_type
                                    rename_map = {
                                        'open': f'open_{suffix}',
                                        'high': f'high_{suffix}',
                                        'low': f'low_{suffix}',
                                        'close': f'close_{suffix}'
                                    }
                                    df_adj = df_adj.rename(columns=rename_map)

                                    # 只保留复权字段
                                    adj_columns = list(rename_map.values())
                                    if df_adj.empty:
                                        df_adj = pd.DataFrame(index=df.index, columns=adj_columns)
                                    else:
                                        df_adj = df_adj[adj_columns]

                                    # 合并到主 DataFrame
                                    df = df.merge(df_adj, left_index=True, right_index=True, how='left')

                                    # 释放临时数据
                                    del data_adj, df_adj
                            except Exception as e:
                                # 如果某种复权方式获取失败，跳过
                                self.status.emit(f"获取 {stock} {div_type} 复权数据失败: {e}")

                        # 保存到DuckDB（包含所有复权字段）
                        records = self.manager.save_kline_data(
                            df, stock, period, 'none'
                        )

                        if records > 0:
                            results['success'] += 1
                            results['total_records'] += records
                            self.status.emit(f"✓ {stock} {period} 导入 {records} 条数据")
                        else:
                            results['empty'] += 1
                            self.status.emit(f"○ {stock} {period} 无新数据")

                        # 显式释放DataFrame内存
                        del df
                    else:
                        results['empty'] += 1
                        self.status.emit(f"○ {stock} {period} 无数据")

                    # 显式释放data变量内存
                    del data_none

                    # 每只股票处理完后立即清理数据库连接
                    self.manager.cleanup_connections_aggressive()

                except Exception as e:
                    results['failed'] += 1
                    self.status.emit(f"✗ {stock} {period} 失败: {e}")

                completed_tasks += 1
                self.progress.emit(int((completed_tasks / total_tasks) * 100), completed_tasks, total_tasks)

            # 每处理完一个周期后，彻底清理内存
            self.manager.cleanup_connections_aggressive()
            import gc
            gc.collect()

        # 导入完成后，彻底清理所有连接
        self.manager.cleanup_connections_aggressive()
        import gc
        gc.collect()

        self.finished.emit(results)


class ImportThreadMP(QThread):
    """
    多进程数据导入线程

    与 ImportThread 的区别：
    1. 数据下载在独立进程中执行，不会阻塞主线程
    2. 支持任务超时，避免无限等待
    3. 支持强制取消，即使 xtdata API 卡住也能中断
    """
    progress = pyqtSignal(int, int, int)  # (百分比, 已完成数, 总数)
    status = pyqtSignal(str)
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)

    def __init__(self, manager: DuckDBManager, stocks: List[str], periods: List[str],
                 start_date: str, end_date: str, timeout_per_task: float = 120.0,
                 dividend_types: Optional[List[str]] = None):
        super().__init__()
        self.manager = manager
        self.stocks = stocks
        self.periods = periods
        self.start_date = start_date
        self.end_date = end_date
        self.timeout_per_task = timeout_per_task
        self.dividend_types = dividend_types
        self._is_running = True
        self._importer: Optional[MultiProcessImporter] = None

    def stop(self):
        """停止导入"""
        self._is_running = False
        if self._importer:
            self._importer.force_stop()

    def run(self):
        # 在方法开头导入 datetime，避免作用域问题
        from datetime import datetime, timedelta

        results = {'success': 0, 'failed': 0, 'empty': 0, 'total_records': 0}

        try:
            # ========== 新增：检查并下载 000300.SH 数据 ==========
            try:
                # 尝试导入xtquant
                from xtquant import xtdata

                self.status.emit("检查基准指数 000300.SH 数据...")

                # 检查是否已有 000300.SH 数据
                benchmark_code = '000300.SH'
                has_benchmark = False

                try:
                    # 查询数据库中是否有 000300.SH 的数据
                    stocks = self.manager.get_available_stocks()
                    has_benchmark = benchmark_code in stocks
                    self.status.emit(f"当前数据库中有 {len(stocks)} 只股票")
                except Exception as e:
                    self.status.emit(f"查询数据库失败: {e}")
                    import traceback
                    traceback.print_exc()

                if not has_benchmark:
                    self.status.emit("未找到基准指数数据，正在下载 000300.SH 近20年日线数据...")

                    # 计算20年前的日期
                    end_date = datetime.now()
                    start_date = end_date - timedelta(days=365*20)

                    start_str = start_date.strftime("%Y%m%d")
                    end_str = end_date.strftime("%Y%m%d")

                    # 下载数据
                    xtdata.download_history_data(
                        benchmark_code,
                        period='1d',
                        start_time=start_str,
                        end_time=end_str,
                        incrementally=True
                    )

                    # 获取不复权数据
                    data_none = xtdata.get_market_data_ex(
                        field_list=[],
                        stock_list=[benchmark_code],
                        period='1d',
                        start_time=start_str,
                        end_time=end_str,
                        dividend_type='none',
                        fill_data=True
                    )

                    if benchmark_code in data_none and data_none[benchmark_code] is not None and len(data_none[benchmark_code]) > 0:
                        df = data_none[benchmark_code].copy()

                        dividend_types = self.dividend_types
                        if dividend_types is None:
                            dividend_types = ['front', 'back', 'front_ratio', 'back_ratio']

                        for div_type in dividend_types:
                            try:
                                data_adj = xtdata.get_market_data_ex(
                                    field_list=['time', 'open', 'high', 'low', 'close'],
                                    stock_list=[benchmark_code],
                                    period='1d',
                                    start_time=start_str,
                                    end_time=end_str,
                                    dividend_type=div_type,
                                    fill_data=True
                                )

                                if benchmark_code in data_adj and data_adj[benchmark_code] is not None:
                                    df_adj = data_adj[benchmark_code]

                                    # 重命名复权字段
                                    suffix = div_type
                                    rename_map = {
                                        'open': f'open_{suffix}',
                                        'high': f'high_{suffix}',
                                        'low': f'low_{suffix}',
                                        'close': f'close_{suffix}'
                                    }
                                    df_adj = df_adj.rename(columns=rename_map)
                                    adj_columns = list(rename_map.values())
                                    if df_adj.empty:
                                        df_adj = pd.DataFrame(index=df.index, columns=adj_columns)
                                    else:
                                        df_adj = df_adj[adj_columns]

                                    # 合并到主 DataFrame
                                    df = df.merge(df_adj, left_index=True, right_index=True, how='left')

                                    del data_adj, df_adj
                            except Exception as e:
                                self.status.emit(f"获取 000300.SH {div_type} 复权数据失败: {e}")

                        # 保存到DuckDB
                        records = self.manager.save_kline_data(df, benchmark_code, '1d', 'none')
                        self.status.emit(f"已成功下载并保存 000300.SH 数据，共 {records} 条记录")

                        del df, data_none
                    else:
                        self.status.emit("警告：000300.SH 数据下载失败，请手动补充")
                else:
                    self.status.emit("基准指数 000300.SH 数据已存在")

            except Exception as e:
                self.status.emit(f"检查/下载 000300.SH 数据时出错: {e}")
                import traceback
                traceback.print_exc()
            # ========== 基准指数检查结束 ==========

            # 创建多进程导入器
            # 使用4个工作进程，实现多线程并行下载
            RESTART_INTERVAL = 200  # 每处理200个任务重启一次工作进程
            self._importer = MultiProcessImporter(num_workers=4, timeout_per_task=self.timeout_per_task)
            self._importer.start()
            tasks_since_restart = 0

            self.status.emit("多进程导入器已启动...")

            # 计算总任务数
            total_tasks = len(self.stocks) * len(self.periods)
            completed_count = 0

            # v3.1.6: 改为边添加边处理，而不是先全部添加再处理
            # 这样可以更好地控制内存和支持周期性重启
            task_index = 0
            all_tasks = [(stock, period) for period in self.periods for stock in self.stocks]

            while (task_index < len(all_tasks) or not self._importer.is_done()) and self._is_running:
                # 添加任务（保持队列中有少量任务，避免堆积）
                while task_index < len(all_tasks) and self._importer.pending_tasks < 3:
                    stock, period = all_tasks[task_index]
                    self._importer.add_task(stock, period, self.start_date, self.end_date, self.dividend_types)
                    task_index += 1

                # 处理进度信息
                for p in self._importer.get_all_progress():
                    if p['type'] == 'status':
                        self.status.emit(p['msg'])
                    elif p['type'] == 'fatal':
                        self.error.emit(p['msg'])
                        self._importer.force_stop()
                        return
                    elif p['type'] == 'error':
                        self.status.emit(f"下载失败: {p['stock']} {p['period']} - {p['error']}")

                # 获取下载结果
                result = self._importer.get_result(timeout=0.2)

                if result:
                    completed_count += 1
                    tasks_since_restart += 1

                    if result['success']:
                        df_dict = result.get('df_dict')
                        stock = result['stock']
                        period = result['period']
                        records = result.get('records', 0)

                        if df_dict is not None and records > 0:
                            try:
                                # 将字典转换回 DataFrame
                                df = dict_to_dataframe(df_dict)

                                # 保存到 DuckDB
                                saved_records = self.manager.save_kline_data(
                                    df, stock, period, 'none'
                                )

                                if saved_records > 0:
                                    results['success'] += 1
                                    results['total_records'] += saved_records
                                    self.status.emit(f"✓ {stock} {period} 导入 {saved_records} 条数据")
                                else:
                                    results['empty'] += 1
                                    self.status.emit(f"○ {stock} {period} 无新数据")

                                del df
                                del df_dict
                            except Exception as e:
                                results['failed'] += 1
                                self.status.emit(f"✗ {stock} {period} 保存失败: {e}")
                        else:
                            results['empty'] += 1
                            self.status.emit(f"○ {result['stock']} {result['period']} 无数据")
                    else:
                        results['failed'] += 1
                        self.status.emit(f"✗ {result['stock']} {result['period']} 下载失败: {result.get('error', '未知错误')}")

                    # 更新进度 - 每完成一只就刷新
                    progress_pct = int((completed_count / total_tasks) * 100)
                    self.progress.emit(progress_pct, completed_count, total_tasks)

                    # v3.1.6: 减少清理频率，从每5个改为每20个
                    if completed_count % 20 == 0:
                        self.manager.cleanup_connections_aggressive()
                        import gc
                        gc.collect()

                    # v3.1.6: 周期性重启工作进程，释放 xtdata 内部缓存
                    if tasks_since_restart >= RESTART_INTERVAL and self._is_running:
                        self.status.emit(f"[内存优化] 已处理 {tasks_since_restart} 个任务，重启工作进程...")
                        self._importer.stop()
                        import gc
                        gc.collect()
                        self._importer = MultiProcessImporter(num_workers=4, timeout_per_task=self.timeout_per_task)
                        self._importer.start()
                        tasks_since_restart = 0

                # 让 Qt 事件循环有机会处理
                QThread.msleep(10)  # 减少等待时间，提高响应速度

            # 导入完成后清理
            self._importer.stop()
            self.manager.cleanup_connections_aggressive()
            import gc
            gc.collect()

            if self._is_running:
                self.finished.emit(results)
            else:
                self.status.emit("导入已取消")

        except Exception as e:
            import traceback
            self.error.emit(f"导入异常: {e}\n{traceback.format_exc()}")
        finally:
            if self._importer:
                self._importer.force_stop()


class MiniQMTImportDialog(QDialog):
    """MiniQMT数据导入对话框 - 包含常规导入和全量增量补充功能"""

    # 进度文件名（用于断点续传）
    PROGRESS_FILE = 'full_increment_progress.json'

    def __init__(self, manager: DuckDBManager, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.import_thread = None
        self.full_increment_thread = None
        self.full_import_local_thread = None
        self.custom_increment_thread = None  # 自定义增量线程
        self.completed_tasks = set()
        self.custom_completed_tasks = set()  # 自定义增量已完成任务
        self.countdown_timer = None
        self.font_scale = get_ui_font_scale()
        self._base_style_raw = None

        self.setWindowTitle("从MiniQMT导入数据")
        self.setMinimumSize(800, 750)

        # 设置窗口属性 - 确保关闭时不影响主程序
        self.setAttribute(Qt.WA_DeleteOnClose, True)  # 关闭时删除对象
        self.setWindowFlags(self.windowFlags() | Qt.Window)  # 设置为独立窗口

        # 设置Windows暗色标题栏
        self._set_dark_titlebar()

        # 设置暗色主题样式（与主界面一致）
        self._base_style_raw = """
            QDialog, QWidget {
                background-color: #333333;
                color: #e8e8e8;
            }
            QLabel {
                color: #e8e8e8;
            }
            QLineEdit, QTextEdit {
                background-color: #3c3c3c;
                color: #e8e8e8;
                border: 1px solid #555555;
                border-radius: 3px;
                padding: 5px;
            }
            QPushButton {
                background-color: #0078d4;
                color: white;
                border: none;
                border-radius: 3px;
                padding: 8px 16px;
            }
            QPushButton:hover {
                background-color: #106ebe;
            }
            QPushButton:pressed {
                background-color: #005a9e;
            }
            QPushButton:disabled {
                background-color: #555555;
                color: #888888;
            }
            QComboBox {
                background-color: #3c3c3c;
                color: #e8e8e8;
                border: 1px solid #555555;
                border-radius: 3px;
                padding: 5px;
            }
            QComboBox QAbstractItemView {
                background-color: #3c3c3c;
                color: #e8e8e8;
                selection-background-color: #0078d4;
            }
            QCheckBox {
                color: #e8e8e8;
            }
            QCheckBox::indicator {
                width: 18px;
                height: 18px;
                border: 1px solid #555555;
                border-radius: 3px;
                background-color: #3c3c3c;
            }
            QCheckBox::indicator:checked {
                background-color: #0078d4;
                border-color: #0078d4;
            }
            QRadioButton {
                color: #e8e8e8;
            }
            QRadioButton::indicator {
                width: 18px;
                height: 18px;
                border: 1px solid #555555;
                border-radius: 9px;
                background-color: #3c3c3c;
            }
            QRadioButton::indicator:checked {
                background-color: #0078d4;
                border-color: #0078d4;
            }
            QGroupBox {
                border: 1px solid #555555;
                border-radius: 5px;
                margin-top: 10px;
                padding-top: 10px;
                color: #e8e8e8;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px;
            }
            QProgressBar {
                background-color: #3c3c3c;
                border: 1px solid #555555;
                border-radius: 3px;
                text-align: center;
                color: #e8e8e8;
            }
            QProgressBar::chunk {
                background-color: #0078d4;
            }
            QTabWidget::pane {
                border: 1px solid #555555;
                background-color: #333333;
            }
            QTabBar::tab {
                background-color: #3c3c3c;
                color: #e8e8e8;
                border: 1px solid #555555;
                padding: 8px 16px;
                margin-right: 2px;
            }
            QTabBar::tab:selected {
                background-color: #0078d4;
            }
            QTabBar::tab:hover {
                background-color: #404040;
            }
            QSpinBox, QDateEdit {
                background-color: #3c3c3c;
                color: #e8e8e8;
                border: 1px solid #555555;
                border-radius: 3px;
                padding: 5px;
            }
            QFrame {
                background-color: #333333;
                color: #e8e8e8;
            }
        """
        self.setStyleSheet(self._scale_stylesheet(self._base_style_raw, self.font_scale))

        self.init_ui()
        self.check_resume()
        self.apply_ui_scale(self.font_scale)
        
        # 初始化xtquant状态检查定时器
        self.xtquant_status_timer = QTimer(self)
        self.xtquant_status_timer.timeout.connect(self.check_xtquant_connection)
        self.xtquant_status_timer.start(5000)  # 每5秒检查一次
        
        # 初始检查
        self.check_xtquant_connection()

    def _set_dark_titlebar(self):
        """设置Windows暗色标题栏"""
        try:
            import platform
            if platform.system() == "Windows":
                from ctypes import windll, c_int, byref, sizeof
                from ctypes.wintypes import DWORD
                DWMWA_USE_IMMERSIVE_DARK_MODE = 20
                DWMWA_CAPTION_COLOR = 35
                windll.dwmapi.DwmSetWindowAttribute(
                    int(self.winId()),
                    DWMWA_USE_IMMERSIVE_DARK_MODE,
                    byref(c_int(2)),
                    sizeof(c_int)
                )
                caption_color = DWORD(0x333333)
                windll.dwmapi.DwmSetWindowAttribute(
                    int(self.winId()),
                    DWMWA_CAPTION_COLOR,
                    byref(caption_color),
                    sizeof(caption_color)
                )
        except Exception as e:
            import logging
            logging.debug(f"设置暗色标题栏失败: {str(e)}")

    def _scale_stylesheet(self, style: str, scale: float) -> str:
        if not style:
            return style
        import re

        def repl(match):
            value = float(match.group(1))
            unit = match.group(2)
            scaled = max(6, int(round(value * float(scale))))
            return f"font-size: {scaled}{unit}"

        return re.sub(
            r"font-size\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*(px|pt)",
            repl,
            style,
            flags=re.IGNORECASE
        )

    def _set_scaled_stylesheet(self, widget: QWidget, style: str):
        widget.setProperty("ui_base_stylesheet", style)
        widget.setStyleSheet(self._scale_stylesheet(style, self.font_scale))

    def _set_scaled_font(self, widget: QWidget, base_pt: int):
        widget.setProperty("ui_base_font_pt", base_pt)
        font = widget.font()
        font.setPointSize(max(6, int(round(base_pt * self.font_scale))))
        widget.setFont(font)

    def apply_ui_scale(self, scale=None):
        if scale is None:
            scale = get_ui_font_scale()
        self.font_scale = scale
        if self._base_style_raw:
            self.setStyleSheet(self._scale_stylesheet(self._base_style_raw, self.font_scale))
        try:
            for child in self.findChildren(QWidget):
                base_ss = child.property("ui_base_stylesheet")
                if base_ss:
                    child.setStyleSheet(self._scale_stylesheet(base_ss, self.font_scale))
                base_pt = child.property("ui_base_font_pt")
                if base_pt:
                    font = child.font()
                    font.setPointSize(max(6, int(round(float(base_pt) * self.font_scale))))
                    child.setFont(font)
        except Exception:
            pass

    def init_ui(self):
        layout = QVBoxLayout(self)

        # ========== 顶部状态栏 ==========
        status_bar_widget = QWidget()
        status_bar_widget.setStyleSheet("""
            QWidget {
                background-color: #2b2b2b;
                border-bottom: 2px solid #404040;
            }
        """)
        status_bar_layout = QHBoxLayout(status_bar_widget)
        status_bar_layout.setContentsMargins(15, 10, 15, 10)
        status_bar_layout.setSpacing(10)
        
        # 连接状态标签
        conn_label = QLabel("xtquant连接状态:")
        self._set_scaled_stylesheet(conn_label, """
            color: #e8e8e8;
            font-weight: bold;
            font-size: 14px;
            padding: 0px;
            margin: 0px;
        """)
        status_bar_layout.addWidget(conn_label)
        
        # 创建状态指示灯容器（确保指示灯有足够的显示空间）
        indicator_container = QWidget()
        indicator_container.setFixedSize(24, 24)
        indicator_layout = QHBoxLayout(indicator_container)
        indicator_layout.setContentsMargins(0, 0, 0, 0)
        indicator_layout.setAlignment(Qt.AlignCenter)
        
        # 创建状态指示灯
        self.xtquant_indicator = QLabel()
        self.xtquant_indicator.setFixedSize(20, 20)
        self.xtquant_indicator.setToolTip("xtquant连接状态")
        indicator_layout.addWidget(self.xtquant_indicator)
        
        status_bar_layout.addWidget(indicator_container)
        
        # 添加状态文字标签
        self.xtquant_status_text = QLabel("检查中...")
        self._set_scaled_stylesheet(self.xtquant_status_text, """
            color: #b0b0b0;
            font-size: 13px;
            padding: 0px;
            margin: 0px;
        """)
        status_bar_layout.addWidget(self.xtquant_status_text)
        
        status_bar_layout.addStretch()
        
        layout.addWidget(status_bar_widget)

        # 创建选项卡
        self.tab_widget = QTabWidget()
        layout.addWidget(self.tab_widget)

        # ===== 选项卡1：全量增量补充（放在首位） =====
        full_tab = QWidget()
        full_layout = QVBoxLayout(full_tab)
        self._init_full_increment_tab(full_layout)
        self.tab_widget.addTab(full_tab, "全量增量补充")

        # ===== 选项卡2：自定义补充数据 =====
        normal_tab = QWidget()
        normal_layout = QVBoxLayout(normal_tab)
        self._init_normal_import_tab(normal_layout)
        self.tab_widget.addTab(normal_tab, "自定义补充数据")

    def _init_normal_import_tab(self, layout):
        """初始化常规导入选项卡"""
        # ========== 股票池选择 ==========
        stock_group = QGroupBox("股票池选择")
        stock_layout = QVBoxLayout(stock_group)

        # 选择方式
        method_layout = QHBoxLayout()
        self.method_group = QButtonGroup(self)

        self.preset_radio = QRadioButton("预设板块")
        self.preset_radio.setChecked(True)
        self.method_group.addButton(self.preset_radio)
        method_layout.addWidget(self.preset_radio)

        self.file_radio = QRadioButton("从文件导入")
        self.method_group.addButton(self.file_radio)
        method_layout.addWidget(self.file_radio)

        self.manual_radio = QRadioButton("手动输入")
        self.method_group.addButton(self.manual_radio)
        method_layout.addWidget(self.manual_radio)

        method_layout.addStretch()
        stock_layout.addLayout(method_layout)

        # 预设板块选择
        self.preset_frame = QFrame()
        preset_layout = QGridLayout(self.preset_frame)
        preset_layout.setContentsMargins(0, 0, 0, 0)

        self.preset_checks = {}
        presets = [
            ('沪深A股', 'all_a'),
            ('上证A股', 'sh_a'),
            ('深证A股', 'sz_a'),
            ('沪深300', 'hs300'),
            ('上证50', 'sz50'),
            ('中证500', 'zz500'),
            ('创业板', 'cyb'),
            ('科创板', 'kcb'),
            ('沪深ETF', 'hs_etf'),
            ('沪深转债', 'hs_convertible_bonds'),
            ('T0型ETF', 't0_etf'),
            ('常用指数', 'common_index'),
        ]

        for i, (name, key) in enumerate(presets):
            cb = QCheckBox(name)
            self.preset_checks[key] = cb
            preset_layout.addWidget(cb, i // 4, i % 4)

        stock_layout.addWidget(self.preset_frame)

        # 文件选择
        self.file_frame = QFrame()
        file_layout = QHBoxLayout(self.file_frame)
        file_layout.setContentsMargins(0, 0, 0, 0)
        self.file_path_edit = QLineEdit()
        self.file_path_edit.setPlaceholderText("选择股票列表CSV文件...")
        file_layout.addWidget(self.file_path_edit)
        self.browse_file_btn = QPushButton("浏览...")
        self.browse_file_btn.clicked.connect(self.browse_stock_file)
        file_layout.addWidget(self.browse_file_btn)
        self.file_frame.setVisible(False)
        stock_layout.addWidget(self.file_frame)

        # 手动输入
        self.manual_frame = QFrame()
        manual_layout = QVBoxLayout(self.manual_frame)
        manual_layout.setContentsMargins(0, 0, 0, 0)
        manual_layout.addWidget(QLabel("输入股票代码（每行一个，支持纯数字或带市场后缀）:"))
        self.manual_edit = QTextEdit()
        self.manual_edit.setMaximumHeight(100)
        self.manual_edit.setPlaceholderText("000001.SZ 或 000001\n600000.SH 或 600000\n300750")
        manual_layout.addWidget(self.manual_edit)
        self.manual_frame.setVisible(False)
        stock_layout.addWidget(self.manual_frame)

        # 连接信号
        self.preset_radio.toggled.connect(self.on_method_changed)
        self.file_radio.toggled.connect(self.on_method_changed)
        self.manual_radio.toggled.connect(self.on_method_changed)

        layout.addWidget(stock_group)

        # ========== 数据周期设置 ==========
        period_group = QGroupBox("数据周期设置")
        period_layout = QGridLayout(period_group)

        today = QDate.currentDate()

        # 日线 - 10年
        self.custom_period_1d_check = QCheckBox("日线 (1d)")
        self.custom_period_1d_check.setChecked(True)
        period_layout.addWidget(self.custom_period_1d_check, 0, 0)
        period_layout.addWidget(QLabel("开始:"), 0, 1)
        self.custom_period_1d_start = QDateEdit()
        self.custom_period_1d_start.setCalendarPopup(True)
        self.custom_period_1d_start.setDate(today.addYears(-10))
        period_layout.addWidget(self.custom_period_1d_start, 0, 2)
        period_layout.addWidget(QLabel("结束:"), 0, 3)
        self.custom_period_1d_end = QDateEdit()
        self.custom_period_1d_end.setCalendarPopup(True)
        self.custom_period_1d_end.setDate(today)
        period_layout.addWidget(self.custom_period_1d_end, 0, 4)

        # 1分钟 - 1年
        self.custom_period_1m_check = QCheckBox("1分钟 (1m)")
        self.custom_period_1m_check.setChecked(True)
        period_layout.addWidget(self.custom_period_1m_check, 1, 0)
        period_layout.addWidget(QLabel("开始:"), 1, 1)
        self.custom_period_1m_start = QDateEdit()
        self.custom_period_1m_start.setCalendarPopup(True)
        self.custom_period_1m_start.setDate(today.addYears(-1))
        period_layout.addWidget(self.custom_period_1m_start, 1, 2)
        period_layout.addWidget(QLabel("结束:"), 1, 3)
        self.custom_period_1m_end = QDateEdit()
        self.custom_period_1m_end.setCalendarPopup(True)
        self.custom_period_1m_end.setDate(today)
        period_layout.addWidget(self.custom_period_1m_end, 1, 4)

        # 5分钟 - 1年
        self.custom_period_5m_check = QCheckBox("5分钟 (5m)")
        self.custom_period_5m_check.setChecked(True)
        period_layout.addWidget(self.custom_period_5m_check, 2, 0)
        period_layout.addWidget(QLabel("开始:"), 2, 1)
        self.custom_period_5m_start = QDateEdit()
        self.custom_period_5m_start.setCalendarPopup(True)
        self.custom_period_5m_start.setDate(today.addYears(-1))
        period_layout.addWidget(self.custom_period_5m_start, 2, 2)
        period_layout.addWidget(QLabel("结束:"), 2, 3)
        self.custom_period_5m_end = QDateEdit()
        self.custom_period_5m_end.setCalendarPopup(True)
        self.custom_period_5m_end.setDate(today)
        period_layout.addWidget(self.custom_period_5m_end, 2, 4)

        # Tick - 1个月
        self.custom_period_tick_check = QCheckBox("Tick数据")
        self.custom_period_tick_check.setChecked(False)  # 默认不选，数据量太大
        period_layout.addWidget(self.custom_period_tick_check, 3, 0)
        period_layout.addWidget(QLabel("开始:"), 3, 1)
        self.custom_period_tick_start = QDateEdit()
        self.custom_period_tick_start.setCalendarPopup(True)
        self.custom_period_tick_start.setDate(today.addMonths(-1))
        period_layout.addWidget(self.custom_period_tick_start, 3, 2)
        period_layout.addWidget(QLabel("结束:"), 3, 3)
        self.custom_period_tick_end = QDateEdit()
        self.custom_period_tick_end.setCalendarPopup(True)
        self.custom_period_tick_end.setDate(today)
        period_layout.addWidget(self.custom_period_tick_end, 3, 4)

        self.custom_force_overwrite_check = QCheckBox("强制覆写已有数据（禁用增量补充）")
        self.custom_force_overwrite_check.setChecked(False)
        period_layout.addWidget(self.custom_force_overwrite_check, 4, 0, 1, 5)

        layout.addWidget(period_group)

        dividend_group = QGroupBox("复权方式")
        dividend_layout = QVBoxLayout(dividend_group)
        dividend_checks_layout = QHBoxLayout()
        self.custom_dividend_none_check = QCheckBox("不复权")
        self.custom_dividend_front_check = QCheckBox("前复权")
        self.custom_dividend_back_check = QCheckBox("后复权")
        self.custom_dividend_front_ratio_check = QCheckBox("等比前复权")
        self.custom_dividend_back_ratio_check = QCheckBox("等比后复权")
        self.custom_dividend_none_check.setChecked(True)
        self.custom_dividend_front_check.setChecked(True)
        self.custom_dividend_back_check.setChecked(True)
        self.custom_dividend_front_ratio_check.setChecked(False)
        self.custom_dividend_back_ratio_check.setChecked(False)
        dividend_checks_layout.addWidget(self.custom_dividend_none_check)
        dividend_checks_layout.addWidget(self.custom_dividend_front_check)
        dividend_checks_layout.addWidget(self.custom_dividend_back_check)
        dividend_checks_layout.addWidget(self.custom_dividend_front_ratio_check)
        dividend_checks_layout.addWidget(self.custom_dividend_back_ratio_check)
        dividend_checks_layout.addStretch()
        custom_dividend_tip = QLabel("提示：不同复权无法增量下载，需勾选“强制覆写”后重新下载所需复权。")
        custom_dividend_tip.setWordWrap(True)
        custom_dividend_tip.setStyleSheet("color: #8a8a8a;")
        dividend_layout.addLayout(dividend_checks_layout)
        dividend_layout.addWidget(custom_dividend_tip)
        layout.addWidget(dividend_group)

        # ========== 进度信息 ==========
        progress_group = QGroupBox("进度信息")
        progress_layout = QVBoxLayout(progress_group)

        # 进度条
        self.progress_bar = QProgressBar()
        progress_layout.addWidget(self.progress_bar)

        # 状态和倒计时
        status_layout = QHBoxLayout()
        self.import_status_label = QLabel("就绪")
        status_layout.addWidget(self.import_status_label)
        status_layout.addStretch()
        self.import_countdown_label = QLabel("")
        self.import_countdown_label.setStyleSheet("color: #1976D2; font-weight: bold;")
        status_layout.addWidget(self.import_countdown_label)
        progress_layout.addLayout(status_layout)

        # 统计信息
        stats_layout = QHBoxLayout()
        self.custom_phase_label = QLabel("阶段: -")
        stats_layout.addWidget(self.custom_phase_label)
        self.custom_tasks_label = QLabel("任务: 0")
        stats_layout.addWidget(self.custom_tasks_label)
        self.custom_completed_label = QLabel("已完成: 0")
        stats_layout.addWidget(self.custom_completed_label)
        stats_layout.addStretch()
        progress_layout.addLayout(stats_layout)

        layout.addWidget(progress_group)

        # ========== 日志 ==========
        log_group = QGroupBox("执行日志")
        log_layout = QVBoxLayout(log_group)
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        log_layout.addWidget(self.log_text)
        layout.addWidget(log_group)

        # ========== 按钮 ==========
        btn_layout = QHBoxLayout()

        self.start_btn = QPushButton("开始扫描并补充")
        self.start_btn.setStyleSheet("""
            QPushButton {
                background-color: #4CAF50;
                color: white;
                font-weight: bold;
                padding: 8px 16px;
            }
            QPushButton:disabled {
                background-color: #555555;
                color: #888888;
            }
        """)
        self.start_btn.clicked.connect(self.start_import)
        btn_layout.addWidget(self.start_btn)

        btn_layout.addWidget(QLabel("下载进程数:"))
        self.custom_dl_workers_spin = QSpinBox()
        self.custom_dl_workers_spin.setRange(1, 8)
        self.custom_dl_workers_spin.setValue(2)
        self.custom_dl_workers_spin.setToolTip("扫描补充时的并行下载进程数，建议2~4，过多可能导致miniQMT连接冲突")
        self.custom_dl_workers_spin.setFixedWidth(60)
        btn_layout.addWidget(self.custom_dl_workers_spin)

        self.stop_btn = QPushButton("停止")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_import)
        btn_layout.addWidget(self.stop_btn)

        btn_layout.addStretch()

        self.close_btn = QPushButton("关闭")
        self.close_btn.clicked.connect(self.close)
        btn_layout.addWidget(self.close_btn)

        layout.addLayout(btn_layout)

    def _init_full_increment_tab(self, layout):
        """初始化全量增量补充选项卡"""
        # ========== 说明信息 ==========
        info_group = QGroupBox("功能说明")
        info_layout = QVBoxLayout(info_group)
        info_label = QLabel(
            "一键扫描所有预设板块的股票数据，自动检测缺失的数据段并进行补充下载。\n"
            "支持断点续传，中断后可继续上次进度。\n\n"
            "预设板块: 沪深A股、上证A股、深证A股、沪深300、上证50、中证500、创业板、科创板、沪深ETF、沪深转债、T0型ETF、指数"
        )
        info_label.setWordWrap(True)
        self._set_scaled_stylesheet(info_label, "color: #e8e8e8; font-size: 14px; line-height: 1.5;")
        self._set_scaled_font(info_label, 11)
        info_layout.addWidget(info_label)
        layout.addWidget(info_group)

        # ========== 周期设置 ==========
        period_group = QGroupBox("数据周期设置")
        period_layout = QGridLayout(period_group)

        today = QDate.currentDate()

        # 日线 - 10年
        self.full_period_1d_check = QCheckBox("日线 (1d)")
        self.full_period_1d_check.setChecked(True)
        period_layout.addWidget(self.full_period_1d_check, 0, 0)
        period_layout.addWidget(QLabel("开始:"), 0, 1)
        self.full_period_1d_start = QDateEdit()
        self.full_period_1d_start.setCalendarPopup(True)
        self.full_period_1d_start.setDate(today.addYears(-10))
        period_layout.addWidget(self.full_period_1d_start, 0, 2)
        period_layout.addWidget(QLabel("结束:"), 0, 3)
        self.full_period_1d_end = QDateEdit()
        self.full_period_1d_end.setCalendarPopup(True)
        self.full_period_1d_end.setDate(today)
        period_layout.addWidget(self.full_period_1d_end, 0, 4)

        # 1分钟 - 1年
        self.full_period_1m_check = QCheckBox("1分钟 (1m)")
        self.full_period_1m_check.setChecked(True)
        period_layout.addWidget(self.full_period_1m_check, 1, 0)
        period_layout.addWidget(QLabel("开始:"), 1, 1)
        self.full_period_1m_start = QDateEdit()
        self.full_period_1m_start.setCalendarPopup(True)
        self.full_period_1m_start.setDate(today.addYears(-1))
        period_layout.addWidget(self.full_period_1m_start, 1, 2)
        period_layout.addWidget(QLabel("结束:"), 1, 3)
        self.full_period_1m_end = QDateEdit()
        self.full_period_1m_end.setCalendarPopup(True)
        self.full_period_1m_end.setDate(today)
        period_layout.addWidget(self.full_period_1m_end, 1, 4)

        # 5分钟 - 1年
        self.full_period_5m_check = QCheckBox("5分钟 (5m)")
        self.full_period_5m_check.setChecked(True)
        period_layout.addWidget(self.full_period_5m_check, 2, 0)
        period_layout.addWidget(QLabel("开始:"), 2, 1)
        self.full_period_5m_start = QDateEdit()
        self.full_period_5m_start.setCalendarPopup(True)
        self.full_period_5m_start.setDate(today.addYears(-1))
        period_layout.addWidget(self.full_period_5m_start, 2, 2)
        period_layout.addWidget(QLabel("结束:"), 2, 3)
        self.full_period_5m_end = QDateEdit()
        self.full_period_5m_end.setCalendarPopup(True)
        self.full_period_5m_end.setDate(today)
        period_layout.addWidget(self.full_period_5m_end, 2, 4)

        # Tick - 1个月
        self.full_period_tick_check = QCheckBox("Tick数据")
        self.full_period_tick_check.setChecked(False)  # 默认不选，数据量太大
        period_layout.addWidget(self.full_period_tick_check, 3, 0)
        period_layout.addWidget(QLabel("开始:"), 3, 1)
        self.full_period_tick_start = QDateEdit()
        self.full_period_tick_start.setCalendarPopup(True)
        self.full_period_tick_start.setDate(today.addMonths(-1))
        period_layout.addWidget(self.full_period_tick_start, 3, 2)
        period_layout.addWidget(QLabel("结束:"), 3, 3)
        self.full_period_tick_end = QDateEdit()
        self.full_period_tick_end.setCalendarPopup(True)
        self.full_period_tick_end.setDate(today)
        period_layout.addWidget(self.full_period_tick_end, 3, 4)

        self.full_force_overwrite_check = QCheckBox("强制覆写已有数据（禁用增量补充）")
        self.full_force_overwrite_check.setChecked(False)
        period_layout.addWidget(self.full_force_overwrite_check, 4, 0, 1, 5)

        layout.addWidget(period_group)

        dividend_group = QGroupBox("复权方式")
        dividend_layout = QVBoxLayout(dividend_group)
        dividend_checks_layout = QHBoxLayout()
        self.full_dividend_none_check = QCheckBox("不复权")
        self.full_dividend_front_check = QCheckBox("前复权")
        self.full_dividend_back_check = QCheckBox("后复权")
        self.full_dividend_front_ratio_check = QCheckBox("等比前复权")
        self.full_dividend_back_ratio_check = QCheckBox("等比后复权")
        self.full_dividend_none_check.setChecked(True)
        self.full_dividend_front_check.setChecked(True)
        self.full_dividend_back_check.setChecked(True)
        self.full_dividend_front_ratio_check.setChecked(False)
        self.full_dividend_back_ratio_check.setChecked(False)
        dividend_checks_layout.addWidget(self.full_dividend_none_check)
        dividend_checks_layout.addWidget(self.full_dividend_front_check)
        dividend_checks_layout.addWidget(self.full_dividend_back_check)
        dividend_checks_layout.addWidget(self.full_dividend_front_ratio_check)
        dividend_checks_layout.addWidget(self.full_dividend_back_ratio_check)
        dividend_checks_layout.addStretch()
        full_dividend_tip = QLabel("提示：不同复权无法增量下载，需勾选“强制覆写”后重新下载所需复权。")
        full_dividend_tip.setWordWrap(True)
        full_dividend_tip.setStyleSheet("color: #8a8a8a;")
        dividend_layout.addLayout(dividend_checks_layout)
        dividend_layout.addWidget(full_dividend_tip)
        layout.addWidget(dividend_group)

        # ========== 进度信息 ==========
        progress_group = QGroupBox("进度信息")
        progress_layout = QVBoxLayout(progress_group)

        # 进度条
        self.full_progress_bar = QProgressBar()
        progress_layout.addWidget(self.full_progress_bar)

        # 状态和倒计时
        status_layout = QHBoxLayout()
        self.full_status_label = QLabel("就绪")
        status_layout.addWidget(self.full_status_label)
        status_layout.addStretch()
        self.full_countdown_label = QLabel("")
        self.full_countdown_label.setStyleSheet("color: #1976D2; font-weight: bold;")
        status_layout.addWidget(self.full_countdown_label)
        progress_layout.addLayout(status_layout)

        # 统计信息
        stats_layout = QHBoxLayout()
        self.full_phase_label = QLabel("阶段: -")
        stats_layout.addWidget(self.full_phase_label)
        self.full_tasks_label = QLabel("任务: 0")
        stats_layout.addWidget(self.full_tasks_label)
        self.full_completed_label = QLabel("已完成: 0")
        stats_layout.addWidget(self.full_completed_label)
        stats_layout.addStretch()
        progress_layout.addLayout(stats_layout)

        layout.addWidget(progress_group)

        # ========== 日志 ==========
        log_group = QGroupBox("执行日志")
        log_layout = QVBoxLayout(log_group)
        self.full_log_text = QTextEdit()
        self.full_log_text.setReadOnly(True)
        log_layout.addWidget(self.full_log_text)
        layout.addWidget(log_group)

        # ========== 按钮 ==========
        btn_layout = QHBoxLayout()

        self.full_start_btn = QPushButton("开始扫描并补充")
        self.full_start_btn.setStyleSheet("""
            QPushButton {
                background-color: #4CAF50;
                color: white;
                font-weight: bold;
                padding: 8px 16px;
            }
            QPushButton:disabled {
                background-color: #555555;
                color: #888888;
            }
        """)
        self.full_start_btn.clicked.connect(self.start_full_increment)
        btn_layout.addWidget(self.full_start_btn)

        dl_workers_label = QLabel("下载进程数:")
        dl_workers_label.setStyleSheet("color: #4CAF50; font-weight: bold;")
        btn_layout.addWidget(dl_workers_label)
        self.full_dl_workers_spin = QSpinBox()
        self.full_dl_workers_spin.setRange(1, 8)
        self.full_dl_workers_spin.setValue(2)
        self.full_dl_workers_spin.setToolTip("扫描补充时的并行下载进程数，建议2~4，过多可能导致miniQMT连接冲突")
        self.full_dl_workers_spin.setFixedWidth(60)
        btn_layout.addWidget(self.full_dl_workers_spin)

        self.full_import_local_btn = QPushButton("从本地miniQMT数据导入")
        self.full_import_local_btn.setToolTip("无需从miniQMT下载新数据，直接从本地miniQMT数据库读取并导入。\\n根据当前勾选的周期、时间段与复权方式，使用 get_local_data 读取本地数据，效率更高，适用于已在miniQMT本地有历史数据的用户。")
        self.full_import_local_btn.setStyleSheet("""
            QPushButton {
                background-color: #2196F3;
                color: white;
                font-weight: bold;
                padding: 8px 16px;
            }
            QPushButton:disabled {
                background-color: #555555;
                color: #888888;
            }
        """)
        self.full_import_local_btn.clicked.connect(self.start_full_import_local)
        btn_layout.addWidget(self.full_import_local_btn)

        local_workers_label = QLabel("线程数:")
        local_workers_label.setStyleSheet("color: #2196F3; font-weight: bold;")
        btn_layout.addWidget(local_workers_label)
        self.full_local_workers_spin = QSpinBox()
        self.full_local_workers_spin.setRange(1, 32)
        self.full_local_workers_spin.setValue(8)
        self.full_local_workers_spin.setToolTip("本地导入的并行线程数，建议4~16")
        self.full_local_workers_spin.setFixedWidth(60)
        btn_layout.addWidget(self.full_local_workers_spin)

        self.full_stop_btn = QPushButton("停止")
        self.full_stop_btn.setEnabled(False)
        self.full_stop_btn.clicked.connect(self.stop_full_increment)
        btn_layout.addWidget(self.full_stop_btn)

        btn_layout.addStretch()

        self.full_close_btn = QPushButton("关闭")
        self.full_close_btn.clicked.connect(self.close)
        btn_layout.addWidget(self.full_close_btn)

        layout.addLayout(btn_layout)

    def on_method_changed(self):
        """切换股票选择方式"""
        self.preset_frame.setVisible(self.preset_radio.isChecked())
        self.file_frame.setVisible(self.file_radio.isChecked())
        self.manual_frame.setVisible(self.manual_radio.isChecked())

    def browse_stock_file(self):
        """浏览股票文件"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择股票列表文件",
            "", "CSV文件 (*.csv);;所有文件 (*.*)"
        )
        if file_path:
            self.file_path_edit.setText(file_path)

    def get_stock_list(self) -> List[str]:
        """获取股票列表"""
        stocks = []

        if self.preset_radio.isChecked():
            # 从预设板块获取
            # 查找stock_lists目录
            base_dirs = [
                os.path.dirname(os.path.dirname(__file__)),  # code/
                os.path.dirname(__file__),  # duckdb_storage/
            ]

            stock_list_dir = None
            for base in base_dirs:
                candidate = os.path.join(base, 'stock_lists')
                if os.path.exists(candidate):
                    stock_list_dir = candidate
                    break
                candidate = os.path.join(base, 'data')
                if os.path.exists(candidate):
                    stock_list_dir = candidate
                    break

            if not stock_list_dir:
                QMessageBox.warning(self, "错误", "找不到股票列表目录")
                return []

            # 板块文件映射
            preset_files = {
                'all_a': '沪深A股_股票列表.csv',
                'sh_a': '上证A股_股票列表.csv',
                'sz_a': '深证A股_股票列表.csv',
                'hs300': '沪深300成分股_股票列表.csv',
                'sz50': '上证50成分股_股票列表.csv',
                'zz500': '中证500成分股_股票列表.csv',
                'cyb': '创业板_股票列表.csv',
                'kcb': '科创板_股票列表.csv',
                'hs_etf': '沪深ETF_成分股列表.csv',
                'hs_convertible_bonds': '沪深转债_列表.csv',
                't0_etf': 'T0型ETF.csv',
                'common_index': '指数_股票列表.csv',
            }

            # 这些文件在data目录，不在stock_lists目录
            data_dir_files = ['hs_etf', 'hs_convertible_bonds', 't0_etf', 'common_index']

            for key, cb in self.preset_checks.items():
                if cb.isChecked() and key in preset_files:
                    file_path = None
                    
                    # 特殊文件（ETF、转债、T0型ETF）优先在data目录查找
                    if key in data_dir_files:
                        base_dirs = [
                            os.path.dirname(os.path.dirname(__file__)),  # code/
                            os.path.dirname(__file__),  # duckdb_storage/
                        ]
                        for base in base_dirs:
                            candidate = os.path.join(base, 'data', preset_files[key])
                            if os.path.exists(candidate):
                                file_path = candidate
                                break
                        # 如果data目录找不到，再尝试stock_lists目录
                        if not file_path:
                            candidate = os.path.join(stock_list_dir, preset_files[key])
                            if os.path.exists(candidate):
                                file_path = candidate
                    else:
                        # 普通股票列表文件，先在stock_lists目录查找
                        candidate = os.path.join(stock_list_dir, preset_files[key])
                        if os.path.exists(candidate):
                            file_path = candidate
                        # 如果stock_lists找不到，再尝试data目录
                        if not file_path:
                            base_dirs = [
                                os.path.dirname(os.path.dirname(__file__)),  # code/
                                os.path.dirname(__file__),  # duckdb_storage/
                            ]
                            for base in base_dirs:
                                candidate = os.path.join(base, 'data', preset_files[key])
                                if os.path.exists(candidate):
                                    file_path = candidate
                                    break
                    
                    if file_path and os.path.exists(file_path):
                        stocks.extend(self._read_stock_file(file_path))
                    elif key in preset_files:
                        # 文件不存在时记录警告
                        logging.warning(f"股票列表文件不存在: {preset_files[key]}")

        elif self.file_radio.isChecked():
            # 从文件获取
            file_path = self.file_path_edit.text().strip()
            if file_path and os.path.exists(file_path):
                stocks = self._read_stock_file(file_path)

        elif self.manual_radio.isChecked():
            # 手动输入
            text = self.manual_edit.toPlainText().strip()
            for line in text.split('\n'):
                code = line.strip()
                if code:
                    # 自动补充市场后缀
                    normalized_code = self._normalize_stock_code_with_market(code)
                    stocks.append(normalized_code)

        # 去重
        return list(set(stocks))

    def _normalize_stock_code_with_market(self, code: str) -> str:
        """
        规范化股票代码，支持只输入数字代号

        规则：
        - 如果已有市场后缀（.SH/.SZ/.BJ），直接返回大写形式
        - 如果只有6位数字，根据开头数字自动添加市场后缀：
          - 6, 5, 9 开头 -> .SH (上海主板、科创板、指数)
          - 0, 2, 3 开头 -> .SZ (深圳主板、中小板、创业板)
          - 4, 8 开头 -> .BJ (北交所)

        Args:
            code: 股票代码，如 "000001", "600000", "000001.SZ"

        Returns:
            标准化后的股票代码，如 "000001.SZ", "600000.SH"
        """
        code = code.strip().upper()

        # 如果已经有市场后缀，直接返回
        if '.' in code:
            parts = code.split('.')
            if len(parts) == 2 and parts[1] in ('SH', 'SZ', 'BJ'):
                return code
            # 处理 miniQMT 格式 (sh.000300 -> 000300.SH)
            elif len(parts) == 2 and parts[0] in ('SH', 'SZ', 'BJ') and parts[1].isdigit():
                return f"{parts[1]}.{parts[0]}"

        # 如果只有6位数字，根据开头自动添加市场后缀
        if code.isdigit() and len(code) == 6:
            first_digit = code[0]

            # 上海证券交易所
            # 6 开头: 主板 (600, 601, 603, 605)
            # 5 开头: ETF基金
            # 9 开头: B股
            # 688: 科创板
            if first_digit in ('6', '5', '9'):
                return f"{code}.SH"

            # 深圳证券交易所
            # 0 开头: 主板 (000, 001)、中小板 (002, 004)
            # 2 开头: B股 (200)、中小板 (002)
            # 3 开头: 创业板 (300, 301)
            elif first_digit in ('0', '2', '3'):
                return f"{code}.SZ"
            elif first_digit == '1':
                if code.startswith(('11', '113', '118')):
                    return f"{code}.SH"
                if code.startswith(('12', '123', '127', '128')):
                    return f"{code}.SZ"
                return f"{code}.SH"

            # 北交所
            # 4 开头: 北交所股票
            # 8 开头: 北交所股票
            elif first_digit in ('4', '8'):
                return f"{code}.BJ"

        # 其他情况返回原值
        return code

    def _read_stock_file(self, file_path: str) -> List[str]:
        """读取股票文件"""
        stocks = []
        try:
            # 首先尝试不使用header读取（假设文件没有表头）
            df = pd.read_csv(file_path, dtype=str, header=None, encoding='utf-8-sig')

            # 检查第一行第一列是否像股票代码（包含.SH或.SZ）
            if len(df) > 0 and len(df.columns) > 0:
                first_cell = str(df.iloc[0, 0])
                if '.SH' in first_cell or '.SZ' in first_cell or '.BJ' in first_cell:
                    # 第一行是数据，使用无表头模式
                    raw_stocks = df.iloc[:, 0].dropna().tolist()
                else:
                    # 第一行可能是表头，重新读取并寻找代码列
                    df = pd.read_csv(file_path, dtype=str, encoding='utf-8-sig')
                    raw_stocks = []
                    for col in df.columns:
                        if '代码' in col or 'code' in col.lower():
                            raw_stocks.extend(df[col].dropna().tolist())
                            break
                    else:
                        # 没有找到代码列，使用第一列
                        if len(df.columns) > 0:
                            raw_stocks.extend(df.iloc[:, 0].dropna().tolist())

                # 对所有读取的股票代码进行规范化处理
                for code in raw_stocks:
                    normalized_code = self._normalize_stock_code_with_market(code)
                    stocks.append(normalized_code)

        except Exception as e:
            self.log(f"读取文件失败: {e}")
        return stocks

    def log(self, message: str):
        """添加日志"""
        self.log_text.append(f"[{datetime.now().strftime('%H:%M:%S')}] {message}")
        # 滚动到底部
        self.log_text.verticalScrollBar().setValue(
            self.log_text.verticalScrollBar().maximum()
        )

    def start_import(self):
        """开始自定义增量补充"""
        if self._dolphin_write_action_blocked():
            return
        # 立即禁用按钮，防止重复点击
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)

        try:
            stocks = self.get_stock_list()

            if not stocks:
                QMessageBox.warning(self, "提示", "请选择要导入的股票")
                self.start_btn.setEnabled(True)
                self.stop_btn.setEnabled(False)
                return

            # 获取周期配置
            periods_config = self.get_custom_periods_config()
            if not periods_config:
                QMessageBox.warning(self, "提示", "请至少选择一个数据周期")
                self.start_btn.setEnabled(True)
                self.stop_btn.setEnabled(False)
                return

            self.log(f"准备扫描并补充 {len(stocks)} 只股票的数据")
            self.log(f"选中周期: {', '.join(periods_config.keys())}")
            for period, (start, end) in periods_config.items():
                self.log(f"  {period}: {start} ~ {end}")

            # 更新UI状态
            self.progress_bar.setValue(0)
            self.custom_phase_label.setText("阶段: 扫描中")
            self.import_status_label.setText("正在启动...")
            self.import_countdown_label.setText("")
            self.custom_tasks_label.setText("任务: 0")
            self.custom_completed_label.setText("已完成: 0")

            # 重置计时器
            self._scan_start_time = None

            force_overwrite = self.custom_force_overwrite_check.isChecked()
            if force_overwrite:
                self.clear_custom_progress()
            else:
                self.load_custom_progress()

            dividend_types = self._get_selected_dividend_types(
                self.custom_dividend_none_check,
                self.custom_dividend_front_check,
                self.custom_dividend_back_check,
                self.custom_dividend_front_ratio_check,
                self.custom_dividend_back_ratio_check
            )

            num_dl_workers = self.custom_dl_workers_spin.value()
            self.custom_increment_thread = CustomIncrementThread(
                self.manager, stocks, periods_config, self.custom_completed_tasks, force_overwrite, dividend_types,
                num_dl_workers=num_dl_workers
            )
            self.custom_increment_thread.scan_progress.connect(self.on_custom_scan_progress)
            self.custom_increment_thread.scan_log.connect(self.log)
            self.custom_increment_thread.scan_finished.connect(self.on_custom_scan_finished)
            self.custom_increment_thread.download_progress.connect(self.on_custom_download_progress)
            self.custom_increment_thread.download_log.connect(self.log)
            self.custom_increment_thread.task_completed.connect(self.on_custom_task_completed)
            self.custom_increment_thread.finished.connect(self.on_custom_finished)
            self.custom_increment_thread.error.connect(self.on_custom_error)
            self.custom_increment_thread.start()  #需要用start()启动
        except Exception as e:
            # 发生异常时恢复按钮状态
            self.start_btn.setEnabled(True)
            self.stop_btn.setEnabled(False)
            self.log(f"启动失败: {e}")
            QMessageBox.warning(self, "错误", f"启动失败: {e}")

    def stop_import(self):
        """停止自定义增量补充"""
        if hasattr(self, 'custom_increment_thread') and self.custom_increment_thread and self.custom_increment_thread.isRunning():
            self.custom_increment_thread.stop()
            self.log("正在停止...")
            self.save_custom_progress()

            # 等待线程结束（最多5秒）
            self.custom_increment_thread.wait(5000)

            # 恢复按钮状态
            self.start_btn.setEnabled(True)
            self.stop_btn.setEnabled(False)
            self.custom_phase_label.setText("阶段: 已停止")
            self.import_status_label.setText("已停止")
            self.import_countdown_label.setText("")
            self.log("已停止")

    def on_import_finished(self, results: dict):
        """导入完成"""
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)

        self.log("=" * 40)
        self.log(f"导入完成!")
        self.log(f"成功: {results['success']} 只")
        self.log(f"空数据: {results['empty']} 只")
        self.log(f"失败: {results['failed']} 只")
        self.log(f"总记录数: {results['total_records']}")
        self.log("=" * 40)

        # 导入完成后，通知父窗口刷新列表
        if self.parent() and hasattr(self.parent(), 'on_refresh_clicked'):
            try:
                self.parent().on_refresh_clicked()
                self.log("股票列表已自动刷新")
            except Exception as e:
                self.log(f"自动刷新列表失败: {e}")

        QMessageBox.information(
            self, "导入完成",
            f"成功导入 {results['success']} 只股票\n"
            f"共 {results['total_records']} 条记录"
        )
        # 清除 ETA 与状态
        try:
            self._import_start_time = None
            self.import_countdown_label.setText("")
            self.import_status_label.setText("完成")
        except Exception:
            pass

    def on_import_progress(self, value: int, completed: int = 0, total: int = 0):
        """处理常规导入的进度回调，计算并显示 ETA"""
        try:
            # 更新进度条
            self.progress_bar.setValue(value)

            # 更新进度文本显示 (已完成/总数)
            if total > 0:
                self.import_status_label.setText(f"进度: {completed}/{total}")

            # 如果尚未记录开始时间，则不计算
            if not hasattr(self, '_import_start_time') or self._import_start_time is None:
                return

            # 当进度大于0时根据百分比估算剩余时间
            if value > 0:
                elapsed = (datetime.now() - self._import_start_time).total_seconds()
                if elapsed > 0 and value > 0:
                    eta_seconds = int(elapsed * (100 - value) / value)
                    self._set_import_countdown(eta_seconds, "导入")
                else:
                    self.import_countdown_label.setText("估算中...")
            else:
                self.import_countdown_label.setText("估算中...")
        except Exception as e:
            logging.debug(f"on_import_progress 异常: {e}")

    def on_import_status(self, message: str):
        """处理导入状态更新，输出到日志窗口"""
        try:
            # 输出到日志窗口
            self.log(message)
        except Exception as e:
            logging.debug(f"on_import_status 异常: {e}")

    def _set_import_countdown(self, eta_seconds: int, phase: str):
        """内部：根据秒数设置导入 ETA 文本"""
        try:
            if eta_seconds <= 0:
                self.import_countdown_label.setText("")
                return
            hours = eta_seconds // 3600
            minutes = (eta_seconds % 3600) // 60
            seconds = eta_seconds % 60
            if hours > 0:
                text = f"{phase}剩余: {hours}时{minutes}分{seconds}秒"
            elif minutes > 0:
                text = f"{phase}剩余: {minutes}分{seconds}秒"
            else:
                text = f"{phase}剩余: {seconds}秒"
            self.import_countdown_label.setText(text)
        except Exception:
            pass

    def on_import_error(self, error: str):
        """导入错误"""
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.log(f"错误: {error}")
        QMessageBox.warning(self, "导入错误", error)

    # ========== 自定义增量补充相关方法 ==========

    def on_custom_scan_progress(self, current: int, total: int, message: str, found_tasks: int):
        """自定义扫描进度更新"""
        percent = int(current * 100 / total) if total > 0 else 0
        self.progress_bar.setValue(percent)
        self.import_status_label.setText(message)
        self.custom_tasks_label.setText(f"任务: {found_tasks}")

        # 第一次调用时设置开始时间
        if not hasattr(self, '_scan_start_time') or self._scan_start_time is None:
            self._scan_start_time = datetime.now()

        # 计算扫描预计剩余时间
        if current > 0:
            elapsed = (datetime.now() - self._scan_start_time).total_seconds()
            if elapsed > 0:
                avg_time = elapsed / current
                eta_seconds = int(avg_time * (total - current))
                self._update_custom_countdown(eta_seconds, "扫描")

    def on_custom_scan_finished(self, total_tasks: int, total_missing: int, report: dict):
        """自定义扫描完成"""
        self.custom_tasks_label.setText(f"任务: {total_tasks}")
        self.custom_phase_label.setText("阶段: 下载中")
        self.progress_bar.setValue(0)
        self._download_start_time = datetime.now()

        # 保存报告供后续使用
        self._last_custom_scan_report = report

        # 弹出可视化报告对话框
        if report and total_tasks > 0:
            dialog = ScanReportDialog(report, self)
            dialog.exec_()

    def on_custom_download_progress(self, current: int, total: int, message: str, eta_seconds: int):
        """自定义下载进度更新"""
        percent = int(current * 100 / total) if total > 0 else 0
        self.progress_bar.setValue(percent)
        self.import_status_label.setText(message)
        self._update_custom_countdown(eta_seconds, "下载")

    def _update_custom_countdown(self, eta_seconds: int, phase: str):
        """更新自定义补充的倒计时显示"""
        if eta_seconds > 0:
            hours = eta_seconds // 3600
            minutes = (eta_seconds % 3600) // 60
            seconds = eta_seconds % 60
            if hours > 0:
                self.import_countdown_label.setText(f"预计剩余: {hours}小时{minutes}分{seconds}秒")
            elif minutes > 0:
                self.import_countdown_label.setText(f"预计剩余: {minutes}分{seconds}秒")
            else:
                self.import_countdown_label.setText(f"预计剩余: {seconds}秒")
        else:
            self.import_countdown_label.setText("")

    def on_custom_task_completed(self, task: dict):
        """自定义单个任务完成"""
        task_key = f"{task['stock']}_{task['period']}_{task['start']}_{task['end']}"
        self.custom_completed_tasks.add(task_key)
        self.custom_completed_label.setText(f"已完成: {len(self.custom_completed_tasks)}")
        self.save_custom_progress()

    def on_custom_finished(self, results: dict):
        """自定义增量补充完成"""
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.custom_phase_label.setText("阶段: 完成")
        self.import_status_label.setText("完成")
        self.import_countdown_label.setText("")

        self.log("=" * 40)
        self.log(f"补充完成!")
        self.log(f"成功: {results['success']} 个任务")
        self.log(f"跳过: {results.get('skipped', 0)} 个任务")
        self.log(f"失败: {results['failed']} 个任务")
        self.log(f"总记录数: {results['total_records']}")
        self.log("=" * 40)

        # 清除进度文件
        self.clear_custom_progress()

        # 通知父窗口刷新列表
        if self.parent() and hasattr(self.parent(), 'on_refresh_clicked'):
            try:
                self.parent().on_refresh_clicked()
                self.log("股票列表已自动刷新")
            except Exception as e:
                self.log(f"自动刷新列表失败: {e}")

        QMessageBox.information(
            self, "补充完成",
            f"成功补充 {results['success']} 个任务\n"
            f"共 {results['total_records']} 条记录"
        )

    def on_custom_error(self, error: str):
        """自定义增量补充错误"""
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.custom_phase_label.setText("阶段: 错误")
        self.import_status_label.setText("错误")
        self.import_countdown_label.setText("")
        self.log(f"错误: {error}")
        QMessageBox.warning(self, "补充错误", error)

    def load_custom_progress(self):
        """加载自定义补充的进度（断点续传）"""
        if not hasattr(self, 'custom_completed_tasks'):
            self.custom_completed_tasks = set()

        progress_file = os.path.join(self.manager.data_root, 'custom_increment_progress.json')
        if os.path.exists(progress_file):
            try:
                with open(progress_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.custom_completed_tasks = set(data.get('completed_tasks', []))
                    self.log(f"已加载 {len(self.custom_completed_tasks)} 个已完成任务（断点续传）")
            except Exception as e:
                self.log(f"加载进度文件失败: {e}")
                self.custom_completed_tasks = set()
        else:
            self.custom_completed_tasks = set()
        self.custom_completed_label.setText(f"已完成: {len(self.custom_completed_tasks)}")

    def save_custom_progress(self):
        """保存自定义补充的进度"""
        if not hasattr(self, 'custom_completed_tasks'):
            return

        progress_file = os.path.join(self.manager.data_root, 'custom_increment_progress.json')
        try:
            data = {
                'completed_tasks': list(self.custom_completed_tasks),
                'save_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            }
            with open(progress_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            self.log(f"进度已保存（{len(self.custom_completed_tasks)} 个任务）")
        except Exception as e:
            self.log(f"保存进度失败: {e}")

    def clear_custom_progress(self):
        """清除自定义补充的进度文件"""
        progress_file = os.path.join(self.manager.data_root, 'custom_increment_progress.json')
        if os.path.exists(progress_file):
            try:
                os.remove(progress_file)
            except Exception:
                pass
        if hasattr(self, 'custom_completed_tasks'):
            self.custom_completed_tasks.clear()

    # ========== 全量增量补充相关方法 ==========

    def get_full_periods_config(self) -> Dict[str, tuple]:
        """获取全量增量补充的周期配置"""
        config = {}
        if self.full_period_1d_check.isChecked():
            config['1d'] = (
                self.full_period_1d_start.date().toString("yyyyMMdd"),
                self.full_period_1d_end.date().toString("yyyyMMdd")
            )
        if self.full_period_1m_check.isChecked():
            config['1m'] = (
                self.full_period_1m_start.date().toString("yyyyMMdd"),
                self.full_period_1m_end.date().toString("yyyyMMdd")
            )
        if self.full_period_5m_check.isChecked():
            config['5m'] = (
                self.full_period_5m_start.date().toString("yyyyMMdd"),
                self.full_period_5m_end.date().toString("yyyyMMdd")
            )
        if self.full_period_tick_check.isChecked():
            config['tick'] = (
                self.full_period_tick_start.date().toString("yyyyMMdd"),
                self.full_period_tick_end.date().toString("yyyyMMdd")
            )
        return config

    def get_custom_periods_config(self) -> Dict[str, tuple]:
        """获取自定义补充的周期配置"""
        config = {}
        if self.custom_period_1d_check.isChecked():
            config['1d'] = (
                self.custom_period_1d_start.date().toString("yyyyMMdd"),
                self.custom_period_1d_end.date().toString("yyyyMMdd")
            )
        if self.custom_period_1m_check.isChecked():
            config['1m'] = (
                self.custom_period_1m_start.date().toString("yyyyMMdd"),
                self.custom_period_1m_end.date().toString("yyyyMMdd")
            )
        if self.custom_period_5m_check.isChecked():
            config['5m'] = (
                self.custom_period_5m_start.date().toString("yyyyMMdd"),
                self.custom_period_5m_end.date().toString("yyyyMMdd")
            )
        if self.custom_period_tick_check.isChecked():
            config['tick'] = (
                self.custom_period_tick_start.date().toString("yyyyMMdd"),
                self.custom_period_tick_end.date().toString("yyyyMMdd")
            )
        return config

    def _get_selected_dividend_types(
        self,
        none_check: QCheckBox,
        front_check: QCheckBox,
        back_check: QCheckBox,
        front_ratio_check: QCheckBox,
        back_ratio_check: QCheckBox
    ):
        selected = []
        if front_check.isChecked():
            selected.append('front')
        if back_check.isChecked():
            selected.append('back')
        if front_ratio_check.isChecked():
            selected.append('front_ratio')
        if back_ratio_check.isChecked():
            selected.append('back_ratio')
        return selected

    def start_full_increment(self):
        periods_config = self.get_full_periods_config()
        if not periods_config:
            QMessageBox.warning(self, "提示", "请至少选择一个数据周期")
            return

        # 禁用按钮
        self.full_start_btn.setEnabled(False)
        self.full_import_local_btn.setEnabled(False)
        self.full_stop_btn.setEnabled(True)
        self.full_progress_bar.setValue(0)
        self.full_phase_label.setText("阶段: 扫描中")
        self.full_status_label.setText("正在启动...")
        self.full_countdown_label.setText("")
        self.full_tasks_label.setText("任务: 0")

        # 重置计时器
        self._scan_start_time = None

        force_overwrite = self.full_force_overwrite_check.isChecked()
        if force_overwrite:
            self.clear_full_progress()

        dividend_types = self._get_selected_dividend_types(
            self.full_dividend_none_check,
            self.full_dividend_front_check,
            self.full_dividend_back_check,
            self.full_dividend_front_ratio_check,
            self.full_dividend_back_ratio_check
        )

        num_dl_workers = self.full_dl_workers_spin.value()
        self.full_increment_thread = FullIncrementThread(
            self.manager, periods_config, self.completed_tasks, force_overwrite, dividend_types,
            num_dl_workers=num_dl_workers
        )
        self.full_increment_thread.scan_progress.connect(self.on_full_scan_progress)
        self.full_increment_thread.scan_log.connect(self.full_log)
        self.full_increment_thread.scan_finished.connect(self.on_full_scan_finished)
        self.full_increment_thread.download_progress.connect(self.on_full_download_progress)
        self.full_increment_thread.download_log.connect(self.full_log)
        self.full_increment_thread.task_completed.connect(self.on_full_task_completed)
        self.full_increment_thread.finished.connect(self.on_full_finished)
        self.full_increment_thread.error.connect(self.on_full_error)
        self.full_increment_thread.start()

    def start_full_import_local(self):
        periods_config = self.get_full_periods_config()
        if not periods_config:
            QMessageBox.warning(self, "提示", "请至少选择一个数据周期")
            return
        self.full_log(f"选中周期: {', '.join(periods_config.keys())}")
        for period, (start, end) in periods_config.items():
            self.full_log(f"周期范围: {period} {start}~{end}")
        dividend_types = self._get_selected_dividend_types(
            self.full_dividend_none_check,
            self.full_dividend_front_check,
            self.full_dividend_back_check,
            self.full_dividend_front_ratio_check,
            self.full_dividend_back_ratio_check
        )
        self.full_start_btn.setEnabled(False)
        self.full_import_local_btn.setEnabled(False)
        self.full_stop_btn.setEnabled(True)
        self.full_progress_bar.setValue(0)
        self.full_phase_label.setText("阶段: 本地导入")
        self.full_status_label.setText("正在启动...")
        self.full_countdown_label.setText("")
        self.full_tasks_label.setText("任务: 0")
        self.full_completed_label.setText("已完成: 0")

        num_workers = self.full_local_workers_spin.value()
        self.full_import_local_thread = LocalMiniQMTImportThread(
            self.manager, periods_config, dividend_types, num_workers=num_workers
        )
        self.full_import_local_thread.progress.connect(self.on_full_local_progress)
        self.full_import_local_thread.log.connect(self.full_log)
        self.full_import_local_thread.finished.connect(self.on_full_local_finished)
        self.full_import_local_thread.error.connect(self.on_full_error)
        self.full_import_local_thread.start()

    def stop_full_increment(self):
        if self.full_increment_thread and self.full_increment_thread.isRunning():
            self.full_increment_thread.stop()
            self.full_log("正在停止...")
            self.save_full_progress()

            # 等待线程结束（最多等待5秒）
            self.full_increment_thread.wait(5000)

            # 恢复按钮状态
            self.full_start_btn.setEnabled(True)
            self.full_import_local_btn.setEnabled(True)
            self.full_stop_btn.setEnabled(False)
            self.full_phase_label.setText("阶段: 已停止")
            self.full_status_label.setText("已停止")
            self.full_countdown_label.setText("")
            self.full_log("已停止")
            return

        if self.full_import_local_thread and self.full_import_local_thread.isRunning():
            self.full_import_local_thread.stop()
            self.full_log("正在停止...")
            self.full_import_local_thread.wait(5000)
            self.full_start_btn.setEnabled(True)
            self.full_import_local_btn.setEnabled(True)
            self.full_stop_btn.setEnabled(False)
            self.full_phase_label.setText("阶段: 已停止")
            self.full_status_label.setText("已停止")
            self.full_countdown_label.setText("")
            self.full_log("已停止")

    def full_log(self, message: str):
        """添加全量增量补充日志"""
        self.full_log_text.append(f"[{datetime.now().strftime('%H:%M:%S')}] {message}")
        self.full_log_text.verticalScrollBar().setValue(
            self.full_log_text.verticalScrollBar().maximum()
        )

    def on_full_scan_progress(self, current: int, total: int, message: str, found_tasks: int):
        """扫描进度更新"""
        percent = int(current * 100 / total) if total > 0 else 0
        self.full_progress_bar.setValue(percent)
        self.full_status_label.setText(message)
        self.full_tasks_label.setText(f"任务: {found_tasks}")

        # 第一次调用时设置开始时间
        if not hasattr(self, '_scan_start_time') or self._scan_start_time is None:
            self._scan_start_time = datetime.now()

        # 计算扫描预计剩余时间
        if current > 0:
            elapsed = (datetime.now() - self._scan_start_time).total_seconds()
            if elapsed > 0:
                avg_time = elapsed / current
                eta_seconds = int(avg_time * (total - current))
                self._update_countdown(eta_seconds, "扫描")

    def on_full_scan_finished(self, total_tasks: int, total_missing: int, report: dict):
        """扫描完成"""
        self.full_tasks_label.setText(f"任务: {total_tasks}")
        self.full_phase_label.setText("阶段: 下载中")
        self.full_progress_bar.setValue(0)
        self._download_start_time = datetime.now()

        # 保存报告供后续使用
        self._last_scan_report = report

        # 弹出可视化报告对话框
        if report and total_tasks > 0:
            dialog = ScanReportDialog(report, self)
            dialog.exec_()

    def on_full_download_progress(self, current: int, total: int, message: str, eta_seconds: int):
        """下载进度更新"""
        percent = int(current * 100 / total) if total > 0 else 0
        self.full_progress_bar.setValue(percent)
        self.full_status_label.setText(message)
        self._update_countdown(eta_seconds, "下载")

    def _update_countdown(self, eta_seconds: int, phase: str):
        """更新倒计时显示"""
        if eta_seconds <= 0:
            self.full_countdown_label.setText("")
            return

        hours = eta_seconds // 3600
        minutes = (eta_seconds % 3600) // 60
        seconds = eta_seconds % 60

        if hours > 0:
            countdown_text = f"{phase}剩余: {hours}时{minutes}分{seconds}秒"
        elif minutes > 0:
            countdown_text = f"{phase}剩余: {minutes}分{seconds}秒"
        else:
            countdown_text = f"{phase}剩余: {seconds}秒"

        self.full_countdown_label.setText(countdown_text)

    def on_full_task_completed(self, task: dict):
        """单个任务完成"""
        task_key = f"{task['stock']}_{task['period']}_{task['start']}_{task['end']}"
        self.completed_tasks.add(task_key)
        self.full_completed_label.setText(f"已完成: {len(self.completed_tasks)}")
        self.save_full_progress()

    def on_full_finished(self, results: dict):
        self.full_start_btn.setEnabled(True)
        self.full_import_local_btn.setEnabled(True)
        self.full_stop_btn.setEnabled(False)
        self.full_phase_label.setText("阶段: 完成")
        self.full_countdown_label.setText("")

        self.full_log("=" * 50)
        self.full_log(f"全量增量补充完成!")
        self.full_log(f"成功: {results['success']}")
        self.full_log(f"失败: {results['failed']}")
        self.full_log(f"跳过: {results['skipped']}")
        self.full_log(f"总记录数: {results['total_records']}")
        self.full_log("=" * 50)

        self.full_status_label.setText("完成")

        # 清除进度文件
        self.clear_full_progress()

        if results['success'] > 0 or results['skipped'] > 0:
            QMessageBox.information(
                self, "完成",
                f"数据补充完成！\n成功: {results['success']}\n"
                f"总记录数: {results['total_records']}"
            )
        elif results['success'] == 0 and results['failed'] == 0:
            QMessageBox.information(self, "完成", "所有数据已完整，无需补充！")

    def on_full_error(self, error: str):
        self.full_start_btn.setEnabled(True)
        self.full_import_local_btn.setEnabled(True)
        self.full_stop_btn.setEnabled(False)
        self.full_log(f"错误: {error}")
        self.full_countdown_label.setText("")
        QMessageBox.warning(self, "错误", error)

    def on_full_local_progress(self, current: int, total: int, message: str, eta_seconds: int):
        percent = int(current * 100 / total) if total > 0 else 0
        self.full_progress_bar.setValue(percent)
        self.full_status_label.setText(message)
        self._update_countdown(eta_seconds, "本地导入")

    def on_full_local_finished(self, results: dict):
        self.full_start_btn.setEnabled(True)
        self.full_import_local_btn.setEnabled(True)
        self.full_stop_btn.setEnabled(False)
        self.full_countdown_label.setText("")
        if results.get('cancelled'):
            self.full_phase_label.setText("阶段: 已停止")
            self.full_status_label.setText("已停止")
            self.full_log("本地导入已停止")
            return
        self.full_phase_label.setText("阶段: 完成")
        self.full_status_label.setText("完成")
        self.full_log("=" * 50)
        self.full_log("本地导入完成!")
        self.full_log(f"成功: {results.get('success', 0)}")
        self.full_log(f"失败: {results.get('failed', 0)}")
        self.full_log(f"总记录数: {results.get('total_records', 0)}")
        self.full_log("=" * 50)
        if results.get('success', 0) > 0:
            QMessageBox.information(
                self, "完成",
                f"本地导入完成！\n成功: {results.get('success', 0)}\n"
                f"总记录数: {results.get('total_records', 0)}"
            )
        elif results.get('failed', 0) == 0:
            QMessageBox.information(self, "完成", "本地数据为空，无需导入！")

    def get_progress_file_path(self) -> str:
        """获取进度文件路径"""
        return os.path.join(self.manager.data_root, self.PROGRESS_FILE)

    def save_full_progress(self):
        """保存进度"""
        import json
        progress_data = {
            'version': 1,
            'last_update': datetime.now().isoformat(),
            'periods_config': self.get_full_periods_config(),
            'completed_tasks': list(self.completed_tasks)
        }
        try:
            with open(self.get_progress_file_path(), 'w', encoding='utf-8') as f:
                json.dump(progress_data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            self.full_log(f"保存进度失败: {e}")

    def load_full_progress(self) -> bool:
        """加载进度"""
        import json
        progress_file = self.get_progress_file_path()
        if not os.path.exists(progress_file):
            return False

        try:
            with open(progress_file, 'r', encoding='utf-8') as f:
                data = json.load(f)

            self.completed_tasks = set(data.get('completed_tasks', []))
            return len(self.completed_tasks) > 0
        except Exception as e:
            self.full_log(f"加载进度失败: {e}")
            return False

    def clear_full_progress(self):
        """清除进度文件"""
        try:
            progress_file = self.get_progress_file_path()
            if os.path.exists(progress_file):
                os.remove(progress_file)
            self.completed_tasks.clear()
        except Exception:
            pass

    def check_xtquant_connection(self):
        """检查xtquant连接状态"""
        try:
            # 尝试导入khQTTools模块
            if khQTTools is None:
                self.update_xtquant_indicator("red", "khQTTools模块未导入", "模块未导入")
                return
            
            # 检查xtquant连接
            if hasattr(khQTTools, '_check_xtquant_connection'):
                is_connected = khQTTools._check_xtquant_connection()
                if is_connected:
                    self.update_xtquant_indicator("green", "xtquant已成功连接，可以正常使用", "已连接")
                else:
                    self.update_xtquant_indicator("red", "xtquant未连接，请检查MiniQMT是否启动并登录", "未连接")
            else:
                # 如果没有检查函数，尝试导入xtdata来判断
                try:
                    from xtquant import xtdata
                    # 尝试获取股票列表来测试连接
                    try:
                        test_list = xtdata.get_stock_list_in_sector('沪深A股')
                        if test_list and len(test_list) > 0:
                            self.update_xtquant_indicator("green", "xtquant已成功连接，可以正常使用", "已连接")
                        else:
                            self.update_xtquant_indicator("red", "xtquant未连接，请检查MiniQMT是否启动并登录", "未连接")
                    except:
                        self.update_xtquant_indicator("red", "xtquant未连接，请检查MiniQMT是否启动并登录", "未连接")
                except ImportError:
                    self.update_xtquant_indicator("red", "xtquant模块未安装", "模块未安装")
        except Exception as e:
            logging.error(f"检查xtquant连接状态时出错: {str(e)}")
            self.update_xtquant_indicator("red", f"状态检查失败: {str(e)}", "检查失败")
    
    def update_xtquant_indicator(self, color, tooltip, status_text=""):
        """更新xtquant连接状态指示器"""
        try:
            # 创建20x20的圆形指示灯
            pixmap = QPixmap(20, 20)
            pixmap.fill(Qt.transparent)
            
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.Antialiasing)
            
            # 设置颜色和样式
            if color == "green":
                # 绿色：已连接
                painter.setBrush(QColor("#4CAF50"))
                painter.setPen(QColor("#2E7D32"))  # 深绿色边框
            else:
                # 红色：未连接
                painter.setBrush(QColor("#F44336"))
                painter.setPen(QColor("#C62828"))  # 深红色边框
            
            # 绘制圆形，留1像素边框
            painter.drawEllipse(1, 1, 18, 18)
            painter.end()
            
            self.xtquant_indicator.setPixmap(pixmap)
            self.xtquant_indicator.setToolTip(tooltip)
            
            # 更新状态文字
            if hasattr(self, 'xtquant_status_text'):
                if not status_text:
                    status_text = "已连接" if color == "green" else "未连接"
                
                text_color = "#4CAF50" if color == "green" else "#F44336"
                self.xtquant_status_text.setText(status_text)
                self._set_scaled_stylesheet(self.xtquant_status_text, f"""
                    color: {text_color};
                    font-size: 13px;
                    font-weight: bold;
                    padding: 0px;
                    margin: 0px;
                """)
            
        except Exception as e:
            logging.error(f"更新xtquant指示器时出错: {str(e)}")
    
    def check_resume(self):
        """检查是否有可恢复的进度"""
        if self.load_full_progress():
            # 全量增量补充现在是第一个选项卡（索引0）
            self.tab_widget.setCurrentIndex(0)

            reply = QMessageBox.question(
                self, "恢复进度",
                f"发现上次未完成的全量增量补充任务 ({len(self.completed_tasks)} 个已完成)。\n"
                "是否继续上次的进度？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes
            )
            if reply == QMessageBox.Yes:
                self.full_completed_label.setText(f"已完成: {len(self.completed_tasks)}")
                self.full_log(f"已恢复进度: {len(self.completed_tasks)} 个任务已完成")
            else:
                self.completed_tasks.clear()
                self.clear_full_progress()

    def closeEvent(self, event):
        """关闭事件"""
        # 停止xtquant状态检查定时器
        if hasattr(self, 'xtquant_status_timer') and self.xtquant_status_timer:
            self.xtquant_status_timer.stop()
        
        # 检查是否有正在运行的任务
        running = False
        if self.import_thread and self.import_thread.isRunning():
            running = True
        if self.full_increment_thread and self.full_increment_thread.isRunning():
            running = True
        if self.full_import_local_thread and self.full_import_local_thread.isRunning():
            running = True
        if self.custom_increment_thread and self.custom_increment_thread.isRunning():
            running = True

        if running:
            reply = QMessageBox.question(
                self, "确认关闭",
                "任务正在进行中，确定要关闭吗？\n进度将被保存，下次可以继续。",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            if reply == QMessageBox.Yes:
                if self.import_thread and self.import_thread.isRunning():
                    self.import_thread.stop()
                if self.full_increment_thread and self.full_increment_thread.isRunning():
                    self.full_increment_thread.stop()
                    self.save_full_progress()
                if self.full_import_local_thread and self.full_import_local_thread.isRunning():
                    self.full_import_local_thread.stop()
                if self.custom_increment_thread and self.custom_increment_thread.isRunning():
                    self.custom_increment_thread.stop()
                # 关闭 DuckDB 连接
                if hasattr(self, 'manager') and self.manager:
                    try:
                        self.manager.close_all()
                        logging.info("ImportDialog: DuckDB 连接已关闭")
                    except Exception as e:
                        logging.warning(f"ImportDialog: 关闭 DuckDB 连接时出错: {e}")
                event.accept()
            else:
                event.ignore()
        else:
            # 关闭 DuckDB 连接
            if hasattr(self, 'manager') and self.manager:
                try:
                    self.manager.close_all()
                    logging.info("ImportDialog: DuckDB 连接已关闭")
                except Exception as e:
                    logging.warning(f"ImportDialog: 关闭 DuckDB 连接时出错: {e}")
            event.accept()


class BaoStockRequestTracker:
    def __init__(self, data_root: str, daily_limit: int = 100000, display_limit: int = 80000):
        self.data_root = data_root
        self.daily_limit = daily_limit
        self.display_limit = display_limit
        self.file_path = os.path.join(self.data_root, "baostock_request_usage.json")
        self._lock = Lock()
        self._date = QDate.currentDate().toString("yyyyMMdd")
        self._count = 0
        self._last_saved_count = 0
        self.limit_message = f"已达到BaoStock当日请求上限{self.daily_limit}次，已停止下载"
        self._load()

    def _load(self):
        if not os.path.exists(self.file_path):
            return
        try:
            with open(self.file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            date_value = str(data.get("date", ""))
            count_value = int(data.get("count", 0))
            if date_value == self._date:
                self._count = max(0, count_value)
                self._last_saved_count = self._count
        except Exception:
            pass

    def _save(self):
        try:
            data = {"date": self._date, "count": self._count}
            with open(self.file_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            self._last_saved_count = self._count
        except Exception:
            pass

    def _reset_if_new_day(self):
        current = QDate.currentDate().toString("yyyyMMdd")
        if current != self._date:
            self._date = current
            self._count = 0
            self._last_saved_count = 0
            self._save()

    def get_count(self) -> int:
        with self._lock:
            self._reset_if_new_day()
            return self._count

    def is_limit_reached(self) -> bool:
        with self._lock:
            self._reset_if_new_day()
            return self._count >= self.daily_limit

    def consume(self, n: int = 1) -> bool:
        with self._lock:
            self._reset_if_new_day()
            if self._count + n > self.daily_limit:
                return False
            self._count += n
            if self._count - self._last_saved_count >= 20 or self._count == self.daily_limit:
                self._save()
            return True


class BaoStockImportThread(QThread):
    progress = pyqtSignal(int, int, int)
    status = pyqtSignal(str)
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)
    conflict = pyqtSignal(str, str, int, int)
    request_count = pyqtSignal(int)

    def __init__(
        self,
        manager: DuckDBManager,
        stocks: List[str],
        periods_config: Dict[str, dict],
        request_tracker=None,
        num_workers: int = 2,
        timeout_per_task: float = 120.0
    ):
        super().__init__()
        self.manager = manager
        self.stocks = stocks
        self.periods_config = periods_config
        self._is_running = True
        self._mutex = QMutex()
        self._wait = QWaitCondition()
        self._pending_resolution = None
        self._pending_apply_all = False
        self._default_resolution = None
        self.request_tracker = request_tracker
        self.num_workers = max(1, int(num_workers))
        self.timeout_per_task = float(timeout_per_task)
        self._mp_importer = None

    def stop(self):
        self._is_running = False
        self._mutex.lock()
        self._wait.wakeAll()
        self._mutex.unlock()
        try:
            if self._mp_importer is not None and getattr(self._mp_importer, "is_running", False):
                self._mp_importer.force_stop()
        except Exception:
            pass

    def set_conflict_resolution(self, resolution: str, apply_all: bool):
        self._mutex.lock()
        self._pending_resolution = resolution
        self._pending_apply_all = apply_all
        self._wait.wakeAll()
        self._mutex.unlock()

    def _to_baostock_code(self, stock_code: str) -> str:
        code = stock_code.strip().upper()
        if '.' in code:
            num, market = code.split('.')
            if market in ('SH', 'SZ', 'BJ'):
                return f"{market.lower()}.{num}"
        return code.lower()

    # 说明：_fetch_kline/_prepare_base_df/_merge_adjusted 已迁移至子进程 worker 中执行，
    # 主线程仅负责冲突处理与写入 DuckDB。

    def _get_existing_times(self, stock_db, period: str, start_time: datetime, end_time: datetime) -> List[datetime]:
        table_name = stock_db.PERIOD_TABLE_MAP.get(period)
        if not table_name:
            return []
        try:
            tables = stock_db.conn.execute("""
                SELECT table_name FROM information_schema.tables
                WHERE table_name = ?
            """, [table_name]).fetchall()
            if not tables:
                return []
            rows = stock_db.conn.execute(
                f"SELECT time FROM {table_name} WHERE time >= ? AND time <= ?",
                [start_time, end_time]
            ).fetchall()
            return [row[0] for row in rows]
        except Exception:
            return []

    def _resolve_conflict(self, stock: str, period: str, existing_count: int, new_count: int) -> str:
        if self._default_resolution:
            return self._default_resolution
        self._mutex.lock()
        self._pending_resolution = None
        self._pending_apply_all = False
        self._mutex.unlock()
        self.conflict.emit(stock, period, existing_count, new_count)
        self._mutex.lock()
        while self._pending_resolution is None and self._is_running:
            self._wait.wait(self._mutex)
        resolution = self._pending_resolution or 'skip'
        apply_all = self._pending_apply_all
        self._mutex.unlock()
        if apply_all:
            self._default_resolution = resolution
        return resolution

    def run(self):
        results = {'success': 0, 'failed': 0, 'empty': 0, 'total_records': 0}
        limit_reached = False
        try:
            # ========== 新增：检查并下载 000300.SH 数据 ==========
            try:
                import baostock as bs
                import pandas as pd
                from datetime import datetime, timedelta

                self.status.emit("检查基准指数 000300.SH 数据...")

                # 检查是否已有 000300.SH 数据
                benchmark_code = '000300.SH'
                has_benchmark = False

                try:
                    # 查询数据库中是否有 000300.SH 的数据
                    stocks_db = self.manager.get_available_stocks()
                    has_benchmark = benchmark_code in stocks_db
                    self.status.emit(f"当前数据库中有 {len(stocks_db)} 只股票")
                except Exception as e:
                    self.status.emit(f"查询数据库失败: {e}")

                if not has_benchmark:
                    self.status.emit("未找到基准指数数据，正在使用 BaoStock 下载 000300.SH 近20年日线数据...")

                    end_date = datetime.now()
                    start_date = end_date - timedelta(days=365*20)

                    start_str = start_date.strftime("%Y-%m-%d")
                    end_str = end_date.strftime("%Y-%m-%d")

                    lg = bs.login()
                    if lg.error_code == '0':
                        rs = bs.query_history_k_data_plus(
                            "sh.000300",
                            "date,code,open,high,low,close,preclose,volume,amount,pctChg",
                            start_date=start_str,
                            end_date=end_str,
                            frequency="d"
                        )
                        
                        data_list = []
                        while (rs.error_code == '0') & rs.next():
                            data_list.append(rs.get_row_data())
                        
                        if data_list:
                            df = pd.DataFrame(data_list, columns=rs.fields)
                            
                            # 转换数据类型并重命名列以匹配 DuckDB 格式
                            df["time"] = pd.to_datetime(df["date"], format="%Y-%m-%d")
                            if "preclose" in df.columns:
                                df["preClose"] = df["preclose"]
                                
                            for col in ["open", "high", "low", "close", "preClose", "volume", "amount"]:
                                if col in df.columns:
                                    df[col] = pd.to_numeric(df[col], errors="coerce")
                                    
                            # 复制复权字段，因为指数没有复权，前后复权等于不复权
                            for suffix in ['front', 'back', 'front_ratio', 'back_ratio']:
                                df[f'open_{suffix}'] = df['open']
                                df[f'high_{suffix}'] = df['high']
                                df[f'low_{suffix}'] = df['low']
                                df[f'close_{suffix}'] = df['close']
                                    
                            keep_cols = ["time", "open", "high", "low", "close", "preClose", "volume", "amount"]
                            for suffix in ['front', 'back', 'front_ratio', 'back_ratio']:
                                keep_cols.extend([f'open_{suffix}', f'high_{suffix}', f'low_{suffix}', f'close_{suffix}'])
                                
                            df = df[[c for c in keep_cols if c in df.columns]]
                            df = df.dropna(subset=["time"]).sort_values("time")
                            
                            records = self.manager.save_kline_data(df, benchmark_code, '1d', 'none')
                            self.status.emit(f"已成功下载并保存 000300.SH 数据，共 {records} 条记录")
                        else:
                            self.status.emit("警告：000300.SH 数据下载失败，返回数据为空")
                            
                        bs.logout()
                    else:
                        self.status.emit(f"警告：BaoStock 登录失败，无法下载 000300.SH: {lg.error_msg}")
                else:
                    self.status.emit("基准指数 000300.SH 数据已存在")

            except Exception as e:
                self.status.emit(f"检查/下载 000300.SH 数据时出错: {e}")
                import traceback
                traceback.print_exc()
            # ========== 基准指数检查结束 ==========

            total_tasks = len(self.stocks) * len(self.periods_config)
            completed_tasks = 0

            # 构建任务列表
            tasks = []
            for period, config in self.periods_config.items():
                start_date = config["start"]
                end_date = config["end"]
                for stock_code in self.stocks:
                    tasks.append(
                        {
                            "stock_code": stock_code,
                            "bs_code": self._to_baostock_code(stock_code),
                            "period": period,
                            "start_date": start_date,
                            "end_date": end_date,
                        }
                    )

            if not tasks:
                self.finished.emit(results)
                return

            self.status.emit(f"使用 {self.num_workers} 个进程并行下载 BaoStock 数据...")

            try:
                from .baostock_import_worker import MultiProcessBaoStockImporter
            except ImportError:
                self.error.emit("未找到 baostock_import_worker 模块，请确保文件存在。你可以使用 miniQMT 接口进行数据导入，或者更新到最新版本。")
                self.finished.emit(results)
                return

            importer = MultiProcessBaoStockImporter(num_workers=self.num_workers, timeout_per_task=self.timeout_per_task)
            self._mp_importer = importer
            importer.start()

            next_submit = 0
            in_flight = 0
            id_to_task = {}

            def _consume_requests_for_task() -> bool:
                # 每个任务固定 3 次请求：不复权 + 前复权 + 后复权
                if not self.request_tracker:
                    return True
                if not self.request_tracker.consume(3):
                    return False
                try:
                    self.request_count.emit(self.request_tracker.get_count())
                except Exception:
                    pass
                return True

            # 预提交填满管道
            while next_submit < min(self.num_workers, len(tasks)) and self._is_running:
                if not _consume_requests_for_task():
                    limit_reached = True
                    self._is_running = False
                    self.error.emit(self.request_tracker.limit_message)
                    break
                t = tasks[next_submit]
                tid = importer.add_task(t["stock_code"], t["bs_code"], t["period"], t["start_date"], t["end_date"])
                id_to_task[tid] = t
                next_submit += 1
                in_flight += 1

            # 主循环：收结果 → 写库 → 提交下一个
            while completed_tasks < total_tasks and in_flight > 0 and self._is_running:
                result = importer.get_result(timeout=0.5)
                if not result:
                    continue

                tid = result.get("task_id")
                orig = id_to_task.pop(tid, None)
                stock_code = (orig or {}).get("stock_code") or result.get("stock_code") or result.get("stock_code", "")
                period = (orig or {}).get("period") or result.get("period", "")

                try:
                    if result.get("success"):
                        df_dict = result.get("df_dict")
                        if df_dict:
                            df = dict_to_dataframe(df_dict)
                        else:
                            df = pd.DataFrame()

                        if df is None or df.empty:
                            results["empty"] += 1
                            self.status.emit(f"○ {stock_code} {period} 无数据")
                        else:
                            # 冲突检测（如有旧数据，弹窗问覆盖/跳过）
                            stock_db = self.manager.get_stock_db(stock_code)
                            min_time = pd.Timestamp(df["time"].min()).to_pydatetime()
                            max_time = pd.Timestamp(df["time"].max()).to_pydatetime()
                            existing_times = self._get_existing_times(stock_db, period, min_time, max_time)

                            if existing_times:
                                resolution = self._resolve_conflict(stock_code, period, len(existing_times), len(df))
                                if resolution == "skip":
                                    existing_set = set(pd.to_datetime(existing_times))
                                    df = df[~df["time"].isin(existing_set)]

                            if df is None or df.empty:
                                results["empty"] += 1
                                self.status.emit(f"○ {stock_code} {period} 无新数据")
                            else:
                                records = self.manager.save_kline_data(df, stock_code, period, "none")
                                if records > 0:
                                    results["success"] += 1
                                    results["total_records"] += records
                                    self.status.emit(f"✓ {stock_code} {period} 导入 {records} 条数据")
                                else:
                                    results["empty"] += 1
                                    self.status.emit(f"○ {stock_code} {period} 无新数据")

                        try:
                            del df
                        except Exception:
                            pass
                    else:
                        results["failed"] += 1
                        err = result.get("error", "未知错误")
                        self.status.emit(f"✗ {stock_code} {period} 失败: {err}")
                except Exception as e:
                    results["failed"] += 1
                    self.status.emit(f"✗ {stock_code} {period} 失败: {e}")

                completed_tasks += 1
                in_flight -= 1
                self.progress.emit(int((completed_tasks / total_tasks) * 100) if total_tasks else 100, completed_tasks, total_tasks)

                # 提交下一个保持管道满
                if next_submit < len(tasks) and self._is_running:
                    if not _consume_requests_for_task():
                        limit_reached = True
                        self._is_running = False
                        self.error.emit(self.request_tracker.limit_message)
                        break
                    t = tasks[next_submit]
                    tid2 = importer.add_task(t["stock_code"], t["bs_code"], t["period"], t["start_date"], t["end_date"])
                    id_to_task[tid2] = t
                    next_submit += 1
                    in_flight += 1

                if completed_tasks % 20 == 0:
                    self.manager.cleanup_connections_aggressive()

            try:
                importer.stop()
            except Exception:
                pass

            self._mp_importer = None
            self.finished.emit(results)
        except Exception as e:
            self.error.emit(str(e))


class BaoStockIndicatorImportThread(QThread):
    progress = pyqtSignal(int, int, int)
    status = pyqtSignal(str)
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)
    request_count = pyqtSignal(int)

    def __init__(self, manager: DuckDBManager, stocks: List[str], start_date: str, end_date: str, indicators: List[str], request_tracker=None):
        super().__init__()
        self.manager = manager
        self.stocks = stocks
        self.start_date = start_date
        self.end_date = end_date
        self.indicators = indicators
        self._is_running = True
        self.request_tracker = request_tracker

    def stop(self):
        self._is_running = False

    def _to_baostock_code(self, stock_code: str) -> str:
        code = stock_code.strip().upper()
        if '.' in code:
            num, market = code.split('.')
            if market in ('SH', 'SZ', 'BJ'):
                return f"{market.lower()}.{num}"
        return code.lower()

    def _fetch_indicators(self, bs, stock: str) -> pd.DataFrame:
        if self.request_tracker:
            if not self.request_tracker.consume(1):
                raise RuntimeError(self.request_tracker.limit_message)
            self.request_count.emit(self.request_tracker.get_count())
        fields = ['date', 'code'] + self.indicators
        rs = bs.query_history_k_data_plus(
            stock,
            ','.join(fields),
            start_date=self.start_date,
            end_date=self.end_date,
            frequency="d",
            adjustflag="3"
        )

        if rs.error_code != '0':
            raise RuntimeError(rs.error_msg or rs.error_code)

        data_list = []
        while (rs.error_code == '0') & rs.next():
            data_list.append(rs.get_row_data())

        if not data_list:
            return pd.DataFrame()

        df = pd.DataFrame(data_list, columns=rs.fields)
        df['time'] = pd.to_datetime(df['date'], format="%Y-%m-%d", errors='coerce')
        df = df.dropna(subset=['time'])
        for col in self.indicators:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors='coerce')
        if 'isST' in df.columns:
            df['isST'] = pd.to_numeric(df['isST'], errors='coerce')
        keep_cols = ['time'] + [c for c in self.indicators if c in df.columns]
        return df[keep_cols]

    def _merge_with_existing(self, stock_code: str, indicator_df: pd.DataFrame) -> pd.DataFrame:
        base_df = self.manager.get_kline_data(
            stock_code,
            '1d',
            self.start_date,
            self.end_date
        )
        if base_df is None or base_df.empty:
            merged = indicator_df.copy()
        else:
            base_df = base_df.copy()
            if 'time' not in base_df.columns:
                return indicator_df.copy()
            base_df['time'] = pd.to_datetime(base_df['time'], errors='coerce')
            indicator_df['time'] = pd.to_datetime(indicator_df['time'], errors='coerce')
            base_df = base_df.dropna(subset=['time']).set_index('time')
            indicator_df = indicator_df.dropna(subset=['time']).set_index('time')
            indicator_cols = [c for c in self.indicators if c in indicator_df.columns]
            for col in indicator_cols:
                if col not in base_df.columns:
                    base_df[col] = pd.NA
            union_index = base_df.index.union(indicator_df.index)
            merged = base_df.reindex(union_index)
            if indicator_cols:
                indicator_aligned = indicator_df[indicator_cols].reindex(union_index)
                for col in indicator_cols:
                    merged[col] = indicator_aligned[col].combine_first(merged[col])
            merged = merged.reset_index()
        merged = merged.dropna(subset=['time'])
        merged = merged.sort_values('time')
        merged = merged.reset_index(drop=True)
        return merged

    def run(self):
        results = {'success': 0, 'failed': 0, 'empty': 0, 'total_records': 0}
        limit_reached = False
        try:
            try:
                import baostock as bs
            except ImportError:
                self.error.emit("无法导入baostock模块，请先安装BaoStock。安装命令：pip install baostock")
                return

            lg = bs.login()
            if lg.error_code != '0':
                self.error.emit(f"BaoStock登录失败: {lg.error_msg}")
                return

            total_tasks = len(self.stocks)
            completed_tasks = 0

            for stock_code in self.stocks:
                if not self._is_running:
                    break

                try:
                    bs_code = self._to_baostock_code(stock_code)
                    indicator_df = self._fetch_indicators(bs, bs_code)
                    if indicator_df is None or indicator_df.empty:
                        results['empty'] += 1
                        self.status.emit(f"○ {stock_code} 无指标数据")
                    else:
                        merged = self._merge_with_existing(stock_code, indicator_df)
                        if merged is None or merged.empty:
                            results['empty'] += 1
                            self.status.emit(f"○ {stock_code} 无新指标数据")
                        else:
                            records = self.manager.save_kline_data(merged, stock_code, '1d', 'none')
                            if records > 0:
                                results['success'] += 1
                                results['total_records'] += records
                                self.status.emit(f"✓ {stock_code} 指标写入 {records} 条数据")
                            else:
                                results['empty'] += 1
                                self.status.emit(f"○ {stock_code} 无新指标数据")
                    self.manager.cleanup_connections_aggressive()
                except Exception as e:
                    results['failed'] += 1
                    self.status.emit(f"✗ {stock_code} 失败: {e}")
                    if self.request_tracker and str(e) == self.request_tracker.limit_message:
                        limit_reached = True
                        self._is_running = False
                        self.error.emit(self.request_tracker.limit_message)
                        break

                completed_tasks += 1
                percent = int((completed_tasks / total_tasks) * 100) if total_tasks else 100
                self.progress.emit(percent, completed_tasks, total_tasks)
            bs.logout()
            self.finished.emit(results)
        except Exception as e:
            self.error.emit(str(e))


class BaoStockImportDialog(QDialog):
    def __init__(self, manager: DuckDBManager, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.import_thread = None
        self.indicator_thread = None
        self.font_scale = get_ui_font_scale()
        self._base_style_raw = None
        self._import_start_time = None
        self._indicator_start_time = None

        self.setWindowTitle("从BaoStock导入数据")
        self.setMinimumSize(800, 700)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setWindowFlags(self.windowFlags() | Qt.Window)
        self._set_dark_titlebar()

        self._base_style_raw = """
            QDialog, QWidget {
                background-color: #333333;
                color: #e8e8e8;
            }
            QLabel {
                color: #e8e8e8;
            }
            QLineEdit, QTextEdit {
                background-color: #3c3c3c;
                color: #e8e8e8;
                border: 1px solid #555555;
                border-radius: 3px;
                padding: 5px;
            }
            QPushButton {
                background-color: #0078d4;
                color: white;
                border: none;
                border-radius: 3px;
                padding: 8px 16px;
            }
            QPushButton:hover {
                background-color: #106ebe;
            }
            QPushButton:pressed {
                background-color: #005a9e;
            }
            QPushButton:disabled {
                background-color: #555555;
                color: #888888;
            }
            QComboBox {
                background-color: #3c3c3c;
                color: #e8e8e8;
                border: 1px solid #555555;
                border-radius: 3px;
                padding: 5px;
            }
            QComboBox QAbstractItemView {
                background-color: #3c3c3c;
                color: #e8e8e8;
                selection-background-color: #0078d4;
            }
            QCheckBox {
                color: #e8e8e8;
            }
            QCheckBox::indicator {
                width: 18px;
                height: 18px;
                border: 1px solid #555555;
                border-radius: 3px;
                background-color: #3c3c3c;
            }
            QCheckBox::indicator:checked {
                background-color: #0078d4;
                border-color: #0078d4;
            }
            QRadioButton {
                color: #e8e8e8;
            }
            QRadioButton::indicator {
                width: 18px;
                height: 18px;
                border: 1px solid #555555;
                border-radius: 9px;
                background-color: #3c3c3c;
            }
            QRadioButton::indicator:checked {
                background-color: #0078d4;
                border-color: #0078d4;
            }
            QGroupBox {
                border: 1px solid #555555;
                border-radius: 5px;
                margin-top: 10px;
                padding-top: 10px;
                color: #e8e8e8;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px;
            }
            QProgressBar {
                background-color: #3c3c3c;
                border: 1px solid #555555;
                border-radius: 3px;
                text-align: center;
                color: #e8e8e8;
            }
            QProgressBar::chunk {
                background-color: #0078d4;
            }
            QSpinBox, QDateEdit {
                background-color: #3c3c3c;
                color: #e8e8e8;
                border: 1px solid #555555;
                border-radius: 3px;
                padding: 5px;
            }
            QFrame {
                background-color: #333333;
                color: #e8e8e8;
            }
        """
        self.setStyleSheet(self._scale_stylesheet(self._base_style_raw, self.font_scale))
        data_root = getattr(self.manager, "data_root", None) or os.getcwd()
        self._request_tracker = BaoStockRequestTracker(data_root)
        self.init_ui()
        self.apply_ui_scale(self.font_scale)
        self._refresh_request_usage_label()

    def _set_dark_titlebar(self):
        try:
            import platform
            if platform.system() == "Windows":
                from ctypes import windll, c_int, byref, sizeof
                from ctypes.wintypes import DWORD
                DWMWA_USE_IMMERSIVE_DARK_MODE = 20
                DWMWA_CAPTION_COLOR = 35
                windll.dwmapi.DwmSetWindowAttribute(
                    int(self.winId()),
                    DWMWA_USE_IMMERSIVE_DARK_MODE,
                    byref(c_int(2)),
                    sizeof(c_int)
                )
                caption_color = DWORD(0x333333)
                windll.dwmapi.DwmSetWindowAttribute(
                    int(self.winId()),
                    DWMWA_CAPTION_COLOR,
                    byref(caption_color),
                    sizeof(caption_color)
                )
        except Exception:
            pass

    def _scale_stylesheet(self, style: str, scale: float) -> str:
        if not style:
            return style
        import re

        def repl(match):
            value = float(match.group(1))
            unit = match.group(2)
            scaled = max(6, int(round(value * float(scale))))
            return f"font-size: {scaled}{unit}"

        return re.sub(
            r"font-size\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*(px|pt)",
            repl,
            style,
            flags=re.IGNORECASE
        )

    def _set_scaled_stylesheet(self, widget: QWidget, style: str):
        widget.setProperty("ui_base_stylesheet", style)
        widget.setStyleSheet(self._scale_stylesheet(style, self.font_scale))

    def _set_scaled_font(self, widget: QWidget, base_pt: int):
        widget.setProperty("ui_base_font_pt", base_pt)
        font = widget.font()
        font.setPointSize(max(6, int(round(base_pt * self.font_scale))))
        widget.setFont(font)

    def apply_ui_scale(self, scale=None):
        if scale is None:
            scale = get_ui_font_scale()
        self.font_scale = scale
        if self._base_style_raw:
            self.setStyleSheet(self._scale_stylesheet(self._base_style_raw, self.font_scale))
        try:
            for child in self.findChildren(QWidget):
                base_ss = child.property("ui_base_stylesheet")
                if base_ss:
                    child.setStyleSheet(self._scale_stylesheet(base_ss, self.font_scale))
                base_pt = child.property("ui_base_font_pt")
                if base_pt:
                    font = child.font()
                    font.setPointSize(max(6, int(round(float(base_pt) * self.font_scale))))
                    child.setFont(font)
        except Exception:
            pass

    def init_ui(self):
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.kline_tab = QWidget()
        self.indicator_tab = QWidget()
        self.tabs.addTab(self.kline_tab, "行情数据")
        self.tabs.addTab(self.indicator_tab, "指标下载")
        layout.addWidget(self.tabs)
        self._build_kline_tab()
        self._build_indicator_tab()

    def _build_kline_tab(self):
        layout = QVBoxLayout(self.kline_tab)

        stock_group = QGroupBox("股票池选择")
        stock_layout = QVBoxLayout(stock_group)

        method_layout = QHBoxLayout()
        self.method_group = QButtonGroup(self)
        self.preset_radio = QRadioButton("预设板块")
        self.preset_radio.setChecked(True)
        self.method_group.addButton(self.preset_radio)
        method_layout.addWidget(self.preset_radio)

        self.file_radio = QRadioButton("从文件导入")
        self.method_group.addButton(self.file_radio)
        method_layout.addWidget(self.file_radio)

        self.manual_radio = QRadioButton("手动输入")
        self.method_group.addButton(self.manual_radio)
        method_layout.addWidget(self.manual_radio)

        method_layout.addStretch()
        stock_layout.addLayout(method_layout)

        self.preset_frame = QFrame()
        preset_layout = QGridLayout(self.preset_frame)
        preset_layout.setContentsMargins(0, 0, 0, 0)
        self.preset_checks = {}
        presets = [
            ('沪深A股', 'all_a'),
            ('上证A股', 'sh_a'),
            ('深证A股', 'sz_a'),
            ('沪深300', 'hs300'),
            ('上证50', 'sz50'),
            ('中证500', 'zz500'),
            ('创业板', 'cyb'),
            ('科创板', 'kcb'),
            ('沪深ETF', 'hs_etf'),
            ('沪深转债', 'hs_convertible_bonds'),
            ('T0型ETF', 't0_etf'),
            ('常用指数', 'common_index'),
        ]
        for i, (name, key) in enumerate(presets):
            cb = QCheckBox(name)
            self.preset_checks[key] = cb
            preset_layout.addWidget(cb, i // 4, i % 4)

        stock_layout.addWidget(self.preset_frame)

        self.file_frame = QFrame()
        file_layout = QHBoxLayout(self.file_frame)
        file_layout.setContentsMargins(0, 0, 0, 0)
        self.file_path_edit = QLineEdit()
        self.file_path_edit.setPlaceholderText("选择股票列表CSV文件...")
        file_layout.addWidget(self.file_path_edit)
        self.browse_file_btn = QPushButton("浏览...")
        self.browse_file_btn.clicked.connect(self.browse_stock_file)
        file_layout.addWidget(self.browse_file_btn)
        self.file_frame.setVisible(False)
        stock_layout.addWidget(self.file_frame)

        self.manual_frame = QFrame()
        manual_layout = QVBoxLayout(self.manual_frame)
        manual_layout.setContentsMargins(0, 0, 0, 0)
        manual_layout.addWidget(QLabel("输入股票代码（每行一个，支持纯数字或带市场后缀）:"))
        self.manual_edit = QTextEdit()
        self.manual_edit.setMaximumHeight(100)
        self.manual_edit.setPlaceholderText("000001.SZ 或 000001\n600000.SH 或 600000\n300750")
        manual_layout.addWidget(self.manual_edit)
        self.manual_frame.setVisible(False)
        stock_layout.addWidget(self.manual_frame)

        self.preset_radio.toggled.connect(self.on_method_changed)
        self.file_radio.toggled.connect(self.on_method_changed)
        self.manual_radio.toggled.connect(self.on_method_changed)

        layout.addWidget(stock_group)

        period_group = QGroupBox("数据周期设置")
        period_layout = QGridLayout(period_group)
        today = QDate.currentDate()

        self.period_1d_check = QCheckBox("日线 (1d)")
        self.period_1d_check.setChecked(True)
        period_layout.addWidget(self.period_1d_check, 0, 0)
        period_layout.addWidget(QLabel("开始:"), 0, 1)
        self.period_1d_start = QDateEdit()
        self.period_1d_start.setCalendarPopup(True)
        self.period_1d_start.setDate(today.addYears(-10))
        period_layout.addWidget(self.period_1d_start, 0, 2)
        period_layout.addWidget(QLabel("结束:"), 0, 3)
        self.period_1d_end = QDateEdit()
        self.period_1d_end.setCalendarPopup(True)
        self.period_1d_end.setDate(today)
        period_layout.addWidget(self.period_1d_end, 0, 4)

        self.period_5m_check = QCheckBox("5分钟 (5m)")
        self.period_5m_check.setChecked(True)
        period_layout.addWidget(self.period_5m_check, 1, 0)
        period_layout.addWidget(QLabel("开始:"), 1, 1)
        self.period_5m_start = QDateEdit()
        self.period_5m_start.setCalendarPopup(True)
        self.period_5m_start.setDate(today.addYears(-1))
        period_layout.addWidget(self.period_5m_start, 1, 2)
        period_layout.addWidget(QLabel("结束:"), 1, 3)
        self.period_5m_end = QDateEdit()
        self.period_5m_end.setCalendarPopup(True)
        self.period_5m_end.setDate(today)
        period_layout.addWidget(self.period_5m_end, 1, 4)

        layout.addWidget(period_group)

        progress_group = QGroupBox("进度信息")
        progress_layout = QVBoxLayout(progress_group)
        self.progress_bar = QProgressBar()
        progress_layout.addWidget(self.progress_bar)
        usage_layout = QHBoxLayout()
        self.request_usage_label = QLabel("BaoStock每日请求上限10万次，建议控制在8万次以内；当前：0/80000")
        usage_layout.addWidget(self.request_usage_label)
        usage_layout.addStretch()
        progress_layout.addLayout(usage_layout)

        status_layout = QHBoxLayout()
        self.import_status_label = QLabel("就绪")
        status_layout.addWidget(self.import_status_label)
        self.import_eta_label = QLabel("预计剩余：--")
        status_layout.addWidget(self.import_eta_label)
        status_layout.addStretch()
        progress_layout.addLayout(status_layout)

        layout.addWidget(progress_group)

        log_group = QGroupBox("执行日志")
        log_layout = QVBoxLayout(log_group)
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        log_layout.addWidget(self.log_text)
        layout.addWidget(log_group)

        btn_layout = QHBoxLayout()
        self.start_btn = QPushButton("开始导入")
        self.start_btn.clicked.connect(self.start_import)
        btn_layout.addWidget(self.start_btn)

        self.stop_btn = QPushButton("停止")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_import)
        btn_layout.addWidget(self.stop_btn)

        btn_layout.addWidget(QLabel("下载进程数:"))
        self.baostock_workers_spin = QSpinBox()
        self.baostock_workers_spin.setRange(1, 8)
        self.baostock_workers_spin.setValue(2)
        self.baostock_workers_spin.setToolTip("BaoStock 并行下载进程数。建议 2~4；过多可能导致网络/请求上限消耗更快。")
        self.baostock_workers_spin.setFixedWidth(60)
        btn_layout.addWidget(self.baostock_workers_spin)

        btn_layout.addStretch()
        self.close_btn = QPushButton("关闭")
        self.close_btn.clicked.connect(self.close)
        btn_layout.addWidget(self.close_btn)

        layout.addLayout(btn_layout)

    def _build_indicator_tab(self):
        layout = QVBoxLayout(self.indicator_tab)

        stock_group = QGroupBox("股票池选择")
        stock_layout = QVBoxLayout(stock_group)

        method_layout = QHBoxLayout()
        self.indicator_method_group = QButtonGroup(self)
        self.indicator_preset_radio = QRadioButton("预设板块")
        self.indicator_preset_radio.setChecked(True)
        self.indicator_method_group.addButton(self.indicator_preset_radio)
        method_layout.addWidget(self.indicator_preset_radio)

        self.indicator_file_radio = QRadioButton("从文件导入")
        self.indicator_method_group.addButton(self.indicator_file_radio)
        method_layout.addWidget(self.indicator_file_radio)

        self.indicator_manual_radio = QRadioButton("手动输入")
        self.indicator_method_group.addButton(self.indicator_manual_radio)
        method_layout.addWidget(self.indicator_manual_radio)

        method_layout.addStretch()
        stock_layout.addLayout(method_layout)

        self.indicator_preset_frame = QFrame()
        preset_layout = QGridLayout(self.indicator_preset_frame)
        preset_layout.setContentsMargins(0, 0, 0, 0)
        self.indicator_preset_checks = {}
        presets = [
            ('沪深A股', 'all_a'),
            ('上证A股', 'sh_a'),
            ('深证A股', 'sz_a'),
            ('沪深300', 'hs300'),
            ('上证50', 'sz50'),
            ('中证500', 'zz500'),
            ('创业板', 'cyb'),
            ('科创板', 'kcb'),
            ('沪深ETF', 'hs_etf'),
            ('沪深转债', 'hs_convertible_bonds'),
            ('T0型ETF', 't0_etf'),
            ('常用指数', 'common_index'),
        ]
        for i, (name, key) in enumerate(presets):
            cb = QCheckBox(name)
            self.indicator_preset_checks[key] = cb
            preset_layout.addWidget(cb, i // 4, i % 4)

        stock_layout.addWidget(self.indicator_preset_frame)

        self.indicator_file_frame = QFrame()
        file_layout = QHBoxLayout(self.indicator_file_frame)
        file_layout.setContentsMargins(0, 0, 0, 0)
        self.indicator_file_path_edit = QLineEdit()
        self.indicator_file_path_edit.setPlaceholderText("选择股票列表CSV文件...")
        file_layout.addWidget(self.indicator_file_path_edit)
        self.indicator_browse_file_btn = QPushButton("浏览...")
        self.indicator_browse_file_btn.clicked.connect(self.browse_indicator_stock_file)
        file_layout.addWidget(self.indicator_browse_file_btn)
        self.indicator_file_frame.setVisible(False)
        stock_layout.addWidget(self.indicator_file_frame)

        self.indicator_manual_frame = QFrame()
        manual_layout = QVBoxLayout(self.indicator_manual_frame)
        manual_layout.setContentsMargins(0, 0, 0, 0)
        manual_layout.addWidget(QLabel("输入股票代码（每行一个，支持纯数字或带市场后缀）:"))
        self.indicator_manual_edit = QTextEdit()
        self.indicator_manual_edit.setMaximumHeight(100)
        self.indicator_manual_edit.setPlaceholderText("000001.SZ 或 000001\n600000.SH 或 600000\n300750")
        manual_layout.addWidget(self.indicator_manual_edit)
        self.indicator_manual_frame.setVisible(False)
        stock_layout.addWidget(self.indicator_manual_frame)

        self.indicator_preset_radio.toggled.connect(self.on_indicator_method_changed)
        self.indicator_file_radio.toggled.connect(self.on_indicator_method_changed)
        self.indicator_manual_radio.toggled.connect(self.on_indicator_method_changed)

        layout.addWidget(stock_group)

        indicator_group = QGroupBox("指标选择")
        indicator_layout = QGridLayout(indicator_group)
        self.indicator_checks = {}
        indicators = [
            ('turn', '换手率'),
            ('pctChg', '涨跌幅'),
            ('peTTM', '滚动市盈率'),
            ('psTTM', '滚动市销率'),
            ('pcfNcfTTM', '滚动市现率'),
            ('pbMRQ', '市净率'),
            ('isST', '是否ST'),
        ]
        for i, (field, label) in enumerate(indicators):
            cb = QCheckBox(f"{label} ({field})")
            cb.setChecked(True)
            self.indicator_checks[field] = cb
            indicator_layout.addWidget(cb, i // 2, i % 2)
        layout.addWidget(indicator_group)

        date_group = QGroupBox("日期范围")
        date_layout = QHBoxLayout(date_group)
        today = QDate.currentDate()
        date_layout.addWidget(QLabel("开始:"))
        self.indicator_start = QDateEdit()
        self.indicator_start.setCalendarPopup(True)
        self.indicator_start.setDate(today.addYears(-10))
        date_layout.addWidget(self.indicator_start)
        date_layout.addWidget(QLabel("结束:"))
        self.indicator_end = QDateEdit()
        self.indicator_end.setCalendarPopup(True)
        self.indicator_end.setDate(today)
        date_layout.addWidget(self.indicator_end)
        layout.addWidget(date_group)

        progress_group = QGroupBox("进度信息")
        progress_layout = QVBoxLayout(progress_group)
        self.indicator_progress_bar = QProgressBar()
        progress_layout.addWidget(self.indicator_progress_bar)
        usage_layout2 = QHBoxLayout()
        self.indicator_request_usage_label = QLabel("BaoStock每日请求上限10万次，建议控制在8万次以内；当前：0/80000（指标请求也计入）")
        usage_layout2.addWidget(self.indicator_request_usage_label)
        usage_layout2.addStretch()
        progress_layout.addLayout(usage_layout2)

        status_layout = QHBoxLayout()
        self.indicator_status_label = QLabel("就绪")
        status_layout.addWidget(self.indicator_status_label)
        self.indicator_eta_label = QLabel("预计剩余：--")
        status_layout.addWidget(self.indicator_eta_label)
        status_layout.addStretch()
        progress_layout.addLayout(status_layout)

        layout.addWidget(progress_group)

        log_group = QGroupBox("执行日志")
        log_layout = QVBoxLayout(log_group)
        self.indicator_log_text = QTextEdit()
        self.indicator_log_text.setReadOnly(True)
        log_layout.addWidget(self.indicator_log_text)
        layout.addWidget(log_group)

        btn_layout = QHBoxLayout()
        self.indicator_start_btn = QPushButton("开始下载")
        self.indicator_start_btn.clicked.connect(self.start_indicator_import)
        btn_layout.addWidget(self.indicator_start_btn)

        self.indicator_stop_btn = QPushButton("停止")
        self.indicator_stop_btn.setEnabled(False)
        self.indicator_stop_btn.clicked.connect(self.stop_indicator_import)
        btn_layout.addWidget(self.indicator_stop_btn)

        btn_layout.addStretch()
        self.indicator_close_btn = QPushButton("关闭")
        self.indicator_close_btn.clicked.connect(self.close)
        btn_layout.addWidget(self.indicator_close_btn)

        layout.addLayout(btn_layout)

    def on_method_changed(self):
        self.preset_frame.setVisible(self.preset_radio.isChecked())
        self.file_frame.setVisible(self.file_radio.isChecked())
        self.manual_frame.setVisible(self.manual_radio.isChecked())

    def on_indicator_method_changed(self):
        self.indicator_preset_frame.setVisible(self.indicator_preset_radio.isChecked())
        self.indicator_file_frame.setVisible(self.indicator_file_radio.isChecked())
        self.indicator_manual_frame.setVisible(self.indicator_manual_radio.isChecked())

    def browse_stock_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择股票列表文件",
            "", "CSV文件 (*.csv);;所有文件 (*.*)"
        )
        if file_path:
            self.file_path_edit.setText(file_path)

    def browse_indicator_stock_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择股票列表文件",
            "", "CSV文件 (*.csv);;所有文件 (*.*)"
        )
        if file_path:
            self.indicator_file_path_edit.setText(file_path)

    def _normalize_stock_code_with_market(self, code: str) -> str:
        code = code.strip().upper()
        if '.' in code:
            parts = code.split('.')
            if len(parts) == 2 and parts[1] in ('SH', 'SZ', 'BJ'):
                return code
            if len(parts) == 2 and parts[0] in ('SH', 'SZ', 'BJ') and parts[1].isdigit():
                return f"{parts[1]}.{parts[0]}"
        if code.isdigit() and len(code) == 6:
            first_digit = code[0]
            if first_digit in ('6', '5', '9'):
                return f"{code}.SH"
            if first_digit in ('0', '2', '3'):
                return f"{code}.SZ"
            if first_digit in ('4', '8'):
                return f"{code}.BJ"
        return code

    def _read_stock_file(self, file_path: str) -> List[str]:
        stocks = []
        try:
            df = pd.read_csv(file_path, dtype=str, header=None, encoding='utf-8-sig')
            if len(df) > 0 and len(df.columns) > 0:
                first_cell = str(df.iloc[0, 0])
                if '.SH' in first_cell or '.SZ' in first_cell or '.BJ' in first_cell:
                    raw_stocks = df.iloc[:, 0].dropna().tolist()
                else:
                    df = pd.read_csv(file_path, dtype=str, encoding='utf-8-sig')
                    raw_stocks = []
                    for col in df.columns:
                        if '代码' in col or 'code' in col.lower():
                            raw_stocks.extend(df[col].dropna().tolist())
                            break
                    else:
                        if len(df.columns) > 0:
                            raw_stocks.extend(df.iloc[:, 0].dropna().tolist())
                for code in raw_stocks:
                    normalized_code = self._normalize_stock_code_with_market(code)
                    stocks.append(normalized_code)
        except Exception as e:
            self.log(f"读取文件失败: {e}")
        return stocks

    def get_stock_list(self) -> List[str]:
        stocks = []
        if self.preset_radio.isChecked():
            base_dirs = [
                os.path.dirname(os.path.dirname(__file__)),
                os.path.dirname(__file__),
            ]
            stock_list_dir = None
            for base in base_dirs:
                candidate = os.path.join(base, 'stock_lists')
                if os.path.exists(candidate):
                    stock_list_dir = candidate
                    break
                candidate = os.path.join(base, 'data')
                if os.path.exists(candidate):
                    stock_list_dir = candidate
                    break
            if not stock_list_dir:
                QMessageBox.warning(self, "错误", "找不到股票列表目录")
                return []
            preset_files = {
                'all_a': '沪深A股_股票列表.csv',
                'sh_a': '上证A股_股票列表.csv',
                'sz_a': '深证A股_股票列表.csv',
                'hs300': '沪深300成分股_股票列表.csv',
                'sz50': '上证50成分股_股票列表.csv',
                'zz500': '中证500成分股_股票列表.csv',
                'cyb': '创业板_股票列表.csv',
                'kcb': '科创板_股票列表.csv',
                'hs_etf': '沪深ETF_成分股列表.csv',
                'hs_convertible_bonds': '沪深转债_列表.csv',
                't0_etf': 'T0型ETF.csv',
                'common_index': '指数_股票列表.csv',
            }
            data_dir_files = ['hs_etf', 'hs_convertible_bonds', 't0_etf', 'common_index']
            for key, cb in self.preset_checks.items():
                if cb.isChecked() and key in preset_files:
                    file_path = None
                    if key in data_dir_files:
                        base_dirs = [
                            os.path.dirname(os.path.dirname(__file__)),
                            os.path.dirname(__file__),
                        ]
                        for base in base_dirs:
                            candidate = os.path.join(base, 'data', preset_files[key])
                            if os.path.exists(candidate):
                                file_path = candidate
                                break
                        if not file_path:
                            candidate = os.path.join(stock_list_dir, preset_files[key])
                            if os.path.exists(candidate):
                                file_path = candidate
                    else:
                        candidate = os.path.join(stock_list_dir, preset_files[key])
                        if os.path.exists(candidate):
                            file_path = candidate
                        if not file_path:
                            base_dirs = [
                                os.path.dirname(os.path.dirname(__file__)),
                                os.path.dirname(__file__),
                            ]
                            for base in base_dirs:
                                candidate = os.path.join(base, 'data', preset_files[key])
                                if os.path.exists(candidate):
                                    file_path = candidate
                                    break
                    if file_path and os.path.exists(file_path):
                        stocks.extend(self._read_stock_file(file_path))
        elif self.file_radio.isChecked():
            file_path = self.file_path_edit.text().strip()
            if file_path and os.path.exists(file_path):
                stocks = self._read_stock_file(file_path)
        elif self.manual_radio.isChecked():
            text = self.manual_edit.toPlainText().strip()
            for line in text.split('\n'):
                code = line.strip()
                if code:
                    normalized_code = self._normalize_stock_code_with_market(code)
                    stocks.append(normalized_code)
        return list(set(stocks))

    def get_indicator_stock_list(self) -> List[str]:
        stocks = []
        if self.indicator_preset_radio.isChecked():
            base_dirs = [
                os.path.dirname(os.path.dirname(__file__)),
                os.path.dirname(__file__),
            ]
            stock_list_dir = None
            for base in base_dirs:
                candidate = os.path.join(base, 'stock_lists')
                if os.path.exists(candidate):
                    stock_list_dir = candidate
                    break
                candidate = os.path.join(base, 'data')
                if os.path.exists(candidate):
                    stock_list_dir = candidate
                    break
            if not stock_list_dir:
                QMessageBox.warning(self, "错误", "找不到股票列表目录")
                return []
            preset_files = {
                'all_a': '沪深A股_股票列表.csv',
                'sh_a': '上证A股_股票列表.csv',
                'sz_a': '深证A股_股票列表.csv',
                'hs300': '沪深300成分股_股票列表.csv',
                'sz50': '上证50成分股_股票列表.csv',
                'zz500': '中证500成分股_股票列表.csv',
                'cyb': '创业板_股票列表.csv',
                'kcb': '科创板_股票列表.csv',
                'hs_etf': '沪深ETF_成分股列表.csv',
                'hs_convertible_bonds': '沪深转债_列表.csv',
                't0_etf': 'T0型ETF.csv',
                'common_index': '指数_股票列表.csv',
            }
            data_dir_files = ['hs_etf', 'hs_convertible_bonds', 't0_etf', 'common_index']
            for key, cb in self.indicator_preset_checks.items():
                if cb.isChecked() and key in preset_files:
                    file_path = None
                    if key in data_dir_files:
                        base_dirs = [
                            os.path.dirname(os.path.dirname(__file__)),
                            os.path.dirname(__file__),
                        ]
                        for base in base_dirs:
                            candidate = os.path.join(base, 'data', preset_files[key])
                            if os.path.exists(candidate):
                                file_path = candidate
                                break
                        if not file_path:
                            candidate = os.path.join(stock_list_dir, preset_files[key])
                            if os.path.exists(candidate):
                                file_path = candidate
                    else:
                        candidate = os.path.join(stock_list_dir, preset_files[key])
                        if os.path.exists(candidate):
                            file_path = candidate
                        if not file_path:
                            base_dirs = [
                                os.path.dirname(os.path.dirname(__file__)),
                                os.path.dirname(__file__),
                            ]
                            for base in base_dirs:
                                candidate = os.path.join(base, 'data', preset_files[key])
                                if os.path.exists(candidate):
                                    file_path = candidate
                                    break
                    if file_path and os.path.exists(file_path):
                        stocks.extend(self._read_stock_file(file_path))
        elif self.indicator_file_radio.isChecked():
            file_path = self.indicator_file_path_edit.text().strip()
            if file_path and os.path.exists(file_path):
                stocks = self._read_stock_file(file_path)
        elif self.indicator_manual_radio.isChecked():
            text = self.indicator_manual_edit.toPlainText().strip()
            for line in text.split('\n'):
                code = line.strip()
                if code:
                    normalized_code = self._normalize_stock_code_with_market(code)
                    stocks.append(normalized_code)
        return list(set(stocks))

    def get_periods_config(self) -> Dict[str, dict]:
        periods = {}
        if self.period_1d_check.isChecked():
            periods['1d'] = {
                'start': self.period_1d_start.date().toString("yyyy-MM-dd"),
                'end': self.period_1d_end.date().toString("yyyy-MM-dd")
            }
        if self.period_5m_check.isChecked():
            periods['5m'] = {
                'start': self.period_5m_start.date().toString("yyyy-MM-dd"),
                'end': self.period_5m_end.date().toString("yyyy-MM-dd")
            }
        return periods

    def log(self, message: str):
        self.log_text.append(f"[{datetime.now().strftime('%H:%M:%S')}] {message}")
        self.log_text.verticalScrollBar().setValue(
            self.log_text.verticalScrollBar().maximum()
        )

    def start_import(self):
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        try:
            self._import_start_time = datetime.now()
            self.import_eta_label.setText("预计剩余：--")
            if self._request_tracker.is_limit_reached():
                self.start_btn.setEnabled(True)
                self.stop_btn.setEnabled(False)
                QMessageBox.warning(self, "提示", self._request_tracker.limit_message)
                return
            try:
                import baostock as bs
            except ImportError:
                self.start_btn.setEnabled(True)
                self.stop_btn.setEnabled(False)
                QMessageBox.warning(
                    self,
                    "导入错误",
                    "无法导入baostock模块，请先安装BaoStock。\n\n安装命令：pip install baostock"
                )
                return
            stocks = self.get_stock_list()
            if not stocks:
                QMessageBox.warning(self, "提示", "请选择要导入的股票")
                self.start_btn.setEnabled(True)
                self.stop_btn.setEnabled(False)
                return
            periods_config = self.get_periods_config()
            if not periods_config:
                QMessageBox.warning(self, "提示", "请至少选择一个数据周期")
                self.start_btn.setEnabled(True)
                self.stop_btn.setEnabled(False)
                return

            self._refresh_request_usage_label()
            num_workers = 2
            try:
                if hasattr(self, "baostock_workers_spin") and self.baostock_workers_spin:
                    num_workers = int(self.baostock_workers_spin.value())
            except Exception:
                num_workers = 2

            self.import_thread = BaoStockImportThread(
                self.manager,
                stocks,
                periods_config,
                self._request_tracker,
                num_workers=num_workers,
                timeout_per_task=120.0
            )
            self.import_thread.progress.connect(self.on_progress)
            self.import_thread.status.connect(self.on_status)
            self.import_thread.finished.connect(self.on_finished)
            self.import_thread.error.connect(self.on_error)
            self.import_thread.conflict.connect(self.on_conflict)
            self.import_thread.request_count.connect(self.on_request_count_changed)
            self.import_thread.start()
            self.log(f"开始导入 {len(stocks)} 只股票")
        except Exception as e:
            self.on_error(str(e))

    def get_selected_indicators(self) -> List[str]:
        return [key for key, cb in self.indicator_checks.items() if cb.isChecked()]

    def start_indicator_import(self):
        self.indicator_start_btn.setEnabled(False)
        self.indicator_stop_btn.setEnabled(True)
        try:
            self._indicator_start_time = datetime.now()
            self.indicator_eta_label.setText("预计剩余：--")
            if self._request_tracker.is_limit_reached():
                self.indicator_start_btn.setEnabled(True)
                self.indicator_stop_btn.setEnabled(False)
                QMessageBox.warning(self, "提示", self._request_tracker.limit_message)
                return
            try:
                import baostock as bs
            except ImportError:
                self.indicator_start_btn.setEnabled(True)
                self.indicator_stop_btn.setEnabled(False)
                QMessageBox.warning(
                    self,
                    "导入错误",
                    "无法导入baostock模块，请先安装BaoStock。\n\n安装命令：pip install baostock"
                )
                return
            stocks = self.get_indicator_stock_list()
            if not stocks:
                QMessageBox.warning(self, "提示", "请选择要导入的股票")
                self.indicator_start_btn.setEnabled(True)
                self.indicator_stop_btn.setEnabled(False)
                return
            indicators = self.get_selected_indicators()
            if not indicators:
                QMessageBox.warning(self, "提示", "请至少选择一个指标")
                self.indicator_start_btn.setEnabled(True)
                self.indicator_stop_btn.setEnabled(False)
                return
            start_date = self.indicator_start.date().toString("yyyy-MM-dd")
            end_date = self.indicator_end.date().toString("yyyy-MM-dd")
            self._refresh_request_usage_label()
            self.indicator_thread = BaoStockIndicatorImportThread(
                self.manager, stocks, start_date, end_date, indicators, self._request_tracker
            )
            self.indicator_thread.progress.connect(self.on_indicator_progress)
            self.indicator_thread.status.connect(self.on_indicator_status)
            self.indicator_thread.finished.connect(self.on_indicator_finished)
            self.indicator_thread.error.connect(self.on_indicator_error)
            self.indicator_thread.request_count.connect(self.on_request_count_changed)
            self.indicator_thread.start()
            self.indicator_log(f"开始下载 {len(stocks)} 只股票指标")
        except Exception as e:
            self.on_indicator_error(str(e))

    def stop_indicator_import(self):
        if self.indicator_thread:
            self.indicator_thread.stop()
        self.indicator_start_btn.setEnabled(True)
        self.indicator_stop_btn.setEnabled(False)
        self.indicator_eta_label.setText("预计剩余：--")
        self.indicator_log("下载已停止")

    def _refresh_request_usage_label(self):
        count = self._request_tracker.get_count()
        total = self._request_tracker.display_limit
        self.request_usage_label.setText(f"BaoStock每日请求上限10万次，建议控制在8万次以内；当前：{count}/{total}")
        self.indicator_request_usage_label.setText(f"BaoStock每日请求上限10万次，建议控制在8万次以内；当前：{count}/{total}（指标请求也计入）")

    def on_request_count_changed(self, count: int):
        self._refresh_request_usage_label()

    def stop_import(self):
        if self.import_thread:
            self.import_thread.stop()
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.import_eta_label.setText("预计剩余：--")
        self.log("导入已停止")

    def on_progress(self, percent: int, completed: int, total: int):
        self.progress_bar.setValue(percent)
        self.import_status_label.setText(f"进度: {completed}/{total}")
        self.import_eta_label.setText(self._estimate_eta_text(self._import_start_time, completed, total))

    def on_status(self, message: str):
        self.import_status_label.setText(message)
        self.log(message)

    def on_indicator_progress(self, percent: int, completed: int, total: int):
        self.indicator_progress_bar.setValue(percent)
        self.indicator_status_label.setText(f"进度: {completed}/{total}")
        self.indicator_eta_label.setText(self._estimate_eta_text(self._indicator_start_time, completed, total))

    def on_indicator_status(self, message: str):
        self.indicator_status_label.setText(message)
        self.indicator_log(message)

    def on_conflict(self, stock: str, period: str, existing_count: int, new_count: int):
        msg = QMessageBox(self)
        msg.setWindowTitle("数据已存在")
        msg.setText(
            f"{stock} {period} 已存在 {existing_count} 条记录，准备导入 {new_count} 条。\n请选择处理方式:"
        )
        overwrite_btn = msg.addButton("覆盖", QMessageBox.AcceptRole)
        skip_btn = msg.addButton("跳过", QMessageBox.RejectRole)
        msg.setDefaultButton(skip_btn)
        checkbox = QCheckBox("后续都采用相同方式处理")
        msg.setCheckBox(checkbox)
        msg.exec_()
        chosen = msg.clickedButton()
        resolution = "overwrite" if chosen == overwrite_btn else "skip"
        apply_all = checkbox.isChecked()
        if self.import_thread:
            self.import_thread.set_conflict_resolution(resolution, apply_all)

    def on_finished(self, results: dict):
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress_bar.setValue(100)
        self.import_eta_label.setText("预计剩余：00:00:00")
        self.log("导入完成")
        QMessageBox.information(
            self, "导入完成",
            f"成功: {results['success']}\n"
            f"失败: {results['failed']}\n"
            f"无数据: {results['empty']}\n"
            f"总记录数: {results['total_records']}"
        )
        try:
            if hasattr(self.parent(), 'refresh_stock_list'):
                self.parent().refresh_stock_list()
        except Exception:
            pass

    def on_indicator_finished(self, results: dict):
        self.indicator_start_btn.setEnabled(True)
        self.indicator_stop_btn.setEnabled(False)
        self.indicator_progress_bar.setValue(100)
        self.indicator_eta_label.setText("预计剩余：00:00:00")
        self.indicator_log("下载完成")
        QMessageBox.information(
            self, "下载完成",
            f"成功: {results['success']}\n"
            f"失败: {results['failed']}\n"
            f"无数据: {results['empty']}\n"
            f"总记录数: {results['total_records']}"
        )
        try:
            if hasattr(self.parent(), 'refresh_stock_list'):
                self.parent().refresh_stock_list()
        except Exception:
            pass

    def on_error(self, error: str):
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.import_eta_label.setText("预计剩余：--")
        QMessageBox.warning(self, "导入错误", error)

    def on_indicator_error(self, error: str):
        self.indicator_start_btn.setEnabled(True)
        self.indicator_stop_btn.setEnabled(False)
        self.indicator_eta_label.setText("预计剩余：--")
        QMessageBox.warning(self, "导入错误", error)

    def _estimate_eta_text(self, start_time: Optional[datetime], completed: int, total: int) -> str:
        if not start_time or completed <= 0 or total <= 0:
            return "预计剩余：--"
        elapsed = (datetime.now() - start_time).total_seconds()
        if elapsed <= 0:
            return "预计剩余：--"
        remaining_tasks = max(0, total - completed)
        if remaining_tasks == 0:
            return "预计剩余：00:00:00"
        seconds = int(round(elapsed * remaining_tasks / max(1, completed)))
        seconds = max(0, seconds)
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        secs = seconds % 60
        return f"预计剩余：{hours:02d}:{minutes:02d}:{secs:02d}"

    def closeEvent(self, event):
        if (self.import_thread and self.import_thread.isRunning()) or (self.indicator_thread and self.indicator_thread.isRunning()):
            reply = QMessageBox.question(
                self, "确认关闭",
                "任务正在进行中，确定要关闭吗？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            if reply == QMessageBox.Yes:
                if self.import_thread and self.import_thread.isRunning():
                    self.import_thread.stop()
                if self.indicator_thread and self.indicator_thread.isRunning():
                    self.indicator_thread.stop()
                event.accept()
            else:
                event.ignore()
        else:
            event.accept()

    def indicator_log(self, message: str):
        self.indicator_log_text.append(f"[{datetime.now().strftime('%H:%M:%S')}] {message}")
        self.indicator_log_text.verticalScrollBar().setValue(
            self.indicator_log_text.verticalScrollBar().maximum()
        )


# ============================================================
# 扫描报告对话框
# ============================================================

class ScanReportDialog(QDialog):
    """扫描报告可视化对话框"""

    def __init__(self, report: dict, parent=None):
        super().__init__(parent)
        self.report = report
        self.setWindowTitle("扫描报告")
        self.setMinimumSize(900, 700)

        # 设置Windows暗色标题栏
        self._set_dark_titlebar()

        # 设置暗色主题样式（与主界面一致）
        self.setStyleSheet("""
            QDialog, QWidget {
                background-color: #333333;
                color: #e8e8e8;
            }
            QLabel {
                color: #e8e8e8;
            }
            QPushButton {
                background-color: #0078d4;
                color: white;
                border: none;
                border-radius: 3px;
                padding: 8px 16px;
            }
            QPushButton:hover {
                background-color: #106ebe;
            }
            QTableView {
                background-color: #3c3c3c;
                color: #e8e8e8;
                border: 1px solid #555555;
                gridline-color: #555555;
                alternate-background-color: #404040;
            }
            QTableView::item:selected {
                background-color: #0078d4;
            }
            QHeaderView::section {
                background-color: #404040;
                color: #e8e8e8;
                border: 1px solid #555555;
                padding: 5px;
            }
            QTabWidget::pane {
                border: 1px solid #555555;
                background-color: #333333;
            }
            QTabBar::tab {
                background-color: #3c3c3c;
                color: #e8e8e8;
                border: 1px solid #555555;
                padding: 8px 16px;
                margin-right: 2px;
            }
            QTabBar::tab:selected {
                background-color: #0078d4;
            }
            QTabBar::tab:hover {
                background-color: #404040;
            }
        """)

        self.init_ui()

    def _set_dark_titlebar(self):
        """设置Windows暗色标题栏"""
        try:
            import platform
            if platform.system() == "Windows":
                from ctypes import windll, c_int, byref, sizeof
                from ctypes.wintypes import DWORD
                DWMWA_USE_IMMERSIVE_DARK_MODE = 20
                DWMWA_CAPTION_COLOR = 35
                windll.dwmapi.DwmSetWindowAttribute(
                    int(self.winId()),
                    DWMWA_USE_IMMERSIVE_DARK_MODE,
                    byref(c_int(2)),
                    sizeof(c_int)
                )
                caption_color = DWORD(0x333333)
                windll.dwmapi.DwmSetWindowAttribute(
                    int(self.winId()),
                    DWMWA_CAPTION_COLOR,
                    byref(caption_color),
                    sizeof(caption_color)
                )
        except Exception as e:
            import logging
            logging.debug(f"设置暗色标题栏失败: {str(e)}")

    def init_ui(self):
        """初始化UI"""
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(15, 15, 15, 15)

        # 创建标签页
        tab_widget = QTabWidget()

        # 标签1: 总体概览
        tab_widget.addTab(self._create_summary_tab(), "总体概览")

        # 标签2: 按周期统计
        tab_widget.addTab(self._create_period_tab(), "按周期统计")

        # 标签3: 按市场统计
        tab_widget.addTab(self._create_market_tab(), "按市场统计")

        # 标签4: 缺失最多的股票
        tab_widget.addTab(self._create_top_stocks_tab(), "缺失最多股票")

        layout.addWidget(tab_widget)

        # 底部按钮
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        export_btn = QPushButton("导出报告")
        export_btn.clicked.connect(self.export_report)
        btn_layout.addWidget(export_btn)

        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        btn_layout.addWidget(close_btn)

        layout.addLayout(btn_layout)

    def _create_summary_tab(self) -> QWidget:
        """创建总体概览标签页"""
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(15)

        summary = self.report.get('summary', {})

        # 统计卡片区域
        cards_layout = QHBoxLayout()
        cards_layout.setSpacing(15)

        # 股票统计卡片
        stock_card = self._create_stat_card(
            "股票统计",
            [
                ("扫描总数", f"{summary.get('total_stocks', 0):,}"),
                ("有本地数据", f"{summary.get('stocks_with_local_data', 0):,}"),
                ("无本地数据", f"{summary.get('stocks_without_local_data', 0):,}"),
            ],
            "#3498db"
        )
        cards_layout.addWidget(stock_card)

        # 任务统计卡片
        task_card = self._create_stat_card(
            "任务统计",
            [
                ("下载任务数", f"{summary.get('total_tasks', 0):,}"),
                ("缺失总天数", f"{summary.get('total_missing_days', 0):,}"),
            ],
            "#e74c3c"
        )
        cards_layout.addWidget(task_card)

        # 数据完整度卡片
        total_stocks = summary.get('total_stocks', 0)
        with_data = summary.get('stocks_with_local_data', 0)
        completeness = (with_data / total_stocks * 100) if total_stocks > 0 else 0

        complete_card = self._create_stat_card(
            "数据完整度",
            [
                ("本地覆盖率", f"{completeness:.1f}%"),
                ("需补充股票", f"{total_stocks - with_data:,}"),
            ],
            "#27ae60"
        )
        cards_layout.addWidget(complete_card)

        layout.addLayout(cards_layout)

        # 饼图: 有数据 vs 无数据
        chart_layout = QHBoxLayout()

        # 左侧饼图
        fig1 = Figure(figsize=(4, 3), dpi=100)
        canvas1 = FigureCanvas(fig1)
        ax1 = fig1.add_subplot(111)

        with_data = summary.get('stocks_with_local_data', 0)
        without_data = summary.get('stocks_without_local_data', 0)

        if with_data > 0 or without_data > 0:
            sizes = [with_data, without_data]
            labels = [f'有本地数据\n({with_data})', f'无本地数据\n({without_data})']
            colors = ['#27ae60', '#e74c3c']
            ax1.pie(sizes, labels=labels, colors=colors, autopct='%1.1f%%', startangle=90)
            ax1.set_title('股票本地数据分布')
        else:
            ax1.text(0.5, 0.5, '无数据', ha='center', va='center')

        fig1.tight_layout()
        chart_layout.addWidget(canvas1)

        # 右侧饼图: 按市场分布
        fig2 = Figure(figsize=(4, 3), dpi=100)
        canvas2 = FigureCanvas(fig2)
        ax2 = fig2.add_subplot(111)

        by_market = self.report.get('by_market', {})
        if by_market:
            markets = list(by_market.keys())
            counts = [by_market[m]['stock_count'] for m in markets]
            colors = ['#3498db', '#e74c3c', '#f39c12', '#9b59b6', '#1abc9c'][:len(markets)]
            labels = [f'{m}\n({c})' for m, c in zip(markets, counts)]
            ax2.pie(counts, labels=labels, colors=colors, autopct='%1.1f%%', startangle=90)
            ax2.set_title('按市场分布（涉及缺失的股票）')
        else:
            ax2.text(0.5, 0.5, '无数据', ha='center', va='center')

        fig2.tight_layout()
        chart_layout.addWidget(canvas2)

        layout.addLayout(chart_layout)

        layout.addStretch()
        return widget

    def _create_stat_card(self, title: str, items: list, color: str) -> QFrame:
        """创建统计卡片"""
        card = QFrame()
        card.setFrameStyle(QFrame.StyledPanel | QFrame.Raised)
        card.setStyleSheet(f"""
            QFrame {{
                background-color: white;
                border: 2px solid {color};
                border-radius: 10px;
                padding: 10px;
            }}
        """)

        layout = QVBoxLayout(card)

        # 标题
        title_label = QLabel(title)
        title_label.setStyleSheet(f"""
            font-size: 14px;
            font-weight: bold;
            color: {color};
            padding-bottom: 5px;
            border-bottom: 1px solid {color};
        """)
        layout.addWidget(title_label)

        # 数据项
        for label, value in items:
            item_layout = QHBoxLayout()
            label_widget = QLabel(label)
            label_widget.setStyleSheet("color: #666; font-size: 12px;")
            value_widget = QLabel(str(value))
            value_widget.setStyleSheet("font-size: 16px; font-weight: bold; color: #333;")
            value_widget.setAlignment(Qt.AlignRight)
            item_layout.addWidget(label_widget)
            item_layout.addWidget(value_widget)
            layout.addLayout(item_layout)

        return card

    def _create_period_tab(self) -> QWidget:
        """创建按周期统计标签页"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        by_period = self.report.get('by_period', {})

        if not by_period:
            layout.addWidget(QLabel("暂无数据"))
            return widget

        # 表格
        table = QTableView()
        model = PeriodStatsModel(by_period)
        table.setModel(model)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.setAlternatingRowColors(True)
        table.setStyleSheet("""
            QTableView {
                gridline-color: #ddd;
                font-size: 12px;
            }
            QTableView::item {
                padding: 8px;
            }
            QHeaderView::section {
                background-color: #3498db;
                color: white;
                padding: 8px;
                font-weight: bold;
            }
        """)
        layout.addWidget(table)

        # 柱状图
        fig = Figure(figsize=(8, 3), dpi=100)
        canvas = FigureCanvas(fig)
        ax = fig.add_subplot(111)

        periods = list(by_period.keys())
        missing_days = [by_period[p]['missing_days'] for p in periods]
        task_counts = [by_period[p]['task_count'] for p in periods]

        x = range(len(periods))
        width = 0.35

        bars1 = ax.bar([i - width/2 for i in x], missing_days, width, label='缺失天数', color='#e74c3c')
        bars2 = ax.bar([i + width/2 for i in x], task_counts, width, label='任务数', color='#3498db')

        ax.set_ylabel('数量')
        ax.set_title('各周期缺失情况对比')
        ax.set_xticks(x)
        ax.set_xticklabels(periods)
        ax.legend()

        # 添加数值标签
        for bar in bars1:
            height = bar.get_height()
            ax.annotate(f'{int(height):,}',
                        xy=(bar.get_x() + bar.get_width() / 2, height),
                        xytext=(0, 3), textcoords="offset points",
                        ha='center', va='bottom', fontsize=8)

        fig.tight_layout()
        layout.addWidget(canvas)

        return widget

    def _create_market_tab(self) -> QWidget:
        """创建按市场统计标签页"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        by_market = self.report.get('by_market', {})

        if not by_market:
            layout.addWidget(QLabel("暂无数据"))
            return widget

        # 表格
        table = QTableView()
        model = MarketStatsModel(by_market)
        table.setModel(model)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.setAlternatingRowColors(True)
        table.setStyleSheet("""
            QTableView {
                gridline-color: #ddd;
                font-size: 12px;
            }
            QTableView::item {
                padding: 8px;
            }
            QHeaderView::section {
                background-color: #27ae60;
                color: white;
                padding: 8px;
                font-weight: bold;
            }
        """)
        layout.addWidget(table)

        # 柱状图
        fig = Figure(figsize=(8, 3), dpi=100)
        canvas = FigureCanvas(fig)
        ax = fig.add_subplot(111)

        markets = list(by_market.keys())
        stock_counts = [by_market[m]['stock_count'] for m in markets]
        missing_days = [by_market[m]['missing_days'] for m in markets]

        x = range(len(markets))
        width = 0.35

        bars1 = ax.bar([i - width/2 for i in x], stock_counts, width, label='涉及股票数', color='#27ae60')
        bars2 = ax.bar([i + width/2 for i in x], missing_days, width, label='缺失天数', color='#e74c3c')

        ax.set_ylabel('数量')
        ax.set_title('各市场缺失情况对比')
        ax.set_xticks(x)
        ax.set_xticklabels(markets)
        ax.legend()

        for bar in bars1:
            height = bar.get_height()
            ax.annotate(f'{int(height):,}',
                        xy=(bar.get_x() + bar.get_width() / 2, height),
                        xytext=(0, 3), textcoords="offset points",
                        ha='center', va='bottom', fontsize=8)

        fig.tight_layout()
        layout.addWidget(canvas)

        return widget

    def _create_top_stocks_tab(self) -> QWidget:
        """创建缺失最多股票标签页"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        by_stock = self.report.get('by_stock', {})

        if not by_stock:
            layout.addWidget(QLabel("所有股票数据完整，无缺失"))
            return widget

        # 提示
        hint_label = QLabel(f"共 {len(self.report.get('incomplete_stocks', []))} 只股票存在缺失，以下显示缺失最多的 {len(by_stock)} 只:")
        hint_label.setStyleSheet("color: #666; margin-bottom: 10px;")
        layout.addWidget(hint_label)

        # 表格
        table = QTableView()
        model = TopStocksModel(by_stock)
        table.setModel(model)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.setAlternatingRowColors(True)
        table.setStyleSheet("""
            QTableView {
                gridline-color: #ddd;
                font-size: 12px;
            }
            QTableView::item {
                padding: 8px;
            }
            QHeaderView::section {
                background-color: #e74c3c;
                color: white;
                padding: 8px;
                font-weight: bold;
            }
        """)
        layout.addWidget(table)

        # 水平柱状图
        fig = Figure(figsize=(8, 4), dpi=100)
        canvas = FigureCanvas(fig)
        ax = fig.add_subplot(111)

        stocks = list(by_stock.keys())[:10]  # 只显示前10
        missing = [by_stock[s]['total_missing'] for s in stocks]

        y_pos = range(len(stocks))
        bars = ax.barh(y_pos, missing, color='#e74c3c')
        ax.set_yticks(y_pos)
        ax.set_yticklabels(stocks)
        ax.invert_yaxis()  # 最大的在上面
        ax.set_xlabel('缺失天数')
        ax.set_title('缺失最多的股票 (Top 10)')

        for i, bar in enumerate(bars):
            width = bar.get_width()
            ax.annotate(f'{int(width):,}',
                        xy=(width, bar.get_y() + bar.get_height()/2),
                        xytext=(3, 0), textcoords="offset points",
                        ha='left', va='center', fontsize=9)

        fig.tight_layout()
        layout.addWidget(canvas)

        return widget

    def export_report(self):
        """导出报告到文件"""
        file_path, _ = QFileDialog.getSaveFileName(
            self, "导出报告", f"scan_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt",
            "文本文件 (*.txt);;所有文件 (*)"
        )

        if not file_path:
            return

        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write("=" * 60 + "\n")
                f.write("扫描报告\n")
                f.write(f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write("=" * 60 + "\n\n")

                # 总体统计
                summary = self.report.get('summary', {})
                f.write("【总体统计】\n")
                f.write(f"  扫描股票总数: {summary.get('total_stocks', 0):,}\n")
                f.write(f"  有本地数据: {summary.get('stocks_with_local_data', 0):,}\n")
                f.write(f"  无本地数据: {summary.get('stocks_without_local_data', 0):,}\n")
                f.write(f"  下载任务数: {summary.get('total_tasks', 0):,}\n")
                f.write(f"  缺失总天数: {summary.get('total_missing_days', 0):,}\n\n")

                # 按周期统计
                by_period = self.report.get('by_period', {})
                if by_period:
                    f.write("【按周期统计】\n")
                    for period, stats in by_period.items():
                        f.write(f"  [{period}]\n")
                        f.write(f"    涉及股票: {stats['stock_count']:,}\n")
                        f.write(f"    任务数: {stats['task_count']:,}\n")
                        f.write(f"    缺失天数: {stats['missing_days']:,}\n")
                        f.write(f"    日期范围: {stats['date_range']}\n")
                    f.write("\n")

                # 按市场统计
                by_market = self.report.get('by_market', {})
                if by_market:
                    f.write("【按市场统计】\n")
                    for market, stats in by_market.items():
                        f.write(f"  [{market}] 股票: {stats['stock_count']:,}, ")
                        f.write(f"任务: {stats['task_count']:,}, ")
                        f.write(f"缺失: {stats['missing_days']:,} 天\n")
                    f.write("\n")

                # 缺失最多的股票
                by_stock = self.report.get('by_stock', {})
                if by_stock:
                    f.write("【缺失最多的股票】\n")
                    for i, (stock, info) in enumerate(by_stock.items(), 1):
                        periods_str = ", ".join([f"{p}:{d['missing_days']}天" for p, d in info['periods'].items()])
                        f.write(f"  {i:2d}. {stock}: 共缺失 {info['total_missing']:,} 天 ({periods_str})\n")

            QMessageBox.information(self, "导出成功", f"报告已导出到:\n{file_path}")

        except Exception as e:
            QMessageBox.warning(self, "导出失败", f"导出报告失败: {e}")


class PeriodStatsModel(QAbstractTableModel):
    """按周期统计的表格模型"""

    def __init__(self, data: dict, parent=None):
        super().__init__(parent)
        self._data = data
        self._periods = list(data.keys())
        self._headers = ['周期', '涉及股票数', '任务数', '缺失天数', '日期范围']

    def rowCount(self, parent=QModelIndex()):
        return len(self._periods)

    def columnCount(self, parent=QModelIndex()):
        return len(self._headers)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None

        if role == Qt.DisplayRole:
            period = self._periods[index.row()]
            stats = self._data[period]
            col = index.column()

            if col == 0:
                return period
            elif col == 1:
                return f"{stats['stock_count']:,}"
            elif col == 2:
                return f"{stats['task_count']:,}"
            elif col == 3:
                return f"{stats['missing_days']:,}"
            elif col == 4:
                return stats['date_range']

        elif role == Qt.TextAlignmentRole:
            if index.column() in [1, 2, 3]:
                return Qt.AlignRight | Qt.AlignVCenter
            return Qt.AlignLeft | Qt.AlignVCenter

        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self._headers[section]
        return None


class MarketStatsModel(QAbstractTableModel):
    """按市场统计的表格模型"""

    def __init__(self, data: dict, parent=None):
        super().__init__(parent)
        self._data = data
        self._markets = list(data.keys())
        self._headers = ['市场', '涉及股票数', '任务数', '缺失天数']

    def rowCount(self, parent=QModelIndex()):
        return len(self._markets)

    def columnCount(self, parent=QModelIndex()):
        return len(self._headers)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None

        if role == Qt.DisplayRole:
            market = self._markets[index.row()]
            stats = self._data[market]
            col = index.column()

            if col == 0:
                return market
            elif col == 1:
                return f"{stats['stock_count']:,}"
            elif col == 2:
                return f"{stats['task_count']:,}"
            elif col == 3:
                return f"{stats['missing_days']:,}"

        elif role == Qt.TextAlignmentRole:
            if index.column() in [1, 2, 3]:
                return Qt.AlignRight | Qt.AlignVCenter
            return Qt.AlignLeft | Qt.AlignVCenter

        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self._headers[section]
        return None


class TopStocksModel(QAbstractTableModel):
    """缺失最多股票的表格模型"""

    def __init__(self, data: dict, parent=None):
        super().__init__(parent)
        self._data = data
        self._stocks = list(data.keys())
        self._headers = ['排名', '股票代码', '总缺失天数', '各周期缺失详情']

    def rowCount(self, parent=QModelIndex()):
        return len(self._stocks)

    def columnCount(self, parent=QModelIndex()):
        return len(self._headers)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None

        if role == Qt.DisplayRole:
            stock = self._stocks[index.row()]
            info = self._data[stock]
            col = index.column()

            if col == 0:
                return str(index.row() + 1)
            elif col == 1:
                return stock
            elif col == 2:
                return f"{info['total_missing']:,}"
            elif col == 3:
                return ", ".join([f"{p}:{d['missing_days']}天" for p, d in info['periods'].items()])

        elif role == Qt.TextAlignmentRole:
            if index.column() in [0, 2]:
                return Qt.AlignRight | Qt.AlignVCenter
            return Qt.AlignLeft | Qt.AlignVCenter

        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self._headers[section]
        return None


# ============================================================
# 数据完整性检查对话框
# ============================================================

class DataIntegrityDialog(QDialog):
    """数据完整性检查对话框"""
    
    def __init__(self, manager: DuckDBManager, stock_code: str, period: str,
                 start_date: str, end_date: str, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.stock_code = stock_code
        self.period = period
        self.start_date = start_date
        self.end_date = end_date
        self.rect_info = {}  # 存储方块信息，用于鼠标悬停

        self.setWindowTitle(f"数据完整性检查 - {stock_code} ({period})")
        self.setMinimumSize(800, 600)

        # 设置Windows暗色标题栏
        self._set_dark_titlebar()

        # 设置暗色主题样式（与主界面一致）
        self.setStyleSheet("""
            QDialog, QWidget {
                background-color: #333333;
                color: #e8e8e8;
            }
            QLabel {
                color: #e8e8e8;
            }
            QPushButton {
                background-color: #0078d4;
                color: white;
                border: none;
                border-radius: 3px;
                padding: 8px 16px;
            }
            QPushButton:hover {
                background-color: #106ebe;
            }
            QFrame {
                background-color: #3c3c3c;
                color: #e8e8e8;
                border: 1px solid #555555;
                border-radius: 5px;
            }
        """)

        self.init_ui()
        self.check_integrity()

    def _set_dark_titlebar(self):
        """设置Windows暗色标题栏"""
        try:
            import platform
            if platform.system() == "Windows":
                from ctypes import windll, c_int, byref, sizeof
                from ctypes.wintypes import DWORD
                DWMWA_USE_IMMERSIVE_DARK_MODE = 20
                DWMWA_CAPTION_COLOR = 35
                windll.dwmapi.DwmSetWindowAttribute(
                    int(self.winId()),
                    DWMWA_USE_IMMERSIVE_DARK_MODE,
                    byref(c_int(2)),
                    sizeof(c_int)
                )
                caption_color = DWORD(0x333333)
                windll.dwmapi.DwmSetWindowAttribute(
                    int(self.winId()),
                    DWMWA_CAPTION_COLOR,
                    byref(caption_color),
                    sizeof(caption_color)
                )
        except Exception as e:
            import logging
            logging.debug(f"设置暗色标题栏失败: {str(e)}")
    
    def init_ui(self):
        """初始化UI"""
        layout = QVBoxLayout(self)
        layout.setSpacing(15)
        layout.setContentsMargins(20, 20, 20, 20)

        # 标题区域 - 暗色主题
        title_frame = QFrame()
        title_frame.setStyleSheet("""
            QFrame {
                background-color: #3c3c3c;
                border-radius: 5px;
                padding: 10px;
            }
        """)
        title_layout = QVBoxLayout(title_frame)
        title_layout.setContentsMargins(10, 10, 10, 10)

        # 信息标签 - 使用更大的字体和更好的样式
        info_label = QLabel(f"📊 股票: <b>{self.stock_code}</b> | 周期: <b>{self.period}</b> | "
                          f"时间范围: <b>{self.start_date}</b> ~ <b>{self.end_date}</b>")
        info_label.setFont(QFont("Microsoft YaHei", 10))
        info_label.setStyleSheet("color: #e8e8e8;")
        title_layout.addWidget(info_label)
        layout.addWidget(title_frame)

        # 图例 - 使用暗色主题样式
        legend_frame = QFrame()
        legend_frame.setStyleSheet("""
            QFrame {
                background-color: #3c3c3c;
                border: 1px solid #555555;
                border-radius: 5px;
                padding: 8px;
            }
        """)
        legend_layout = QHBoxLayout(legend_frame)
        legend_layout.setContentsMargins(10, 5, 10, 5)
        legend_layout.addWidget(QLabel("<b>图例:</b>"))
        legend_layout.addSpacing(10)

        legend_items = [
            ("完整数据", "#4CAF50", "#2E7D32"),  # 绿色系
            ("部分数据", "#FF9800", "#F57C00"),  # 橙色系
            ("无数据", "#5a5a5a", "#404040")      # 暗灰色系
        ]

        for text, color, border_color in legend_items:
            # 颜色方块
            color_label = QLabel()
            color_label.setStyleSheet(f"""
                QLabel {{
                    background-color: {color};
                    border: 2px solid {border_color};
                    border-radius: 3px;
                    min-width: 24px;
                    max-width: 24px;
                    min-height: 24px;
                    max-height: 24px;
                }}
            """)
            legend_layout.addWidget(color_label)

            # 文字标签
            text_label = QLabel(text)
            text_label.setFont(QFont("Microsoft YaHei", 9))
            text_label.setStyleSheet("color: #e8e8e8;")
            legend_layout.addWidget(text_label)
            legend_layout.addSpacing(15)

        legend_layout.addStretch()
        layout.addWidget(legend_frame)

        # Matplotlib图表 - 暗色背景
        self.figure = Figure(figsize=(11, 7))
        self.figure.patch.set_facecolor('#333333')
        self.canvas = FigureCanvas(self.figure)
        self.canvas.setStyleSheet("background-color: #333333; border: 1px solid #404040; border-radius: 5px;")
        layout.addWidget(self.canvas)
        
        # 统计信息 - 使用暗色主题样式
        stats_frame = QFrame()
        stats_frame.setStyleSheet("""
            QFrame {
                background-color: #3c3c3c;
                border: 1px solid #555555;
                border-radius: 5px;
                padding: 10px;
            }
        """)
        stats_layout = QHBoxLayout(stats_frame)
        stats_layout.setContentsMargins(15, 8, 15, 8)
        self.stats_label = QLabel("正在检查...")
        self.stats_label.setFont(QFont("Microsoft YaHei", 10, QFont.Bold))
        self.stats_label.setStyleSheet("color: #e8e8e8;")
        stats_layout.addWidget(self.stats_label)
        stats_layout.addStretch()
        layout.addWidget(stats_frame)

        # 关闭按钮 - 使用暗色主题样式
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        close_btn = QPushButton("关闭")
        close_btn.setFont(QFont("Microsoft YaHei", 9))
        close_btn.setStyleSheet("""
            QPushButton {
                background-color: #0078d4;
                color: white;
                border: none;
                border-radius: 5px;
                padding: 8px 25px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #106ebe;
            }
            QPushButton:pressed {
                background-color: #005a9e;
            }
        """)
        close_btn.clicked.connect(self.close)
        btn_layout.addWidget(close_btn)
        layout.addLayout(btn_layout)
    
    def check_integrity(self):
        """检查数据完整性"""
        try:
            # 获取交易日列表
            if khQTTools is None:
                QMessageBox.warning(self, "错误", "无法导入khQTTools模块")
                return

            # 使用 _get_trade_days_list 方法（接收datetime对象）
            # 支持两种日期格式: YYYYMMDD 或 YYYY-MM-DD
            try:
                start_dt = datetime.strptime(self.start_date, '%Y%m%d')
            except ValueError:
                start_dt = datetime.strptime(self.start_date, '%Y-%m-%d')

            try:
                end_dt = datetime.strptime(self.end_date, '%Y%m%d')
            except ValueError:
                end_dt = datetime.strptime(self.end_date, '%Y-%m-%d')

            trade_days_dt = khQTTools._get_trade_days_list(start_dt, end_dt)

            # 转换为字符串列表
            trade_days = [dt.strftime('%Y-%m-%d') for dt in trade_days_dt]
            
            if not trade_days:
                QMessageBox.warning(self, "错误", "无法获取交易日列表")
                return
            
            # 获取实际数据
            df = self.manager.get_kline_data(
                self.stock_code, self.period,
                self.start_date, self.end_date
            )
            
            if df.empty:
                QMessageBox.warning(self, "提示", "该时间段内无数据")
                return
            
            # 转换时间列为日期
            if 'time' in df.columns:
                df['date'] = pd.to_datetime(df['time']).dt.date
            else:
                QMessageBox.warning(self, "错误", "数据中缺少time列")
                return
            
            # 根据周期判断每个交易日的数据完整性
            integrity_status = {}
            
            if self.period == '1d':
                # 日线数据：每个交易日应该有1条数据
                for trade_day_str in trade_days:
                    trade_day = datetime.strptime(trade_day_str, '%Y-%m-%d').date()
                    day_data = df[df['date'] == trade_day]
                    
                    if len(day_data) == 0:
                        integrity_status[trade_day_str] = 'none'  # 无数据
                    elif len(day_data) >= 1:
                        integrity_status[trade_day_str] = 'complete'  # 完整数据
                    else:
                        integrity_status[trade_day_str] = 'partial'  # 部分数据
            
            elif self.period in ['1m', '5m']:
                # 分钟数据：需要判断是否有足够的K线
                # 正常交易日应该有240条1分钟数据（4小时 * 60分钟）
                # 或者48条5分钟数据（4小时 * 12个5分钟）
                expected_count = 240 if self.period == '1m' else 48
                
                for trade_day_str in trade_days:
                    trade_day = datetime.strptime(trade_day_str, '%Y-%m-%d').date()
                    day_data = df[df['date'] == trade_day]
                    
                    if len(day_data) == 0:
                        integrity_status[trade_day_str] = 'none'
                    elif len(day_data) >= expected_count * 0.95:  # 95%以上认为完整
                        integrity_status[trade_day_str] = 'complete'
                    else:
                        integrity_status[trade_day_str] = 'partial'
            
            elif self.period == 'tick':
                # Tick数据：需要判断是否有足够的数据
                # 正常交易日应该有4700条以上的tick数据
                expected_count = 4700
                # 以95%作为完整标准
                complete_threshold = int(expected_count * 0.95)  # 4465条
                
                for trade_day_str in trade_days:
                    trade_day = datetime.strptime(trade_day_str, '%Y-%m-%d').date()
                    day_data = df[df['date'] == trade_day]
                    
                    if len(day_data) == 0:
                        integrity_status[trade_day_str] = 'none'
                    elif len(day_data) >= complete_threshold:  # 达到4700的95%（4465条）认为完整
                        integrity_status[trade_day_str] = 'complete'
                    else:
                        integrity_status[trade_day_str] = 'partial'
            
            else:
                # 其他周期：简单判断有数据即可
                for trade_day_str in trade_days:
                    trade_day = datetime.strptime(trade_day_str, '%Y-%m-%d').date()
                    day_data = df[df['date'] == trade_day]
                    
                    if len(day_data) == 0:
                        integrity_status[trade_day_str] = 'none'
                    elif len(day_data) > 0:
                        integrity_status[trade_day_str] = 'complete'
                    else:
                        integrity_status[trade_day_str] = 'partial'
            
            # 绘制方块矩阵图
            self.plot_integrity_matrix(trade_days, integrity_status)
            
            # 更新统计信息 - 使用更美观的格式
            complete_count = sum(1 for v in integrity_status.values() if v == 'complete')
            partial_count = sum(1 for v in integrity_status.values() if v == 'partial')
            none_count = sum(1 for v in integrity_status.values() if v == 'none')
            total_count = len(trade_days)
            
            # 计算百分比
            complete_pct = (complete_count / total_count * 100) if total_count > 0 else 0
            partial_pct = (partial_count / total_count * 100) if total_count > 0 else 0
            none_pct = (none_count / total_count * 100) if total_count > 0 else 0
            
            stats_text = (f"📈 统计: "
                         f"<span style='color: #4CAF50; font-weight: bold;'>完整 {complete_count} 天 ({complete_pct:.1f}%)</span> | "
                         f"<span style='color: #FF9800; font-weight: bold;'>部分 {partial_count} 天 ({partial_pct:.1f}%)</span> | "
                         f"<span style='color: #757575; font-weight: bold;'>缺失 {none_count} 天 ({none_pct:.1f}%)</span> | "
                         f"<span style='color: #2196F3; font-weight: bold;'>总计 {total_count} 个交易日</span>")
            self.stats_label.setText(stats_text)
            
        except Exception as e:
            QMessageBox.warning(self, "错误", f"检查数据完整性时出错: {str(e)}")
            import traceback
            traceback.print_exc()
    
    def plot_integrity_matrix(self, trade_days: List[str], integrity_status: Dict[str, str]):
        """绘制数据完整性方块矩阵图"""
        self.figure.clear()
        ax = self.figure.add_subplot(111)

        # 颜色映射 - 暗色主题
        color_map = {
            'complete': '#4CAF50',  # 柔和的绿色
            'partial': '#FF9800',   # 柔和的橙色
            'none': '#5a5a5a'       # 暗灰色（适合暗色主题）
        }
        
        # 计算矩阵大小（尽量接近正方形）
        total_days = len(trade_days)
        cols = int(np.ceil(np.sqrt(total_days)))
        rows = int(np.ceil(total_days / cols))
        
        # 存储每个方块的位置和对应的日期信息
        self.rect_info = {}  # {(row, col): {'date': date_str, 'status': status}}
        
        # 绘制彩色方块
        for row in range(rows):
            for col in range(cols):
                idx = row * cols + col
                if idx < len(trade_days):
                    trade_day = trade_days[idx]
                    status = integrity_status.get(trade_day, 'none')
                    color = color_map.get(status, '#FFFFFF')
                    
                    # 根据状态设置边框颜色
                    edge_color = {
                        'complete': '#2E7D32',  # 深绿色边框
                        'partial': '#F57C00',   # 深橙色边框
                        'none': '#BDBDBD'       # 灰色边框
                    }.get(status, '#CCCCCC')
                    
                    rect = Rectangle((col - 0.5, row - 0.5), 1, 1,
                                    facecolor=color,
                                    edgecolor=edge_color, 
                                    linewidth=1.2,
                                    alpha=0.9)
                    ax.add_patch(rect)
                    
                    # 存储方块信息
                    self.rect_info[(row, col)] = {
                        'date': trade_day,
                        'status': status
                    }
        
        ax.set_xlim(-0.5, cols - 0.5)
        ax.set_ylim(-0.5, rows - 0.5)
        ax.set_xticks([])
        ax.set_yticks([])

        # 设置标题样式 - 暗色主题
        ax.set_title(f"股票数据完整性 ({self.stock_code} - {self.period})",
                    fontsize=14, fontweight='bold', pad=15, color='#e8e8e8')

        # 设置背景色 - 暗色主题
        ax.set_facecolor('#333333')

        # 反转Y轴，使第一个交易日显示在左上角（从下往上排列）
        ax.invert_yaxis()

        # 添加鼠标悬停提示 - 暗色主题样式
        self.annot = ax.annotate("", xy=(0,0), xytext=(20,20), textcoords="offset points",
                                bbox=dict(boxstyle="round,pad=0.8",
                                         facecolor='#3c3c3c',
                                         edgecolor='#0078d4',
                                         linewidth=2,
                                         alpha=0.95),
                                arrowprops=dict(arrowstyle="->",
                                               connectionstyle="arc3,rad=0.3",
                                               color='#0078d4',
                                               lw=2))
        self.annot.set_visible(False)
        
        # 连接鼠标移动事件
        self.canvas.mpl_connect("motion_notify_event", self.on_hover)
        
        self.canvas.draw()
    
    def on_hover(self, event):
        """鼠标悬停事件处理"""
        if event.inaxes is None or event.inaxes != self.figure.axes[0]:
            self.annot.set_visible(False)
            self.canvas.draw_idle()
            return
        
        if event.xdata is None or event.ydata is None:
            return
        
        # 获取鼠标位置对应的行列
        # 由于使用了invert_yaxis()，Y轴已反转
        # 绘制时row从0到rows-1，Y坐标从rows-0.5到-0.5（反转后）
        # 所以需要从反转后的坐标计算row
        col = int(round(event.xdata + 0.5))
        # 计算row：由于Y轴反转，需要从顶部计算
        # 反转后Y坐标范围：顶部是rows-0.5，底部是-0.5
        # row = rows - 1 - int(round(event.ydata + 0.5))
        # 更简单的方法：直接使用反转后的坐标
        row = int(round(event.ydata + 0.5))
        
        # 检查是否有对应的方块
        if (row, col) in self.rect_info:
            info = self.rect_info[(row, col)]
            date_str = info['date']
            status = info['status']
            
            # 状态中文描述和颜色
            status_info = {
                'complete': ('完整数据', '#4CAF50'),
                'partial': ('部分数据', '#FF9800'),
                'none': ('无数据', '#757575')
            }.get(status, ('未知', '#757575'))
            
            status_text, status_color = status_info
            
            # 格式化日期显示（添加星期）
            try:
                date_obj = datetime.strptime(date_str, '%Y-%m-%d')
                weekday = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'][date_obj.weekday()]
                date_display = f"{date_str} ({weekday})"
            except:
                date_display = date_str
            
            # 显示提示信息 - 使用更美观的格式
            self.annot.xy = (event.xdata, event.ydata)
            
            # 使用纯文本格式（matplotlib不支持HTML）
            text = f"📅 日期: {date_display}\n📊 状态: {status_text}"
            self.annot.set_text(text)
            self.annot.set_fontsize(10)
            self.annot.set_fontfamily('Microsoft YaHei')
            self.annot.set_visible(True)
        else:
            self.annot.set_visible(False)

        self.canvas.draw_idle()


# ============================================================
# 全量增量数据补充线程（扫描+下载一体化）
# ============================================================

class FullIncrementThread(QThread):
    """
    全量增量数据补充线程
    合并了扫描和下载功能，一键完成
    """
    # 信号定义
    scan_progress = pyqtSignal(int, int, str, int)  # (当前, 总数, 消息, 已发现任务数)
    scan_log = pyqtSignal(str)  # 扫描日志（显示详细缺失信息）
    scan_finished = pyqtSignal(int, int, dict)  # (总任务数, 总缺失天数, 详细报告字典)
    download_progress = pyqtSignal(int, int, str, int)  # (当前, 总数, 消息, 预计剩余秒数)
    download_log = pyqtSignal(str)  # 下载日志
    task_completed = pyqtSignal(dict)  # 单个任务完成
    finished = pyqtSignal(dict)  # 最终结果统计
    error = pyqtSignal(str)

    # 预设板块文件列表
    PRESET_SECTORS = [
        ('沪深A股', '沪深A股_股票列表.csv'),
        ('上证A股', '上证A股_股票列表.csv'),
        ('深证A股', '深证A股_股票列表.csv'),
        ('沪深300', '沪深300成分股_股票列表.csv'),
        ('上证50', '上证50成分股_股票列表.csv'),
        ('中证500', '中证500成分股_股票列表.csv'),
        ('创业板', '创业板_股票列表.csv'),
        ('科创板', '科创板_股票列表.csv'),
        ('沪深ETF', '沪深ETF_成分股列表.csv'),
        ('沪深转债', '沪深转债_列表.csv'),
        ('T0型ETF', 'T0型ETF.csv'),
        ('指数', '指数_股票列表.csv'),
    ]

    # 进度文件名
    PROGRESS_FILE = 'full_increment_progress.json'

    def __init__(self, manager: DuckDBManager, periods_config: Dict[str, tuple],
                 completed_tasks: set = None, force_overwrite: bool = False,
                 dividend_types: Optional[List[str]] = None, num_dl_workers: int = 2, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.periods_config = periods_config  # {'1d': ('20150101', '20251221'), ...}
        self.completed_tasks = completed_tasks if completed_tasks is not None else set()
        self.force_overwrite = force_overwrite
        self.dividend_types = dividend_types
        self.num_dl_workers = num_dl_workers
        self._stop_flag = False
        self.tasks = []
        self.start_time = None
        self._scan_lock = None  # 扫描结果锁

    def stop(self):
        self._stop_flag = True

    def collect_all_stocks(self) -> List[str]:
        """收集所有预设板块的股票"""
        all_stocks = set()

        base_dirs = [
            os.path.dirname(os.path.dirname(__file__)),  # code/
            os.path.dirname(__file__),  # duckdb_storage/
        ]

        for sector_name, filename in self.PRESET_SECTORS:
            file_path = None

            for base in base_dirs:
                for subdir in ['data', 'stock_lists']:
                    candidate = os.path.join(base, subdir, filename)
                    if os.path.exists(candidate):
                        file_path = candidate
                        break
                if file_path:
                    break

            if file_path:
                # v3.1.6: 内存优化 - 使用 try-finally 确保 DataFrame 释放
                df = None
                try:
                    # 首先尝试不使用header读取（假设文件没有表头）
                    df = pd.read_csv(file_path, dtype=str, header=None, encoding='utf-8-sig')

                    # 检查第一行第一列是否像股票代码（包含.SH或.SZ）
                    if len(df) > 0 and len(df.columns) > 0:
                        first_cell = str(df.iloc[0, 0])
                        if '.SH' in first_cell or '.SZ' in first_cell or '.BJ' in first_cell:
                            # 第一行是数据，使用无表头模式
                            stocks = df.iloc[:, 0].dropna().tolist()
                            all_stocks.update(stocks)
                        else:
                            # v3.1.6: 避免重复读取文件 - 直接使用已读取的数据
                            # 将第一行作为表头处理
                            df.columns = df.iloc[0]
                            df = df.iloc[1:]  # 移除第一行（现在是表头）

                            # 寻找代码列
                            found_col = None
                            for col in df.columns:
                                col_str = str(col) if col is not None else ''
                                if '代码' in col_str or 'code' in col_str.lower():
                                    found_col = col
                                    break

                            if found_col is not None:
                                all_stocks.update(df[found_col].dropna().tolist())
                            elif len(df.columns) > 0:
                                # 没有找到代码列，使用第一列
                                all_stocks.update(df.iloc[:, 0].dropna().tolist())
                except Exception as e:
                    self.scan_log.emit(f"读取 {filename} 失败: {e}")
                finally:
                    # v3.1.6: 显式释放 DataFrame
                    if df is not None:
                        del df
            else:
                self.scan_log.emit(f"未找到文件: {filename}")

        return list(all_stocks)

    def _generate_trade_days_cache(self) -> Dict[str, set]:
        """预先生成所有需要的交易日缓存"""
        import sys
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from khQTTools import is_trade_day
        from datetime import datetime, timedelta

        cache = {}
        sorted_cache = {}  # 同时缓存排序后的列表
        for period, (target_start, target_end) in self.periods_config.items():
            cache_key = f"{target_start}_{target_end}"
            if cache_key not in cache:
                start_dt = datetime.strptime(target_start, '%Y%m%d')
                end_dt = datetime.strptime(target_end, '%Y%m%d')

                all_trade_days = set()
                current = start_dt
                while current <= end_dt:
                    date_str = current.strftime('%Y%m%d')
                    if is_trade_day(date_str):
                        all_trade_days.add(date_str)
                    current += timedelta(days=1)

                cache[cache_key] = all_trade_days
                sorted_cache[cache_key] = sorted(all_trade_days)  # 预排序

        self._sorted_trade_days_cache = sorted_cache  # 保存排序缓存
        return cache

    def _scan_single_stock(self, stock: str, trade_days_cache: Dict[str, set]) -> List[dict]:
        """扫描单只股票的缺失数据"""
        if self._stop_flag:
            return []

        tasks = []
        try:
            # 批量获取所有周期的已有日期
            existing_dates = self.manager.get_existing_dates_batch(stock, list(self.periods_config.keys()))

            for period, (target_start, target_end) in self.periods_config.items():
                cache_key = f"{target_start}_{target_end}"
                all_trade_days = trade_days_cache.get(cache_key, set())
                existing = existing_dates.get(period, set())

                # 计算缺失日期
                missing = all_trade_days - existing
                if missing:
                    missing_dates = sorted(missing)

                    # 使用简化的分组逻辑（传入已排序的existing）
                    sorted_existing = sorted(existing) if existing else []
                    groups = self._group_missing_dates_fast2(missing_dates, sorted_existing)

                    for group_start, group_end, group_count in groups:
                        tasks.append({
                            'stock': stock,
                            'period': period,
                            'start': group_start,
                            'end': group_end,
                            'missing_days': group_count
                        })
        except Exception:
            pass  # 忽略单个股票的错误

        return tasks

    def _group_missing_dates_fast2(self, missing_dates: List[str], sorted_existing: List[str]) -> List[tuple]:
        """
        快速版缺失日期分组（性能优化版 - 接收已排序的列表）

        Args:
            missing_dates: 已排序的缺失日期列表
            sorted_existing: 已排序的已有数据日期列表

        Returns:
            [(start, end, count), ...] 分组结果
        """
        if not missing_dates:
            return []

        if not sorted_existing:
            # 没有已存在数据，所有缺失日期合并为一个任务
            return [(missing_dates[0], missing_dates[-1], len(missing_dates))]

        import bisect

        groups = []
        group_start = missing_dates[0]
        group_count = 1

        for i in range(1, len(missing_dates)):
            prev_date = missing_dates[i - 1]
            curr_date = missing_dates[i]

            # 使用二分查找检查是否有已存在数据在 prev_date 和 curr_date 之间
            idx = bisect.bisect_right(sorted_existing, prev_date)
            has_existing_between = (idx < len(sorted_existing) and sorted_existing[idx] < curr_date)

            if has_existing_between:
                # 需要分开，保存当前组
                groups.append((group_start, prev_date, group_count))
                # 开始新组
                group_start = curr_date
                group_count = 1
            else:
                group_count += 1

        # 保存最后一组
        groups.append((group_start, missing_dates[-1], group_count))

        return groups

    def _group_missing_dates(self, missing_dates: List[str], existing_dates: set, all_trade_days: set) -> List[tuple]:
        """
        将缺失日期按连续性分组

        规则：如果两个缺失日期之间有"已存在数据的交易日"，则分开成两个任务
              如果中间只有非交易日，则合并成一个任务

        Args:
            missing_dates: 已排序的缺失日期列表
            existing_dates: 已有数据的日期集合
            all_trade_days: 所有交易日集合

        Returns:
            [(start, end, count), ...] 分组结果
        """
        if not missing_dates:
            return []

        # 将所有交易日排序，用于快速判断两个日期之间是否有已存在数据
        sorted_trade_days = sorted(all_trade_days)

        groups = []
        group_start = missing_dates[0]
        group_dates = [missing_dates[0]]

        for i in range(1, len(missing_dates)):
            prev_date = missing_dates[i - 1]
            curr_date = missing_dates[i]

            # 检查 prev_date 和 curr_date 之间是否有已存在数据的交易日
            has_existing_between = False
            for trade_day in sorted_trade_days:
                if trade_day > prev_date and trade_day < curr_date:
                    # 这个交易日在两个缺失日期之间
                    if trade_day in existing_dates:
                        has_existing_between = True
                        break
                elif trade_day >= curr_date:
                    break

            if has_existing_between:
                # 需要分开，保存当前组
                groups.append((group_start, group_dates[-1], len(group_dates)))
                # 开始新组
                group_start = curr_date
                group_dates = [curr_date]
            else:
                # 不需要分开，继续当前组
                group_dates.append(curr_date)

        # 保存最后一组
        groups.append((group_start, group_dates[-1], len(group_dates)))

        return groups

    def _group_missing_dates_fast(self, missing_dates: List[str], existing_dates: set) -> List[tuple]:
        """
        快速版缺失日期分组（优化性能）

        简化规则：如果两个相邻的缺失日期之间有已存在数据的交易日，则分开

        Args:
            missing_dates: 已排序的缺失日期列表
            existing_dates: 已有数据的日期集合

        Returns:
            [(start, end, count), ...] 分组结果
        """
        if not missing_dates:
            return []

        if not existing_dates:
            # 没有已存在数据，所有缺失日期合并为一个任务
            return [(missing_dates[0], missing_dates[-1], len(missing_dates))]

        # 将 existing_dates 排序，用于二分查找
        import bisect
        sorted_existing = sorted(existing_dates)

        groups = []
        group_start = missing_dates[0]
        group_count = 1

        for i in range(1, len(missing_dates)):
            prev_date = missing_dates[i - 1]
            curr_date = missing_dates[i]

            # 使用二分查找检查是否有已存在数据在 prev_date 和 curr_date 之间
            # bisect_right 返回第一个大于 prev_date 的位置
            idx = bisect.bisect_right(sorted_existing, prev_date)
            has_existing_between = (idx < len(sorted_existing) and sorted_existing[idx] < curr_date)

            if has_existing_between:
                # 需要分开，保存当前组
                groups.append((group_start, prev_date, group_count))
                # 开始新组
                group_start = curr_date
                group_count = 1
            else:
                group_count += 1

        # 保存最后一组
        groups.append((group_start, missing_dates[-1], group_count))

        return groups

    def _generate_scan_report(self, tasks: List[dict], stocks_total: int,
                               stocks_with_db: int, stocks_without_db: int) -> dict:
        """
        生成详细的扫描报告

        Args:
            tasks: 扫描出的任务列表
            stocks_total: 总股票数
            stocks_with_db: 有本地数据的股票数
            stocks_without_db: 无本地数据的股票数

        Returns:
            详细报告字典
        """
        report = {
            'summary': {
                'total_stocks': stocks_total,
                'stocks_with_local_data': stocks_with_db,
                'stocks_without_local_data': stocks_without_db,
                'total_tasks': len(tasks),
                'total_missing_days': sum(t['missing_days'] for t in tasks),
            },
            'by_period': {},      # 按周期统计
            'by_market': {},      # 按市场统计
            'by_stock': {},       # 按股票统计
            'complete_stocks': [],  # 数据完整的股票列表
            'incomplete_stocks': [],  # 数据不完整的股票列表
        }

        # 收集所有涉及的股票
        stocks_in_tasks = set()

        # 按周期统计
        period_stats = {}
        for task in tasks:
            period = task['period']
            stock = task['stock']
            stocks_in_tasks.add(stock)

            if period not in period_stats:
                period_stats[period] = {
                    'task_count': 0,
                    'missing_days': 0,
                    'stocks': set(),
                    'date_range': {'min': None, 'max': None}
                }

            period_stats[period]['task_count'] += 1
            period_stats[period]['missing_days'] += task['missing_days']
            period_stats[period]['stocks'].add(stock)

            # 更新日期范围
            if period_stats[period]['date_range']['min'] is None or task['start'] < period_stats[period]['date_range']['min']:
                period_stats[period]['date_range']['min'] = task['start']
            if period_stats[period]['date_range']['max'] is None or task['end'] > period_stats[period]['date_range']['max']:
                period_stats[period]['date_range']['max'] = task['end']

        # 转换为可序列化格式
        for period, stats in period_stats.items():
            report['by_period'][period] = {
                'task_count': stats['task_count'],
                'missing_days': stats['missing_days'],
                'stock_count': len(stats['stocks']),
                'date_range': f"{stats['date_range']['min']} ~ {stats['date_range']['max']}"
            }

        # 按市场统计
        market_stats = {}
        for task in tasks:
            stock = task['stock']
            market = stock.split('.')[-1] if '.' in stock else 'Unknown'

            if market not in market_stats:
                market_stats[market] = {
                    'task_count': 0,
                    'missing_days': 0,
                    'stocks': set()
                }

            market_stats[market]['task_count'] += 1
            market_stats[market]['missing_days'] += task['missing_days']
            market_stats[market]['stocks'].add(stock)

        for market, stats in market_stats.items():
            report['by_market'][market] = {
                'task_count': stats['task_count'],
                'missing_days': stats['missing_days'],
                'stock_count': len(stats['stocks'])
            }

        # 按股票统计（前20个缺失最多的）
        stock_missing = {}
        for task in tasks:
            stock = task['stock']
            if stock not in stock_missing:
                stock_missing[stock] = {'periods': {}, 'total_missing': 0}

            period = task['period']
            stock_missing[stock]['periods'][period] = {
                'missing_days': task['missing_days'],
                'date_range': f"{task['start']} ~ {task['end']}"
            }
            stock_missing[stock]['total_missing'] += task['missing_days']

        # 排序取前20
        sorted_stocks = sorted(stock_missing.items(), key=lambda x: x[1]['total_missing'], reverse=True)
        report['by_stock'] = {k: v for k, v in sorted_stocks[:20]}

        # 完整 vs 不完整的股票
        report['incomplete_stocks'] = list(stocks_in_tasks)
        # 注意：complete_stocks 需要从外部传入，这里暂时留空

        return report

    def _log_scan_report(self, report: dict):
        """将扫描报告输出到日志"""
        summary = report['summary']

        self.scan_log.emit("")
        self.scan_log.emit("=" * 50)
        self.scan_log.emit("【扫描报告】")
        self.scan_log.emit("=" * 50)

        # 总体统计
        self.scan_log.emit("")
        self.scan_log.emit("▶ 总体统计:")
        self.scan_log.emit(f"  • 扫描股票总数: {summary['total_stocks']}")
        self.scan_log.emit(f"  • 有本地数据: {summary['stocks_with_local_data']} 只")
        self.scan_log.emit(f"  • 无本地数据: {summary['stocks_without_local_data']} 只")
        self.scan_log.emit(f"  • 生成任务数: {summary['total_tasks']}")
        self.scan_log.emit(f"  • 缺失总天数: {summary['total_missing_days']}")

        # 按周期统计
        if report['by_period']:
            self.scan_log.emit("")
            self.scan_log.emit("▶ 按周期统计:")
            for period, stats in report['by_period'].items():
                self.scan_log.emit(f"  [{period}]")
                self.scan_log.emit(f"    • 涉及股票: {stats['stock_count']} 只")
                self.scan_log.emit(f"    • 任务数: {stats['task_count']}")
                self.scan_log.emit(f"    • 缺失天数: {stats['missing_days']}")
                self.scan_log.emit(f"    • 日期范围: {stats['date_range']}")

        # 按市场统计
        if report['by_market']:
            self.scan_log.emit("")
            self.scan_log.emit("▶ 按市场统计:")
            for market, stats in report['by_market'].items():
                self.scan_log.emit(f"  [{market}] 股票: {stats['stock_count']} 只, 任务: {stats['task_count']}, 缺失: {stats['missing_days']} 天")

        # 缺失最多的股票
        if report['by_stock']:
            self.scan_log.emit("")
            self.scan_log.emit("▶ 缺失最多的股票 (Top 20):")
            for i, (stock, info) in enumerate(report['by_stock'].items(), 1):
                periods_str = ", ".join([f"{p}:{d['missing_days']}天" for p, d in info['periods'].items()])
                self.scan_log.emit(f"  {i:2d}. {stock}: 共缺失 {info['total_missing']} 天 ({periods_str})")

        self.scan_log.emit("")
        self.scan_log.emit("=" * 50)

    def _parallel_scan(self, stocks: List[str], trade_days_cache: Dict[str, set] = None) -> tuple:
        """
        扫描股票缺失数据（使用khQTTools中的check_duckdb_data_integrity函数）

        Args:
            stocks: 股票列表
            trade_days_cache: 交易日缓存（已废弃，保留参数仅为兼容性）

        Returns:
            (tasks, scan_stats) - 任务列表和扫描统计信息
        """
        # 扫描前确保释放所有数据库连接，防止多线程直接 duckdb.connect 发生文件锁冲突
        if hasattr(self.manager, 'close_all_no_checkpoint'):
            self.manager.close_all_no_checkpoint()
        elif hasattr(self.manager, 'close_all'):
            self.manager.close_all()

        # 获取数据目录
        data_root = self.manager.data_root

        # 预先获取已存在的数据库文件列表（用于统计）
        existing_dbs = set()
        for market in ['SH', 'SZ', 'BJ']:
            market_dir = os.path.join(data_root, market)
            if os.path.exists(market_dir):
                for f in os.listdir(market_dir):
                    if f.endswith('.db'):
                        code = f[:-3]
                        existing_dbs.add(f"{code}.{market}")

        self.scan_log.emit(f"本地已有 {len(existing_dbs)} 个数据库文件")

        # 统计：有本地数据的股票 vs 无本地数据的股票
        stocks_sorted = sorted(stocks, key=lambda x: (x.split('.')[-1] if '.' in x else 'SZ', x))
        stocks_with_db = [s for s in stocks_sorted if s in existing_dbs]
        stocks_without_db = [s for s in stocks_sorted if s not in existing_dbs]

        self.scan_log.emit(f"需扫描: {len(stocks_with_db)} 只（有本地数据）, {len(stocks_without_db)} 只（无本地数据）")

        # 获取周期列表和日期范围
        periods = list(self.periods_config.keys())

        # 找出所有周期的最早开始日期和最晚结束日期
        all_starts = [v[0] for v in self.periods_config.values()]
        all_ends = [v[1] for v in self.periods_config.values()]
        min_start = min(all_starts)
        max_end = max(all_ends)

        # 进度回调函数
        scan_progress_count = [0]  # 用列表封装以便在回调中修改
        total_stocks = len(stocks_sorted)

        def progress_callback(current, total, message, task_count):
            scan_progress_count[0] = current
            self.scan_progress.emit(current, total_stocks, message, task_count)

        # 停止标志检查函数
        def stop_flag_check():
            return self._stop_flag

        # 使用khQTTools中的check_duckdb_data_integrity函数
        try:
            result = khQTTools.check_duckdb_data_integrity(
                stock_list=stocks_sorted,
                periods=periods,
                start_date=min_start,
                end_date=max_end,
                duckdb_data_path=data_root,
                progress_callback=progress_callback,
                stop_flag=stop_flag_check
            )

            # 从结果中提取任务列表
            all_tasks = result.get('missing_tasks', [])

            # 过滤：只保留在periods_config中配置的周期对应日期范围内的任务
            filtered_tasks = []
            for task in all_tasks:
                period = task['period']
                if period in self.periods_config:
                    period_start, period_end = self.periods_config[period]
                    # 检查任务日期是否在配置的范围内
                    if task['start'] >= period_start and task['end'] <= period_end:
                        filtered_tasks.append(task)
                    elif task['start'] <= period_end and task['end'] >= period_start:
                        # 部分重叠，调整日期范围
                        new_start = max(task['start'], period_start)
                        new_end = min(task['end'], period_end)
                        if new_start <= new_end:
                            # 重新计算缺失天数（近似）
                            original_days = task['missing_days']
                            original_span = int(task['end']) - int(task['start']) + 1
                            new_span = int(new_end) - int(new_start) + 1
                            if original_span > 0:
                                new_missing_days = max(1, int(original_days * new_span / original_span))
                            else:
                                new_missing_days = original_days
                            filtered_tasks.append({
                                'stock': task['stock'],
                                'period': period,
                                'start': new_start,
                                'end': new_end,
                                'missing_days': new_missing_days
                            })

            all_tasks = filtered_tasks
            self.scan_log.emit(f"扫描完成，共发现 {len(all_tasks)} 个下载任务")

        except Exception as e:
            self.scan_log.emit(f"使用check_duckdb_data_integrity扫描失败: {e}，回退到旧方法")
            import traceback
            traceback.print_exc()
            # 回退到原来的扫描逻辑（需要生成交易日缓存）
            if trade_days_cache is None or not trade_days_cache:
                self.scan_log.emit("生成交易日缓存用于回退扫描...")
                trade_days_cache = self._generate_trade_days_cache()
            all_tasks = self._parallel_scan_fallback(stocks_sorted, trade_days_cache, existing_dbs)

        # 返回任务和统计信息
        scan_stats = {
            'stocks_total': len(stocks_sorted),
            'stocks_with_db': len(stocks_with_db),
            'stocks_without_db': len(stocks_without_db),
        }
        return all_tasks, scan_stats

    def _parallel_scan_fallback(self, stocks_sorted: List[str], trade_days_cache: Dict[str, set], existing_dbs: set) -> List[dict]:
        """
        回退扫描方法（当khQTTools函数不可用时使用）
        """
        all_tasks = []
        total = len(stocks_sorted)
        batch_size = 100

        # 统计：有本地数据的股票 vs 无本地数据的股票
        stocks_with_db = [s for s in stocks_sorted if s in existing_dbs]
        stocks_without_db = [s for s in stocks_sorted if s not in existing_dbs]

        # 1. 先处理无本地数据的股票（直接标记为全部缺失，无需打开数据库）
        for stock in stocks_without_db:
            if self._stop_flag:
                break
            for period, (target_start, target_end) in self.periods_config.items():
                cache_key = f"{target_start}_{target_end}"
                all_trade_days = trade_days_cache.get(cache_key, set())
                if all_trade_days:
                    all_tasks.append({
                        'stock': stock,
                        'period': period,
                        'start': target_start,
                        'end': target_end,
                        'missing_days': len(all_trade_days)
                    })

        self.scan_log.emit(f"无本地数据股票处理完成，已添加 {len(all_tasks)} 个任务")

        # 2. 扫描有本地数据的股票
        for i in range(0, len(stocks_with_db), batch_size):
            if self._stop_flag:
                break

            batch = stocks_with_db[i:i + batch_size]
            batch_tasks = []

            for stock in batch:
                if self._stop_flag:
                    break
                tasks = self._scan_single_stock(stock, trade_days_cache)
                batch_tasks.extend(tasks)

            all_tasks.extend(batch_tasks)

            current = min(i + len(batch), len(stocks_with_db))
            self.scan_progress.emit(
                len(stocks_without_db) + current, total,
                f"已扫描 {current}/{len(stocks_with_db)} (有数据)",
                len(all_tasks)
            )

            if (i + batch_size) % 500 == 0 or current == len(stocks_with_db):
                self.scan_log.emit(f"进度: {current}/{len(stocks_with_db)}, 共发现 {len(all_tasks)} 个任务")

        self.scan_log.emit(f"扫描完成，共发现 {len(all_tasks)} 个下载任务")
        return all_tasks

    def run(self):
        # 在方法开头导入 datetime，避免作用域问题
        from datetime import datetime, timedelta

        try:
            # ========== 新增：检查并下载 000300.SH 数据 ==========
            try:
                # 尝试导入xtquant
                from xtquant import xtdata

                self.scan_log.emit("检查基准指数 000300.SH 数据...")

                # 检查是否已有 000300.SH 数据
                benchmark_code = '000300.SH'
                has_benchmark = False

                try:
                    # 查询数据库中是否有 000300.SH 的数据
                    stocks = self.manager.get_available_stocks()
                    has_benchmark = benchmark_code in stocks
                    self.scan_log.emit(f"当前数据库中有 {len(stocks)} 只股票")
                except Exception as e:
                    self.scan_log.emit(f"查询数据库失败: {e}")
                    import traceback
                    traceback.print_exc()

                if not has_benchmark:
                    self.scan_log.emit("未找到基准指数数据，正在下载 000300.SH 近20年日线数据...")

                    # 计算20年前的日期
                    end_date = datetime.now()
                    start_date = end_date - timedelta(days=365*20)

                    start_str = start_date.strftime("%Y%m%d")
                    end_str = end_date.strftime("%Y%m%d")

                    # 下载数据
                    xtdata.download_history_data(
                        benchmark_code,
                        period='1d',
                        start_time=start_str,
                        end_time=end_str,
                        incrementally=True
                    )

                    # 获取不复权数据
                    data_none = xtdata.get_market_data_ex(
                        field_list=[],
                        stock_list=[benchmark_code],
                        period='1d',
                        start_time=start_str,
                        end_time=end_str,
                        dividend_type='none',
                        fill_data=True
                    )

                    if benchmark_code in data_none and data_none[benchmark_code] is not None and len(data_none[benchmark_code]) > 0:
                        df = data_none[benchmark_code].copy()

                        dividend_types = self.dividend_types
                        if dividend_types is None:
                            dividend_types = ['front', 'back', 'front_ratio', 'back_ratio']

                        for div_type in dividend_types:
                            try:
                                data_adj = xtdata.get_market_data_ex(
                                    field_list=['time', 'open', 'high', 'low', 'close'],
                                    stock_list=[benchmark_code],
                                    period='1d',
                                    start_time=start_str,
                                    end_time=end_str,
                                    dividend_type=div_type,
                                    fill_data=True
                                )

                                if benchmark_code in data_adj and data_adj[benchmark_code] is not None:
                                    df_adj = data_adj[benchmark_code]

                                    # 重命名复权字段
                                    suffix = div_type
                                    rename_map = {
                                        'open': f'open_{suffix}',
                                        'high': f'high_{suffix}',
                                        'low': f'low_{suffix}',
                                        'close': f'close_{suffix}'
                                    }
                                    df_adj = df_adj.rename(columns=rename_map)
                                    df_adj = df_adj[list(rename_map.values())]

                                    # 合并到主 DataFrame
                                    df = df.merge(df_adj, left_index=True, right_index=True, how='left')

                                    del data_adj, df_adj
                            except Exception as e:
                                self.scan_log.emit(f"获取 000300.SH {div_type} 复权数据失败: {e}")

                        # 保存到DuckDB
                        records = self.manager.save_kline_data(df, benchmark_code, '1d', 'none')
                        self.scan_log.emit(f"已成功下载并保存 000300.SH 数据，共 {records} 条记录")

                        del df, data_none
                    else:
                        self.scan_log.emit("警告：000300.SH 数据下载失败，请手动补充")
                else:
                    self.scan_log.emit("基准指数 000300.SH 数据已存在")

            except Exception as e:
                self.scan_log.emit(f"检查/下载 000300.SH 数据时出错: {e}")
                import traceback
                traceback.print_exc()
            # ========== 基准指数检查结束 ==========

            # ===== 第一阶段：扫描 =====
            self.scan_log.emit("开始收集股票列表...")
            stocks = self.collect_all_stocks()

            if not stocks:
                self.error.emit("未找到任何股票")
                return

            self.scan_log.emit(f"共收集 {len(stocks)} 只股票")
            self.scan_log.emit(f"选中周期: {', '.join(self.periods_config.keys())}")
            self.scan_log.emit("=" * 50)

            if self.force_overwrite:
                self.scan_log.emit("已启用强制覆写，跳过增量扫描，直接生成全量任务")
                data_root = self.manager.data_root
                existing_dbs = set()
                for market in ['SH', 'SZ', 'BJ']:
                    market_dir = os.path.join(data_root, market)
                    if os.path.exists(market_dir):
                        for f in os.listdir(market_dir):
                            if f.endswith('.db'):
                                code = f[:-3]
                                existing_dbs.add(f"{code}.{market}")

                stocks_sorted = sorted(stocks, key=lambda x: (x.split('.')[-1] if '.' in x else 'SZ', x))
                stocks_with_db = [s for s in stocks_sorted if s in existing_dbs]
                stocks_without_db = [s for s in stocks_sorted if s not in existing_dbs]

                trade_days_cache = self._generate_trade_days_cache()
                self.tasks = []
                for stock in stocks_sorted:
                    for period, (target_start, target_end) in self.periods_config.items():
                        cache_key = f"{target_start}_{target_end}"
                        all_trade_days = trade_days_cache.get(cache_key, set())
                        self.tasks.append({
                            'stock': stock,
                            'period': period,
                            'start': target_start,
                            'end': target_end,
                            'missing_days': len(all_trade_days)
                        })

                scan_stats = {
                    'stocks_total': len(stocks_sorted),
                    'stocks_with_db': len(stocks_with_db),
                    'stocks_without_db': len(stocks_without_db),
                }
            else:
                self.scan_log.emit("开始扫描缺失数据（使用优化方法）...")
                self.tasks, scan_stats = self._parallel_scan(stocks, {})

            if self._stop_flag:
                self.scan_log.emit("扫描已取消")
                return

            # 生成详细报告
            report = self._generate_scan_report(
                self.tasks,
                scan_stats['stocks_total'],
                scan_stats['stocks_with_db'],
                scan_stats['stocks_without_db']
            )

            # 统计结果
            total_missing = sum(t['missing_days'] for t in self.tasks)
            self.scan_log.emit("=" * 50)
            self.scan_log.emit(f"扫描完成: 发现 {len(self.tasks)} 个下载任务, 共缺失 {total_missing} 天数据")

            # 输出详细报告到日志
            self._log_scan_report(report)

            self.scan_finished.emit(len(self.tasks), total_missing, report)

            if not self.tasks:
                self.scan_log.emit("所有数据已完整，无需补充")
                self.finished.emit({'success': 0, 'failed': 0, 'skipped': 0, 'total_records': 0})
                return

            # ===== 第二阶段：下载（流水线并行模式）=====
            self.download_log.emit("=" * 50)
            self.download_log.emit(f"开始下载 {len(self.tasks)} 个任务...")
            self.start_time = datetime.now()

            results = {'success': 0, 'failed': 0, 'skipped': 0, 'total_records': 0}

            # 构建待下载列表（跳过已完成）
            pending_tasks = []
            for task in self.tasks:
                task_key = f"{task['stock']}_{task['period']}_{task['start']}_{task['end']}"
                if task_key in self.completed_tasks:
                    results['skipped'] += 1
                else:
                    pending_tasks.append(task)

            total_pending = len(pending_tasks)
            if total_pending == 0:
                self.download_log.emit("所有任务已完成，无需下载")
                self.finished.emit(results)
                return

            NUM_DL_WORKERS = self.num_dl_workers
            RESTART_INTERVAL = 300
            importer = MultiProcessImporter(num_workers=NUM_DL_WORKERS, timeout_per_task=120.0)
            importer.start()

            next_submit = 0
            completed_count = 0
            tasks_since_restart = 0
            id_to_task = {}  # task_id -> task dict

            self.download_log.emit(f"使用 {NUM_DL_WORKERS} 个下载进程并行下载")

            # 预提交填满管道
            while next_submit < min(NUM_DL_WORKERS, total_pending) and not self._stop_flag:
                t = pending_tasks[next_submit]
                importer.add_task(t['stock'], t['period'], t['start'], t['end'], self.dividend_types)
                id_to_task[importer._task_id] = t
                next_submit += 1

            # 主循环：收到结果→处理→提交下一个
            while completed_count < next_submit and not self._stop_flag:
                result = importer.get_result(timeout=0.5)
                if not result:
                    continue

                # 通过 task_id 匹配原始任务
                tid = result.get('task_id')
                orig_task = id_to_task.pop(tid, None)
                r_stock = result.get('stock', '')
                r_period = result.get('period', '')

                df = None
                df_dict = None
                try:
                    if result.get('success'):
                        df_dict = result.get('df_dict')
                        if df_dict:
                            df = dict_to_dataframe(df_dict)
                            if df is not None and len(df) > 0:
                                if r_period == 'tick':
                                    self.manager.save_tick_data(df, r_stock)
                                else:
                                    self.manager.save_kline_data(df, r_stock, r_period)
                                results['success'] += 1
                                results['total_records'] += len(df)
                                self.download_log.emit(f"  成功: {r_stock} {r_period} ({len(df)}条)")
                            else:
                                results['failed'] += 1
                                self.download_log.emit(f"  空数据: {r_stock} {r_period}")
                        else:
                            results['failed'] += 1
                            self.download_log.emit(f"  无数据: {r_stock} {r_period}")
                    else:
                        results['failed'] += 1
                        error_msg = result.get('error', '未知错误')
                        tb = result.get('traceback', '')
                        if tb and 'KeyError' in tb:
                            error_msg = f"数据字段缺失: {error_msg}"
                        elif tb and 'Connection' in tb:
                            error_msg = f"连接错误: {error_msg}"
                        self.download_log.emit(f"  失败: {r_stock} {r_period} - {error_msg}")

                    # 标记完成
                    if orig_task:
                        tk = f"{orig_task['stock']}_{orig_task['period']}_{orig_task['start']}_{orig_task['end']}"
                        self.completed_tasks.add(tk)
                        self.task_completed.emit(orig_task)
                finally:
                    if df is not None:
                        del df
                    if df_dict is not None:
                        del df_dict

                completed_count += 1
                tasks_since_restart += 1

                # 提交下一个任务保持管道满
                if next_submit < total_pending and not self._stop_flag:
                    t = pending_tasks[next_submit]
                    importer.add_task(t['stock'], t['period'], t['start'], t['end'], self.dividend_types)
                    id_to_task[importer._task_id] = t
                    next_submit += 1

                # 更新进度和ETA
                eta_seconds = 0
                if completed_count > 0:
                    elapsed = (datetime.now() - self.start_time).total_seconds()
                    avg_time = elapsed / completed_count
                    eta_seconds = int(avg_time * (total_pending - completed_count))
                self.download_progress.emit(
                    completed_count, total_pending,
                    f"下载 {r_stock} {r_period} ({completed_count}/{total_pending})",
                    eta_seconds
                )

                if completed_count % 20 == 0:
                    self.manager.cleanup_connections_aggressive()
                    import gc
                    gc.collect()

                # 工作进程重启：先排空管道
                if tasks_since_restart >= RESTART_INTERVAL and not self._stop_flag:
                    self.download_log.emit(f"  [内存优化] 已处理 {tasks_since_restart} 个任务，重启工作进程...")
                    # 排空管道中剩余的in-flight任务
                    while completed_count < next_submit and not self._stop_flag:
                        r2 = importer.get_result(timeout=1.0)
                        if r2:
                            tid2 = r2.get('task_id')
                            ot2 = id_to_task.pop(tid2, None)
                            # 简化处理排空结果
                            df2, dd2 = None, None
                            try:
                                if r2.get('success'):
                                    dd2 = r2.get('df_dict')
                                    if dd2:
                                        df2 = dict_to_dataframe(dd2)
                                        if df2 is not None and len(df2) > 0:
                                            rs, rp = r2.get('stock',''), r2.get('period','')
                                            if rp == 'tick': self.manager.save_tick_data(df2, rs)
                                            else: self.manager.save_kline_data(df2, rs, rp)
                                            results['success'] += 1; results['total_records'] += len(df2)
                                            self.download_log.emit(f"  成功: {rs} {rp} ({len(df2)}条)")
                                        else: results['failed'] += 1
                                    else: results['failed'] += 1
                                else: results['failed'] += 1
                                if ot2:
                                    tk2 = f"{ot2['stock']}_{ot2['period']}_{ot2['start']}_{ot2['end']}"
                                    self.completed_tasks.add(tk2); self.task_completed.emit(ot2)
                            finally:
                                del df2, dd2
                            completed_count += 1
                    importer.stop()
                    import gc; gc.collect()
                    importer = MultiProcessImporter(num_workers=NUM_DL_WORKERS, timeout_per_task=120.0)
                    importer.start()
                    tasks_since_restart = 0
                    id_to_task.clear()
                    # 重新填充管道
                    _refill_limit = min(next_submit + NUM_DL_WORKERS, total_pending)
                    while next_submit < _refill_limit and not self._stop_flag:
                        t = pending_tasks[next_submit]
                        importer.add_task(t['stock'], t['period'], t['start'], t['end'], self.dividend_types)
                        id_to_task[importer._task_id] = t
                        next_submit += 1
                    self.download_log.emit(f"  [内存优化] 工作进程已重启")

            importer.stop()
            self.finished.emit(results)

        except Exception as e:
            import traceback
            self.error.emit(f"执行异常: {e}\n{traceback.format_exc()}")


class LocalMiniQMTImportThread(QThread):
    progress = pyqtSignal(int, int, str, int)
    log = pyqtSignal(str)
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)

    PRESET_SECTORS = [
        ('沪深A股', '沪深A股_股票列表.csv'),
        ('上证A股', '上证A股_股票列表.csv'),
        ('深证A股', '深证A股_股票列表.csv'),
        ('沪深300', '沪深300成分股_股票列表.csv'),
        ('上证50', '上证50成分股_股票列表.csv'),
        ('中证500', '中证500成分股_股票列表.csv'),
        ('创业板', '创业板_股票列表.csv'),
        ('科创板', '科创板_股票列表.csv'),
        ('沪深ETF', '沪深ETF_成分股列表.csv'),
        ('沪深转债', '沪深转债_列表.csv'),
        ('T0型ETF', 'T0型ETF.csv'),
        ('指数', '指数_股票列表.csv'),
    ]

    def __init__(self, manager: DuckDBManager, periods_config: Dict[str, tuple], dividend_types: Optional[List[str]] = None, num_workers: int = 8, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.periods_config = periods_config
        self.dividend_types = dividend_types or ['none', 'front', 'back', 'front_ratio', 'back_ratio']
        self.num_workers = num_workers
        self._stop_flag = False

    def stop(self):
        self._stop_flag = True

    def _resolve_miniqmt_path(self) -> Optional[str]:
        try:
            settings = QSettings('KHQuant', 'StockAnalyzer')
            qmt_path = settings.value('qmt_path', '')
            if qmt_path:
                data_dir = os.path.join(qmt_path, 'datadir')
                if os.path.exists(data_dir):
                    return data_dir
        except Exception:
            return None
        return None

    def collect_all_stocks(self) -> List[str]:
        all_stocks = set()
        base_dirs = [
            os.path.dirname(os.path.dirname(__file__)),
            os.path.dirname(__file__),
        ]
        for _, filename in self.PRESET_SECTORS:
            file_path = None
            for base in base_dirs:
                for subdir in ['data', 'stock_lists']:
                    candidate = os.path.join(base, subdir, filename)
                    if os.path.exists(candidate):
                        file_path = candidate
                        break
                if file_path:
                    break
            if file_path:
                df = None
                try:
                    df = pd.read_csv(file_path, dtype=str, header=None, encoding='utf-8-sig')
                    if len(df) > 0 and len(df.columns) > 0:
                        first_cell = str(df.iloc[0, 0])
                        if '.SH' in first_cell or '.SZ' in first_cell or '.BJ' in first_cell:
                            stocks = df.iloc[:, 0].dropna().tolist()
                            all_stocks.update(stocks)
                        else:
                            df.columns = df.iloc[0]
                            df = df.iloc[1:]
                            found_col = None
                            for col in df.columns:
                                col_str = str(col) if col is not None else ''
                                if '代码' in col_str or 'code' in col_str.lower():
                                    found_col = col
                                    break
                            if found_col is not None:
                                all_stocks.update(df[found_col].dropna().tolist())
                            elif len(df.columns) > 0:
                                all_stocks.update(df.iloc[:, 0].dropna().tolist())
                except Exception as e:
                    self.log.emit(f"读取 {filename} 失败: {e}")
                finally:
                    if df is not None:
                        del df
            else:
                self.log.emit(f"未找到文件: {filename}")
        return list(all_stocks)

    def _process_stock_worker(self, importer, code, periods_config, dividend_types):
        """单只股票的处理函数（在线程池工作线程中运行）"""
        # #region agent log
        import time
        import json
        import os
        _t_stock_start = time.time()
        # #endregion
        result = {'success': 0, 'failed': 0, 'records': 0, 'pairs': [], 'errors': []}
        if self._stop_flag:
            return result
        for period, (start, end) in periods_config.items():
            if self._stop_flag:
                break
            # #region agent log
            _t_period_start = time.time()
            # #endregion
            try:
                r = importer.import_stock_data(
                    stock_list=[code],
                    period=period,
                    start_time=start,
                    end_time=end,
                    dividend_types=dividend_types,
                    progress_callback=None
                )
                # #region agent log
                _t_period_elapsed = (time.time() - _t_period_start) * 1000
                _conn_count = len(importer.manager._stock_dbs) if hasattr(importer.manager, '_stock_dbs') else 0
                try:
                    with open(r'i:\qmt5\code\.cursor\debug.log', 'a', encoding='utf-8') as f:
                        f.write(json.dumps({
                            'location': 'viewer.py:_process_stock_worker',
                            'message': 'Stock import period completed',
                            'data': {
                                'code': code,
                                'period': period,
                                'elapsed_ms': _t_period_elapsed,
                                'records': r.get('total_records', 0),
                                'connection_pool_size': _conn_count
                            },
                            'timestamp': int(time.time() * 1000),
                            'runId': 'post-fix',
                            'hypothesisId': 'A'
                        }, ensure_ascii=False) + '\n')
                except:
                    pass
                # #endregion
                result['success'] += r.get('success', 0)
                result['failed'] += r.get('failed', 0)
                rec = r.get('total_records', 0)
                result['records'] += rec
                if rec > 0:
                    result['pairs'].append((code, period))
            except Exception as e:
                result['failed'] += 1
                result['errors'].append(f"{code} {period}: {e}")
        # #region agent log
        _t_stock_elapsed = (time.time() - _t_stock_start) * 1000
        try:
            with open(r'i:\qmt5\code\.cursor\debug.log', 'a', encoding='utf-8') as f:
                f.write(json.dumps({
                    'location': 'viewer.py:_process_stock_worker',
                    'message': 'Stock import completed',
                    'data': {
                        'code': code,
                        'total_elapsed_ms': _t_stock_elapsed,
                        'total_records': result['records']
                    },
                    'timestamp': int(time.time() * 1000),
                    'runId': 'pre-fix',
                    'hypothesisId': 'A'
                }, ensure_ascii=False) + '\n')
        except:
            pass
        # #endregion
        return result

    def run(self):
        from concurrent.futures import ThreadPoolExecutor, as_completed
        import time
        _t_run_start = time.time()
        try:
            try:
                from .miniQMT_importer import MiniQMTImporter
            except ImportError:
                from duckdb_storage.miniQMT_importer import MiniQMTImporter
        except ImportError as e:
            self.error.emit(f"无法加载miniQMT导入模块: {e}")
            return

        stocks = self.collect_all_stocks()
        if not stocks:
            self.error.emit("未找到任何股票")
            return
        miniqmt_path = self._resolve_miniqmt_path()
        if miniqmt_path:
            self.log.emit(f"使用miniQMT数据路径: {miniqmt_path}")
        else:
            self.error.emit("未配置miniQMT数据路径，请在设置中配置后再使用本地导入")
            return
        self.log.emit(f"数据路径: {self.manager.data_root}")
        importer = MiniQMTImporter(
            self.manager.data_root, miniqmt_path, storage_manager=self.manager
        )

        total_success = 0
        total_failed = 0
        total_records = 0
        imported_pairs = []
        period_names = ', '.join(self.periods_config.keys())

        NUM_WORKERS = self.num_workers
        BATCH_SIZE = 100
        total = len(stocks)
        self.log.emit(f"开始本地导入: 周期[{period_names}] 共{total}只股票 ({NUM_WORKERS}线程并行)")
        start_time_all = datetime.now()
        completed_count = 0

        with ThreadPoolExecutor(max_workers=NUM_WORKERS) as executor:
            for batch_start in range(0, total, BATCH_SIZE):
                if self._stop_flag:
                    break
                # #region agent log
                _t_batch_start = time.time()
                _batch_num = (batch_start // BATCH_SIZE) + 1
                # #endregion
                batch_end = min(batch_start + BATCH_SIZE, total)
                batch_stocks = stocks[batch_start:batch_end]

                # 提交本批所有股票到线程池
                futures = {}
                for code in batch_stocks:
                    if self._stop_flag:
                        break
                    future = executor.submit(
                        self._process_stock_worker,
                        importer, code, self.periods_config, self.dividend_types
                    )
                    futures[future] = code

                # 收集结果（按完成顺序）
                processed_futures = set()
                for future in as_completed(futures):
                    if self._stop_flag:
                        break
                    processed_futures.add(future)
                    code = futures[future]
                    try:
                        result = future.result()
                        total_success += result['success']
                        total_failed += result['failed']
                        total_records += result['records']
                        imported_pairs.extend(result['pairs'])
                        if result['records'] == 0:
                            self.log.emit(f"无数据: {code}")
                        for err in result.get('errors', []):
                            self.log.emit(f"本地导入失败: {err}")
                    except Exception as e:
                        total_failed += 1
                        self.log.emit(f"本地导入异常: {code} - {e}")

                    completed_count += 1
                    # #region agent log
                    _t_batch_elapsed = (time.time() - _t_batch_start) if '_t_batch_start' in locals() else 0
                    if completed_count % 10 == 0:  # 每10只股票记录一次
                        try:
                            import json
                            import os
                            with open(r'i:\qmt5\code\.cursor\debug.log', 'a', encoding='utf-8') as f:
                                f.write(json.dumps({
                                    'location': 'viewer.py:run',
                                    'message': 'Progress checkpoint',
                                    'data': {
                                        'completed_count': completed_count,
                                        'total': total,
                                        'batch_elapsed_ms': _t_batch_elapsed * 1000,
                                        'avg_time_per_stock': elapsed / completed_count if completed_count > 0 else 0
                                    },
                                    'timestamp': int(time.time() * 1000),
                                    'runId': 'post-fix',
                                    'hypothesisId': 'D'
                                }, ensure_ascii=False) + '\n')
                        except:
                            pass
                    # #endregion
                    # 每处理20只股票后，主动清理连接池（防止连接数累积）
                    if completed_count % 20 == 0:
                        try:
                            importer.manager._cleanup_idle_connections(keep_recent=10)
                        except Exception:
                            pass
                    # 更新进度和ETA
                    elapsed = (datetime.now() - start_time_all).total_seconds()
                    avg_time = elapsed / completed_count if completed_count > 0 else 0
                    eta_seconds = int(avg_time * (total - completed_count))
                    self.progress.emit(completed_count, total,
                        f"本地导入 {completed_count}/{total} {code} [{period_names}]",
                        eta_seconds)

                # 如果用户取消，等待剩余future完成并收集结果（确保数据写入）
                if self._stop_flag:
                    for f in futures:
                        if f in processed_futures:
                            continue
                        code = futures[f]
                        try:
                            result = f.result(timeout=30)
                            total_success += result['success']
                            total_failed += result['failed']
                            total_records += result['records']
                            imported_pairs.extend(result['pairs'])
                        except Exception:
                            total_failed += 1
                        completed_count += 1
                    # 停止时：写元数据 + checkpoint确保数据落盘
                    try:
                        if imported_pairs:
                            importer.manager.batch_update_metadata(imported_pairs)
                            imported_pairs = []
                    except Exception:
                        pass
                    try:
                        importer.manager.checkpoint_and_close_all()
                    except Exception:
                        pass
                    break  # 退出batch循环

                # 正常批次完成：写元数据 + 释放连接（防止内存累积）
                # #region agent log
                _t_batch_cleanup_start = time.time()
                _conn_count_before = len(importer.manager._stock_dbs) if hasattr(importer.manager, '_stock_dbs') else 0
                # #endregion
                try:
                    if imported_pairs:
                        importer.manager.batch_update_metadata(imported_pairs)
                        imported_pairs = []
                except Exception:
                    pass
                try:
                    importer.manager.close_all_no_checkpoint()
                except Exception:
                    pass
                # #region agent log
                _t_batch_cleanup_elapsed = (time.time() - _t_batch_cleanup_start) * 1000
                _conn_count_after = len(importer.manager._stock_dbs) if hasattr(importer.manager, '_stock_dbs') else 0
                _batch_num = (batch_start // BATCH_SIZE) + 1
                try:
                    with open(r'i:\qmt5\code\.cursor\debug.log', 'a', encoding='utf-8') as f:
                        f.write(json.dumps({
                            'location': 'viewer.py:run',
                            'message': 'Batch cleanup completed',
                            'data': {
                                'batch_num': _batch_num,
                                'cleanup_elapsed_ms': _t_batch_cleanup_elapsed,
                                'conn_count_before': _conn_count_before,
                                'conn_count_after': _conn_count_after,
                                'completed_stocks': completed_count
                            },
                            'timestamp': int(time.time() * 1000),
                            'runId': 'post-fix',
                            'hypothesisId': 'B'
                        }, ensure_ascii=False) + '\n')
                except:
                    pass
                # #endregion

        # 导入完成：写剩余元数据 + 最终关闭
        if imported_pairs:
            try:
                importer.manager.batch_update_metadata(imported_pairs)
            except Exception:
                pass
        try:
            importer.manager.checkpoint_and_close_all()
        except Exception:
            pass

        _total_elapsed = time.time() - _t_run_start
        if completed_count > 0:
            self.log.emit(f"[耗时统计] 总耗时: {_total_elapsed:.1f}秒, 处理{completed_count}只股票, 平均每只: {_total_elapsed*1000/completed_count:.0f}ms ({NUM_WORKERS}线程)")

        if not self._stop_flag:
            self.log.emit(f"完成本地导入: 成功{total_success} 失败{total_failed} 记录数{total_records}")

        self.finished.emit({
            'success': total_success,
            'failed': total_failed,
            'total_records': total_records,
            'cancelled': self._stop_flag
        })


class CustomIncrementThread(QThread):
    """
    自定义增量数据补充线程
    与 FullIncrementThread 类似，但接收外部传入的股票列表
    """
    # 信号定义
    scan_progress = pyqtSignal(int, int, str, int)  # (当前, 总数, 消息, 已发现任务数)
    scan_log = pyqtSignal(str)  # 扫描日志
    scan_finished = pyqtSignal(int, int, dict)  # (总任务数, 总缺失天数, 详细报告字典)
    download_progress = pyqtSignal(int, int, str, int)  # (当前, 总数, 消息, 预计剩余秒数)
    download_log = pyqtSignal(str)  # 下载日志
    task_completed = pyqtSignal(dict)  # 单个任务完成
    finished = pyqtSignal(dict)  # 最终结果统计
    error = pyqtSignal(str)

    # 进度文件名
    PROGRESS_FILE = 'custom_increment_progress.json'

    def __init__(self, manager: DuckDBManager, stocks: List[str], periods_config: Dict[str, tuple],
                 completed_tasks: set = None, force_overwrite: bool = False,
                 dividend_types: Optional[List[str]] = None, num_dl_workers: int = 2, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.stocks = stocks  # 外部传入的股票列表
        self.periods_config = periods_config  # {'1d': ('20150101', '20251221'), ...}
        self.completed_tasks = completed_tasks if completed_tasks is not None else set()
        self.force_overwrite = force_overwrite
        self.dividend_types = dividend_types
        self.num_dl_workers = num_dl_workers
        self._stop_flag = False
        self.tasks = []
        self.start_time = None

    def stop(self):
        self._stop_flag = True

    def _generate_trade_days_cache(self) -> Dict[str, set]:
        """预先生成所有需要的交易日缓存"""
        import sys
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from khQTTools import is_trade_day
        from datetime import datetime, timedelta

        cache = {}
        sorted_cache = {}
        for period, (target_start, target_end) in self.periods_config.items():
            cache_key = f"{target_start}_{target_end}"
            if cache_key not in cache:
                start_dt = datetime.strptime(target_start, '%Y%m%d')
                end_dt = datetime.strptime(target_end, '%Y%m%d')

                all_trade_days = set()
                current = start_dt
                while current <= end_dt:
                    date_str = current.strftime('%Y%m%d')
                    if is_trade_day(date_str):
                        all_trade_days.add(date_str)
                    current += timedelta(days=1)

                cache[cache_key] = all_trade_days
                sorted_cache[cache_key] = sorted(all_trade_days)

        self._sorted_trade_days_cache = sorted_cache
        return cache

    def _group_missing_dates_fast2(self, missing_dates: List[str], sorted_existing: List[str]) -> List[tuple]:
        """快速版缺失日期分组"""
        if not missing_dates:
            return []

        if not sorted_existing:
            return [(missing_dates[0], missing_dates[-1], len(missing_dates))]

        import bisect

        groups = []
        group_start = missing_dates[0]
        group_count = 1

        for i in range(1, len(missing_dates)):
            prev_date = missing_dates[i - 1]
            curr_date = missing_dates[i]

            idx = bisect.bisect_right(sorted_existing, prev_date)
            has_existing_between = (idx < len(sorted_existing) and sorted_existing[idx] < curr_date)

            if has_existing_between:
                groups.append((group_start, prev_date, group_count))
                group_start = curr_date
                group_count = 1
            else:
                group_count += 1

        groups.append((group_start, missing_dates[-1], group_count))
        return groups

    def _generate_scan_report(self, tasks: List[dict], stocks_total: int,
                               stocks_with_db: int, stocks_without_db: int) -> dict:
        """生成详细的扫描报告"""
        report = {
            'summary': {
                'total_stocks': stocks_total,
                'stocks_with_local_data': stocks_with_db,
                'stocks_without_local_data': stocks_without_db,
                'total_tasks': len(tasks),
                'total_missing_days': sum(t['missing_days'] for t in tasks),
            },
            'by_period': {},
            'by_market': {},
            'by_stock': {},
            'complete_stocks': [],
            'incomplete_stocks': [],
        }

        stocks_in_tasks = set()
        period_stats = {}

        for task in tasks:
            period = task['period']
            stock = task['stock']
            stocks_in_tasks.add(stock)

            if period not in period_stats:
                period_stats[period] = {
                    'task_count': 0,
                    'missing_days': 0,
                    'stocks': set(),
                    'date_range': {'min': None, 'max': None}
                }

            period_stats[period]['task_count'] += 1
            period_stats[period]['missing_days'] += task['missing_days']
            period_stats[period]['stocks'].add(stock)

            if period_stats[period]['date_range']['min'] is None or task['start'] < period_stats[period]['date_range']['min']:
                period_stats[period]['date_range']['min'] = task['start']
            if period_stats[period]['date_range']['max'] is None or task['end'] > period_stats[period]['date_range']['max']:
                period_stats[period]['date_range']['max'] = task['end']

        for period, stats in period_stats.items():
            report['by_period'][period] = {
                'task_count': stats['task_count'],
                'missing_days': stats['missing_days'],
                'stock_count': len(stats['stocks']),
                'date_range': f"{stats['date_range']['min']} ~ {stats['date_range']['max']}"
            }

        # 按市场统计
        market_stats = {}
        for task in tasks:
            stock = task['stock']
            market = stock.split('.')[-1] if '.' in stock else 'Unknown'
            if market not in market_stats:
                market_stats[market] = {'task_count': 0, 'missing_days': 0, 'stocks': set()}
            market_stats[market]['task_count'] += 1
            market_stats[market]['missing_days'] += task['missing_days']
            market_stats[market]['stocks'].add(stock)

        for market, stats in market_stats.items():
            report['by_market'][market] = {
                'task_count': stats['task_count'],
                'missing_days': stats['missing_days'],
                'stock_count': len(stats['stocks'])
            }

        return report

    def _log_scan_report(self, report: dict):
        """输出扫描报告到日志"""
        self.scan_log.emit("=" * 50)
        self.scan_log.emit("扫描报告摘要:")
        summary = report['summary']
        self.scan_log.emit(f"  总股票数: {summary['total_stocks']}")
        self.scan_log.emit(f"  有本地数据: {summary['stocks_with_local_data']}")
        self.scan_log.emit(f"  无本地数据: {summary['stocks_without_local_data']}")
        self.scan_log.emit(f"  总任务数: {summary['total_tasks']}")
        self.scan_log.emit(f"  总缺失天数: {summary['total_missing_days']}")

        if report['by_period']:
            self.scan_log.emit("\n按周期统计:")
            for period, stats in report['by_period'].items():
                self.scan_log.emit(f"  {period}: {stats['task_count']}个任务, {stats['missing_days']}天, {stats['stock_count']}只股票")

        if report['by_market']:
            self.scan_log.emit("\n按市场统计:")
            for market, stats in report['by_market'].items():
                self.scan_log.emit(f"  {market}: {stats['task_count']}个任务, {stats['missing_days']}天, {stats['stock_count']}只股票")

    def _parallel_scan(self, stocks: List[str], trade_days_cache: Dict[str, set] = None) -> tuple:
        """扫描股票缺失数据"""
        data_root = self.manager.data_root

        # 预先获取已存在的数据库文件列表
        existing_dbs = set()
        for market in ['SH', 'SZ', 'BJ']:
            market_dir = os.path.join(data_root, market)
            if os.path.exists(market_dir):
                for f in os.listdir(market_dir):
                    if f.endswith('.db'):
                        code = f[:-3]
                        existing_dbs.add(f"{code}.{market}")

        self.scan_log.emit(f"本地已有 {len(existing_dbs)} 个数据库文件")

        stocks_sorted = sorted(stocks, key=lambda x: (x.split('.')[-1] if '.' in x else 'SZ', x))
        stocks_with_db = [s for s in stocks_sorted if s in existing_dbs]
        stocks_without_db = [s for s in stocks_sorted if s not in existing_dbs]

        self.scan_log.emit(f"需扫描: {len(stocks_with_db)} 只（有本地数据）, {len(stocks_without_db)} 只（无本地数据）")

        periods = list(self.periods_config.keys())
        all_starts = [v[0] for v in self.periods_config.values()]
        all_ends = [v[1] for v in self.periods_config.values()]
        min_start = min(all_starts)
        max_end = max(all_ends)

        scan_progress_count = [0]
        total_stocks = len(stocks_sorted)

        def progress_callback(current, total, message, task_count):
            scan_progress_count[0] = current
            self.scan_progress.emit(current, total_stocks, message, task_count)

        def stop_flag_check():
            return self._stop_flag

        try:
            result = khQTTools.check_duckdb_data_integrity(
                stock_list=stocks_sorted,
                periods=periods,
                start_date=min_start,
                end_date=max_end,
                duckdb_data_path=data_root,
                progress_callback=progress_callback,
                stop_flag=stop_flag_check
            )

            all_tasks = result.get('missing_tasks', [])

            # 过滤任务
            filtered_tasks = []
            for task in all_tasks:
                period = task['period']
                if period in self.periods_config:
                    period_start, period_end = self.periods_config[period]
                    if task['start'] >= period_start and task['end'] <= period_end:
                        filtered_tasks.append(task)
                    elif task['start'] <= period_end and task['end'] >= period_start:
                        new_start = max(task['start'], period_start)
                        new_end = min(task['end'], period_end)
                        if new_start <= new_end:
                            original_days = task['missing_days']
                            original_span = int(task['end']) - int(task['start']) + 1
                            new_span = int(new_end) - int(new_start) + 1
                            if original_span > 0:
                                new_missing_days = max(1, int(original_days * new_span / original_span))
                            else:
                                new_missing_days = original_days
                            filtered_tasks.append({
                                'stock': task['stock'],
                                'period': period,
                                'start': new_start,
                                'end': new_end,
                                'missing_days': new_missing_days
                            })

            all_tasks = filtered_tasks
            self.scan_log.emit(f"扫描完成，共发现 {len(all_tasks)} 个下载任务")

        except Exception as e:
            self.scan_log.emit(f"使用check_duckdb_data_integrity扫描失败: {e}，回退到旧方法")
            import traceback
            traceback.print_exc()
            if trade_days_cache is None or not trade_days_cache:
                self.scan_log.emit("生成交易日缓存用于回退扫描...")
                trade_days_cache = self._generate_trade_days_cache()
            all_tasks = self._parallel_scan_fallback(stocks_sorted, trade_days_cache, existing_dbs)

        scan_stats = {
            'stocks_total': len(stocks_sorted),
            'stocks_with_db': len(stocks_with_db),
            'stocks_without_db': len(stocks_without_db),
        }
        return all_tasks, scan_stats

    def _parallel_scan_fallback(self, stocks_sorted: List[str], trade_days_cache: Dict[str, set], existing_dbs: set) -> List[dict]:
        """回退扫描方法"""
        all_tasks = []
        stocks_with_db = [s for s in stocks_sorted if s in existing_dbs]
        stocks_without_db = [s for s in stocks_sorted if s not in existing_dbs]

        # 处理无本地数据的股票
        for stock in stocks_without_db:
            if self._stop_flag:
                break
            for period, (target_start, target_end) in self.periods_config.items():
                cache_key = f"{target_start}_{target_end}"
                all_trade_days = trade_days_cache.get(cache_key, set())
                if all_trade_days:
                    all_tasks.append({
                        'stock': stock,
                        'period': period,
                        'start': target_start,
                        'end': target_end,
                        'missing_days': len(all_trade_days)
                    })

        self.scan_log.emit(f"无本地数据股票处理完成，已添加 {len(all_tasks)} 个任务")

        # 处理有本地数据的股票
        total = len(stocks_with_db)
        for i, stock in enumerate(stocks_with_db):
            if self._stop_flag:
                break

            if (i + 1) % 100 == 0 or i == total - 1:
                self.scan_progress.emit(i + 1, total, f"扫描 {stock}", len(all_tasks))

            try:
                existing_dates = self.manager.get_existing_dates_batch(stock, list(self.periods_config.keys()))

                for period, (target_start, target_end) in self.periods_config.items():
                    cache_key = f"{target_start}_{target_end}"
                    all_trade_days = trade_days_cache.get(cache_key, set())
                    existing = existing_dates.get(period, set())

                    missing = all_trade_days - existing
                    if missing:
                        missing_dates = sorted(missing)
                        sorted_existing = sorted(existing) if existing else []
                        groups = self._group_missing_dates_fast2(missing_dates, sorted_existing)

                        for group_start, group_end, group_count in groups:
                            all_tasks.append({
                                'stock': stock,
                                'period': period,
                                'start': group_start,
                                'end': group_end,
                                'missing_days': group_count
                            })
            except Exception:
                pass

        return all_tasks

    def run(self):
        from datetime import datetime, timedelta

        try:
            # ========== 新增：检查并下载 000300.SH 数据 ==========
            try:
                # 尝试导入xtquant
                from xtquant import xtdata

                self.scan_log.emit("检查基准指数 000300.SH 数据...")

                # 检查是否已有 000300.SH 数据
                benchmark_code = '000300.SH'
                has_benchmark = False

                try:
                    # 查询数据库中是否有 000300.SH 的数据
                    stocks_db = self.manager.get_available_stocks()
                    has_benchmark = benchmark_code in stocks_db
                    self.scan_log.emit(f"当前数据库中有 {len(stocks_db)} 只股票")
                except Exception as e:
                    self.scan_log.emit(f"查询数据库失败: {e}")
                    import traceback
                    traceback.print_exc()

                if not has_benchmark:
                    self.scan_log.emit("未找到基准指数数据，正在下载 000300.SH 近20年日线数据...")

                    # 计算20年前的日期
                    end_date = datetime.now()
                    start_date = end_date - timedelta(days=365*20)

                    start_str = start_date.strftime("%Y%m%d")
                    end_str = end_date.strftime("%Y%m%d")

                    # 下载数据
                    xtdata.download_history_data(
                        benchmark_code,
                        period='1d',
                        start_time=start_str,
                        end_time=end_str,
                        incrementally=True
                    )

                    # 获取不复权数据
                    data_none = xtdata.get_market_data_ex(
                        field_list=[],
                        stock_list=[benchmark_code],
                        period='1d',
                        start_time=start_str,
                        end_time=end_str,
                        dividend_type='none',
                        fill_data=True
                    )

                    if benchmark_code in data_none and data_none[benchmark_code] is not None and len(data_none[benchmark_code]) > 0:
                        df = data_none[benchmark_code].copy()

                        dividend_types = self.dividend_types
                        if dividend_types is None:
                            dividend_types = ['front', 'back', 'front_ratio', 'back_ratio']

                        for div_type in dividend_types:
                            try:
                                data_adj = xtdata.get_market_data_ex(
                                    field_list=['time', 'open', 'high', 'low', 'close'],
                                    stock_list=[benchmark_code],
                                    period='1d',
                                    start_time=start_str,
                                    end_time=end_str,
                                    dividend_type=div_type,
                                    fill_data=True
                                )

                                if benchmark_code in data_adj and data_adj[benchmark_code] is not None:
                                    df_adj = data_adj[benchmark_code]

                                    # 重命名复权字段
                                    suffix = div_type
                                    rename_map = {
                                        'open': f'open_{suffix}',
                                        'high': f'high_{suffix}',
                                        'low': f'low_{suffix}',
                                        'close': f'close_{suffix}'
                                    }
                                    df_adj = df_adj.rename(columns=rename_map)
                                    df_adj = df_adj[list(rename_map.values())]

                                    # 合并到主 DataFrame
                                    df = df.merge(df_adj, left_index=True, right_index=True, how='left')

                                    del data_adj, df_adj
                            except Exception as e:
                                self.scan_log.emit(f"获取 000300.SH {div_type} 复权数据失败: {e}")

                        # 保存到DuckDB
                        records = self.manager.save_kline_data(df, benchmark_code, '1d', 'none')
                        self.scan_log.emit(f"已成功下载并保存 000300.SH 数据，共 {records} 条记录")

                        del df, data_none
                    else:
                        self.scan_log.emit("警告：000300.SH 数据下载失败，请手动补充")
                else:
                    self.scan_log.emit("基准指数 000300.SH 数据已存在")

            except Exception as e:
                self.scan_log.emit(f"检查/下载 000300.SH 数据时出错: {e}")
                import traceback
                traceback.print_exc()
            # ========== 基准指数检查结束 ==========

            # ===== 第一阶段：扫描 =====
            self.scan_log.emit("开始扫描缺失数据...")
            self.scan_log.emit(f"共 {len(self.stocks)} 只股票")
            self.scan_log.emit(f"选中周期: {', '.join(self.periods_config.keys())}")
            self.scan_log.emit("=" * 50)

            if self.force_overwrite:
                self.scan_log.emit("已启用强制覆写，跳过增量扫描，直接生成全量任务")
                data_root = self.manager.data_root
                existing_dbs = set()
                for market in ['SH', 'SZ', 'BJ']:
                    market_dir = os.path.join(data_root, market)
                    if os.path.exists(market_dir):
                        for f in os.listdir(market_dir):
                            if f.endswith('.db'):
                                code = f[:-3]
                                existing_dbs.add(f"{code}.{market}")

                stocks_sorted = sorted(self.stocks, key=lambda x: (x.split('.')[-1] if '.' in x else 'SZ', x))
                stocks_with_db = [s for s in stocks_sorted if s in existing_dbs]
                stocks_without_db = [s for s in stocks_sorted if s not in existing_dbs]

                trade_days_cache = self._generate_trade_days_cache()
                self.tasks = []
                for stock in stocks_sorted:
                    for period, (target_start, target_end) in self.periods_config.items():
                        cache_key = f"{target_start}_{target_end}"
                        all_trade_days = trade_days_cache.get(cache_key, set())
                        self.tasks.append({
                            'stock': stock,
                            'period': period,
                            'start': target_start,
                            'end': target_end,
                            'missing_days': len(all_trade_days)
                        })

                scan_stats = {
                    'stocks_total': len(stocks_sorted),
                    'stocks_with_db': len(stocks_with_db),
                    'stocks_without_db': len(stocks_without_db),
                }
            else:
                self.tasks, scan_stats = self._parallel_scan(self.stocks, {})

            if self._stop_flag:
                self.scan_log.emit("扫描已取消")
                return

            # 生成详细报告
            report = self._generate_scan_report(
                self.tasks,
                scan_stats['stocks_total'],
                scan_stats['stocks_with_db'],
                scan_stats['stocks_without_db']
            )

            total_missing = sum(t['missing_days'] for t in self.tasks)
            self.scan_log.emit("=" * 50)
            self.scan_log.emit(f"扫描完成: 发现 {len(self.tasks)} 个下载任务, 共缺失 {total_missing} 天数据")

            self._log_scan_report(report)
            self.scan_finished.emit(len(self.tasks), total_missing, report)

            if not self.tasks:
                self.scan_log.emit("所有数据已完整，无需补充")
                self.finished.emit({'success': 0, 'failed': 0, 'skipped': 0, 'total_records': 0})
                return

            # ===== 第二阶段：下载（流水线并行模式）=====
            self.download_log.emit("=" * 50)
            self.download_log.emit(f"开始下载 {len(self.tasks)} 个任务...")
            self.start_time = datetime.now()

            results = {'success': 0, 'failed': 0, 'skipped': 0, 'total_records': 0}

            # 构建待下载列表（跳过已完成）
            pending_tasks = []
            for task in self.tasks:
                task_key = f"{task['stock']}_{task['period']}_{task['start']}_{task['end']}"
                if task_key in self.completed_tasks:
                    results['skipped'] += 1
                else:
                    pending_tasks.append(task)

            total_pending = len(pending_tasks)
            if total_pending == 0:
                self.download_log.emit("所有任务已完成，无需下载")
                self.finished.emit(results)
                return

            NUM_DL_WORKERS = self.num_dl_workers
            RESTART_INTERVAL = 300
            importer = MultiProcessImporter(num_workers=NUM_DL_WORKERS, timeout_per_task=120.0)
            importer.start()

            next_submit = 0
            completed_count = 0
            tasks_since_restart = 0
            id_to_task = {}  # task_id -> task dict

            self.download_log.emit(f"使用 {NUM_DL_WORKERS} 个下载进程并行下载")

            # 预提交填满管道
            while next_submit < min(NUM_DL_WORKERS, total_pending) and not self._stop_flag:
                t = pending_tasks[next_submit]
                importer.add_task(t['stock'], t['period'], t['start'], t['end'], self.dividend_types)
                id_to_task[importer._task_id] = t
                next_submit += 1

            # 主循环：收到结果→处理→提交下一个
            while completed_count < next_submit and not self._stop_flag:
                result = importer.get_result(timeout=0.5)
                if not result:
                    continue

                tid = result.get('task_id')
                orig_task = id_to_task.pop(tid, None)
                r_stock = result.get('stock', '')
                r_period = result.get('period', '')

                df = None
                df_dict = None
                try:
                    if result.get('success'):
                        df_dict = result.get('df_dict')
                        if df_dict:
                            df = dict_to_dataframe(df_dict)
                            if df is not None and len(df) > 0:
                                if r_period == 'tick':
                                    self.manager.save_tick_data(df, r_stock)
                                else:
                                    self.manager.save_kline_data(df, r_stock, r_period)
                                results['success'] += 1
                                results['total_records'] += len(df)
                                self.download_log.emit(f"  成功: {r_stock} {r_period} ({len(df)}条)")
                            else:
                                results['failed'] += 1
                                self.download_log.emit(f"  空数据: {r_stock} {r_period}")
                        else:
                            results['failed'] += 1
                            self.download_log.emit(f"  无数据: {r_stock} {r_period}")
                    else:
                        results['failed'] += 1
                        error_msg = result.get('error', '未知错误')
                        self.download_log.emit(f"  失败: {r_stock} {r_period} - {error_msg}")

                    if orig_task:
                        tk = f"{orig_task['stock']}_{orig_task['period']}_{orig_task['start']}_{orig_task['end']}"
                        self.completed_tasks.add(tk)
                        self.task_completed.emit(orig_task)
                finally:
                    if df is not None:
                        del df
                    if df_dict is not None:
                        del df_dict

                completed_count += 1
                tasks_since_restart += 1

                # 提交下一个任务保持管道满
                if next_submit < total_pending and not self._stop_flag:
                    t = pending_tasks[next_submit]
                    importer.add_task(t['stock'], t['period'], t['start'], t['end'], self.dividend_types)
                    id_to_task[importer._task_id] = t
                    next_submit += 1

                # 更新进度和ETA
                eta_seconds = 0
                if completed_count > 0:
                    elapsed = (datetime.now() - self.start_time).total_seconds()
                    avg_time = elapsed / completed_count
                    eta_seconds = int(avg_time * (total_pending - completed_count))
                self.download_progress.emit(
                    completed_count, total_pending,
                    f"下载 {r_stock} {r_period} ({completed_count}/{total_pending})",
                    eta_seconds
                )

                if completed_count % 20 == 0:
                    self.manager.cleanup_connections_aggressive()
                    import gc
                    gc.collect()

                # 工作进程重启：先排空管道
                if tasks_since_restart >= RESTART_INTERVAL and not self._stop_flag:
                    self.download_log.emit(f"  [内存优化] 已处理 {tasks_since_restart} 个任务，重启工作进程...")
                    while completed_count < next_submit and not self._stop_flag:
                        r2 = importer.get_result(timeout=1.0)
                        if r2:
                            tid2 = r2.get('task_id')
                            ot2 = id_to_task.pop(tid2, None)
                            df2, dd2 = None, None
                            try:
                                if r2.get('success'):
                                    dd2 = r2.get('df_dict')
                                    if dd2:
                                        df2 = dict_to_dataframe(dd2)
                                        if df2 is not None and len(df2) > 0:
                                            rs, rp = r2.get('stock',''), r2.get('period','')
                                            if rp == 'tick': self.manager.save_tick_data(df2, rs)
                                            else: self.manager.save_kline_data(df2, rs, rp)
                                            results['success'] += 1; results['total_records'] += len(df2)
                                            self.download_log.emit(f"  成功: {rs} {rp} ({len(df2)}条)")
                                        else: results['failed'] += 1
                                    else: results['failed'] += 1
                                else: results['failed'] += 1
                                if ot2:
                                    tk2 = f"{ot2['stock']}_{ot2['period']}_{ot2['start']}_{ot2['end']}"
                                    self.completed_tasks.add(tk2); self.task_completed.emit(ot2)
                            finally:
                                del df2, dd2
                            completed_count += 1
                    importer.stop()
                    import gc; gc.collect()
                    importer = MultiProcessImporter(num_workers=NUM_DL_WORKERS, timeout_per_task=120.0)
                    importer.start()
                    tasks_since_restart = 0
                    id_to_task.clear()
                    _refill_limit = min(next_submit + NUM_DL_WORKERS, total_pending)
                    while next_submit < _refill_limit and not self._stop_flag:
                        t = pending_tasks[next_submit]
                        importer.add_task(t['stock'], t['period'], t['start'], t['end'], self.dividend_types)
                        id_to_task[importer._task_id] = t
                        next_submit += 1
                    self.download_log.emit(f"  [内存优化] 工作进程已重启")

            importer.stop()
            self.finished.emit(results)

        except Exception as e:
            import traceback
            self.error.emit(f"执行异常: {e}\n{traceback.format_exc()}")


class TushareImportDialog(QDialog):
    """
    Tushare 数据导入对话框

    单页 UI，参照 MiniQMTImportDialog 的"自定义补充数据"风格。
    使用乘法前复权（adj_factor 方式）。
    Token 和代理配置从 QSettings 读取，在【软件设置 → Tushare设置】中设置。
    """

    def __init__(self, manager: DuckDBManager, parent=None):
        super().__init__(parent)
        self.manager      = manager
        self.import_thread = None
        self._close_after_stop = False
        self.font_scale    = get_ui_font_scale()
        self._base_style_raw = None
        self._import_start_time = None

        self.setWindowTitle("从Tushare导入数据")
        self.setMinimumSize(820, 760)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setWindowFlags(self.windowFlags() | Qt.Window)
        self._set_dark_titlebar()

        self._base_style_raw = """
            QDialog, QWidget {
                background-color: #333333;
                color: #e8e8e8;
            }
            QLabel { color: #e8e8e8; }
            QLineEdit, QTextEdit {
                background-color: #3c3c3c;
                color: #e8e8e8;
                border: 1px solid #555555;
                border-radius: 3px;
                padding: 5px;
            }
            QPushButton {
                background-color: #0078d4;
                color: white;
                border: none;
                border-radius: 3px;
                padding: 8px 16px;
            }
            QPushButton:hover { background-color: #106ebe; }
            QPushButton:pressed { background-color: #005a9e; }
            QPushButton:disabled {
                background-color: #555555;
                color: #888888;
            }
            QCheckBox { color: #e8e8e8; }
            QCheckBox::indicator {
                width: 18px; height: 18px;
                border: 1px solid #555555;
                border-radius: 3px;
                background-color: #3c3c3c;
            }
            QCheckBox::indicator:checked {
                background-color: #0078d4;
                border-color: #0078d4;
            }
            QRadioButton { color: #e8e8e8; }
            QRadioButton::indicator {
                width: 18px; height: 18px;
                border: 1px solid #555555;
                border-radius: 9px;
                background-color: #3c3c3c;
            }
            QRadioButton::indicator:checked {
                background-color: #0078d4;
                border-color: #0078d4;
            }
            QGroupBox {
                border: 1px solid #555555;
                border-radius: 5px;
                margin-top: 10px;
                padding-top: 10px;
                color: #e8e8e8;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px;
            }
            QProgressBar {
                background-color: #3c3c3c;
                border: 1px solid #555555;
                border-radius: 3px;
                text-align: center;
                color: #e8e8e8;
            }
            QProgressBar::chunk { background-color: #0078d4; }
            QSpinBox, QDateEdit {
                background-color: #3c3c3c;
                color: #e8e8e8;
                border: 1px solid #555555;
                border-radius: 3px;
                padding: 5px;
            }
            QFrame { background-color: #333333; color: #e8e8e8; }
        """
        self.setStyleSheet(self._scale_stylesheet(self._base_style_raw, self.font_scale))
        self._init_ui()
        self.apply_ui_scale(self.font_scale)

    # ------------------------------------------------------------------
    # 暗色标题栏 / 字号缩放（与其他对话框保持一致）
    # ------------------------------------------------------------------

    def _set_dark_titlebar(self):
        try:
            import platform
            if platform.system() == "Windows":
                from ctypes import windll, c_int, byref, sizeof
                from ctypes.wintypes import DWORD
                DWMWA_USE_IMMERSIVE_DARK_MODE = 20
                DWMWA_CAPTION_COLOR = 35
                windll.dwmapi.DwmSetWindowAttribute(
                    int(self.winId()), DWMWA_USE_IMMERSIVE_DARK_MODE,
                    byref(c_int(2)), sizeof(c_int)
                )
                caption_color = DWORD(0x333333)
                windll.dwmapi.DwmSetWindowAttribute(
                    int(self.winId()), DWMWA_CAPTION_COLOR,
                    byref(caption_color), sizeof(caption_color)
                )
        except Exception:
            pass

    def _scale_stylesheet(self, style: str, scale: float) -> str:
        if not style:
            return style
        import re
        def repl(m):
            scaled = max(6, int(round(float(m.group(1)) * float(scale))))
            return f"font-size: {scaled}{m.group(2)}"
        return re.sub(
            r"font-size\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*(px|pt)",
            repl, style, flags=re.IGNORECASE
        )

    def apply_ui_scale(self, scale=None):
        if scale is None:
            scale = get_ui_font_scale()
        self.font_scale = scale
        if self._base_style_raw:
            self.setStyleSheet(self._scale_stylesheet(self._base_style_raw, self.font_scale))
        try:
            for child in self.findChildren(QWidget):
                base_ss = child.property("ui_base_stylesheet")
                if base_ss:
                    child.setStyleSheet(self._scale_stylesheet(base_ss, self.font_scale))
                base_pt = child.property("ui_base_font_pt")
                if base_pt:
                    font = child.font()
                    font.setPointSize(max(6, int(round(float(base_pt) * self.font_scale))))
                    child.setFont(font)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # UI 构建
    # ------------------------------------------------------------------

    def _init_ui(self):
        layout = QVBoxLayout(self)

        # ===== 股票池选择 =====
        stock_group = QGroupBox("股票池选择")
        stock_layout = QVBoxLayout(stock_group)

        method_layout = QHBoxLayout()
        self.method_group = QButtonGroup(self)
        self.preset_radio = QRadioButton("预设板块")
        self.preset_radio.setChecked(True)
        self.method_group.addButton(self.preset_radio)
        method_layout.addWidget(self.preset_radio)

        self.file_radio = QRadioButton("从文件导入")
        self.method_group.addButton(self.file_radio)
        method_layout.addWidget(self.file_radio)

        self.manual_radio = QRadioButton("手动输入")
        self.method_group.addButton(self.manual_radio)
        method_layout.addWidget(self.manual_radio)
        method_layout.addStretch()
        stock_layout.addLayout(method_layout)

        # 预设板块
        self.preset_frame = QFrame()
        preset_grid = QGridLayout(self.preset_frame)
        preset_grid.setContentsMargins(0, 0, 0, 0)
        self.preset_checks = {}
        presets = [
            ('沪深A股',   'all_a'),
            ('上证A股',   'sh_a'),
            ('深证A股',   'sz_a'),
            ('沪深300',   'hs300'),
            ('上证50',    'sz50'),
            ('中证500',   'zz500'),
            ('创业板',    'cyb'),
            ('科创板',    'kcb'),
            ('沪深ETF',   'hs_etf'),
            ('沪深转债',  'hs_convertible_bonds'),
            ('T0型ETF',   't0_etf'),
            ('常用指数',  'common_index'),
        ]
        for i, (name, key) in enumerate(presets):
            cb = QCheckBox(name)
            self.preset_checks[key] = cb
            preset_grid.addWidget(cb, i // 4, i % 4)
        stock_layout.addWidget(self.preset_frame)

        # 文件导入
        self.file_frame = QFrame()
        file_layout = QHBoxLayout(self.file_frame)
        file_layout.setContentsMargins(0, 0, 0, 0)
        self.file_path_edit = QLineEdit()
        self.file_path_edit.setPlaceholderText("选择股票列表CSV文件...")
        file_layout.addWidget(self.file_path_edit)
        self.browse_file_btn = QPushButton("浏览...")
        self.browse_file_btn.clicked.connect(self.browse_stock_file)
        file_layout.addWidget(self.browse_file_btn)
        self.file_frame.setVisible(False)
        stock_layout.addWidget(self.file_frame)

        # 手动输入
        self.manual_frame = QFrame()
        manual_layout = QVBoxLayout(self.manual_frame)
        manual_layout.setContentsMargins(0, 0, 0, 0)
        manual_layout.addWidget(QLabel("输入股票代码（每行一个，支持纯数字或带市场后缀）:"))
        self.manual_edit = QTextEdit()
        self.manual_edit.setMaximumHeight(100)
        self.manual_edit.setPlaceholderText("000001.SZ 或 000001\n600000.SH 或 600000\n300750")
        manual_layout.addWidget(self.manual_edit)
        self.manual_frame.setVisible(False)
        stock_layout.addWidget(self.manual_frame)

        self.preset_radio.toggled.connect(self._on_method_changed)
        self.file_radio.toggled.connect(self._on_method_changed)
        self.manual_radio.toggled.connect(self._on_method_changed)
        layout.addWidget(stock_group)

        # ===== 数据周期设置 =====
        period_group = QGroupBox("数据周期设置")
        period_layout = QGridLayout(period_group)
        today = QDate.currentDate()

        self.period_1d_check = QCheckBox("日线 (1d)")
        self.period_1d_check.setChecked(True)
        period_layout.addWidget(self.period_1d_check, 0, 0)
        period_layout.addWidget(QLabel("开始:"), 0, 1)
        self.period_1d_start = QDateEdit()
        self.period_1d_start.setCalendarPopup(True)
        self.period_1d_start.setDate(today.addYears(-10))
        period_layout.addWidget(self.period_1d_start, 0, 2)
        period_layout.addWidget(QLabel("结束:"), 0, 3)
        self.period_1d_end = QDateEdit()
        self.period_1d_end.setCalendarPopup(True)
        self.period_1d_end.setDate(today)
        period_layout.addWidget(self.period_1d_end, 0, 4)

        self.period_1m_check = QCheckBox("1分钟 (1m)")
        self.period_1m_check.setChecked(True)
        period_layout.addWidget(self.period_1m_check, 1, 0)
        period_layout.addWidget(QLabel("开始:"), 1, 1)
        self.period_1m_start = QDateEdit()
        self.period_1m_start.setCalendarPopup(True)
        self.period_1m_start.setDate(today.addYears(-1))
        period_layout.addWidget(self.period_1m_start, 1, 2)
        period_layout.addWidget(QLabel("结束:"), 1, 3)
        self.period_1m_end = QDateEdit()
        self.period_1m_end.setCalendarPopup(True)
        self.period_1m_end.setDate(today)
        period_layout.addWidget(self.period_1m_end, 1, 4)

        self.period_5m_check = QCheckBox("5分钟 (5m)")
        self.period_5m_check.setChecked(False)
        period_layout.addWidget(self.period_5m_check, 2, 0)
        period_layout.addWidget(QLabel("开始:"), 2, 1)
        self.period_5m_start = QDateEdit()
        self.period_5m_start.setCalendarPopup(True)
        self.period_5m_start.setDate(today.addYears(-1))
        period_layout.addWidget(self.period_5m_start, 2, 2)
        period_layout.addWidget(QLabel("结束:"), 2, 3)
        self.period_5m_end = QDateEdit()
        self.period_5m_end.setCalendarPopup(True)
        self.period_5m_end.setDate(today)
        period_layout.addWidget(self.period_5m_end, 2, 4)

        layout.addWidget(period_group)

        # ===== 复权方式 =====
        adj_group = QGroupBox("复权方式（需 adj_factor 接口约2000积分；分钟线同样支持）")
        adj_layout = QHBoxLayout(adj_group)
        self.adj_none_check  = QCheckBox("不复权")
        self.adj_front_check = QCheckBox("前复权")
        self.adj_back_check  = QCheckBox("后复权")
        self.adj_none_check.setChecked(True)
        self.adj_front_check.setChecked(True)
        self.adj_back_check.setChecked(True)
        adj_layout.addWidget(self.adj_none_check)
        adj_layout.addWidget(self.adj_front_check)
        adj_layout.addWidget(self.adj_back_check)
        adj_layout.addStretch()
        layout.addWidget(adj_group)

        # ===== 进度信息 =====
        progress_group = QGroupBox("进度信息")
        progress_layout = QVBoxLayout(progress_group)
        self.progress_bar = QProgressBar()
        self.progress_bar.setFormat("%v/%m (%p%)")
        progress_layout.addWidget(self.progress_bar)
        status_layout = QVBoxLayout()
        self.import_status_label = QLabel("就绪")
        self.import_status_label.setWordWrap(True)
        status_layout.addWidget(self.import_status_label)
        self.import_eta_label = QLabel("预计剩余：--")
        self.import_eta_label.setWordWrap(True)
        status_layout.addWidget(self.import_eta_label)
        progress_layout.addLayout(status_layout)
        layout.addWidget(progress_group)

        # ===== 执行日志 =====
        log_group = QGroupBox("执行日志")
        log_layout = QVBoxLayout(log_group)
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        log_layout.addWidget(self.log_text)
        layout.addWidget(log_group)

        # ===== 按钮行 =====
        # 覆写选项（默认增量，勾选才强制覆写）
        overwrite_layout = QHBoxLayout()
        self.force_overwrite_check = QCheckBox("强制覆写已有数据（跳过增量检测，重新下载上方设定的全部时间范围）")
        self.force_overwrite_check.setChecked(False)
        overwrite_layout.addWidget(self.force_overwrite_check)
        overwrite_layout.addStretch()
        layout.addLayout(overwrite_layout)

        btn_layout = QHBoxLayout()
        self.start_btn = QPushButton("开始下载")
        self.start_btn.clicked.connect(self.start_import)
        btn_layout.addWidget(self.start_btn)

        self.stop_btn = QPushButton("停止")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_import)
        btn_layout.addWidget(self.stop_btn)

        btn_layout.addStretch()

        self.close_btn = QPushButton("关闭")
        self.close_btn.clicked.connect(self.close)
        btn_layout.addWidget(self.close_btn)

        layout.addLayout(btn_layout)

    # ------------------------------------------------------------------
    # 事件处理
    # ------------------------------------------------------------------

    def _on_method_changed(self):
        self.preset_frame.setVisible(self.preset_radio.isChecked())
        self.file_frame.setVisible(self.file_radio.isChecked())
        self.manual_frame.setVisible(self.manual_radio.isChecked())

    def browse_stock_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择股票列表文件", "", "CSV文件 (*.csv);;所有文件 (*.*)"
        )
        if file_path:
            self.file_path_edit.setText(file_path)

    def _normalize_stock_code_with_market(self, code: str) -> str:
        code = code.strip().upper()
        if '.' in code:
            parts = code.split('.')
            if len(parts) == 2 and parts[1] in ('SH', 'SZ', 'BJ'):
                return code
            if len(parts) == 2 and parts[0] in ('SH', 'SZ', 'BJ') and parts[1].isdigit():
                return f"{parts[1]}.{parts[0]}"
        if code.isdigit() and len(code) == 6:
            first = code[0]
            if first in ('6', '5', '9'):
                return f"{code}.SH"
            if first in ('0', '2', '3'):
                return f"{code}.SZ"
            if first in ('4', '8'):
                return f"{code}.BJ"
        return code

    def _read_stock_file(self, file_path: str) -> List[str]:
        stocks = []
        try:
            # 只读一次（header=None），根据首行内容判断是否有列名行，避免二次 I/O
            df = pd.read_csv(file_path, dtype=str, header=None, encoding='utf-8-sig')
            if df.empty or df.shape[1] == 0:
                return stocks
            first_cell = str(df.iloc[0, 0]).strip()
            if any(x in first_cell for x in ('.SH', '.SZ', '.BJ')):
                # 首行已是带市场后缀的代码，直接取第一列
                raw_stocks = df.iloc[:, 0].dropna().tolist()
            else:
                # 首行是列名；将首行提升为表头，其余为数据
                df.columns = [str(c).strip() for c in df.iloc[0]]
                df = df.iloc[1:].reset_index(drop=True)
                code_col = next(
                    (c for c in df.columns if '代码' in c or 'code' in c.lower()),
                    None,
                )
                raw_stocks = (
                    df[code_col].dropna().tolist() if code_col
                    else df.iloc[:, 0].dropna().tolist()
                )
            for code in raw_stocks:
                stocks.append(self._normalize_stock_code_with_market(code))
        except Exception as e:
            self._append_log(f"[错误] 读取文件失败: {e}")
        return stocks

    def get_stock_list(self) -> List[str]:
        stocks = []
        if self.preset_radio.isChecked():
            base_dirs = [
                os.path.dirname(os.path.dirname(__file__)),
                os.path.dirname(__file__),
            ]
            stock_list_dir = None
            for base in base_dirs:
                for subdir in ('stock_lists', 'data'):
                    candidate = os.path.join(base, subdir)
                    if os.path.exists(candidate):
                        stock_list_dir = candidate
                        break
                if stock_list_dir:
                    break
            if not stock_list_dir:
                QMessageBox.warning(self, "错误", "找不到股票列表目录")
                return []
            preset_files = {
                'all_a':  '沪深A股_股票列表.csv',
                'sh_a':   '上证A股_股票列表.csv',
                'sz_a':   '深证A股_股票列表.csv',
                'hs300':  '沪深300成分股_股票列表.csv',
                'sz50':   '上证50成分股_股票列表.csv',
                'zz500':  '中证500成分股_股票列表.csv',
                'cyb':    '创业板_股票列表.csv',
                'kcb':    '科创板_股票列表.csv',
                'hs_etf': '沪深ETF_成分股列表.csv',
                'hs_convertible_bonds': '沪深转债_列表.csv',
                't0_etf': 'T0型ETF.csv',
                'common_index': '指数_股票列表.csv',
            }
            data_dir_keys = {'hs_etf', 'hs_convertible_bonds', 't0_etf', 'common_index'}
            for key, cb in self.preset_checks.items():
                if not cb.isChecked() or key not in preset_files:
                    continue
                fname = preset_files[key]
                file_path = None
                search_dirs = (
                    [os.path.join(base, 'data') for base in base_dirs]
                    if key in data_dir_keys
                    else [stock_list_dir]
                    + [os.path.join(base, 'data') for base in base_dirs]
                )
                for d in search_dirs:
                    candidate = os.path.join(d, fname)
                    if os.path.exists(candidate):
                        file_path = candidate
                        break
                if file_path:
                    stocks.extend(self._read_stock_file(file_path))

        elif self.file_radio.isChecked():
            fp = self.file_path_edit.text().strip()
            if fp and os.path.exists(fp):
                stocks = self._read_stock_file(fp)
            else:
                QMessageBox.warning(self, "错误", "请选择有效的股票列表文件")
                return []

        elif self.manual_radio.isChecked():
            text = self.manual_edit.toPlainText().strip()
            for line in text.split('\n'):
                code = line.strip()
                if code:
                    stocks.append(self._normalize_stock_code_with_market(code))

        return list(set(stocks))

    def get_periods_config(self) -> List[dict]:
        """构建传给 TushareImportThread 的 periods 列表。"""
        periods = []
        do_none  = self.adj_none_check.isChecked()
        do_front = self.adj_front_check.isChecked()
        do_back  = self.adj_back_check.isChecked()

        if self.period_1d_check.isChecked():
            periods.append({
                'period':     '1d',
                'start_date': self.period_1d_start.date().toString("yyyyMMdd"),
                'end_date':   self.period_1d_end.date().toString("yyyyMMdd"),
                'adj_none':   do_none,
                'adj_front':  do_front,
                'adj_back':   do_back,
            })
        if self.period_1m_check.isChecked():
            periods.append({
                'period':     '1m',
                'start_date': self.period_1m_start.date().toString("yyyy-MM-dd") + " 09:00:00",
                'end_date':   self.period_1m_end.date().toString("yyyy-MM-dd")   + " 15:00:00",
                'adj_none':   do_none,
                'adj_front':  do_front,
                'adj_back':   do_back,
            })
        if self.period_5m_check.isChecked():
            periods.append({
                'period':     '5m',
                'start_date': self.period_5m_start.date().toString("yyyy-MM-dd") + " 09:00:00",
                'end_date':   self.period_5m_end.date().toString("yyyy-MM-dd")   + " 15:00:00",
                'adj_none':   do_none,
                'adj_front':  do_front,
                'adj_back':   do_back,
            })
        return periods

    def _append_log(self, msg: str):
        self.log_text.append(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}")
        self.log_text.verticalScrollBar().setValue(
            self.log_text.verticalScrollBar().maximum()
        )

    # ------------------------------------------------------------------
    # 导入逻辑
    # ------------------------------------------------------------------

    def _read_token(self) -> str:
        """从 QSettings 读取并解码 token（base64 混淆存储）。"""
        import base64
        from PyQt5.QtCore import QSettings
        settings  = QSettings('KHQuant', 'StockAnalyzer')
        token_b64 = settings.value('tushare_token', '')
        if not token_b64:
            return ''
        try:
            return base64.b64decode(token_b64.encode()).decode()
        except Exception:
            return token_b64  # 兼容未加密的旧值

    def _read_proxy(self) -> Tuple[bool, str, str]:
        from PyQt5.QtCore import QSettings
        settings  = QSettings('KHQuant', 'StockAnalyzer')
        use_proxy = settings.value('tushare_use_proxy', False, type=bool)
        proxy_url = settings.value('tushare_proxy_url', '')
        api_url   = settings.value('tushare_api_url', '')
        return use_proxy, proxy_url, api_url

    def start_import(self):
        self._close_after_stop = False
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self._import_start_time = datetime.now()
        self.import_eta_label.setText("预计剩余：--")

        # 读取 token
        token = self._read_token()
        if not token:
            QMessageBox.warning(self, "错误", "Token 未配置，请在【软件设置 → Tushare设置】中设置。")
            self.start_btn.setEnabled(True)
            self.stop_btn.setEnabled(False)
            return

        # 校验股票列表
        stock_list = self.get_stock_list()
        if not stock_list:
            QMessageBox.warning(self, "错误", "股票列表为空，请至少选择或输入一只股票。")
            self.start_btn.setEnabled(True)
            self.stop_btn.setEnabled(False)
            return

        # 校验周期
        periods = self.get_periods_config()
        if not periods:
            QMessageBox.warning(self, "错误", "请至少勾选一个数据周期。")
            self.start_btn.setEnabled(True)
            self.stop_btn.setEnabled(False)
            return

        # 校验复权（三选一，至少要勾一种）
        if not any([
            self.adj_none_check.isChecked(),
            self.adj_front_check.isChecked(),
            self.adj_back_check.isChecked(),
        ]):
            QMessageBox.warning(self, "错误", "请至少勾选一种复权方式（不复权 / 前复权 / 后复权）。")
            self.start_btn.setEnabled(True)
            self.stop_btn.setEnabled(False)
            return

        use_proxy, proxy_url, api_url = self._read_proxy()
        data_root = getattr(self.manager, 'data_root', None) or ''

        self.log_text.clear()
        self.progress_bar.setValue(0)
        self._append_log(f"开始下载，股票 {len(stock_list)} 只，周期 {[p['period'] for p in periods]}")

        # 导入前先释放当前进程已持有的 DuckDB 连接，避免线程启动后写入时撞锁。
        try:
            if hasattr(self.manager, 'close_all_no_checkpoint'):
                self.manager.close_all_no_checkpoint()
            elif hasattr(self.manager, 'close_all'):
                self.manager.close_all()
        except Exception as e:
            self._append_log(f"[警告] 导入前释放数据库连接失败: {e}")

        from .tushare_import_worker import TushareImportThread
        self.import_thread = TushareImportThread(
            token=token,
            use_proxy=use_proxy,
            proxy_url=proxy_url,
            api_url=api_url,
            stock_list=stock_list,
            periods=periods,
            manager=self.manager,
            force_overwrite=self.force_overwrite_check.isChecked(),
            parent=self,
        )
        self.import_thread.progress.connect(self._on_progress)
        self.import_thread.status.connect(self.import_status_label.setText)
        self.import_thread.log.connect(self._append_log)
        self.import_thread.finished.connect(self._on_finished)
        self.import_thread.start()

    def is_import_running(self) -> bool:
        """返回后台下载线程是否仍在运行。"""
        try:
            return bool(self.import_thread and self.import_thread.isRunning())
        except RuntimeError:
            self.import_thread = None
            return False

    def request_close_after_stop(self):
        """请求线程停止，并在真正退出后自动关闭窗口。"""
        if not self.is_import_running():
            self.close()
            return

        self._close_after_stop = True
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(False)
        self.close_btn.setEnabled(False)
        self.import_status_label.setText("正在停止下载，线程退出后自动关闭...")
        self.import_eta_label.setText("预计剩余：--")
        self._append_log("正在停止下载，等待当前请求结束后自动关闭窗口...")
        try:
            self.import_thread.stop()
        except Exception:
            pass
        self.hide()

    def stop_import(self):
        if self.import_thread and self.import_thread.isRunning():
            self.import_thread.stop()
            self._append_log("已发送停止信号，等待当前任务完成...")
            # 注意：start_btn 由 _on_finished 信号在线程真正结束时重新启用
            # 此处不立即启用，防止旧线程未退出时重复启动
        else:
            self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.import_eta_label.setText("预计剩余：--")

    def closeEvent(self, event):
        """关闭前检查线程状态，防止线程仍在运行时销毁对话框导致崩溃。"""
        if self.is_import_running():
            reply = QMessageBox.question(
                self, "确认关闭",
                "数据下载正在进行中，确定要关闭吗？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            if reply == QMessageBox.Yes:
                self.request_close_after_stop()
                event.ignore()
            else:
                event.ignore()
        else:
            event.accept()

    def _on_progress(self, completed: int, total: int, requests: int = 0, recent_requests: int = 0):
        if total > 0:
            self.progress_bar.setMaximum(total)
            self.progress_bar.setValue(completed)
            # 更新 ETA 和完成比例
            if self._import_start_time:
                elapsed = (datetime.now() - self._import_start_time).total_seconds()
                
                # 如果运行时间不足1分钟，推算每分钟速率；否则直接使用最近一分钟的真实请求数
                if elapsed < 60 and elapsed > 0:
                    req_per_min = (requests / elapsed) * 60
                else:
                    req_per_min = recent_requests
                
                if completed > 0:
                    eta_sec = elapsed / completed * (total - completed)
                    mins, secs = divmod(int(eta_sec), 60)
                    if mins >= 60:
                        hours, mins = divmod(mins, 60)
                        eta_str = f"{hours}小时{mins}分{secs:02d}秒"
                    else:
                        eta_str = f"{mins}分{secs:02d}秒"
                        
                    self.import_eta_label.setText(f"进度：{completed}/{total} | 请求数：{requests} ({req_per_min:.1f}次/分) | 预计剩余：{eta_str}")
                else:
                    self.import_eta_label.setText(f"进度：0/{total} | 请求数：{requests} ({req_per_min:.1f}次/分) | 预计剩余：计算中...")

    def _on_finished(self, ok: bool, summary: str):
        thread = self.import_thread
        self.import_thread = None

        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.import_eta_label.setText("已完成")
        self._append_log(f"{'[完成]' if ok else '[部分失败]'} {summary}")
        if self._close_after_stop:
            self._close_after_stop = False
            if thread:
                try:
                    thread.deleteLater()
                except Exception:
                    pass
            QTimer.singleShot(0, self.close)
            return

        if ok:
            QMessageBox.information(self, "完成", summary)
        else:
            QMessageBox.warning(self, "部分失败", summary)

        if thread:
            try:
                thread.deleteLater()
            except Exception:
                pass


def main():
    """主函数"""
    app = QApplication(sys.argv)

    # 设置样式
    app.setStyle('Fusion')

    # 获取命令行参数中的数据目录
    data_root = None
    if len(sys.argv) > 1:
        data_root = sys.argv[1]

    viewer = DuckDBViewer(data_root=data_root)
    viewer.show()

    sys.exit(app.exec_())


if __name__ == '__main__':
    main()
