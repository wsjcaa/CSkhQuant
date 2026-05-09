# -*- coding: utf-8 -*-
"""
DolphinDB 数据管理主窗口：与 DuckDB 数据管理界面并列的独立实现，
使用 DolphinDataManager + DolphinDB 服务端，不复用 DuckDBViewer。
"""
from __future__ import annotations

import logging
import os
from typing import Optional

from PyQt5.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QTableView,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QComboBox,
    QDateEdit,
    QTextEdit,
    QFileDialog,
    QMessageBox,
    QProgressBar,
    QStatusBar,
    QTabWidget,
    QHeaderView,
    QAbstractItemView,
    QMenu,
    QAction,
    QToolBar,
    QGridLayout,
    QSpinBox,
    QDesktopWidget,
)
from PyQt5.QtCore import Qt, QDate, QTimer, QSettings
from PyQt5.QtGui import QFont, QIcon

from khUiScale import get_ui_font_scale

from dolphindb_storage.dolphin_data_manager import DolphinDataManager

from duckdb_storage.viewer import (
    PandasModel,
    DataLoadThread,
    ScanThread,
    WalRepairThread,
    DataIntegrityDialog,
    MiniQMTImportDialog,
    BaoStockImportDialog,
    TushareImportDialog,
    WrapHeaderView,
)

logger = logging.getLogger(__name__)


class DolphinDBDataViewer(QMainWindow):
    """DolphinDB 数据管理（独立窗口）。"""

    def __init__(self, dolphindb_flat: dict, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.Window)
        self.setAttribute(Qt.WA_DeleteOnClose)

        self._dolphindb_flat = dict(dolphindb_flat or {})
        self.manager: Optional[DolphinDataManager] = None
        self.current_stock = None
        self.current_period = "1d"
        self.import_dialog = None
        self.baostock_import_dialog = None
        self.tushare_import_dialog = None
        self._pending_close_after_tushare_stop = False
        self.font_scale = get_ui_font_scale()
        self._base_style_raw = None
        self.wal_repair_thread = None
        self.scheduled_sync_window = None
        self.scan_thread = None

        self.manager = DolphinDataManager(self._dolphindb_flat)

        self.init_ui()
        self._set_dark_titlebar()
        self.path_edit.setText(self.manager.data_root)
        self.refresh_stock_list()
        self.statusBar.showMessage(f"已连接 DolphinDB: {self.manager.display_uri()}")

        QTimer.singleShot(0, lambda: self.apply_ui_scale(self.font_scale))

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
                    sizeof(c_int),
                )
                caption_color = DWORD(0x333333)
                windll.dwmapi.DwmSetWindowAttribute(
                    int(self.winId()),
                    DWMWA_CAPTION_COLOR,
                    byref(caption_color),
                    sizeof(caption_color),
                )
        except Exception as e:
            logging.debug("设置暗色标题栏失败: %s", e)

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
            flags=re.IGNORECASE,
        )

    def apply_ui_scale(self, scale=None):
        if scale is None:
            scale = get_ui_font_scale()
        self.font_scale = scale
        base_style = self._base_style_raw or ""
        self.setStyleSheet(self._scale_stylesheet(base_style, self.font_scale))

    def init_ui(self):
        self.setWindowTitle("看海数据管理模块")
        desktop = QDesktopWidget()
        screen_rect = desktop.availableGeometry(desktop.primaryScreen())
        window_width = int(screen_rect.width() * 2 / 3)
        window_height = int(screen_rect.height() * 2 / 3)
        x = (screen_rect.width() - window_width) // 2
        y = (screen_rect.height() - window_height) // 2
        self.setGeometry(x, y, window_width, window_height)

        icon_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "icons", "stock_icon.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        else:
            icon_path_png = os.path.join(
                os.path.dirname(os.path.dirname(__file__)), "icons", "stock_icon.png"
            )
            if os.path.exists(icon_path_png):
                self.setWindowIcon(QIcon(icon_path_png))

        self._base_style_raw = """
            QMainWindow, QWidget { background-color: #333333; color: #e8e8e8; font-size: 14px; }
            QLabel { color: #e8e8e8; font-size: 14px; }
            QLineEdit, QTextEdit { background-color: #404040; color: #e8e8e8; border: 1px solid #4d4d4d;
                border-radius: 4px; padding: 5px; font-size: 14px; }
            QPushButton { background-color: #0078d4; color: white; border: none; border-radius: 4px;
                padding: 8px 16px; font-size: 14px; font-weight: bold; }
            QPushButton:hover { background-color: #106ebe; }
            QPushButton:pressed { background-color: #005a9e; }
            QPushButton:disabled { background-color: #555555; color: #888888; }
            QComboBox { background-color: #404040; color: #e8e8e8; border: 1px solid #4d4d4d;
                border-radius: 4px; padding: 5px; font-size: 14px; }
            QTreeWidget, QTableView { background-color: #333333; alternate-background-color: #383838;
                color: #e8e8e8; border: 1px solid #404040; gridline-color: #404040; font-size: 14px; }
            QHeaderView::section { background-color: #404040; color: #e8e8e8; border: none;
                border-right: 1px solid #4d4d4d; border-bottom: 1px solid #4d4d4d; padding: 8px;
                font-weight: bold; font-size: 14px; }
            QGroupBox { background-color: #333333; border: 1px solid #404040; border-radius: 6px;
                margin-top: 1em; padding-top: 1em; color: #e8e8e8; font-size: 14px; }
            QProgressBar { background-color: #404040; border: 1px solid #4d4d4d; border-radius: 4px;
                text-align: center; color: #e8e8e8; font-size: 14px; }
            QProgressBar::chunk { background-color: #0078d4; }
            QStatusBar { background-color: #333333; color: #e8e8e8; border-top: 1px solid #404040; font-size: 14px; }
            QToolBar { background-color: #333333; border: none; border-bottom: 1px solid #404040; spacing: 3px; padding: 5px; }
            QToolButton { background-color: #505050; color: #e8e8e8; border: none; border-radius: 4px;
                padding: 8px 16px; margin: 2px; font-weight: bold; font-size: 14px; }
            QTabWidget::pane { border: 1px solid #404040; background-color: #333333; }
            QTabBar::tab { background-color: #404040; color: #e8e8e8; padding: 8px 16px; margin-right: 2px;
                border-top-left-radius: 4px; border-top-right-radius: 4px; font-size: 14px; }
            QTabBar::tab:selected { background-color: #333333; border-bottom: 2px solid #007acc; }
            QSpinBox, QDateEdit { background-color: #404040; color: #e8e8e8; border: 1px solid #4d4d4d;
                border-radius: 4px; padding: 5px; font-size: 14px; }
        """
        self.setStyleSheet(self._base_style_raw)

        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(5, 5, 5, 5)

        self._create_toolbar()

        top_layout = QHBoxLayout()
        top_layout.addWidget(QLabel("数据目录:"))
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("选择或输入DolphinDB数据目录...")
        self.path_edit.setReadOnly(True)
        top_layout.addWidget(self.path_edit, 1)
        self.browse_btn = QPushButton("浏览...")
        self.browse_btn.clicked.connect(self.browse_workspace)
        top_layout.addWidget(self.browse_btn)
        main_layout.addLayout(top_layout)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self._create_left_panel())
        splitter.addWidget(self._create_right_panel())
        splitter.setSizes([300, 1100])
        main_layout.addWidget(splitter, 1)

        self.statusBar = QStatusBar()
        self.setStatusBar(self.statusBar)
        self.progress_bar = QProgressBar()
        self.progress_bar.setMaximumWidth(200)
        self.progress_bar.setVisible(False)
        self.statusBar.addPermanentWidget(self.progress_bar)
        self.statusBar.showMessage("就绪")

    def _create_toolbar(self):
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
        self.schedule_action = QAction("定时补充", self)
        self.schedule_action.setToolTip("打开定时数据补充模块")
        self.schedule_action.triggered.connect(self.open_scheduled_sync)
        toolbar.addAction(self.schedule_action)
        schedule_btn = toolbar.widgetForAction(self.schedule_action)
        if schedule_btn:
            schedule_btn.setStyleSheet(
                """
                QToolButton { background-color: #e67e22; color: white; border: none; border-radius: 4px;
                    padding: 8px 16px; margin: 2px; font-weight: bold; font-size: 14px; }
                QToolButton:hover { background-color: #f39c12; }
                QToolButton:pressed { background-color: #d35400; }
                """
            )
        toolbar.addSeparator()
        stats_action = QAction("统计信息", self)
        stats_action.triggered.connect(self.show_statistics)
        toolbar.addAction(stats_action)
        wal_repair_action = QAction("WAL修复", self)
        wal_repair_action.setToolTip("检测并修复本地数据库WAL错误")
        wal_repair_action.triggered.connect(self.run_wal_repair)
        toolbar.addAction(wal_repair_action)

    def _create_left_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        search_layout = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索股票代码...")
        self.search_edit.textChanged.connect(self.filter_stock_list)
        search_layout.addWidget(self.search_edit)
        layout.addLayout(search_layout)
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
        self.stock_tree = QTreeWidget()
        self.stock_tree.setHeaderLabels(["股票/市场", "记录数"])
        self.stock_tree.setColumnWidth(0, 200)
        self.stock_tree.itemClicked.connect(self.on_stock_selected)
        self.stock_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.stock_tree.customContextMenuRequested.connect(self.show_tree_context_menu)
        layout.addWidget(self.stock_tree)
        self.stats_label = QLabel("股票数: 0")
        layout.addWidget(self.stats_label)
        return panel

    def _create_right_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        query_group = QGroupBox("查询条件")
        query_layout = QGridLayout(query_group)
        query_layout.addWidget(QLabel("股票代码:"), 0, 0)
        self.stock_code_label = QLabel("-")
        self.stock_code_label.setFont(QFont("Arial", 12, QFont.Bold))
        query_layout.addWidget(self.stock_code_label, 0, 1)
        query_layout.addWidget(QLabel("周期:"), 0, 2)
        self.period_combo = QComboBox()
        self.period_combo.addItems(["1d", "1m", "5m", "tick"])
        self.period_combo.currentTextChanged.connect(self.on_period_changed)
        query_layout.addWidget(self.period_combo, 0, 3)
        query_layout.addWidget(QLabel("开始日期:"), 1, 0)
        self.start_date = QDateEdit()
        self.start_date.setCalendarPopup(True)
        self.start_date.setDate(QDate.currentDate().addYears(-1))
        query_layout.addWidget(self.start_date, 1, 1)
        query_layout.addWidget(QLabel("结束日期:"), 1, 2)
        self.end_date = QDateEdit()
        self.end_date.setCalendarPopup(True)
        self.end_date.setDate(QDate.currentDate())
        query_layout.addWidget(self.end_date, 1, 3)
        self.query_btn = QPushButton("查询")
        self.query_btn.clicked.connect(self.query_data)
        query_layout.addWidget(self.query_btn, 1, 4)
        self.integrity_btn = QPushButton("数据完整性检查")
        self.integrity_btn.clicked.connect(self.check_data_integrity)
        query_layout.addWidget(self.integrity_btn, 1, 5)
        self.export_btn = QPushButton("导出CSV")
        self.export_btn.clicked.connect(self.export_to_csv)
        query_layout.addWidget(self.export_btn, 1, 6)
        query_layout.addWidget(QLabel("限制:"), 0, 4)
        self.limit_spin = QSpinBox()
        self.limit_spin.setRange(100, 10000000)
        self.limit_spin.setValue(10000)
        self.limit_spin.setSingleStep(1000)
        query_layout.addWidget(self.limit_spin, 0, 5, 1, 2)
        layout.addWidget(query_group)

        self.tab_widget = QTabWidget()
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
        self.data_info_label = QLabel("加载数据后显示信息")
        table_layout.addWidget(self.data_info_label)
        self.tab_widget.addTab(table_tab, "数据表格")

        sql_tab = QWidget()
        sql_layout = QVBoxLayout(sql_tab)
        sql_layout.addWidget(QLabel("SQL查询 (针对当前选中股票的数据库):"))
        self.sql_edit = QTextEdit()
        self.sql_edit.setMaximumHeight(100)
        self.sql_edit.setPlaceholderText(
            "输入 DolphinDB 脚本，例如:\n"
            "t=loadTable(\"dfs://库路径\",`表名); SELECT * FROM t WHERE string(code)==\"{STOCK}\" LIMIT 100\n"
            "提示: 可使用 {STOCK} 占位符代表当前股票代码"
        )
        sql_layout.addWidget(self.sql_edit)
        btn_layout = QHBoxLayout()
        self.exec_sql_btn = QPushButton("执行SQL")
        self.exec_sql_btn.clicked.connect(self.execute_sql)
        btn_layout.addWidget(self.exec_sql_btn)
        btn_layout.addStretch()
        sql_layout.addLayout(btn_layout)
        self.sql_table = QTableView()
        self.sql_model = PandasModel()
        self.sql_table.setModel(self.sql_model)
        self.sql_table.setAlternatingRowColors(True)
        self.sql_table.setHorizontalHeader(WrapHeaderView(Qt.Horizontal, self.sql_table))
        self.sql_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        sql_layout.addWidget(self.sql_table, 1)
        self.sql_info_label = QLabel("")
        sql_layout.addWidget(self.sql_info_label)
        self.tab_widget.addTab(sql_tab, "SQL查询")

        layout.addWidget(self.tab_widget, 1)
        return panel

    def browse_workspace(self):
        path = QFileDialog.getExistingDirectory(
            self,
            "选择DolphinDB数据目录",
            self.manager.data_root if self.manager else os.path.expanduser("~"),
        )
        if path and self.manager:
            self.manager.set_workspace_root(path)
            self.path_edit.setText(path)
            self.statusBar.showMessage(f"已加载数据目录: {path}")

    def on_refresh_clicked(self):
        if not self.manager:
            QMessageBox.warning(self, "提示", "请先加载数据目录")
            return
        try:
            if getattr(self.manager, "_metadata_conn", None):
                try:
                    self.manager._metadata_conn.close()
                except Exception:
                    pass
                self.manager._metadata_conn = None
            self.manager._init_metadata_db()
            self.refresh_stock_list()
            self.statusBar.showMessage("股票列表已刷新")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"刷新失败:\n{e}")

    def refresh_stock_list(self):
        if not self.manager:
            return
        self.stock_tree.clear()
        market_filter = self.market_combo.currentText()
        period_filter = self.filter_period_combo.currentText()
        market = None if market_filter == "全部" else market_filter
        period = None if period_filter == "全部" else period_filter
        stocks = self.manager.get_available_stocks(period=period, market=market)
        get_stock_name_func = None
        try:
            import sys

            parent_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            if parent_dir not in sys.path:
                sys.path.insert(0, parent_dir)
            import khQTTools

            get_stock_name_func = khQTTools.get_stock_name
        except Exception:
            pass
        market_groups = {"SH": [], "SZ": [], "BJ": []}
        for stock in stocks:
            if "." in stock:
                _, m = stock.split(".")
                if m in market_groups:
                    market_groups[m].append(stock)
        search_text = self.search_edit.text().strip().upper()
        total_count = 0
        for market_name, stock_list in market_groups.items():
            if market is not None and market != market_name:
                continue
            if not stock_list:
                continue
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
                stock_name = get_stock_name_func(stock_code) if get_stock_name_func else ""
                display_text = f"{stock_code} {stock_name}" if stock_name else stock_code
                stock_item = QTreeWidgetItem([display_text, "点击查看"])
                stock_item.setData(0, Qt.UserRole, stock_code)
                market_item.addChild(stock_item)
                total_count += 1
            self.stock_tree.addTopLevelItem(market_item)
        self.stats_label.setText(f"股票数: {total_count}")

    def filter_stock_list(self):
        self.refresh_stock_list()

    def on_stock_selected(self, item: QTreeWidgetItem, column: int):
        stock_code = item.data(0, Qt.UserRole)
        if stock_code:
            self.current_stock = stock_code
            try:
                import khQTTools

                display_text = khQTTools.get_stock_display(stock_code)
            except Exception:
                display_text = stock_code
            self.stock_code_label.setText(display_text)
            try:
                stock_db = self.manager.get_stock_db(stock_code)
                counts = stock_db.get_all_counts()
                count_str = f"1d:{counts.get('1d', 0)} 1m:{counts.get('1m', 0)} 5m:{counts.get('5m', 0)}"
                item.setText(1, count_str)
            except Exception:
                item.setText(1, "加载失败")
            self.query_data()

    def on_period_changed(self, period: str):
        self.current_period = period
        if self.current_stock:
            self.query_data()

    def query_data(self):
        if not self.manager or not self.current_stock:
            return
        start = self.start_date.date().toString("yyyyMMdd")
        end = self.end_date.date().toString("yyyyMMdd")
        period = self.period_combo.currentText()
        self.statusBar.showMessage(f"正在查询 {self.current_stock} {period} 数据...")
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self.load_thread = DataLoadThread(self.manager, self.current_stock, period, start, end)
        self.load_thread.finished.connect(self.on_data_loaded)
        self.load_thread.error.connect(self.on_load_error)
        self.load_thread.progress.connect(self.progress_bar.setValue)
        self.load_thread.start()

    def on_data_loaded(self, df):
        self.progress_bar.setVisible(False)
        limit = self.limit_spin.value()
        display_df = df.tail(limit) if len(df) > limit else df
        self.data_model.update_data(display_df)
        info = f"共 {len(df)} 条记录"
        if len(df) > limit:
            info += f" (显示最近 {limit} 条)"
        if len(df) > 0 and "time" in df.columns:
            info += f" | 时间范围: {df['time'].min()} ~ {df['time'].max()}"
        self.data_info_label.setText(info)
        self.statusBar.showMessage(f"查询完成: {len(df)} 条记录")

    def on_load_error(self, error: str):
        self.progress_bar.setVisible(False)
        QMessageBox.warning(self, "查询错误", error)
        self.statusBar.showMessage(f"查询失败: {error}")

    def check_data_integrity(self):
        if not self.manager or not self.current_stock:
            QMessageBox.warning(self, "提示", "请先选择股票并查询数据")
            return
        period = self.period_combo.currentText()
        start_date_str = self.start_date.date().toString("yyyy-MM-dd")
        end_date_str = self.end_date.date().toString("yyyy-MM-dd")
        dialog = DataIntegrityDialog(
            self.manager, self.current_stock, period, start_date_str, end_date_str, self
        )
        dialog.exec_()

    def execute_sql(self):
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
        item = self.stock_tree.itemAt(pos)
        if not item:
            return
        stock_code = item.data(0, Qt.UserRole)
        if not stock_code:
            return
        menu = QMenu(self)
        menu.addAction("查看数据").triggered.connect(lambda: self.on_stock_selected(item, 0))
        menu.addAction("导出CSV").triggered.connect(lambda: self.export_stock_data(stock_code))
        menu.addSeparator()
        menu.addAction("删除数据").triggered.connect(lambda: self.delete_stock_data(stock_code))
        menu.exec_(self.stock_tree.mapToGlobal(pos))

    def export_stock_data(self, stock_code: str):
        if not self.manager:
            return
        period = self.period_combo.currentText()
        file_path, _ = QFileDialog.getSaveFileName(
            self, "导出CSV", f"{stock_code}_{period}.csv", "CSV文件 (*.csv)"
        )
        if file_path:
            df = self.manager.get_kline_data(stock_code, period)
            df.to_csv(file_path, index=False, encoding="utf-8-sig")
            QMessageBox.information(self, "导出成功", f"已导出 {len(df)} 条记录到:\n{file_path}")

    def export_to_csv(self):
        if not self.manager or not self.current_stock:
            QMessageBox.warning(self, "提示", "请先查询数据")
            return
        if self.data_model._df is None or self.data_model._df.empty:
            QMessageBox.warning(self, "提示", "没有可导出的数据")
            return
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "导出CSV",
            f"{self.current_stock}_{self.current_period}.csv",
            "CSV文件 (*.csv)",
        )
        if file_path:
            self.data_model._df.to_csv(file_path, index=False, encoding="utf-8-sig")
            QMessageBox.information(
                self, "导出成功", f"已导出 {len(self.data_model._df)} 条记录到:\n{file_path}"
            )

    def delete_stock_data(self, stock_code: str):
        reply = QMessageBox.question(
            self,
            "确认删除",
            f"确定要删除 {stock_code} 的所有数据吗?\n此操作不可恢复!",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        try:
            self.manager.purge_stock(stock_code)
            self._remove_stock_from_tree(stock_code)
            QMessageBox.information(self, "删除成功", f"已删除 {stock_code} 的数据")
        except Exception as e:
            QMessageBox.warning(self, "删除失败", str(e))

    def _remove_stock_from_tree(self, stock_code: str):
        for i in range(self.stock_tree.topLevelItemCount()):
            market_item = self.stock_tree.topLevelItem(i)
            for j in range(market_item.childCount()):
                stock_item = market_item.child(j)
                if stock_item.data(0, Qt.UserRole) == stock_code:
                    market_item.removeChild(stock_item)
                    if market_item.childCount() == 0:
                        market_item.setText(0, f"{market_item.text(0).split('(')[0]} (0)")
                    else:
                        market_name = market_item.text(0).split("(")[0].strip()
                        market_item.setText(0, f"{market_name} ({market_item.childCount()})")
                    return

    def scan_data_directory(self):
        if not self.manager:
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
        self.progress_bar.setVisible(False)
        self.refresh_stock_list()
        self.statusBar.showMessage("扫描完成")

    def on_scan_error(self, error: str):
        self.progress_bar.setVisible(False)
        QMessageBox.warning(self, "扫描错误", error)

    def show_statistics(self):
        if not self.manager:
            return
        stats = self.manager.get_statistics()
        msg = f"""数据目录统计信息

数据路径: {stats['data_root']}
总股票数: {stats['total_stocks']}
总大小: {stats['total_size_mb']} MB

各市场:
"""
        for market, info in stats["markets"].items():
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
        path = QFileDialog.getExistingDirectory(
            self, "选择本地 DuckDB 数据根目录（含 SH/SZ/BJ 子目录）", os.path.expanduser("~")
        )
        if not path:
            return
        confirm = QMessageBox.question(
            self,
            "确认修复",
            f"将对目录下的 DuckDB 文件执行 WAL 修复:\n{path}\n是否继续？",
            QMessageBox.Yes | QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        self.statusBar.showMessage("正在执行 WAL 修复...")
        self.wal_repair_thread = WalRepairThread(path)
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
            f"失败: {len(result.get('failed', []))}"
        )
        QMessageBox.information(self, "WAL修复结果", msg)

    def _on_wal_repair_error(self, error: str):
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setVisible(False)
        self.statusBar.showMessage("WAL修复失败")
        QMessageBox.warning(self, "WAL修复失败", error)

    def open_scheduled_sync(self):
        try:
            try:
                import sys

                parent_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                if parent_dir not in sys.path:
                    sys.path.insert(0, parent_dir)
                from GUIScheduledDataSync import ScheduledDataSyncWindow
            except ImportError as e:
                QMessageBox.warning(self, "错误", f"无法导入定时补充模块: {e}")
                return

            data_root = self.manager.data_root if self.manager else None
            self.scheduled_sync_window = ScheduledDataSyncWindow(
                data_root=data_root, manager=self.manager, parent=self
            )
            if hasattr(self.scheduled_sync_window, "apply_ui_scale"):
                self.scheduled_sync_window.apply_ui_scale(
                    get_ui_font_scale(getattr(self.parent(), "settings", None))
                )
            self.scheduled_sync_window.show()
        except Exception as e:
            import traceback

            QMessageBox.critical(self, "错误", f"打开定时补充窗口失败:\n{e}\n{traceback.format_exc()}")

    def show_import_dialog(self):
        if not self.manager:
            QMessageBox.warning(self, "提示", "请先加载数据目录")
            return
        if self.import_dialog:
            try:
                if self.import_dialog.isVisible():
                    self.import_dialog.raise_()
                    self.import_dialog.activateWindow()
                    return
            except RuntimeError:
                self.import_dialog = None
        self.import_dialog = MiniQMTImportDialog(self.manager, self)
        self.import_dialog.destroyed.connect(lambda: setattr(self, "import_dialog", None))
        if hasattr(self.import_dialog, "apply_ui_scale"):
            self.import_dialog.apply_ui_scale(
                get_ui_font_scale(getattr(self.parent(), "settings", None))
            )
        self.import_dialog.show()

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
        self.baostock_import_dialog.destroyed.connect(
            lambda: setattr(self, "baostock_import_dialog", None)
        )
        if hasattr(self.baostock_import_dialog, "apply_ui_scale"):
            self.baostock_import_dialog.apply_ui_scale(
                get_ui_font_scale(getattr(self.parent(), "settings", None))
            )
        self.baostock_import_dialog.show()

    def show_tushare_import_dialog(self):
        if not self.manager:
            QMessageBox.warning(self, "提示", "请先加载数据目录")
            return
        settings = QSettings("KHQuant", "StockAnalyzer")
        if not settings.value("tushare_token", ""):
            QMessageBox.warning(
                self,
                "未配置Token",
                "请先在【软件设置 → Tushare设置】中填写 Tushare Token。",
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
            lambda: setattr(self, "tushare_import_dialog", None)
        )
        if hasattr(self.tushare_import_dialog, "apply_ui_scale"):
            self.tushare_import_dialog.apply_ui_scale(
                get_ui_font_scale(getattr(self.parent(), "settings", None))
            )
        self.tushare_import_dialog.show()

    def closeEvent(self, event):
        if self.tushare_import_dialog:
            try:
                if self.tushare_import_dialog.is_import_running():
                    if self._pending_close_after_tushare_stop:
                        event.ignore()
                        return
                    reply = QMessageBox.question(
                        self,
                        "确认关闭",
                        "Tushare 数据下载正在进行中，确定要关闭数据管理模块吗？",
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.No,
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
        self._pending_close_after_tushare_stop = False
        self.close()
