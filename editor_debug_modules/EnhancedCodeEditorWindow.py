#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
增强版代码编辑器窗口
集成Monaco Editor和DAP调试功能
"""

import sys
import os
import logging
from typing import Optional
from PyQt5.QtWidgets import (
    QMainWindow, QVBoxLayout, QHBoxLayout, QWidget, QSplitter,
    QMenuBar, QMenu, QAction, QToolBar, QFileDialog, QMessageBox,
    QStatusBar, QLabel, QTabWidget, QPushButton, QComboBox
)
from PyQt5.QtCore import Qt, QTimer, pyqtSignal, QSettings
from PyQt5.QtGui import QIcon, QFont, QKeySequence

# 导入Monaco Editor和DAP组件
try:
    from .MonacoEditorWidget import MonacoEditorWidget
    from .DAPClient import DAPClient
    from .DAPDebugServer import DAPDebugServer
except ImportError:
    # 如果相对导入失败，尝试绝对导入
    from MonacoEditorWidget import MonacoEditorWidget
    from DAPClient import DAPClient
    from editor_debug_modules.DAPDebugServer import DAPDebugServer

# 导入现有的调试器组件（保持兼容性）
try:
    from .DebuggerModule import DebuggerCore
    from .DebuggerUI import DebuggerPanel
    LEGACY_DEBUGGER_AVAILABLE = True
except ImportError:
    try:
        from DebuggerModule import DebuggerCore
        from DebuggerUI import DebuggerPanel
        LEGACY_DEBUGGER_AVAILABLE = True
    except ImportError:
        LEGACY_DEBUGGER_AVAILABLE = False
        print("Legacy debugger modules not available")


class EnhancedCodeEditorWindow(QMainWindow):
    """增强版代码编辑器主窗口"""
    
    # 信号定义
    file_opened = pyqtSignal(str)
    file_saved = pyqtSignal(str)
    debug_started = pyqtSignal()
    debug_stopped = pyqtSignal()
    
    def __init__(self, parent=None, strategy_file_path=None):
        super().__init__(parent)
        self.parent_window = parent
        self.strategy_file_path = strategy_file_path
        self.current_file = None
        self.is_modified = False
        
        # 设置日志
        self.logger = logging.getLogger(__name__)
        
        # 编辑器模式：'monaco' 或 'legacy'
        self.editor_mode = 'monaco'
        
        # 组件初始化
        self.monaco_editor = None
        self.legacy_editor = None
        self.dap_server = None
        self.dap_client = None
        self.legacy_debugger = None
        
        # 设置
        self.settings = QSettings('KHQuant', 'EnhancedCodeEditor')
        
        self._init_ui()
        self._init_components()
        self._setup_connections()
        self._auto_open_strategy_file()
        
    def _init_ui(self):
        """初始化用户界面"""
        self.setWindowTitle("看海量化 - 增强版代码编辑器")
        self.setGeometry(100, 100, 1400, 900)
        
        # 创建中央组件
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # 主布局
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        # 创建工具栏
        self._create_toolbar()
        
        # 创建主分割器
        self.main_splitter = QSplitter(Qt.Horizontal)
        main_layout.addWidget(self.main_splitter)
        
        # 创建编辑器选项卡
        self.editor_tabs = QTabWidget()
        self.main_splitter.addWidget(self.editor_tabs)
        
        # 创建调试面板
        self.debug_panel = QWidget()
        self.debug_panel.setMinimumWidth(300)
        self.debug_panel.setMaximumWidth(400)
        self.main_splitter.addWidget(self.debug_panel)
        
        # 初始隐藏调试面板
        self.debug_panel.hide()
        
        # 创建状态栏
        self._create_status_bar()
        
        # 创建菜单栏
        self._create_menu_bar()
        
    def _create_toolbar(self):
        """创建工具栏"""
        toolbar = self.addToolBar("主工具栏")
        toolbar.setMovable(False)
        
        # 文件操作
        new_action = QAction("新建", self)
        new_action.setShortcut(QKeySequence.New)
        new_action.triggered.connect(self.new_file)
        toolbar.addAction(new_action)
        
        open_action = QAction("打开", self)
        open_action.setShortcut(QKeySequence.Open)
        open_action.triggered.connect(self.open_file)
        toolbar.addAction(open_action)
        
        save_action = QAction("保存", self)
        save_action.setShortcut(QKeySequence.Save)
        save_action.triggered.connect(self.save_file)
        toolbar.addAction(save_action)
        
        toolbar.addSeparator()
        
        # 编辑器模式切换
        self.editor_mode_combo = QComboBox()
        self.editor_mode_combo.addItems(["Monaco Editor", "传统编辑器"])
        self.editor_mode_combo.currentTextChanged.connect(self._switch_editor_mode)
        toolbar.addWidget(QLabel("编辑器:"))
        toolbar.addWidget(self.editor_mode_combo)
        
        toolbar.addSeparator()
        
        # 调试操作
        self.debug_toggle_btn = QPushButton("开始调试")
        self.debug_toggle_btn.clicked.connect(self.toggle_debug)
        toolbar.addWidget(self.debug_toggle_btn)
        
        self.debug_panel_btn = QPushButton("调试面板")
        self.debug_panel_btn.setCheckable(True)
        self.debug_panel_btn.clicked.connect(self.toggle_debug_panel)
        toolbar.addWidget(self.debug_panel_btn)
        
    def _create_menu_bar(self):
        """创建菜单栏"""
        menubar = self.menuBar()
        
        # 文件菜单
        file_menu = menubar.addMenu("文件")
        
        new_action = QAction("新建", self)
        new_action.setShortcut(QKeySequence.New)
        new_action.triggered.connect(self.new_file)
        file_menu.addAction(new_action)
        
        open_action = QAction("打开", self)
        open_action.setShortcut(QKeySequence.Open)
        open_action.triggered.connect(self.open_file)
        file_menu.addAction(open_action)
        
        file_menu.addSeparator()
        
        save_action = QAction("保存", self)
        save_action.setShortcut(QKeySequence.Save)
        save_action.triggered.connect(self.save_file)
        file_menu.addAction(save_action)
        
        save_as_action = QAction("另存为", self)
        save_as_action.setShortcut(QKeySequence.SaveAs)
        save_as_action.triggered.connect(self.save_as_file)
        file_menu.addAction(save_as_action)
        
        file_menu.addSeparator()
        
        exit_action = QAction("退出", self)
        exit_action.setShortcut(QKeySequence.Quit)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)
        
        # 编辑菜单
        edit_menu = menubar.addMenu("编辑")
        
        undo_action = QAction("撤销", self)
        undo_action.setShortcut(QKeySequence.Undo)
        undo_action.triggered.connect(self.undo)
        edit_menu.addAction(undo_action)
        
        redo_action = QAction("重做", self)
        redo_action.setShortcut(QKeySequence.Redo)
        redo_action.triggered.connect(self.redo)
        edit_menu.addAction(redo_action)
        
        edit_menu.addSeparator()
        
        find_action = QAction("查找", self)
        find_action.setShortcut(QKeySequence.Find)
        find_action.triggered.connect(self.show_find)
        edit_menu.addAction(find_action)
        
        replace_action = QAction("替换", self)
        replace_action.setShortcut(QKeySequence.Replace)
        replace_action.triggered.connect(self.show_replace)
        edit_menu.addAction(replace_action)
        
        # 调试菜单
        debug_menu = menubar.addMenu("调试")
        
        start_debug_action = QAction("开始调试", self)
        start_debug_action.setShortcut(QKeySequence("F5"))
        start_debug_action.triggered.connect(self.start_debug)
        debug_menu.addAction(start_debug_action)
        
        stop_debug_action = QAction("停止调试", self)
        stop_debug_action.setShortcut(QKeySequence("Shift+F5"))
        stop_debug_action.triggered.connect(self.stop_debug)
        debug_menu.addAction(stop_debug_action)
        
        debug_menu.addSeparator()
        
        toggle_breakpoint_action = QAction("切换断点", self)
        toggle_breakpoint_action.setShortcut(QKeySequence("F9"))
        toggle_breakpoint_action.triggered.connect(self.toggle_breakpoint)
        debug_menu.addAction(toggle_breakpoint_action)
        
        # 视图菜单
        view_menu = menubar.addMenu("视图")
        
        toggle_debug_panel_action = QAction("调试面板", self)
        toggle_debug_panel_action.setCheckable(True)
        toggle_debug_panel_action.triggered.connect(self.toggle_debug_panel)
        view_menu.addAction(toggle_debug_panel_action)
        
    def _create_status_bar(self):
        """创建状态栏"""
        self.status_bar = self.statusBar()
        
        # 文件状态
        self.file_status_label = QLabel("就绪")
        self.status_bar.addWidget(self.file_status_label)
        
        # 编辑器模式
        self.editor_mode_label = QLabel("Monaco Editor")
        self.status_bar.addPermanentWidget(self.editor_mode_label)
        
        # 调试状态
        self.debug_status_label = QLabel("调试就绪")
        self.status_bar.addPermanentWidget(self.debug_status_label)
        
        # 光标位置
        self.cursor_position_label = QLabel("行 1, 列 1")
        self.status_bar.addPermanentWidget(self.cursor_position_label)
        
    def _init_components(self):
        """初始化组件"""
        # 初始化DAP服务器
        self.dap_server = DAPDebugServer()
        
        # 初始化DAP客户端
        self.dap_client = DAPClient()
        
        # 初始化Monaco Editor
        self.monaco_editor = MonacoEditorWidget()
        self.monaco_editor.set_dap_client(self.dap_client)
        
        # 添加Monaco Editor到选项卡
        self.editor_tabs.addTab(self.monaco_editor, "Monaco Editor")
        
        # 如果可用，初始化传统编辑器
        if LEGACY_DEBUGGER_AVAILABLE:
            try:
                # 这里可以添加传统编辑器的初始化代码
                # self.legacy_editor = ...
                pass
            except Exception as e:
                self.logger.warning(f"Failed to initialize legacy editor: {e}")
        
        # 启动DAP服务器
        self._start_dap_server()
        
    def _setup_connections(self):
        """设置信号连接"""
        # Monaco Editor信号
        if self.monaco_editor:
            self.monaco_editor.code_changed.connect(self._on_code_changed)
            self.monaco_editor.file_saved.connect(self._on_file_saved)
            self.monaco_editor.debug_started.connect(self._on_debug_started)
            self.monaco_editor.debug_stopped.connect(self._on_debug_stopped)
        
        # DAP客户端信号
        if self.dap_client:
            self.dap_client.connected.connect(self._on_dap_connected)
            self.dap_client.disconnected.connect(self._on_dap_disconnected)
            self.dap_client.execution_stopped.connect(self._on_execution_stopped)
            self.dap_client.execution_continued.connect(self._on_execution_continued)
        
    def _start_dap_server(self):
        """启动DAP服务器"""
        try:
            if self.dap_server.start():
                self.logger.info("DAP server started successfully")
                # 延迟连接客户端
                QTimer.singleShot(1000, self._connect_dap_client)
            else:
                self.logger.error("Failed to start DAP server")
        except Exception as e:
            self.logger.error(f"Error starting DAP server: {e}")
    
    def _connect_dap_client(self):
        """连接DAP客户端"""
        try:
            if self.dap_client.connect_to_server():
                self.logger.info("DAP client connected successfully")
            else:
                self.logger.warning("Failed to connect DAP client")
        except Exception as e:
            self.logger.error(f"Error connecting DAP client: {e}")
    
    def _switch_editor_mode(self, mode_text: str):
        """切换编辑器模式"""
        if mode_text == "Monaco Editor":
            self.editor_mode = 'monaco'
            self.editor_mode_label.setText("Monaco Editor")
            # 切换到Monaco Editor选项卡
            if self.monaco_editor:
                for i in range(self.editor_tabs.count()):
                    if self.editor_tabs.widget(i) == self.monaco_editor:
                        self.editor_tabs.setCurrentIndex(i)
                        break
        else:
            self.editor_mode = 'legacy'
            self.editor_mode_label.setText("传统编辑器")
            # 切换到传统编辑器选项卡（如果存在）
            if self.legacy_editor:
                for i in range(self.editor_tabs.count()):
                    if self.editor_tabs.widget(i) == self.legacy_editor:
                        self.editor_tabs.setCurrentIndex(i)
                        break
    
    def _auto_open_strategy_file(self):
        """自动打开策略文件"""
        try:
            # 优先使用传入的策略文件路径
            if self.strategy_file_path and os.path.exists(self.strategy_file_path):
                self.load_file(self.strategy_file_path)
                return
            
            # 从设置中读取最后打开的文件
            last_file = self.settings.value('last_opened_file')
            if last_file and os.path.exists(last_file):
                self.load_file(last_file)
                return
            
            # 尝试打开默认策略文件
            default_strategies_dir = os.path.join(os.path.dirname(__file__), 'allstrategies')
            if os.path.exists(default_strategies_dir):
                for file in os.listdir(default_strategies_dir):
                    if file.endswith('.py'):
                        default_file = os.path.join(default_strategies_dir, file)
                        self.load_file(default_file)
                        return
                        
        except Exception as e:
            self.logger.error(f"Error auto-opening strategy file: {e}")
    
    # ==================== 文件操作方法 ====================
    
    def new_file(self):
        """新建文件"""
        if self.check_save_changes():
            self.current_file = None
            self.is_modified = False
            
            # 设置默认内容
            default_content = '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
看海量化交易策略
"""

import pandas as pd
import numpy as np
from datetime import datetime

def initialize(context):
    """初始化函数"""
    pass

def handle_data(context, data):
    """数据处理函数"""
    pass

if __name__ == "__main__":
    print("策略开发中...")
'''
            
            if self.editor_mode == 'monaco' and self.monaco_editor:
                self.monaco_editor.set_content(default_content)
            
            self._update_window_title()
            self.file_status_label.setText("新文件")
    
    def open_file(self):
        """打开文件"""
        if not self.check_save_changes():
            return
            
        file_path, _ = QFileDialog.getOpenFileName(
            self, "打开文件", "", "Python文件 (*.py);;所有文件 (*)"
        )
        
        if file_path:
            self.load_file(file_path)
    
    def save_file(self):
        """保存文件"""
        if self.current_file:
            return self._save_to_file(self.current_file)
        else:
            return self.save_as_file()
    
    def save_as_file(self):
        """另存为文件"""
        file_path, _ = QFileDialog.getSaveFileName(
            self, "另存为", "", "Python文件 (*.py);;所有文件 (*)"
        )
        
        if file_path:
            return self._save_to_file(file_path)
        return False
    
    def load_file(self, file_path: str):
        """加载文件"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            self.current_file = file_path
            self.is_modified = False
            
            # 设置编辑器内容
            if self.editor_mode == 'monaco' and self.monaco_editor:
                self.monaco_editor.load_file(file_path)
            
            # 保存到设置
            self.settings.setValue('last_opened_file', file_path)
            
            self._update_window_title()
            self.file_status_label.setText(f"已打开: {os.path.basename(file_path)}")
            self.file_opened.emit(file_path)
            
            self.logger.info(f"Loaded file: {file_path}")
            
        except Exception as e:
            QMessageBox.critical(self, "错误", f"无法打开文件：{str(e)}")
            self.logger.error(f"Failed to load file {file_path}: {e}")
    
    def _save_to_file(self, file_path: str) -> bool:
        """保存到文件"""
        try:
            if self.editor_mode == 'monaco' and self.monaco_editor:
                # Monaco Editor有自己的保存方法
                success = self.monaco_editor.save_file(file_path)
                if success:
                    self.current_file = file_path
                    self.is_modified = False
                    self._update_window_title()
                    self.file_status_label.setText(f"已保存: {os.path.basename(file_path)}")
                    self.file_saved.emit(file_path)
                    return True
                return False
            else:
                # 传统编辑器的保存逻辑
                # TODO: 实现传统编辑器的保存
                return False
                
        except Exception as e:
            QMessageBox.critical(self, "错误", f"无法保存文件：{str(e)}")
            self.logger.error(f"Failed to save file {file_path}: {e}")
            return False
    
    def check_save_changes(self) -> bool:
        """检查是否需要保存更改"""
        if not self.is_modified:
            return True
            
        reply = QMessageBox.question(
            self, "保存更改", "文件已修改，是否保存？",
            QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel
        )
        
        if reply == QMessageBox.Yes:
            return self.save_file()
        elif reply == QMessageBox.No:
            return True
        else:
            return False
    
    def _update_window_title(self):
        """更新窗口标题"""
        if self.current_file:
            filename = os.path.basename(self.current_file)
            title = f"{filename}{'*' if self.is_modified else ''} - 看海量化增强版编辑器"
        else:
            title = f"未命名{'*' if self.is_modified else ''} - 看海量化增强版编辑器"
        
        self.setWindowTitle(title)
    
    # ==================== 编辑操作方法 ====================
    
    def undo(self):
        """撤销"""
        # TODO: 实现撤销功能
        pass
    
    def redo(self):
        """重做"""
        # TODO: 实现重做功能
        pass
    
    def show_find(self):
        """显示查找对话框"""
        # TODO: 实现查找功能
        pass
    
    def show_replace(self):
        """显示替换对话框"""
        # TODO: 实现替换功能
        pass
    
    # ==================== 调试操作方法 ====================
    
    def toggle_debug(self):
        """切换调试状态"""
        if self.dap_client and self.dap_client.connected_flag:
            # 如果正在调试，停止调试
            self.stop_debug()
        else:
            # 开始调试
            self.start_debug()
    
    def start_debug(self):
        """开始调试"""
        if not self.current_file:
            QMessageBox.warning(self, "调试", "请先打开一个Python文件")
            return
        
        if self.is_modified:
            if not self.save_file():
                return
        
        # 显示调试面板
        self.show_debug_panel()
        
        # 开始调试
        if self.editor_mode == 'monaco' and self.monaco_editor:
            self.monaco_editor.start_debugging()
        
        self.debug_toggle_btn.setText("停止调试")
        self.debug_status_label.setText("调试中")
        self.debug_started.emit()
    
    def stop_debug(self):
        """停止调试"""
        if self.editor_mode == 'monaco' and self.monaco_editor:
            self.monaco_editor.stop_debugging()
        
        self.debug_toggle_btn.setText("开始调试")
        self.debug_status_label.setText("调试就绪")
        self.debug_stopped.emit()
    
    def toggle_breakpoint(self):
        """切换断点"""
        # TODO: 实现断点切换
        pass
    
    def toggle_debug_panel(self):
        """切换调试面板显示"""
        if self.debug_panel.isVisible():
            self.hide_debug_panel()
        else:
            self.show_debug_panel()
    
    def show_debug_panel(self):
        """显示调试面板"""
        self.debug_panel.show()
        self.debug_panel_btn.setChecked(True)
        
        # 调整分割器大小
        total_width = self.main_splitter.width()
        self.main_splitter.setSizes([int(total_width * 0.7), int(total_width * 0.3)])
    
    def hide_debug_panel(self):
        """隐藏调试面板"""
        self.debug_panel.hide()
        self.debug_panel_btn.setChecked(False)
        
        # 调整分割器大小
        total_width = self.main_splitter.width()
        self.main_splitter.setSizes([total_width, 0])
    
    # ==================== 信号处理方法 ====================
    
    def _on_code_changed(self, content: str):
        """代码内容改变处理"""
        self.is_modified = True
        self._update_window_title()
        self.file_status_label.setText("已修改")
    
    def _on_file_saved(self, file_path: str):
        """文件保存处理"""
        self.current_file = file_path
        self.is_modified = False
        self._update_window_title()
        self.file_status_label.setText(f"已保存: {os.path.basename(file_path)}")
    
    def _on_debug_started(self):
        """调试开始处理"""
        self.debug_status_label.setText("调试会话已开始")
    
    def _on_debug_stopped(self):
        """调试停止处理"""
        self.debug_status_label.setText("调试会话已结束")
    
    def _on_dap_connected(self):
        """DAP连接成功处理"""
        self.debug_status_label.setText("DAP已连接")
    
    def _on_dap_disconnected(self):
        """DAP连接断开处理"""
        self.debug_status_label.setText("DAP已断开")
    
    def _on_execution_stopped(self, reason: str):
        """执行停止处理"""
        self.debug_status_label.setText(f"已暂停: {reason}")
    
    def _on_execution_continued(self):
        """执行继续处理"""
        self.debug_status_label.setText("运行中")
    
    # ==================== 窗口事件处理 ====================
    
    def closeEvent(self, event):
        """关闭事件处理"""
        # 停止调试
        if self.dap_client and self.dap_client.connected_flag:
            self.stop_debug()
        
        # 停止DAP服务器
        if self.dap_server:
            self.dap_server.stop_server()
        
        # 检查保存更改
        if self.check_save_changes():
            # 保存窗口状态
            self.settings.setValue('window_geometry', self.saveGeometry())
            self.settings.setValue('window_state', self.saveState())
            event.accept()
        else:
            event.ignore()
    
    def resizeEvent(self, event):
        """窗口大小改变事件"""
        super().resizeEvent(event)
        # 通知Monaco Editor调整大小
        if self.monaco_editor:
            QTimer.singleShot(100, lambda: self.monaco_editor.resizeEvent(event))


if __name__ == '__main__':
    import sys
    from PyQt5.QtWidgets import QApplication
    
    # 设置日志
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    app = QApplication(sys.argv)
    
    # 设置应用程序属性
    app.setApplicationName("看海量化增强版编辑器")
    app.setApplicationVersion("2.0")
    
    # 创建并显示主窗口
    window = EnhancedCodeEditorWindow()
    window.show()
    
    # 运行应用程序
    sys.exit(app.exec_())