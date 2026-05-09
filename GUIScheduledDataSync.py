# -*- coding: utf-8 -*-
"""
GUIScheduledDataSync.py - 定时数据补充模块

功能：
1. 股票池选择（预设板块）
2. 周期选择（1d, 1m, 5m, tick）
3. 定时补充当天数据（默认15:30）
4. 日志显示
5. 开始定时 / 立即执行一次
6. 最小化到系统托盘
7. 可脱离主程序独立运行
"""

import sys
import os
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Set

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QGroupBox, QCheckBox, QGridLayout, QTextEdit, QPushButton,
    QProgressBar, QLabel, QTimeEdit, QMessageBox, QSystemTrayIcon,
    QMenu, QAction, QSplitter, QStatusBar, QFrame,
    QSizePolicy
)
from PyQt5.QtCore import Qt, QSettings, QThread, pyqtSignal, QTime, QTimer
from PyQt5.QtGui import QIcon, QFont, QTextCursor, QFontMetrics
from khUiScale import get_ui_font_scale

import pandas as pd

# 设置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# 添加父目录到路径
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

# 导入DuckDB模块
try:
    from duckdb_storage.manager import DuckDBManager
    from duckdb_storage.import_worker import MultiProcessImporter, dict_to_dataframe
except ImportError as e:
    logging.error(f"无法导入DuckDB模块: {e}")
    DuckDBManager = None
    MultiProcessImporter = None

# region agent log: debug-mode NDJSON helper
def _agent_debug_log(hypothesis_id: str, location: str, message: str, data: dict = None, run_id: str = "pre-fix") -> None:
    """轻量级调试日志，写入 NDJSON 文件，不影响正常逻辑"""
    try:
        import json
        import time

        ts = int(time.time() * 1000)
        payload = {
            "id": f"log_{ts}",
            "timestamp": ts,
            "location": location,
            "message": message,
            "data": data or {},
            "runId": run_id,
            "hypothesisId": hypothesis_id,
        }
        with open(r"i:\qmt5\code\.cursor\debug.log", "a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")
    except Exception:
        # 调试日志绝不能影响主流程
        pass
# endregion

# 导入交易日判断
try:
    from khQTTools import is_trade_day
except ImportError:
    def is_trade_day(date_str):
        """简单判断是否为工作日"""
        try:
            if '-' in date_str:
                dt = datetime.strptime(date_str, '%Y-%m-%d')
            else:
                dt = datetime.strptime(date_str, '%Y%m%d')
            return dt.weekday() < 5
        except:
            return False

# 预设板块定义
PRESET_SECTORS = [
    ('沪深A股', '沪深A股_股票列表.csv', 'all_a'),
    ('上证A股', '上证A股_股票列表.csv', 'sh_a'),
    ('深证A股', '深证A股_股票列表.csv', 'sz_a'),
    ('沪深300', '沪深300成分股_股票列表.csv', 'hs300'),
    ('上证50', '上证50成分股_股票列表.csv', 'sz50'),
    ('中证500', '中证500成分股_股票列表.csv', 'zz500'),
    ('创业板', '创业板_股票列表.csv', 'gem'),
    ('科创板', '科创板_股票列表.csv', 'star'),
    ('沪深ETF', '沪深ETF_成分股列表.csv', 'etf'),
    ('沪深转债', '沪深转债_列表.csv', 'bond'),
    ('T0型ETF', 'T0型ETF.csv', 't0'),
    ('指数', '指数_股票列表.csv', 'index'),
]


class DailySyncThread(QThread):
    """当天数据补充线程"""

    # 信号定义
    log_message = pyqtSignal(str)
    progress_update = pyqtSignal(int, int, str)  # (当前, 总数, 消息)
    time_remaining = pyqtSignal(int)  # 剩余秒数
    finished_signal = pyqtSignal(dict)  # 完成结果
    error_signal = pyqtSignal(str)

    def __init__(self, manager: DuckDBManager, stocks: List[str],
                 periods: List[str], dividend_types: Optional[List[str]] = None, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.stocks = stocks
        self.periods = periods
        self.dividend_types = dividend_types or []
        self._stop_flag = False
        self._start_time = None
        self._tasks_completed = 0
        self._total_tasks = 0

    def stop(self):
        self._stop_flag = True

    def _estimate_remaining_time(self):
        """估算剩余时间"""
        if self._tasks_completed == 0 or self._start_time is None:
            return -1  # 无法估算
        elapsed = (datetime.now() - self._start_time).total_seconds()
        if elapsed <= 0:
            return -1
        avg_time_per_task = elapsed / self._tasks_completed
        remaining_tasks = self._total_tasks - self._tasks_completed
        return int(avg_time_per_task * remaining_tasks)

    def run(self):
        """执行当天数据补充"""
        try:
            today = datetime.now().strftime('%Y%m%d')
            today_display = datetime.now().strftime('%Y-%m-%d')

            self.log_message.emit(f"开始补充 {today_display} 的数据...")
            self.log_message.emit(f"股票数量: {len(self.stocks)}, 周期: {', '.join(self.periods)}")
            if self.dividend_types:
                self.log_message.emit(
                    f"复权附加字段: 不复权基础数据固定写入，额外写入 {', '.join(self.dividend_types)}"
                )
            else:
                self.log_message.emit("复权附加字段: 仅写入不复权基础数据")

            # 记录本次补充的总体信息与初始连接数（假设 DuckDBManager 使用连接池）
            try:
                conn_count = len(getattr(self.manager, "_stock_dbs", {})) if self.manager else None
            except Exception:
                conn_count = None
            _agent_debug_log(
                hypothesis_id="H1_DB_CONN",
                location="GUIScheduledDataSync.DailySyncThread.run:before_trade_day_check",
                message="start_daily_sync",
                data={
                    "today": today,
                    "stocks": len(self.stocks),
                    "periods": list(self.periods),
                    "initial_connection_count": conn_count,
                },
            )

            # 检查是否为交易日
            if not is_trade_day(today):
                self.log_message.emit(f"{today_display} 不是交易日，跳过补充")
                self.finished_signal.emit({'success': 0, 'failed': 0, 'skipped': 0, 'not_trade_day': True, 'total_records': 0})
                return

            results = {'success': 0, 'failed': 0, 'skipped': 0, 'total_records': 0}
            self._total_tasks = len(self.stocks) * len(self.periods)
            self._tasks_completed = 0
            self._start_time = datetime.now()

            # 创建多进程导入器（默认4线程）
            importer = MultiProcessImporter(num_workers=4, timeout_per_task=60.0)
            importer.start()

            try:
                # 批量添加所有任务（实现真正的并行下载）
                task_list = []
                for stock in self.stocks:
                    if self._stop_flag:
                        self.log_message.emit("⚠ 任务已被用户取消")
                        break

                    for period in self.periods:
                        if self._stop_flag:
                            break

                        # 添加下载任务
                        task_dividend_types = [] if period == 'tick' else self.dividend_types
                        importer.add_task(
                            stock, period, today, today, task_dividend_types
                        )
                        task_list.append((stock, period))

                # 批量获取结果（并行处理）
                for stock, period in task_list:
                    if self._stop_flag:
                        break

                    # 等待结果
                    result = importer.get_result(timeout=30)

                    # 更新已完成任务数并发送剩余时间
                    self._tasks_completed += 1
                    self.progress_update.emit(self._tasks_completed, self._total_tasks,
                                              f"下载 {stock} {period}")
                    remaining = self._estimate_remaining_time()
                    if remaining >= 0:
                        self.time_remaining.emit(remaining)

                    if result:
                        if result.get('success'):
                            df_dict = result.get('df_dict')
                            if df_dict:
                                df = dict_to_dataframe(df_dict)
                                if df is not None and len(df) > 0:
                                    record_count = len(df)
                                    try:
                                        if period == 'tick':
                                            saved = self.manager.save_tick_data(df, stock)
                                        else:
                                            saved = self.manager.save_kline_data(df, stock, period)
                                        results['success'] += 1
                                        results['total_records'] += record_count
                                        self.log_message.emit(f"  ✓ {stock} {period}: 下载{record_count}条, 写入{saved}条")
                                    except Exception as save_err:
                                        results['failed'] += 1
                                        self.log_message.emit(f"  ✗ {stock} {period} 保存失败: {save_err}")
                                else:
                                    results['skipped'] += 1
                                    self.log_message.emit(f"  - {stock} {period}: 无数据")
                            else:
                                results['skipped'] += 1
                                self.log_message.emit(f"  - {stock} {period}: 无数据")
                        else:
                            results['failed'] += 1
                            error = result.get('error', '未知错误')
                            self.log_message.emit(f"  ✗ {stock} {period} 失败: {error}")
                    else:
                        results['failed'] += 1
                        self.log_message.emit(f"  ✗ {stock} {period} 超时")

                    # 每完成一定数量任务，记录一次连接数与耗时，评估“连接越多越慢”的假设
                    if self._tasks_completed in (1, 10, 50) or self._tasks_completed % 100 == 0:
                        try:
                            conn_count_mid = len(getattr(self.manager, "_stock_dbs", {})) if self.manager else None
                        except Exception:
                            conn_count_mid = None
                        elapsed = (datetime.now() - self._start_time).total_seconds() if self._start_time else None
                        _agent_debug_log(
                            hypothesis_id="H1_DB_CONN",
                            location="GUIScheduledDataSync.DailySyncThread.run:per_task_sample",
                            message="mid_sync_sample",
                            data={
                                "tasks_completed": self._tasks_completed,
                                "total_tasks": self._total_tasks,
                                "elapsed_seconds": elapsed,
                                "connection_count": conn_count_mid,
                                "stock": stock,
                                "period": period,
                            },
                        )

            finally:
                importer.stop()

            self.log_message.emit("=" * 40)
            self.log_message.emit(f"补充完成: 成功 {results['success']}, 失败 {results['failed']}, 跳过 {results['skipped']}")
            self.log_message.emit(f"共写入 {results['total_records']} 条数据记录")

            # 记录结束时的连接数和总体耗时
            try:
                conn_count_final = len(getattr(self.manager, "_stock_dbs", {})) if self.manager else None
            except Exception:
                conn_count_final = None
            total_elapsed = (datetime.now() - self._start_time).total_seconds() if self._start_time else None
            _agent_debug_log(
                hypothesis_id="H1_DB_CONN",
                location="GUIScheduledDataSync.DailySyncThread.run:after_finish",
                message="end_daily_sync",
                data={
                    "tasks_completed": self._tasks_completed,
                    "total_tasks": self._total_tasks,
                    "total_elapsed_seconds": total_elapsed,
                    "final_connection_count": conn_count_final,
                    "results": results,
                },
            )

            self.finished_signal.emit(results)

        except Exception as e:
            import traceback
            error_msg = f"执行出错: {e}\n{traceback.format_exc()}"
            self.log_message.emit(error_msg)
            self.error_signal.emit(str(e))


class ScheduledDataSyncWindow(QMainWindow):
    """定时数据补充窗口"""

    def __init__(self, data_root: str = None, manager: DuckDBManager = None, parent=None):
        super().__init__(parent)

        # 初始化设置
        self.settings = QSettings('KHQuant', 'ScheduledDataSync')
        self.data_root = data_root
        self.external_manager = manager  # 外部传入的manager
        self.font_scale = get_ui_font_scale()
        self._base_style_raw = None

        # 状态变量
        self.is_scheduled_running = False
        self.sync_thread: Optional[DailySyncThread] = None
        self.manager: Optional[DuckDBManager] = None
        self.today_executed = False  # 记录今天是否已执行
        self.last_execute_date = None

        # 定时器
        self.schedule_timer = QTimer()
        self.schedule_timer.timeout.connect(self._check_schedule)

        # 系统托盘
        self.tray_icon: Optional[QSystemTrayIcon] = None

        # 初始化 - 注意顺序：先UI再manager（因为manager初始化时会写日志）
        self._init_ui()
        self._init_manager()
        self._init_tray_icon()
        self._load_settings()

        # 设置Windows暗色标题栏
        self._set_dark_titlebar()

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
            logging.debug(f"设置暗色标题栏失败: {str(e)}")

    def _get_button_min_height(self) -> int:
        """按钮最小高度，避免文字被压扁"""
        return max(32, int(round(32 * self.font_scale)))

    def _ensure_button_text_visible(self, button: QPushButton, extra_padding: int = 24):
        """确保按钮文本完整显示（设置最小宽度/高度）"""
        try:
            font = button.font()
            metrics = QFontMetrics(font)
            text_width = metrics.horizontalAdvance(button.text())
            min_width = text_width + self._scale_size(extra_padding, 16)
            button.setMinimumWidth(min_width)
            button.setMinimumHeight(self._get_button_min_height())
        except Exception:
            button.setMinimumHeight(self._get_button_min_height())

    def _scale_size(self, value: int, min_value: Optional[int] = None) -> int:
        """按倍率缩放尺寸"""
        scaled = int(round(value * self.font_scale))
        if min_value is None:
            return scaled
        return max(min_value, scaled)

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
        self.setStyleSheet(self._get_stylesheet())
        self._apply_panel_constraints()
        self._enforce_minimum_size()

    def _apply_panel_constraints(self):
        """强制左右面板尺寸约束，避免被挤压到不可见"""
        try:
            splitter = getattr(self, "main_splitter", None)
            config_widget = getattr(self, "config_widget", None)
            log_widget = getattr(self, "log_widget", None)
            if splitter is None or config_widget is None or log_widget is None:
                return
            config_widget.adjustSize()
            log_widget.adjustSize()
            left_width = max(self._scale_size(360, 300), config_widget.sizeHint().width())
            right_width = max(self._scale_size(520, 360), log_widget.sizeHint().width())

            config_widget.setMinimumWidth(left_width)
            config_widget.setMaximumWidth(left_width)
            log_widget.setMinimumWidth(right_width)

            total = max(1, splitter.size().width())
            if total < left_width + right_width:
                splitter.setSizes([left_width, right_width])
            else:
                splitter.setSizes([left_width, total - left_width])
        except Exception:
            pass

    def _enforce_minimum_size(self):
        """强制窗口最小尺寸以显示完整内容"""
        try:
            self._apply_panel_constraints()
            self.adjustSize()
            hint = self.sizeHint()
            if hint.isValid():
                self.setMinimumSize(hint.width(), hint.height())
        except Exception:
            pass

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._enforce_minimum_size)

    def _init_manager(self):
        """初始化DuckDB管理器"""
        if DuckDBManager is None:
            return

        try:
            # 优先使用外部传入的manager（确保和viewer使用同一个实例）
            if self.external_manager:
                self.manager = self.external_manager
                self._add_log(f"使用外部数据管理器，数据目录: {self.manager.data_root}")
            elif self.data_root:
                self.manager = DuckDBManager(data_root=self.data_root, max_connections=20)  # 数据补充场景使用20个连接
                self._add_log(f"数据目录: {self.manager.data_root}")
            else:
                self.manager = DuckDBManager(max_connections=20)  # 数据补充场景使用20个连接
                self._add_log(f"数据目录: {self.manager.data_root}")
        except Exception as e:
            self._add_log(f"初始化数据管理器失败: {e}")

    def _init_ui(self):
        """初始化用户界面"""
        self.setWindowTitle("定时数据补充 - 看海量化")
        self.setMinimumSize(1100, 800)
        self.resize(1200, 750)  # 设置默认大小，避免按钮被遮挡

        # 尝试设置图标
        icon_path = os.path.join(current_dir, 'icons', 'stock_icon.ico')
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        # 设置样式
        self.setStyleSheet(self._get_stylesheet())

        # 创建中央部件
        central_widget = QWidget()
        self._central_widget = central_widget
        self.setCentralWidget(central_widget)
        main_layout = QHBoxLayout(central_widget)
        self._main_layout = main_layout
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(10, 10, 10, 10)

        # 创建分割器
        splitter = QSplitter(Qt.Horizontal)
        self.main_splitter = splitter
        splitter.setChildrenCollapsible(False)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)

        # 左侧配置区
        config_widget = self._create_config_widget()
        config_widget.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.config_widget = config_widget
        splitter.addWidget(config_widget)

        # 右侧日志区
        log_widget = self._create_log_widget()
        log_widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.log_widget = log_widget
        splitter.addWidget(log_widget)

        splitter.setSizes([self._scale_size(380, 300), self._scale_size(620, 500)])
        main_layout.addWidget(splitter)

        # 创建状态栏
        self._create_status_bar()
        QTimer.singleShot(0, self._enforce_minimum_size)

    def _create_config_widget(self) -> QWidget:
        """创建配置区域"""
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(10)
        layout.setContentsMargins(5, 5, 5, 5)

        # 股票池选择组
        stock_group = QGroupBox("股票池选择")
        stock_layout = QGridLayout(stock_group)
        stock_layout.setSpacing(5)

        self.sector_checkboxes: Dict[str, QCheckBox] = {}
        row, col = 0, 0
        max_columns = 2
        for display_name, filename, key in PRESET_SECTORS:
            checkbox = QCheckBox(display_name)
            checkbox.setToolTip(filename)
            checkbox.setMinimumHeight(self._scale_size(22, 18))
            self.sector_checkboxes[key] = checkbox
            stock_layout.addWidget(checkbox, row, col)
            col += 1
            if col >= max_columns:
                col = 0
                row += 1

        # 全选/取消按钮
        btn_layout = QHBoxLayout()
        select_all_btn = QPushButton("全选")
        select_all_btn.clicked.connect(lambda: self._select_all_sectors(True))
        select_none_btn = QPushButton("取消全选")
        select_none_btn.clicked.connect(lambda: self._select_all_sectors(False))
        self._ensure_button_text_visible(select_all_btn)
        self._ensure_button_text_visible(select_none_btn)
        btn_layout.addWidget(select_all_btn)
        btn_layout.addWidget(select_none_btn)
        stock_layout.addLayout(btn_layout, row + 1, 0, 1, 2)

        layout.addWidget(stock_group)

        # 周期选择组
        period_group = QGroupBox("周期选择")
        period_layout = QGridLayout(period_group)

        self.period_checkboxes: Dict[str, QCheckBox] = {}
        periods = [('1d', '日线'), ('1m', '1分钟'), ('5m', '5分钟'), ('tick', 'Tick')]
        for i, (key, name) in enumerate(periods):
            checkbox = QCheckBox(name)
            checkbox.setMinimumHeight(self._scale_size(22, 18))
            self.period_checkboxes[key] = checkbox
            period_layout.addWidget(checkbox, i // 2, i % 2)

        layout.addWidget(period_group)

        # 复权方式组
        dividend_group = QGroupBox("复权方式")
        dividend_layout = QVBoxLayout(dividend_group)
        dividend_layout.setSpacing(6)

        fixed_none_label = QLabel("不复权基础数据：默认写入")
        fixed_none_label.setStyleSheet("color: #e8e8e8; font-weight: bold;")
        fixed_none_label.setWordWrap(True)
        dividend_layout.addWidget(fixed_none_label)

        self.dividend_checkboxes: Dict[str, QCheckBox] = {}
        dividend_checks_layout = QGridLayout()
        dividend_checks_layout.setSpacing(5)
        dividend_options = [
            ('front', '前复权'),
            ('back', '后复权'),
            ('front_ratio', '等比前复权'),
            ('back_ratio', '等比后复权'),
        ]
        for i, (key, name) in enumerate(dividend_options):
            checkbox = QCheckBox(name)
            checkbox.setMinimumHeight(self._scale_size(22, 18))
            self.dividend_checkboxes[key] = checkbox
            dividend_checks_layout.addWidget(checkbox, i // 2, i % 2)
        dividend_layout.addLayout(dividend_checks_layout)

        dividend_tip = QLabel("提示：当前仅为日线和分钟线写入附加复权字段，Tick 周期暂不额外写入复权字段。")
        dividend_tip.setStyleSheet("color: #8a8a8a;")
        dividend_tip.setWordWrap(True)
        dividend_layout.addWidget(dividend_tip)

        layout.addWidget(dividend_group)

        # 定时设置组
        schedule_group = QGroupBox("定时设置")
        schedule_layout = QHBoxLayout(schedule_group)

        schedule_layout.addWidget(QLabel("每日执行时间:"))
        self.time_edit = QTimeEdit()
        self.time_edit.setTime(QTime(15, 30))
        self.time_edit.setDisplayFormat("HH:mm")
        self.time_edit.setMinimumHeight(self._scale_size(28, 24))
        schedule_layout.addWidget(self.time_edit)
        schedule_layout.addStretch()

        layout.addWidget(schedule_group)

        # 控制按钮组
        button_group = QGroupBox("操作")
        button_layout = QVBoxLayout(button_group)

        self.start_btn = QPushButton("开始定时")
        self._ensure_button_text_visible(self.start_btn)
        self.start_btn.clicked.connect(self._toggle_scheduled_sync)
        self.start_btn.setStyleSheet("""
            QPushButton {
                background-color: #27ae60;
                color: white;
                font-weight: bold;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #2ecc71;
            }
            QPushButton:pressed {
                background-color: #1e8449;
            }
        """)
        button_layout.addWidget(self.start_btn)

        self.immediate_btn = QPushButton("立即执行一次")
        self._ensure_button_text_visible(self.immediate_btn)
        self.immediate_btn.clicked.connect(self._execute_immediate)
        button_layout.addWidget(self.immediate_btn)

        self.stop_sync_btn = QPushButton("停止补充")
        self._ensure_button_text_visible(self.stop_sync_btn)
        self.stop_sync_btn.setEnabled(False)
        self.stop_sync_btn.clicked.connect(self._stop_current_sync)
        self.stop_sync_btn.setStyleSheet("""
            QPushButton {
                background-color: #e74c3c;
                color: white;
                font-weight: bold;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #c0392b;
            }
            QPushButton:pressed {
                background-color: #a93226;
            }
            QPushButton:disabled {
                background-color: #555555;
                color: #888888;
            }
        """)
        button_layout.addWidget(self.stop_sync_btn)

        layout.addWidget(button_group)

        layout.addStretch()
        return widget

    def _create_log_widget(self) -> QWidget:
        """创建日志区域"""
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(10)

        # 状态信息
        status_frame = QFrame()
        status_frame.setFrameStyle(QFrame.StyledPanel)
        status_layout = QHBoxLayout(status_frame)
        status_layout.setContentsMargins(
            self._scale_size(10, 6),
            self._scale_size(5, 4),
            self._scale_size(10, 6),
            self._scale_size(5, 4)
        )
        status_layout.setSpacing(self._scale_size(15, 10))

        self.status_label = QLabel("状态: 未启动")
        self.status_label.setStyleSheet("font-weight: bold;")
        self.status_label.setMinimumWidth(self._scale_size(120, 80))
        self.status_label.setWordWrap(True)
        status_layout.addWidget(self.status_label)

        status_layout.addStretch()

        self.countdown_label = QLabel("剩余时间: —")
        self.countdown_label.setStyleSheet("color: #e67e22; font-weight: bold;")
        self.countdown_label.setMinimumWidth(self._scale_size(150, 90))
        self.countdown_label.setWordWrap(True)
        status_layout.addWidget(self.countdown_label)

        separator = QLabel("|")
        separator.setStyleSheet("color: #666666;")
        status_layout.addWidget(separator)

        self.next_run_label = QLabel("下次执行: —")
        self.next_run_label.setMinimumWidth(self._scale_size(150, 90))
        self.next_run_label.setWordWrap(True)
        status_layout.addWidget(self.next_run_label)

        layout.addWidget(status_frame)

        # 日志文本框
        log_group = QGroupBox("运行日志")
        log_layout = QVBoxLayout(log_group)

        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setFont(QFont("Consolas", max(8, int(round(9 * self.font_scale)))))
        log_layout.addWidget(self.log_text)

        layout.addWidget(log_group)

        # 进度条
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setTextVisible(True)
        layout.addWidget(self.progress_bar)

        # 底部按钮
        btn_layout = QHBoxLayout()
        clear_btn = QPushButton("清空日志")
        clear_btn.clicked.connect(self.log_text.clear)
        self._ensure_button_text_visible(clear_btn)
        btn_layout.addWidget(clear_btn)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)

        return widget

    def _create_status_bar(self):
        """创建状态栏"""
        self.statusBar = QStatusBar()
        self.setStatusBar(self.statusBar)
        self.statusBar.showMessage("就绪")

    def _init_tray_icon(self):
        """初始化系统托盘图标"""
        self.tray_icon = QSystemTrayIcon(self)

        # 设置图标
        icon_path = os.path.join(current_dir, 'icons', 'stock_icon.ico')
        if os.path.exists(icon_path):
            self.tray_icon.setIcon(QIcon(icon_path))
        else:
            # 使用默认图标
            self.tray_icon.setIcon(self.style().standardIcon(self.style().SP_ComputerIcon))

        self.tray_icon.setToolTip("定时数据补充 - 看海量化")

        # 创建托盘菜单
        tray_menu = QMenu()

        show_action = QAction("显示主窗口", self)
        show_action.triggered.connect(self._show_window)
        tray_menu.addAction(show_action)

        tray_menu.addSeparator()

        self.tray_status_action = QAction("状态: 未运行", self)
        self.tray_status_action.setEnabled(False)
        tray_menu.addAction(self.tray_status_action)

        immediate_action = QAction("立即执行", self)
        immediate_action.triggered.connect(self._execute_immediate)
        tray_menu.addAction(immediate_action)

        tray_menu.addSeparator()

        quit_action = QAction("退出", self)
        quit_action.triggered.connect(self._quit_application)
        tray_menu.addAction(quit_action)

        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.activated.connect(self._on_tray_activated)
        self.tray_icon.show()

    def closeEvent(self, event):
        """窗口关闭事件 - 弹窗选择最小化还是退出"""
        # 创建选择对话框
        msg_box = QMessageBox(self)
        msg_box.setWindowTitle("关闭确认")
        msg_box.setText("请选择操作:")
        msg_box.setIcon(QMessageBox.Question)

        # 设置对话框样式，确保文字完整显示且背景一致
        msg_box.setStyleSheet(self._scale_stylesheet("""
            QMessageBox {
                background-color: #333333;
            }
            QMessageBox QLabel {
                background-color: #333333;
                color: #e8e8e8;
                font-size: 16px;
            }
            QMessageBox QPushButton {
                background-color: #0078d4;
                color: white;
                border: none;
                border-radius: 4px;
                padding: 8px 16px;
                font-size: 14px;
                min-width: 120px;
            }
            QMessageBox QPushButton:hover {
                background-color: #1084d8;
            }
            QMessageBox QPushButton:pressed {
                background-color: #006cbd;
            }
        """, self.font_scale))

        minimize_btn = msg_box.addButton("最小化到托盘", QMessageBox.ActionRole)
        quit_btn = msg_box.addButton("退出程序", QMessageBox.ActionRole)
        cancel_btn = msg_box.addButton("取消", QMessageBox.RejectRole)

        self._ensure_button_text_visible(minimize_btn)
        self._ensure_button_text_visible(quit_btn)
        self._ensure_button_text_visible(cancel_btn)

        msg_box.exec_()

        clicked = msg_box.clickedButton()
        if clicked == minimize_btn:
            # 最小化到托盘
            if self.tray_icon and self.tray_icon.isVisible():
                self.hide()
                self.tray_icon.showMessage(
                    "定时数据补充",
                    "程序已最小化到系统托盘，双击图标可恢复窗口",
                    QSystemTrayIcon.Information,
                    2000
                )
            event.ignore()
        elif clicked == quit_btn:
            # 退出程序
            self._save_settings()
            self._quit_application()
            event.accept()
        else:
            # 取消
            event.ignore()

    def _show_window(self):
        """显示主窗口"""
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _on_tray_activated(self, reason):
        """托盘图标激活事件"""
        if reason == QSystemTrayIcon.DoubleClick:
            self._show_window()

    def _quit_application(self):
        """退出应用程序"""
        # 停止定时任务
        if self.is_scheduled_running:
            self._stop_scheduled_sync()

        # 停止同步线程
        if self.sync_thread and self.sync_thread.isRunning():
            self.sync_thread.stop()
            self.sync_thread.wait(3000)

        # 保存配置
        self._save_settings()

        # 隐藏托盘图标
        if self.tray_icon:
            self.tray_icon.hide()

        # 关闭窗口而不是退出整个应用
        # 如果有父窗口(从主程序调用),只关闭自己
        # 如果没有父窗口(独立运行),则退出应用
        if self.parent():
            # 有父窗口,只关闭自己
            self.close()
            self.deleteLater()
        else:
            # 没有父窗口,独立运行,退出应用
            QApplication.quit()

    def _toggle_scheduled_sync(self):
        """切换定时同步状态"""
        if self.is_scheduled_running:
            self._stop_scheduled_sync()
        else:
            self._start_scheduled_sync()

    def _start_scheduled_sync(self):
        """开始定时同步"""
        if not self._validate_config():
            return

        self.is_scheduled_running = True
        self.start_btn.setText("停止定时")
        self.start_btn.setStyleSheet("""
            QPushButton {
                background-color: #e74c3c;
                color: white;
                font-weight: bold;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #c0392b;
            }
            QPushButton:pressed {
                background-color: #a93226;
            }
        """)
        self.status_label.setText("状态: 定时运行中")
        self.status_label.setStyleSheet("font-weight: bold; color: #27ae60;")

        # 更新托盘状态
        if self.tray_status_action:
            self.tray_status_action.setText("状态: 定时运行中")

        # 启动定时器（每30秒检查一次）
        self.schedule_timer.start(30000)

        self._add_log("定时同步已启动")
        self._update_next_run_time()
        self.statusBar.showMessage("定时任务运行中")

    def _stop_scheduled_sync(self):
        """停止定时同步"""
        self.is_scheduled_running = False
        self.start_btn.setText("开始定时")
        self.start_btn.setStyleSheet("""
            QPushButton {
                background-color: #27ae60;
                color: white;
                font-weight: bold;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #2ecc71;
            }
            QPushButton:pressed {
                background-color: #1e8449;
            }
        """)
        self.status_label.setText("状态: 已停止")
        self.status_label.setStyleSheet("font-weight: bold; color: #888888;")

        # 更新托盘状态
        if self.tray_status_action:
            self.tray_status_action.setText("状态: 已停止")

        # 停止定时器
        self.schedule_timer.stop()

        self._add_log("定时同步已停止")
        self.next_run_label.setText("下次执行: --")
        self.statusBar.showMessage("就绪")

    def _check_schedule(self):
        """检查是否到达执行时间"""
        now = datetime.now()
        scheduled_time = self.time_edit.time()
        today_str = now.strftime('%Y%m%d')

        # 检查日期是否变更，重置执行标记
        if self.last_execute_date != today_str:
            self.today_executed = False
            self.last_execute_date = today_str

        # 检查是否到达执行时间且今天未执行
        if (now.hour == scheduled_time.hour() and
            now.minute == scheduled_time.minute() and
            not self.today_executed):

            # 检查是否为交易日
            if is_trade_day(today_str):
                self._add_log("到达定时执行时间，开始数据补充...")
                self.today_executed = True
                self._execute_sync()
            else:
                self._add_log(f"{now.strftime('%Y-%m-%d')} 不是交易日，跳过执行")
                self.today_executed = True

        self._update_next_run_time()

    def _execute_immediate(self):
        """立即执行一次"""
        if not self._validate_config():
            return

        if self.sync_thread and self.sync_thread.isRunning():
            QMessageBox.warning(self, "提示", "已有任务正在执行中")
            return

        self._add_log("开始立即执行数据补充...")
        self._execute_sync()

    def _execute_sync(self):
        """执行数据同步"""
        if self.sync_thread and self.sync_thread.isRunning():
            self._add_log("上一次同步任务仍在运行中，跳过")
            return

        if self.manager is None:
            self._add_log("数据管理器未初始化")
            return

        # 收集选中的股票
        stocks = self._collect_stocks()
        if not stocks:
            self._add_log("未找到股票列表")
            return

        # 获取选中的周期
        periods = [key for key, cb in self.period_checkboxes.items() if cb.isChecked()]
        dividend_types = self._get_selected_dividend_types()

        self._add_log(f"共 {len(stocks)} 只股票，{len(periods)} 个周期")
        if dividend_types:
            self._add_log(f"附加复权字段: {', '.join(dividend_types)}（不复权基础数据固定写入）")
        else:
            self._add_log("附加复权字段: 未选择，仅写入不复权基础数据")
        if 'tick' in periods:
            self._add_log("说明: Tick 周期本次仍仅写入不复权基础数据")

        # 禁用按钮
        self.immediate_btn.setEnabled(False)
        self.stop_sync_btn.setEnabled(True)
        self.stop_sync_btn.setText("停止补充")
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)

        # 创建并启动同步线程
        self.sync_thread = DailySyncThread(
            self.manager, stocks, periods, dividend_types
        )
        self.sync_thread.log_message.connect(self._add_log)
        self.sync_thread.progress_update.connect(self._on_progress_update)
        self.sync_thread.time_remaining.connect(self._on_time_remaining)
        self.sync_thread.finished_signal.connect(self._on_sync_finished)
        self.sync_thread.error_signal.connect(self._on_sync_error)
        self.sync_thread.start()

        # 显示倒计时标签为"计算中..."
        self.countdown_label.setText("剩余时间: 计算中...")

    def _on_progress_update(self, current: int, total: int, message: str):
        """进度更新"""
        if total > 0:
            percent = int(current * 100 / total)
            self.progress_bar.setValue(percent)
            self.progress_bar.setFormat(f"{message} ({current}/{total})")

    def _on_time_remaining(self, seconds: int):
        """更新剩余时间显示"""
        if seconds < 0:
            self.countdown_label.setText("剩余时间: 计算中...")
            return

        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        secs = seconds % 60

        if hours > 0:
            self.countdown_label.setText(f"剩余时间: {hours}时{minutes}分{secs}秒")
        elif minutes > 0:
            self.countdown_label.setText(f"剩余时间: {minutes}分{secs}秒")
        else:
            self.countdown_label.setText(f"剩余时间: {secs}秒")

    def _on_sync_finished(self, results: dict):
        """同步完成"""
        self.immediate_btn.setEnabled(True)
        self.stop_sync_btn.setEnabled(False)
        self.stop_sync_btn.setText("停止补充")
        self.progress_bar.setVisible(False)
        self.countdown_label.setText("剩余时间: --")

        if results.get('not_trade_day'):
            self.statusBar.showMessage("今天不是交易日")
        else:
            total_records = results.get('total_records', 0)
            self.statusBar.showMessage(
                f"完成: 成功 {results.get('success', 0)}, "
                f"失败 {results.get('failed', 0)}, "
                f"跳过 {results.get('skipped', 0)}, "
                f"共 {total_records} 条记录"
            )

    def _on_sync_error(self, error: str):
        """同步出错"""
        self.immediate_btn.setEnabled(True)
        self.stop_sync_btn.setEnabled(False)
        self.stop_sync_btn.setText("停止补充")
        self.progress_bar.setVisible(False)
        self.countdown_label.setText("剩余时间: --")
        self._add_log(f"同步出错: {error}")
        self.statusBar.showMessage("执行出错")

    def _collect_stocks(self) -> List[str]:
        """收集选中板块的股票"""
        all_stocks = set()

        # 可能的目录
        base_dirs = [
            current_dir,
            os.path.dirname(current_dir),
        ]

        for display_name, filename, key in PRESET_SECTORS:
            cb = self.sector_checkboxes.get(key)
            if cb and cb.isChecked():
                # 查找文件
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
                    try:
                        # 首先尝试不使用header读取（假设文件没有表头）
                        df = pd.read_csv(file_path, dtype=str, header=None, encoding='utf-8-sig')

                        # 检查第一行第一列是否像股票代码（包含.SH或.SZ或.BJ）
                        if len(df) > 0 and len(df.columns) > 0:
                            first_cell = str(df.iloc[0, 0])
                            if '.SH' in first_cell or '.SZ' in first_cell or '.BJ' in first_cell:
                                # 第一行是数据，使用无表头模式
                                all_stocks.update(df.iloc[:, 0].dropna().tolist())
                            else:
                                # 第一行可能是表头，重新读取并寻找代码列
                                df = pd.read_csv(file_path, dtype=str, encoding='utf-8-sig')
                                for col in df.columns:
                                    if '代码' in col or 'code' in col.lower():
                                        all_stocks.update(df[col].dropna().tolist())
                                        break
                                else:
                                    # 没有找到代码列，使用第一列
                                    if len(df.columns) > 0:
                                        all_stocks.update(df.iloc[:, 0].dropna().tolist())
                    except Exception as e:
                        self._add_log(f"读取 {filename} 失败: {e}")
                else:
                    self._add_log(f"未找到文件: {filename}")

        return list(all_stocks)

    def _validate_config(self) -> bool:
        """验证配置"""
        # 检查板块选择
        if not any(cb.isChecked() for cb in self.sector_checkboxes.values()):
            QMessageBox.warning(self, "配置错误", "请至少选择一个股票池！")
            return False

        # 检查周期选择
        if not any(cb.isChecked() for cb in self.period_checkboxes.values()):
            QMessageBox.warning(self, "配置错误", "请至少选择一个周期！")
            return False

        # 检查管理器
        if self.manager is None:
            QMessageBox.warning(self, "错误", "数据管理器未初始化！")
            return False

        return True

    def _get_selected_dividend_types(self) -> List[str]:
        """获取选中的附加复权类型，不包含默认写入的不复权数据"""
        selected = []
        for dividend_type in ['front', 'back', 'front_ratio', 'back_ratio']:
            checkbox = self.dividend_checkboxes.get(dividend_type)
            if checkbox and checkbox.isChecked():
                selected.append(dividend_type)
        return selected

    def _select_all_sectors(self, checked: bool):
        """全选/取消全选板块"""
        for cb in self.sector_checkboxes.values():
            cb.setChecked(checked)

    def _update_next_run_time(self):
        """更新下次执行时间显示"""
        if self.is_scheduled_running:
            scheduled_time = self.time_edit.time()
            now = datetime.now()
            next_run = now.replace(
                hour=scheduled_time.hour(),
                minute=scheduled_time.minute(),
                second=0, microsecond=0
            )
            if next_run <= now or self.today_executed:
                next_run = next_run + timedelta(days=1)
            self.next_run_label.setText(
                f"下次执行: {next_run.strftime('%Y-%m-%d %H:%M')}"
            )
        else:
            self.next_run_label.setText("下次执行: --")

    def _stop_current_sync(self):
        """停止当前正在执行的补充任务"""
        if self.sync_thread and self.sync_thread.isRunning():
            self._add_log("正在停止补充任务...")
            self.sync_thread.stop()
            self.stop_sync_btn.setEnabled(False)
            self.stop_sync_btn.setText("正在停止...")
        else:
            self._add_log("没有正在运行的补充任务")

    def _add_log(self, message: str):
        """添加日志"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.append(f"[{timestamp}] {message}")
        # 滚动到底部
        cursor = self.log_text.textCursor()
        cursor.movePosition(QTextCursor.End)
        self.log_text.setTextCursor(cursor)

    def _save_settings(self):
        """保存配置"""
        # 保存选中的板块
        selected_sectors = [key for key, cb in self.sector_checkboxes.items()
                           if cb.isChecked()]
        self.settings.setValue('selected_sectors', selected_sectors)

        # 保存选中的周期
        selected_periods = [key for key, cb in self.period_checkboxes.items()
                           if cb.isChecked()]
        self.settings.setValue('selected_periods', selected_periods)

        # 保存选中的附加复权方式
        selected_dividend_types = self._get_selected_dividend_types()
        self.settings.setValue('selected_dividend_types', selected_dividend_types)

        # 保存定时时间
        self.settings.setValue('schedule_time', self.time_edit.time())

        # 保存窗口位置和大小
        self.settings.setValue('geometry', self.saveGeometry())
        self.settings.setValue('windowState', self.saveState())

        self.settings.sync()

    def _load_settings(self):
        """加载配置"""
        # 加载选中的板块
        selected_sectors = self.settings.value('selected_sectors', [])
        if selected_sectors:
            for key, cb in self.sector_checkboxes.items():
                cb.setChecked(key in selected_sectors)

        # 加载选中的周期（默认选中日线）
        selected_periods = self.settings.value('selected_periods', ['1d'])
        for key, cb in self.period_checkboxes.items():
            cb.setChecked(key in selected_periods)

        # 加载选中的附加复权方式
        selected_dividend_types = self.settings.value('selected_dividend_types', ['front', 'back'])
        if isinstance(selected_dividend_types, str):
            selected_dividend_types = [selected_dividend_types]
        for key, cb in self.dividend_checkboxes.items():
            cb.setChecked(key in selected_dividend_types)

        # 加载定时时间
        schedule_time = self.settings.value('schedule_time')
        if schedule_time:
            self.time_edit.setTime(schedule_time)

        # 加载窗口位置和大小
        geometry = self.settings.value('geometry')
        if geometry:
            self.restoreGeometry(geometry)
        windowState = self.settings.value('windowState')
        if windowState:
            self.restoreState(windowState)
        self._enforce_minimum_size()

    def _get_stylesheet(self) -> str:
        """获取样式表 - 深色主题（与主界面一致）"""
        if self._base_style_raw is None:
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
            QGroupBox {
                font-weight: bold;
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
            QCheckBox {
                spacing: 5px;
                color: #e8e8e8;
                font-size: 14px;
            }
            QCheckBox::indicator {
                width: 18px;
                height: 18px;
                border: 1px solid #4d4d4d;
                border-radius: 3px;
                background-color: #404040;
            }
            QCheckBox::indicator:checked {
                background-color: #0078d4;
                border-color: #0078d4;
            }
            QTextEdit {
                border: 1px solid #4d4d4d;
                border-radius: 4px;
                background-color: #404040;
                color: #e8e8e8;
                font-size: 14px;
            }
            QPushButton {
                padding: 8px 16px;
                border: none;
                border-radius: 4px;
                background-color: #0078d4;
                color: white;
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
            QProgressBar {
                border: 1px solid #4d4d4d;
                border-radius: 4px;
                text-align: center;
                background-color: #404040;
                color: #e8e8e8;
                font-size: 14px;
            }
            QProgressBar::chunk {
                background-color: #0078d4;
            }
            QTimeEdit {
                padding: 5px;
                border: 1px solid #4d4d4d;
                border-radius: 4px;
                background-color: #404040;
                color: #e8e8e8;
                font-size: 14px;
            }
            QTimeEdit::up-button, QTimeEdit::down-button {
                background-color: #555555;
                border: none;
            }
            QFrame {
                background-color: #404040;
                border: 1px solid #4d4d4d;
                border-radius: 5px;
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
            QSplitter::handle {
                background-color: #404040;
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
            QMessageBox {
                background-color: #333333;
            }
            QMessageBox QLabel {
                color: #e8e8e8;
            }
            QMessageBox QPushButton {
                min-width: 80px;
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
        return self._scale_stylesheet(self._base_style_raw, self.font_scale)


def main():
    """主函数"""
    import multiprocessing
    multiprocessing.freeze_support()

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)  # 关闭窗口不退出应用

    # 获取命令行参数中的数据目录
    data_root = None
    if len(sys.argv) > 1:
        data_root = sys.argv[1]

    window = ScheduledDataSyncWindow(data_root=data_root)
    window.show()

    sys.exit(app.exec_())


if __name__ == '__main__':
    main()
