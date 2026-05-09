#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
代码编辑器窗口模块

功能：
- 独立的代码编辑器窗口
- 基本的文件操作（新建、打开、保存、另存为）
- 文本编辑功能
- 菜单栏和工具栏
"""

import sys
import os
import re
import subprocess
from PyQt5.QtWidgets import (
    QMainWindow, QTextEdit, QVBoxLayout, QHBoxLayout, QWidget,
    QMenuBar, QMenu, QAction, QToolBar, QFileDialog, QMessageBox,
    QStatusBar, QLabel, QDesktopWidget, QApplication, QDialog, 
    QLineEdit, QPushButton, QCheckBox, QGridLayout, QSplitter
)
from PyQt5.QtCore import Qt, QFileInfo, pyqtSignal, QTimer
from PyQt5.QtGui import QIcon, QFont, QKeySequence, QColor, QTextCursor
from PyQt5.Qsci import QsciScintilla, QsciLexerPython, QsciAPIs
from khUiScale import get_ui_font_scale

# 导入调试器模块
try:
    from .DebuggerModule import DebuggerCore
    from .DebuggerUI import DebuggerPanel
except ImportError:
    # 如果相对导入失败，尝试绝对导入
    from DebuggerModule import DebuggerCore
    from DebuggerUI import DebuggerPanel

# 尝试导入Jedi用于代码补全
try:
    import jedi
    JEDI_AVAILABLE = True
except ImportError:
    JEDI_AVAILABLE = False
    print("Jedi库未安装，代码补全功能将不可用")

class CodeEditorWindow(QMainWindow):
    """代码编辑器主窗口"""
    
    def __init__(self, parent=None, strategy_file_path=None):
        super().__init__(parent)
        self.parent_window = parent
        self.current_file = None
        self.is_modified = False
        self.strategy_file_path = strategy_file_path  # 传入的策略文件路径
        
        # 检测屏幕分辨率并设置字体缩放比例
        self.font_scale = self.detect_screen_resolution()
        
        # 初始化调试器
        self.debugger_core = DebuggerCore()
        self.debugger_panel = None
        self.breakpoint_markers = {}  # 存储断点标记 {行号: marker_handle}
        
        self.init_ui()
        self.setup_connections()
        self.setup_debugger()
        
        # 自动打开策略文件
        self.auto_open_strategy_file()
    
    def auto_open_strategy_file(self):
        """自动打开策略文件"""
        try:
            # 优先使用传入的策略文件路径
            if self.strategy_file_path and os.path.exists(self.strategy_file_path):
                self.load_file(self.strategy_file_path)
                return
            
            # 从QSettings读取策略文件路径
            from PyQt5.QtCore import QSettings
            settings = QSettings('KHQuant', 'StockAnalyzer')
            
            # 尝试从不同的设置键读取策略文件路径
            strategy_paths = [
                settings.value('strategy_file'),  # khQuant系统的策略文件
                settings.value('last_opened_strategy'),  # 最后打开的策略文件
                settings.value('current_strategy_path')  # 当前策略路径
            ]
            
            for path in strategy_paths:
                if path and os.path.exists(path) and path.endswith('.py'):
                    self.load_file(path)
                    return
            
            # 如果没有找到策略文件，尝试打开默认策略目录中的文件
            default_strategies_dir = os.path.join(os.path.dirname(__file__), 'allstrategies')
            if os.path.exists(default_strategies_dir):
                for file in os.listdir(default_strategies_dir):
                    if file.endswith('.py'):
                        default_file = os.path.join(default_strategies_dir, file)
                        self.load_file(default_file)
                        return
                        
        except Exception as e:
            print(f"自动打开策略文件时出错: {str(e)}")
        
    def init_ui(self):
        """初始化用户界面"""
        # 设置窗口标题栏颜色（仅适用于Windows）
        if sys.platform == 'win32':
            try:
                from ctypes import windll, c_int, byref, sizeof
                from ctypes.wintypes import DWORD

                DWMWA_USE_IMMERSIVE_DARK_MODE = 20
                DWMWA_CAPTION_COLOR = 35
                
                hwnd = int(self.winId())
                # 先尝试启用深色模式（一些较新Windows版本需要这个才能让标题栏颜色生效）
                windll.dwmapi.DwmSetWindowAttribute(
                    hwnd,
                    DWMWA_USE_IMMERSIVE_DARK_MODE,
                    byref(c_int(1)), # 1 for true, 0 for false, 2 for force true
                    sizeof(c_int)
                )
                
                # 设置标题栏颜色为 #2b2b2b
                # BGR format: 0x00bbggrr
                caption_color_val = 0x002B2B2B 
                caption_color = DWORD(caption_color_val)
                windll.dwmapi.DwmSetWindowAttribute(
                    hwnd,
                    DWMWA_CAPTION_COLOR,
                    byref(caption_color),
                    sizeof(caption_color)
                )

            except Exception as e:
                import logging
                logging.warning(f"设置Windows标题栏深色模式或颜色失败: {str(e)}")
        
        self.setWindowTitle("代码编辑器")
        self.setGeometry(200, 200, 1200, 800)
        
        # 创建主布局区域作为中央部件
        self.create_main_layout()
        
        # 创建菜单栏
        self.create_menu_bar()
        
        # 创建工具栏
        self.create_tool_bar()
        
        # 创建状态栏
        self.create_status_bar()
        
        # 应用样式
        self.apply_style()
        
    def detect_screen_resolution(self):
        """检测屏幕分辨率并返回字体缩放比例"""
        return get_ui_font_scale()

    def apply_ui_scale(self, scale=None):
        """应用界面字号倍率到当前窗口"""
        if scale is None:
            scale = get_ui_font_scale()
        self.font_scale = scale
        self.apply_style()
        

        

        

        
    def create_main_layout(self):
        """创建主布局（包含编辑器和调试面板）"""
        # 创建主分割器
        main_splitter = QSplitter(Qt.Horizontal)
        
        # 创建代码编辑器
        self.create_editor_widget()
        main_splitter.addWidget(self.text_editor)
        
        # 创建调试面板（初始隐藏）
        self.create_integrated_debug_panel()
        main_splitter.addWidget(self.debugger_panel)
        
        # 设置分割器比例（编辑器占大部分空间）
        main_splitter.setSizes([800, 400])
        main_splitter.setCollapsible(1, True)  # 调试面板可折叠
        
        # 初始隐藏调试面板
        self.debugger_panel.hide()
        
        # 设置为中央部件
        self.setCentralWidget(main_splitter)
        self.main_splitter = main_splitter
    
    def create_integrated_debug_panel(self):
        """创建集成的调试面板"""
        self.debugger_panel = DebuggerPanel()
        
        # 连接调试面板信号
        self.debugger_panel.start_debug_action.triggered.connect(self.start_debug)
        self.debugger_panel.stop_debug_action.triggered.connect(self.stop_debug)
        self.debugger_panel.continue_action.triggered.connect(self.debugger_core.continue_execution)
        self.debugger_panel.step_over_action.triggered.connect(self.debugger_core.step_over)
        self.debugger_panel.step_into_action.triggered.connect(self.debugger_core.step_into)
        self.debugger_panel.step_out_action.triggered.connect(self.debugger_core.step_out)
        
        # 连接调试模式改变信号
        self.debugger_panel.debug_mode_changed.connect(self.debugger_core.set_debug_mode)
        
        # 连接断点管理信号
        self.debugger_panel.breakpoint_manager.clear_all_btn.clicked.connect(self.clear_all_breakpoints)
        self.debugger_panel.breakpoint_manager.breakpoint_double_clicked.connect(self.goto_breakpoint)
    
    def create_editor_widget(self):
        """创建代码编辑器组件"""
        # 创建QsciScintilla编辑器
        self.text_editor = QsciScintilla()
        
        # 设置字体
        font = QFont("Consolas", 11)
        self.text_editor.setFont(font)
        
        # 配置Python语法高亮
        lexer = QsciLexerPython()
        lexer.setFont(font)
        
        # 设置深色主题配色
        lexer.setDefaultColor(QColor("#e8e8e8"))  # 默认文本颜色
        lexer.setDefaultPaper(QColor("#2b2b2b"))  # 默认背景色
        
        # 使用正确的QsciLexerPython常量，设置前景色和背景色
        dark_bg = QColor("#2b2b2b")  # 深色背景
        
        # 为每个语法元素设置颜色和背景
        lexer.setColor(QColor("#569cd6"), lexer.Keyword)  # 关键字
        lexer.setPaper(dark_bg, lexer.Keyword)
        
        lexer.setColor(QColor("#ce9178"), lexer.SingleQuotedString)  # 单引号字符串
        lexer.setPaper(dark_bg, lexer.SingleQuotedString)
        
        lexer.setColor(QColor("#ce9178"), lexer.DoubleQuotedString)  # 双引号字符串
        lexer.setPaper(dark_bg, lexer.DoubleQuotedString)
        
        lexer.setColor(QColor("#6a9955"), lexer.Comment)  # 注释
        lexer.setPaper(dark_bg, lexer.Comment)
        
        lexer.setColor(QColor("#b5cea8"), lexer.Number)  # 数字
        lexer.setPaper(dark_bg, lexer.Number)
        
        lexer.setColor(QColor("#4ec9b0"), lexer.ClassName)  # 类名
        lexer.setPaper(dark_bg, lexer.ClassName)
        
        lexer.setColor(QColor("#dcdcaa"), lexer.FunctionMethodName)  # 函数名
        lexer.setPaper(dark_bg, lexer.FunctionMethodName)
        
        lexer.setColor(QColor("#c586c0"), lexer.Operator)  # 操作符
        lexer.setPaper(dark_bg, lexer.Operator)
        
        # 添加更多语法元素的深色背景设置
        lexer.setColor(QColor("#9cdcfe"), lexer.Identifier)  # 标识符
        lexer.setPaper(dark_bg, lexer.Identifier)
        
        lexer.setColor(QColor("#ce9178"), lexer.TripleSingleQuotedString)  # 三重单引号字符串
        lexer.setPaper(dark_bg, lexer.TripleSingleQuotedString)
        
        lexer.setColor(QColor("#ce9178"), lexer.TripleDoubleQuotedString)  # 三重双引号字符串
        lexer.setPaper(dark_bg, lexer.TripleDoubleQuotedString)
        
        lexer.setColor(QColor("#6a9955"), lexer.CommentBlock)  # 块注释
        lexer.setPaper(dark_bg, lexer.CommentBlock)
        
        lexer.setColor(QColor("#4fc1ff"), lexer.Decorator)  # 装饰器
        lexer.setPaper(dark_bg, lexer.Decorator)
        
        # 添加更多可能的语法元素背景色设置
        try:
            # f-string相关
            if hasattr(lexer, 'UnclosedString'):
                lexer.setColor(QColor("#ce9178"), lexer.UnclosedString)
                lexer.setPaper(dark_bg, lexer.UnclosedString)
            
            if hasattr(lexer, 'HighlightedIdentifier'):
                lexer.setColor(QColor("#9cdcfe"), lexer.HighlightedIdentifier)
                lexer.setPaper(dark_bg, lexer.HighlightedIdentifier)
                
            # 其他可能的字符串类型
            for attr_name in dir(lexer):
                if 'String' in attr_name and hasattr(lexer, attr_name):
                    attr_value = getattr(lexer, attr_name)
                    if isinstance(attr_value, int) and attr_value >= 0:
                        lexer.setColor(QColor("#ce9178"), attr_value)
                        lexer.setPaper(dark_bg, attr_value)
        except Exception as e:
            pass  # 忽略可能的属性错误
        
        # 设置默认样式的背景
        lexer.setColor(QColor("#e8e8e8"), lexer.Default)  # 默认文本
        lexer.setPaper(dark_bg, lexer.Default)
        
        self.text_editor.setLexer(lexer)
        
        # 设置编辑器背景色
        self.text_editor.setPaper(QColor("#2b2b2b"))
        self.text_editor.setColor(QColor("#e8e8e8"))
        
        # 启用行号显示
        self.text_editor.setMarginType(0, QsciScintilla.NumberMargin)
        self.text_editor.setMarginWidth(0, "0000")
        self.text_editor.setMarginLineNumbers(0, True)
        self.text_editor.setMarginsBackgroundColor(QColor("#2b2b2b"))  # 行号区域背景
        self.text_editor.setMarginsForegroundColor(QColor("#858585"))  # 行号文字颜色
        
        # 设置断点边距
        self.text_editor.setMarginType(1, QsciScintilla.SymbolMargin)
        self.text_editor.setMarginWidth(1, 20)
        self.text_editor.setMarginLineNumbers(1, False)
        self.text_editor.setMarginMarkerMask(1, 0x02)
        self.text_editor.setMarginSensitivity(1, True)
        self.text_editor.setMarginBackgroundColor(1, QColor("#2b2b2b"))
        
        # 定义断点标记
        self.text_editor.markerDefine(QsciScintilla.Circle, 1)
        self.text_editor.setMarkerBackgroundColor(QColor("#ff4444"), 1)
        self.text_editor.setMarkerForegroundColor(QColor("#ffffff"), 1)
        
        # 连接边距点击信号
        self.text_editor.marginClicked.connect(self.on_margin_clicked)
        
        # 确保所有边距都有正确的背景色
        for i in range(5):  # 设置多个边距的背景色
            self.text_editor.setMarginBackgroundColor(i, QColor("#2b2b2b"))
        
        # 启用代码折叠
        self.text_editor.setFolding(QsciScintilla.BoxedTreeFoldStyle)
        
        # 设置折叠区域的背景色
        self.text_editor.setFoldMarginColors(QColor("#2b2b2b"), QColor("#2b2b2b"))
        
        # 设置Tab宽度
        self.text_editor.setTabWidth(4)
        self.text_editor.setIndentationsUseTabs(False)
        self.text_editor.setAutoIndent(True)
        
        # 启用增强的括号匹配
        self.text_editor.setBraceMatching(QsciScintilla.StrictBraceMatch)
        
        # 设置括号匹配的颜色
        self.text_editor.setMatchedBraceBackgroundColor(QColor("#4A90E2"))  # 匹配括号背景色
        self.text_editor.setMatchedBraceForegroundColor(QColor("#FFFFFF"))  # 匹配括号前景色
        self.text_editor.setUnmatchedBraceBackgroundColor(QColor("#FF6B6B"))  # 不匹配括号背景色
        self.text_editor.setUnmatchedBraceForegroundColor(QColor("#FFFFFF"))  # 不匹配括号前景色
        
        # 设置当前行高亮
        self.text_editor.setCaretLineVisible(True)
        self.text_editor.setCaretLineBackgroundColor(QColor("#404040"))  # 当前行背景色
        
        # 设置选择背景色
        self.text_editor.setSelectionBackgroundColor(QColor("#264f78"))  # 选择文本背景色
        
        # 设置光标颜色为蓝色
        self.text_editor.setCaretForegroundColor(QColor("#4A90E2"))  # 蓝色光标
        self.text_editor.setCaretWidth(2)  # 设置光标宽度
        
        # 配置智能功能
        self.setup_autocompletion()
        self.setup_enhanced_editing()
        
        # 将编辑器设置为主窗口的中央部件
        self.setCentralWidget(self.text_editor)
        
    def create_menu_bar(self):
        """创建菜单栏"""
        menubar = self.menuBar()
        
        # 文件菜单
        file_menu = menubar.addMenu('文件(&F)')
        
        # 新建文件
        new_action = QAction('新建(&N)', self)
        new_action.setShortcut(QKeySequence.New)
        new_action.triggered.connect(self.new_file)
        file_menu.addAction(new_action)
        
        # 打开文件
        open_action = QAction('打开(&O)', self)
        open_action.setShortcut(QKeySequence.Open)
        open_action.triggered.connect(self.open_file)
        file_menu.addAction(open_action)
        
        file_menu.addSeparator()
        
        # 保存文件
        save_action = QAction('保存(&S)', self)
        save_action.setShortcut(QKeySequence.Save)
        save_action.triggered.connect(self.save_file)
        file_menu.addAction(save_action)
        
        # 另存为
        save_as_action = QAction('另存为(&A)', self)
        save_as_action.setShortcut(QKeySequence.SaveAs)
        save_as_action.triggered.connect(self.save_as_file)
        file_menu.addAction(save_as_action)
        
        file_menu.addSeparator()
        
        # 退出
        exit_action = QAction('退出(&X)', self)
        exit_action.setShortcut(QKeySequence.Quit)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)
        
        # 编辑菜单
        edit_menu = menubar.addMenu('编辑(&E)')
        
        # 撤销
        undo_action = QAction('撤销(&U)', self)
        undo_action.setShortcut(QKeySequence.Undo)
        undo_action.triggered.connect(self.text_editor.undo)
        edit_menu.addAction(undo_action)
        
        # 重做
        redo_action = QAction('重做(&R)', self)
        redo_action.setShortcut(QKeySequence.Redo)
        redo_action.triggered.connect(self.text_editor.redo)
        edit_menu.addAction(redo_action)
        
        edit_menu.addSeparator()
        
        # 复制
        copy_action = QAction('复制(&C)', self)
        copy_action.setShortcut(QKeySequence.Copy)
        copy_action.triggered.connect(self.text_editor.copy)
        edit_menu.addAction(copy_action)
        
        # 粘贴
        paste_action = QAction('粘贴(&P)', self)
        paste_action.setShortcut(QKeySequence.Paste)
        paste_action.triggered.connect(self.text_editor.paste)
        edit_menu.addAction(paste_action)
        
        # 全选
        select_all_action = QAction('全选(&A)', self)
        select_all_action.setShortcut(QKeySequence.SelectAll)
        select_all_action.triggered.connect(self.text_editor.selectAll)
        edit_menu.addAction(select_all_action)
        
        edit_menu.addSeparator()
        
        # 查找
        find_action = QAction('查找(&F)', self)
        find_action.setShortcut(QKeySequence.Find)
        find_action.triggered.connect(self.show_find_dialog)
        edit_menu.addAction(find_action)
        
        # 替换
        replace_action = QAction('替换(&H)', self)
        replace_action.setShortcut(QKeySequence.Replace)
        replace_action.triggered.connect(self.show_replace_dialog)
        edit_menu.addAction(replace_action)
        
        # 调试菜单
        debug_menu = menubar.addMenu('调试(&D)')
        
        # 开始调试
        start_debug_action = QAction('开始调试(&S)', self)
        start_debug_action.setShortcut('F5')
        start_debug_action.triggered.connect(self.start_debug)
        debug_menu.addAction(start_debug_action)
        
        # 停止调试
        stop_debug_action = QAction('停止调试(&T)', self)
        stop_debug_action.setShortcut('Shift+F5')
        stop_debug_action.triggered.connect(self.stop_debug)
        debug_menu.addAction(stop_debug_action)
        
        debug_menu.addSeparator()
        
        # 切换断点
        toggle_breakpoint_action = QAction('切换断点(&B)', self)
        toggle_breakpoint_action.setShortcut('F9')
        toggle_breakpoint_action.triggered.connect(self.toggle_breakpoint)
        debug_menu.addAction(toggle_breakpoint_action)
        
        # 清除所有断点
        clear_breakpoints_action = QAction('清除所有断点(&C)', self)
        clear_breakpoints_action.triggered.connect(self.clear_all_breakpoints)
        debug_menu.addAction(clear_breakpoints_action)
        
        debug_menu.addSeparator()
        
        # 显示/隐藏调试面板
        toggle_debug_panel_action = QAction('显示调试面板(&P)', self)
        toggle_debug_panel_action.setShortcut('F12')
        toggle_debug_panel_action.triggered.connect(self.toggle_debug_panel)
        debug_menu.addAction(toggle_debug_panel_action)
        
        # 格式化菜单
        format_menu = menubar.addMenu('格式(&M)')
        
        # 格式化代码
        format_action = QAction('格式化代码(&F)', self)
        format_action.setShortcut(QKeySequence('Ctrl+Shift+F'))
        format_action.triggered.connect(self.format_code)
        format_menu.addAction(format_action)
        
    def create_tool_bar(self):
        """创建工具栏"""
        toolbar = self.addToolBar('主工具栏')
        
        # 设置工具栏样式：显示图标和文字，文字在下方，更白的主题
        toolbar.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        toolbar.setStyleSheet("""
            QToolBar {
                font-size: 16px;
                spacing: 3px;
                color: #f0f0f0;
            }
            QToolButton {
                font-size: 16px;
                padding: 2px;
                color: #f0f0f0;
            }
            QToolButton QIcon {
                color: #f0f0f0;
            }
        """)
        
        # 新建按钮
        new_action = QAction(QIcon('icons/new.svg'), '新建', self)
        new_action.triggered.connect(self.new_file)
        toolbar.addAction(new_action)
        
        # 打开按钮
        open_action = QAction(QIcon('icons/open.svg'), '打开', self)
        open_action.triggered.connect(self.open_file)
        toolbar.addAction(open_action)
        
        # 保存按钮
        save_action = QAction(QIcon('icons/save.svg'), '保存', self)
        save_action.triggered.connect(self.save_file)
        toolbar.addAction(save_action)
        
        toolbar.addSeparator()
        
        # 查找按钮
        find_action = QAction(QIcon('icons/search.svg'), '查找', self)
        find_action.setShortcut(QKeySequence.Find)
        find_action.triggered.connect(self.show_find_dialog)
        toolbar.addAction(find_action)
        
        # 替换按钮
        replace_action = QAction(QIcon('icons/replace.svg'), '替换', self)
        replace_action.setShortcut(QKeySequence.Replace)
        replace_action.triggered.connect(self.show_replace_dialog)
        toolbar.addAction(replace_action)
        
        # 格式化按钮
        format_action = QAction(QIcon('icons/format.svg'), '格式化', self)
        format_action.setShortcut(QKeySequence('Ctrl+Shift+F'))
        format_action.triggered.connect(self.format_code)
        toolbar.addAction(format_action)
        
        toolbar.addSeparator()
        
        # 运行按钮（预留）
        run_action = QAction(QIcon('icons/play.svg'), '运行', self)
        run_action.triggered.connect(self.run_code)
        toolbar.addAction(run_action)
        
        # 调试按钮
        debug_action = QAction(QIcon('icons/debug.svg'), '调试', self)
        debug_action.triggered.connect(self.start_debug)
        toolbar.addAction(debug_action)
        
        # 调试面板切换按钮
        debug_panel_action = QAction(QIcon('icons/panel.svg'), '调试面板', self)
        debug_panel_action.triggered.connect(self.toggle_debug_panel)
        toolbar.addAction(debug_panel_action)
        
    def create_status_bar(self):
        """创建状态栏"""
        self.status_bar = self.statusBar()
        
        # 文件信息标签
        self.file_label = QLabel("就绪")
        self.status_bar.addWidget(self.file_label)
        
        # 工作目录标签
        self.status_folder_label = QLabel(f"工作目录: {os.getcwd()}")
        self.status_bar.addWidget(self.status_folder_label)
        
        # 行列信息标签
        self.cursor_label = QLabel("行: 1, 列: 1")
        self.status_bar.addPermanentWidget(self.cursor_label)
        
    def setup_connections(self):
        """设置信号连接"""
        # 文本变化时标记为已修改
        self.text_editor.textChanged.connect(self.on_text_changed)
        
        # 光标位置变化时更新状态栏 (QsciScintilla信号参数为line, index)
        self.text_editor.cursorPositionChanged.connect(self.update_cursor_position)
        

        
    def apply_style(self):
        """应用与主界面一致的深色主题样式，支持字体缩放"""
        # 计算缩放后的字体大小
        font_12 = int(12 * self.font_scale)
        font_13 = int(13 * self.font_scale)
        font_14 = int(14 * self.font_scale)
        font_16 = int(16 * self.font_scale)
        
        # 计算控件尺寸
        button_height = max(30, int(30 * self.font_scale))
        input_height = max(25, int(25 * self.font_scale))
        padding = max(4, int(4 * self.font_scale))
        
        # 与主界面保持一致的配色方案，使用缩放字体
        unified_style = f"""
        /* 主窗口样式 */
        QMainWindow {{
            background-color: #2b2b2b;
            color: #e8e8e8;
            border: none;
            font-size: {font_14}px;
        }}
        

        
        /* 基础组件样式 */
        QWidget {{
            background-color: #2b2b2b;
            color: #e8e8e8;
            font-size: {font_13}px;
        }}
        
        /* 文本编辑器样式 */
        QTextEdit {{
            background-color: #2b2b2b;
            color: #e8e8e8;
            border: 1px solid #404040;
            border-radius: 4px;
            font-family: 'Consolas', 'Monaco', 'Courier New', monospace;
            font-size: {font_14}px;
            line-height: 1.5;
            selection-background-color: #264f78;
            selection-color: #ffffff;
        }}
        
        /* QsciScintilla编辑器样式 */
        QsciScintilla {{
            background-color: #2b2b2b;
            color: #e8e8e8;
            border: 1px solid #404040;
            border-radius: 4px;
            font-family: 'Consolas', 'Monaco', 'Courier New', monospace;
            font-size: {font_14}px;
            selection-background-color: #264f78;
            selection-color: #ffffff;
        }}
        
        /* QsciScintilla边距和其他区域样式 */
        QsciScintilla QWidget {{
            background-color: #2b2b2b;
            color: #e8e8e8;
        }}
        
        /* 文件树样式 */
        QTreeWidget {{
            background-color: #333333;
            color: #e8e8e8;
            border: 1px solid #404040;
            border-radius: 4px;
            alternate-background-color: #383838;
            font-size: {font_13}px;
        }}
        QTreeWidget::item {{
            padding: {padding}px;
            border: none;
        }}
        QTreeWidget::item:selected {{
            background-color: #505050;
            color: #ffffff;
        }}
        QTreeWidget::item:hover {{
            background-color: #454545;
        }}
        
        /* 菜单栏样式 */
        QMenuBar {{
            background-color: #333333;
            color: #e8e8e8;
            border: none;
            border-bottom: 1px solid #404040;
            padding: 2px;
            font-size: {font_13}px;
        }}
        QMenuBar::item {{
            background-color: transparent;
            padding: {padding}px {int(padding*2)}px;
            margin: 0px 2px;
            border-radius: 4px;
        }}
        QMenuBar::item:selected {{
            background-color: #505050;
        }}
        QMenuBar::item:pressed {{
            background-color: #454545;
        }}
        
        /* 菜单样式 */
        QMenu {{
            background-color: #333333;
            color: #e8e8e8;
            border: 1px solid #404040;
            border-radius: 4px;
            padding: 4px;
            font-size: {font_13}px;
        }}
        QMenu::item {{
            padding: {padding}px {int(padding*3)}px;
            border-radius: 4px;
        }}
        QMenu::item:selected {{
            background-color: #505050;
        }}
        QMenu::separator {{
            height: 1px;
            background-color: #404040;
            margin: 4px 0px;
        }}
        
        /* 工具栏样式 */
        QToolBar {{
            background-color: #333333;
            border: none;
            spacing: 10px;
            padding: 5px;
        }}
        QToolButton {{
            background-color: #505050;
            border: none;
            border-radius: 4px;
            padding: {int(padding*0.8)}px {padding}px;
            color: #f0f0f0;
            min-width: {int(45 * self.font_scale)}px;
            min-height: {max(18, int(18 * self.font_scale))}px;
            font-weight: bold;
            font-size: {int(13 * self.font_scale)}px;
        }}
        QToolButton:hover {{
            background-color: #606060;
        }}
        QToolButton:pressed {{
            background-color: #454545;
        }}
        QToolButton:disabled {{
            background-color: #404040;
            color: #808080;
        }}
        
        /* 状态栏样式 */
        QStatusBar {{
            background-color: #333333;
            color: #e8e8e8;
            padding: 4px;
            border-top: 1px solid #404040;
            font-size: {font_12}px;
        }}
        
        /* 分割器样式 */
        QSplitter::handle {{
            background-color: #404040;
        }}
        QSplitter::handle:horizontal {{
            width: {max(3, int(3 * self.font_scale))}px;
        }}
        QSplitter::handle:vertical {{
            height: {max(3, int(3 * self.font_scale))}px;
        }}
        
        /* 滚动条样式 */
        QScrollBar:vertical {{
            background-color: #2b2b2b;
            width: {max(12, int(12 * self.font_scale))}px;
            margin: 0px;
        }}
        QScrollBar::handle:vertical {{
            background-color: #505050;
            min-height: {max(20, int(20 * self.font_scale))}px;
            border-radius: {max(6, int(6 * self.font_scale))}px;
            margin: 2px;
        }}
        QScrollBar::handle:vertical:hover {{
            background-color: #606060;
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0px;
        }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
            background: none;
        }}
        
        QScrollBar:horizontal {{
            background-color: #2b2b2b;
            height: {max(12, int(12 * self.font_scale))}px;
            margin: 0px;
        }}
        QScrollBar::handle:horizontal {{
            background-color: #505050;
            min-width: {max(20, int(20 * self.font_scale))}px;
            border-radius: {max(6, int(6 * self.font_scale))}px;
            margin: 2px;
        }}
        QScrollBar::handle:horizontal:hover {{
            background-color: #606060;
        }}
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
            width: 0px;
        }}
        QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
            background: none;
        }}
        """
        self.setStyleSheet(unified_style)
        
    # 文件操作方法
    def new_file(self):
        """新建文件"""
        if self.check_save_changes():
            self.text_editor.clear()
            self.current_file = None
            self.is_modified = False
            self.update_window_title()
            self.file_label.setText("新建文件")
            
    def open_file(self):
        """打开文件"""
        if self.check_save_changes():
            file_path, _ = QFileDialog.getOpenFileName(
                self, '打开文件', '', 
                'Python文件 (*.py);;策略文件 (*.kh);;所有文件 (*)'
            )
            if file_path:
                self.load_file(file_path)
    

                
    def save_file(self):
        """保存文件"""
        if self.current_file:
            self.write_file(self.current_file)
        else:
            self.save_as_file()
            
    def save_as_file(self):
        """另存为文件"""
        file_path, _ = QFileDialog.getSaveFileName(
            self, "另存为", "", 
            "Python文件 (*.py);;策略文件 (*.kh);;所有文件 (*.*)"
        )
        if file_path:
            self.write_file(file_path)
            self.current_file = file_path
            self.update_window_title()
            
    def load_file(self, file_path):
        """加载文件内容"""
        try:
            with open(file_path, 'r', encoding='utf-8') as file:
                content = file.read()
                self.text_editor.setText(content)
                self.current_file = file_path
                self.is_modified = False
                self.update_window_title()
                self.file_label.setText(f"已打开: {os.path.basename(file_path)}")

        except Exception as e:
            QMessageBox.critical(self, "错误", f"无法打开文件: {str(e)}")
            
    def write_file(self, file_path):
        """写入文件内容"""
        try:
            with open(file_path, 'w', encoding='utf-8') as file:
                file.write(self.text_editor.text())
                self.is_modified = False
                self.update_window_title()
                self.file_label.setText(f"已保存: {os.path.basename(file_path)}")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"无法保存文件: {str(e)}")
            
    def check_save_changes(self):
        """检查是否需要保存更改"""
        if self.is_modified:
            reply = QMessageBox.question(
                self, "保存更改", 
                "文件已修改，是否保存更改？",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel
            )
            if reply == QMessageBox.Yes:
                self.save_file()
                return True
            elif reply == QMessageBox.No:
                return True
            else:
                return False
        return True
        
    def update_window_title(self):
        """更新窗口标题"""
        title = "代码编辑器"
        if self.current_file:
            title += f" - {os.path.basename(self.current_file)}"
        if self.is_modified:
            title += " *"
        self.setWindowTitle(title)
        
    def on_text_changed(self):
        """文本变化事件"""
        self.is_modified = True
        self.update_window_title()
        
    def update_cursor_position(self, line=None, index=None):
        """更新光标位置显示"""
        if line is not None and index is not None:
            # QsciScintilla信号直接提供line和index参数
            self.cursor_label.setText(f"行: {line + 1}, 列: {index + 1}")
        else:
            # 手动获取光标位置（兼容性处理）
            line, index = self.text_editor.getCursorPosition()
            self.cursor_label.setText(f"行: {line + 1}, 列: {index + 1}")
        

                
    def run_code(self):
        """运行代码（预留功能）"""
        QMessageBox.information(self, "提示", "运行功能将在后续版本中实现")
        
    def debug_strategy(self):
        """调试策略 - 在回测系统中运行当前策略"""
        try:
            # 检查是否有打开的文件
            if not self.current_file:
                QMessageBox.warning(self, "警告", "请先打开一个策略文件")
                return
                
            # 检查文件是否为Python文件
            if not self.current_file.endswith('.py'):
                QMessageBox.warning(self, "警告", "只能调试Python策略文件")
                return
                
            # 保存当前文件
            if self.is_modified:
                self.save_file()
                
            # 导入回测框架
            try:
                from khFrame import KhQuantFramework
                from khConfig import KhConfig
            except ImportError as e:
                QMessageBox.critical(self, "错误", f"无法导入回测框架：{str(e)}")
                return
                
            # 检查配置文件是否存在
            config_path = "config.json"
            if not os.path.exists(config_path):
                QMessageBox.critical(self, "错误", f"配置文件 {config_path} 不存在")
                return
                
            # 创建回测框架实例并运行
            QMessageBox.information(self, "调试", f"开始调试策略：{os.path.basename(self.current_file)}")
            
            # 在新线程中运行回测，避免阻塞UI
            import threading
            def run_backtest():
                try:
                    framework = KhQuantFramework(config_path, self.current_file)
                    framework.run()
                    QMessageBox.information(self, "调试完成", "策略调试运行完成")
                except Exception as e:
                    QMessageBox.critical(self, "调试错误", f"策略调试失败：{str(e)}")
                    
            thread = threading.Thread(target=run_backtest)
            thread.daemon = True
            thread.start()
            
        except Exception as e:
            QMessageBox.critical(self, "错误", f"调试功能出现错误：{str(e)}")
        
    def setup_autocompletion(self):
        """设置自动补全功能"""
        # 启用自动补全
        self.text_editor.setAutoCompletionSource(QsciScintilla.AcsAll)
        self.text_editor.setAutoCompletionThreshold(2)  # 输入2个字符后显示补全
        self.text_editor.setAutoCompletionCaseSensitivity(False)
        self.text_editor.setAutoCompletionUseSingle(QsciScintilla.AcusNever)
        
        # 如果Jedi可用，设置智能补全
        if JEDI_AVAILABLE:
            self.setup_jedi_completion()
        else:
            # 使用基本的API补全
            self.setup_basic_completion()
    
    def setup_jedi_completion(self):
        """设置Jedi智能补全"""
        # 连接文本变化信号到补全处理
        self.text_editor.textChanged.connect(self.on_text_changed_for_completion)
        
        # 创建补全定时器，避免频繁触发
        self.completion_timer = QTimer()
        self.completion_timer.setSingleShot(True)
        self.completion_timer.timeout.connect(self.update_jedi_completion)
        
    def setup_basic_completion(self):
        """设置基本API补全"""
        # 创建API对象
        apis = QsciAPIs(self.text_editor.lexer())
        
        # 添加Python内置关键字和函数
        python_keywords = [
            'and', 'as', 'assert', 'break', 'class', 'continue', 'def', 'del',
            'elif', 'else', 'except', 'exec', 'finally', 'for', 'from', 'global',
            'if', 'import', 'in', 'is', 'lambda', 'not', 'or', 'pass', 'print',
            'raise', 'return', 'try', 'while', 'with', 'yield', 'True', 'False',
            'None', 'len', 'str', 'int', 'float', 'list', 'dict', 'tuple', 'set',
            'range', 'enumerate', 'zip', 'open', 'file', 'input', 'raw_input'
        ]
        
        for keyword in python_keywords:
            apis.add(keyword)
        
        # 准备API
        apis.prepare()
        
    def on_text_changed_for_completion(self):
        """文本变化时的补全处理"""
        if JEDI_AVAILABLE and hasattr(self, 'completion_timer'):
            # 重启定时器
            self.completion_timer.stop()
            self.completion_timer.start(300)  # 300ms延迟
    
    def update_jedi_completion(self):
        """更新Jedi补全建议"""
        try:
            # 获取当前文本和光标位置
            text = self.text_editor.text()
            line, col = self.text_editor.getCursorPosition()
            
            # 使用Jedi获取补全建议
            script = jedi.Script(source=text, line=line+1, column=col)
            completions = script.completions()
            
            # 创建增强的补全列表，包含类型信息
            completion_list = []
            for completion in completions[:25]:  # 增加显示数量
                # 添加类型信息到补全项
                completion_text = completion.name
                if completion.type == 'function':
                    completion_text += '()'
                elif completion.type == 'class':
                    completion_text += ' (class)'
                elif completion.type == 'module':
                    completion_text += ' (module)'
                completion_list.append(completion_text)
            
            # 如果有补全建议，显示它们
            if completion_list:
                self.text_editor.showUserList(1, completion_list)
            
            # 尝试显示函数签名提示
            self.show_function_signature(script)
                
        except Exception as e:
            # 如果Jedi出错，静默处理
            pass
    
    def show_function_signature(self, script):
        """显示函数签名提示"""
        try:
            signatures = script.get_signatures()
            if signatures:
                sig = signatures[0]
                signature_text = f"{sig.name}({', '.join([param.description for param in sig.params])})"
                # 在状态栏显示函数签名
                self.status_bar.showMessage(f"函数签名: {signature_text}", 3000)
        except:
            pass
    
    def setup_enhanced_editing(self):
        """设置增强编辑功能"""
        # 启用自动括号匹配
        self.text_editor.setBraceMatching(QsciScintilla.StrictBraceMatch)
        
        # 设置自动缩进模式
        self.text_editor.setAutoIndent(True)
        self.text_editor.setIndentationGuides(True)
        self.text_editor.setIndentationWidth(4)
        
        # 启用智能缩进
        self.text_editor.setBackspaceUnindents(True)
        
        # 连接按键事件处理自动括号补全
        self.text_editor.keyPressEvent = self.enhanced_key_press_event
        
    def enhanced_key_press_event(self, event):
        """增强的按键事件处理"""
        # 获取按下的键
        key = event.key()
        text = event.text()
        
        # 自动括号补全
        bracket_pairs = {
            '(': ')',
            '[': ']',
            '{': '}',
            '"': '"',
            "'": "'"
        }
        
        if text in bracket_pairs:
            # 插入配对的括号
            cursor_pos = self.text_editor.getCursorPosition()
            QsciScintilla.keyPressEvent(self.text_editor, event)
            
            # 插入闭合括号
            self.text_editor.insert(bracket_pairs[text])
            
            # 将光标移回到括号中间
            line, col = self.text_editor.getCursorPosition()
            self.text_editor.setCursorPosition(line, col - 1)
            return
        
        # 处理回车键的智能缩进
        elif key == Qt.Key_Return or key == Qt.Key_Enter:
            line, col = self.text_editor.getCursorPosition()
            current_line_text = self.text_editor.text(line)
            
            # 计算当前行的缩进
            indent = 0
            for char in current_line_text:
                if char == ' ':
                    indent += 1
                elif char == '\t':
                    indent += 4
                else:
                    break
            
            # 智能缩进规则
            stripped_line = current_line_text.strip()
            
            # 如果行末是冒号，增加缩进
            if stripped_line.endswith(':'):
                indent += 4
            # 如果是多行字符串或括号内，保持当前缩进
            elif stripped_line.endswith(('\\', ',', '(', '[', '{')):
                indent += 4
            # 如果是装饰器，下一行保持相同缩进
            elif stripped_line.startswith('@'):
                pass  # 保持当前缩进
            # 如果是注释行，保持相同缩进
            elif stripped_line.startswith('#'):
                pass  # 保持当前缩进
            # 如果前一行是return、break、continue、pass、raise，可能需要减少缩进
            elif stripped_line in ('return', 'break', 'continue', 'pass') or stripped_line.startswith(('return ', 'raise ')):
                # 检查是否在函数或循环内，这里简化处理
                pass
            
            # 调用原始按键事件
            QsciScintilla.keyPressEvent(self.text_editor, event)
            
            # 添加缩进
            if indent > 0:
                self.text_editor.insert(' ' * indent)
            return
        
        # 其他按键使用默认处理
        QsciScintilla.keyPressEvent(self.text_editor, event)
    
    def show_find_dialog(self):
        """显示查找对话框"""
        dialog = FindDialog(self)
        if dialog.exec_() == QDialog.Accepted:
            search_text = dialog.get_search_text()
            case_sensitive = dialog.is_case_sensitive()
            whole_word = dialog.is_whole_word()
            
            if search_text:
                self.find_text(search_text, case_sensitive, whole_word)
    
    def show_replace_dialog(self):
        """显示替换对话框"""
        dialog = ReplaceDialog(self)
        if dialog.exec_() == QDialog.Accepted:
            search_text = dialog.get_search_text()
            replace_text = dialog.get_replace_text()
            case_sensitive = dialog.is_case_sensitive()
            whole_word = dialog.is_whole_word()
            replace_all = dialog.is_replace_all()
            
            if search_text:
                if replace_all:
                    self.replace_all_text(search_text, replace_text, case_sensitive, whole_word)
                else:
                    self.replace_text(search_text, replace_text, case_sensitive, whole_word)
    
    def find_text(self, search_text, case_sensitive=False, whole_word=False, use_regex=False):
        """查找文本"""
        # 设置查找选项
        forward = True
        wrap = True
        
        # 从当前光标位置开始查找
        found = self.text_editor.findFirst(
            search_text, use_regex, case_sensitive, whole_word, wrap, forward
        )
        
        if found:
            # 高亮显示找到的文本
            self.text_editor.ensureCursorVisible()
        else:
            QMessageBox.information(self, "查找", f"未找到 '{search_text}'")
    
    def find_next(self, search_text, case_sensitive=False, whole_word=False, use_regex=False):
        """查找下一个"""
        found = self.text_editor.findNext()
        if not found:
            # 如果没找到下一个，从头开始查找
            self.text_editor.setCursorPosition(0, 0)
            self.find_text(search_text, case_sensitive, whole_word, use_regex)
    
    def find_previous(self, search_text, case_sensitive=False, whole_word=False, use_regex=False):
        """查找上一个"""
        # 向后查找
        found = self.text_editor.findFirst(
            search_text, use_regex, case_sensitive, whole_word, True, False
        )
        if not found:
            QMessageBox.information(self, "查找", f"未找到 '{search_text}'")
    
    def replace_text(self, search_text, replace_text, case_sensitive=False, whole_word=False, use_regex=False):
        """替换当前选中的文本"""
        if self.text_editor.hasSelectedText():
            selected_text = self.text_editor.selectedText()
            
            # 检查选中的文本是否匹配搜索文本
            if use_regex:
                import re
                flags = 0 if case_sensitive else re.IGNORECASE
                matches = re.match(search_text, selected_text, flags)
            else:
                if case_sensitive:
                    matches = selected_text == search_text
                else:
                    matches = selected_text.lower() == search_text.lower()
            
            if matches:
                self.text_editor.replaceSelectedText(replace_text)
                # 查找下一个
                self.find_text(search_text, case_sensitive, whole_word, use_regex)
            else:
                # 如果当前选中的不匹配，先查找
                self.find_text(search_text, case_sensitive, whole_word, use_regex)
        else:
            # 如果没有选中文本，先查找
            self.find_text(search_text, case_sensitive, whole_word, use_regex)
    
    def replace_all_text(self, search_text, replace_text, case_sensitive=False, whole_word=False):
        """替换所有匹配的文本"""
        count = 0
        
        # 从文档开始位置查找
        self.text_editor.setCursorPosition(0, 0)
        
        while True:
            found = self.text_editor.findFirst(
                search_text, False, case_sensitive, whole_word, False, True
            )
            
            if found:
                self.text_editor.replaceSelectedText(replace_text)
                count += 1
            else:
                break
        
        if count > 0:
            QMessageBox.information(self, "替换完成", f"已替换 {count} 处")
        else:
            QMessageBox.information(self, "替换", f"未找到 '{search_text}'")
    
    def format_code(self, formatter_type='auto'):
        """格式化代码
        
        Args:
            formatter_type: 格式化器类型 ('auto', 'black', 'autopep8', 'simple')
        """
        try:
            # 获取当前文本
            text = self.text_editor.text()
            
            if not text.strip():
                QMessageBox.information(self, "格式化", "没有代码需要格式化")
                return
            
            # 保存当前光标位置
            line, col = self.text_editor.getCursorPosition()
            
            formatted_text = None
            formatter_used = None
            
            # 根据指定的格式化器类型进行格式化
            if formatter_type in ('auto', 'black'):
                formatted_text, formatter_used = self._format_with_black(text)
                if formatted_text and formatter_type == 'black':
                    pass  # 成功使用black
                elif formatter_type == 'black':
                    QMessageBox.warning(self, "格式化错误", "Black格式化失败")
                    return
            
            if not formatted_text and formatter_type in ('auto', 'autopep8'):
                formatted_text, formatter_used = self._format_with_autopep8(text)
                if formatted_text and formatter_type == 'autopep8':
                    pass  # 成功使用autopep8
                elif formatter_type == 'autopep8':
                    QMessageBox.warning(self, "格式化错误", "Autopep8格式化失败")
                    return
            
            if not formatted_text:
                # 使用简单格式化作为后备
                formatted_text = self.simple_format_code(text)
                formatter_used = "内置格式化"
            
            # 应用格式化结果
            if formatted_text and formatted_text != text:
                self.text_editor.beginUndoAction()
                self.text_editor.selectAll()
                self.text_editor.replaceSelectedText(formatted_text)
                self.text_editor.endUndoAction()
                
                # 恢复光标位置（尽可能）
                try:
                    self.text_editor.setCursorPosition(line, col)
                except:
                    pass
                
                QMessageBox.information(self, "格式化", f"代码格式化完成（使用{formatter_used}）")
            else:
                QMessageBox.information(self, "格式化", "代码已经是正确格式")
                
        except Exception as e:
            QMessageBox.warning(self, "格式化错误", f"格式化代码时出错：{str(e)}")
    
    def _format_with_black(self, text):
        """使用Black格式化代码"""
        try:
            result = subprocess.run(
                ['python', '-m', 'black', '--line-length', '88', '-'],
                input=text,
                capture_output=True,
                text=True,
                timeout=15
            )
            
            if result.returncode == 0:
                return result.stdout, "Black"
        except (subprocess.TimeoutExpired, FileNotFoundError, subprocess.SubprocessError):
            pass
        return None, None
    
    def _format_with_autopep8(self, text):
        """使用Autopep8格式化代码"""
        try:
            result = subprocess.run(
                ['python', '-m', 'autopep8', '--max-line-length', '88', '-'],
                input=text,
                capture_output=True,
                text=True,
                timeout=15
            )
                
            if result.returncode == 0:
                return result.stdout, "Autopep8"
        except (subprocess.TimeoutExpired, FileNotFoundError, subprocess.SubprocessError):
            pass
        return None, None
    
    def simple_format_code(self, text):
        """简单的代码格式化"""
        lines = text.split('\n')
        formatted_lines = []
        indent_level = 0
        
        for line in lines:
            stripped = line.strip()
            
            if not stripped:
                formatted_lines.append('')
                continue
            
            # 减少缩进的关键字
            if stripped.startswith(('except', 'elif', 'else', 'finally')):
                indent_level = max(0, indent_level - 1)
            elif stripped.startswith(('return', 'break', 'continue', 'pass')):
                pass
            elif stripped.endswith(':'):
                # 增加缩进的行
                formatted_lines.append('    ' * indent_level + stripped)
                indent_level += 1
                continue
            
            formatted_lines.append('    ' * indent_level + stripped)
            
            # 处理特殊情况
            if stripped.startswith(('except', 'elif', 'else', 'finally')) and stripped.endswith(':'):
                indent_level += 1
        
        return '\n'.join(formatted_lines)
    
    # ==================== 调试器相关方法 ====================
    
    def setup_debugger(self):
        """设置调试器"""
        # 连接调试器信号
        self.debugger_core.debug_started.connect(self.on_debug_started)
        self.debugger_core.debug_stopped.connect(self.on_debug_stopped)
        self.debugger_core.breakpoint_hit.connect(self.on_breakpoint_hit)
        self.debugger_core.variable_updated.connect(self.on_variable_updated)
        self.debugger_core.output_received.connect(self.on_debug_output)
        self.debugger_core.error_occurred.connect(self.on_debug_error)
    
    def on_margin_clicked(self, margin, line, modifiers):
        """处理边距点击事件（用于设置断点）"""
        if margin == 1:  # 断点边距
            self.toggle_breakpoint_at_line(line)
    
    def toggle_breakpoint(self):
        """切换当前行的断点"""
        line, _ = self.text_editor.getCursorPosition()
        self.toggle_breakpoint_at_line(line)
    
    def toggle_breakpoint_at_line(self, line):
        """在指定行切换断点"""
        if not self.current_file:
            QMessageBox.warning(self, "断点设置", "请先保存文件后再设置断点")
            return
        
        # 检查是否已有断点
        if line in self.breakpoint_markers:
            # 移除断点
            self.text_editor.markerDelete(line, 1)
            del self.breakpoint_markers[line]
            self.debugger_core.remove_breakpoint(self.current_file, line + 1)  # 行号从1开始
            
            # 从调试面板移除
            if self.debugger_panel:
                self.debugger_panel.breakpoint_manager.remove_breakpoint(self.current_file, line + 1)
        else:
            # 添加断点
            marker_handle = self.text_editor.markerAdd(line, 1)
            self.breakpoint_markers[line] = marker_handle
            self.debugger_core.set_breakpoint(self.current_file, line + 1)  # 行号从1开始
            
            # 添加到调试面板
            if self.debugger_panel:
                self.debugger_panel.breakpoint_manager.add_breakpoint(self.current_file, line + 1)
    
    def clear_all_breakpoints(self):
        """清除所有断点"""
        # 清除编辑器中的断点标记
        for line in list(self.breakpoint_markers.keys()):
            self.text_editor.markerDelete(line, 1)
        self.breakpoint_markers.clear()
        
        # 清除调试器中的断点
        if self.current_file:
            self.debugger_core.clear_breakpoints(self.current_file)
        
        # 清除调试面板中的断点显示
        if self.debugger_panel:
            self.debugger_panel.breakpoint_manager.clear_all_breakpoints()
    
    def start_debug(self):
        """开始调试"""
        if not self.current_file:
            QMessageBox.warning(self, "调试", "请先保存文件后再开始调试")
            return
        
        # 确保文件已保存
        if self.is_modified:
            reply = QMessageBox.question(self, "调试", "文件已修改，是否保存后开始调试？",
                                       QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
            if reply == QMessageBox.Yes:
                if not self.save_file():
                    return
            elif reply == QMessageBox.Cancel:
                return
        
        # 显示调试面板
        self.show_debug_panel()
        
        # 开始调试
        self.debugger_core.start_debug(self.current_file)
    
    def stop_debug(self):
        """停止调试"""
        self.debugger_core.stop_debug()
    
    def toggle_debug_panel(self):
        """切换调试面板显示"""
        if self.debugger_panel and self.debugger_panel.isVisible():
            self.hide_debug_panel()
        else:
            self.show_debug_panel()
    
    def show_debug_panel(self):
        """显示调试面板"""
        if self.debugger_panel:
            self.debugger_panel.show()
            # 调整分割器大小，确保调试面板可见
            total_width = self.main_splitter.width()
            self.main_splitter.setSizes([int(total_width * 0.65), int(total_width * 0.35)])
    
    def hide_debug_panel(self):
        """隐藏调试面板"""
        if self.debugger_panel:
            self.debugger_panel.hide()
            # 调整分割器大小，让编辑器占满整个空间
            total_width = self.main_splitter.width()
            self.main_splitter.setSizes([total_width, 0])
    
    def goto_breakpoint(self, file_path, line_number):
        """跳转到断点位置"""
        if file_path == self.current_file:
            # 跳转到指定行
            self.text_editor.setCursorPosition(line_number - 1, 0)  # 行号从0开始
            self.text_editor.ensureLineVisible(line_number - 1)
        else:
            # 如果是其他文件，可以考虑打开该文件
            QMessageBox.information(self, "断点跳转", f"断点位于其他文件：{file_path}")
    
    def on_debug_started(self):
        """调试开始处理"""
        if self.debugger_panel:
            self.debugger_panel.set_debug_state(True, False)
            self.debugger_panel.debug_output.append_output("调试会话已开始", "success")
    
    def on_debug_stopped(self):
        """调试停止处理"""
        if self.debugger_panel:
            self.debugger_panel.set_debug_state(False, False)
            self.debugger_panel.debug_output.append_output("调试会话已结束", "info")
            self.debugger_panel.variable_watch.clear_variables()
    
    def on_breakpoint_hit(self, file_path, line_number):
        """断点命中处理"""
        if self.debugger_panel:
            self.debugger_panel.set_debug_state(True, True)  # 调试中且已暂停
            self.debugger_panel.debug_output.append_output(
                f"断点命中：{os.path.basename(file_path)} 第{line_number}行", "warning"
            )
        
        # 跳转到断点位置
        if file_path == self.current_file:
            self.text_editor.setCursorPosition(line_number - 1, 0)
            self.text_editor.ensureLineVisible(line_number - 1)
    
    def on_variable_updated(self, variables):
        """变量更新处理"""
        if self.debugger_panel:
            self.debugger_panel.variable_watch.update_variables(variables)
    
    def on_debug_output(self, output):
        """调试输出处理"""
        if self.debugger_panel:
            self.debugger_panel.debug_output.append_output(output, "info")
    
    def on_debug_error(self, error):
        """调试错误处理"""
        if self.debugger_panel:
            self.debugger_panel.debug_output.append_output(error, "error")
    
    def closeEvent(self, event):
        """关闭事件处理"""
        # 停止调试
        if self.debugger_core.is_debugging:
            self.stop_debug()
        
        # 调试面板已集成到主窗口中，无需单独关闭
        
        if self.check_save_changes():
            event.accept()
        else:
            event.ignore()


class FindDialog(QDialog):
    """查找对话框"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        
        # 设置窗口标题栏颜色（仅适用于Windows）
        if sys.platform == 'win32':
            try:
                from ctypes import windll, c_int, byref, sizeof
                from ctypes.wintypes import DWORD

                DWMWA_USE_IMMERSIVE_DARK_MODE = 20
                DWMWA_CAPTION_COLOR = 35
                
                hwnd = int(self.winId())
                windll.dwmapi.DwmSetWindowAttribute(
                    hwnd,
                    DWMWA_USE_IMMERSIVE_DARK_MODE,
                    byref(c_int(1)),
                    sizeof(c_int)
                )
                
                caption_color_val = 0x002B2B2B 
                caption_color = DWORD(caption_color_val)
                windll.dwmapi.DwmSetWindowAttribute(
                    hwnd,
                    DWMWA_CAPTION_COLOR,
                    byref(caption_color),
                    sizeof(caption_color)
                )
            except Exception:
                pass  # 忽略设置失败的情况
        
        self.setWindowTitle("查找")
        self.setModal(True)
        self.resize(400, 150)
        
        layout = QGridLayout()
        
        # 查找文本输入
        layout.addWidget(QLabel("查找内容:"), 0, 0)
        self.search_edit = QLineEdit()
        layout.addWidget(self.search_edit, 0, 1, 1, 2)
        
        # 选项
        self.case_sensitive_cb = QCheckBox("区分大小写")
        layout.addWidget(self.case_sensitive_cb, 1, 0)
        
        self.whole_word_cb = QCheckBox("全字匹配")
        layout.addWidget(self.whole_word_cb, 1, 1)
        
        # 按钮
        self.find_button = QPushButton("查找")
        self.find_button.clicked.connect(self.accept)
        layout.addWidget(self.find_button, 2, 1)
        
        cancel_button = QPushButton("取消")
        cancel_button.clicked.connect(self.reject)
        layout.addWidget(cancel_button, 2, 2)
        
        self.setLayout(layout)
        self.search_edit.setFocus()
    
    def get_search_text(self):
        return self.search_edit.text()
    
    def is_case_sensitive(self):
        return self.case_sensitive_cb.isChecked()
    
    def is_whole_word(self):
        return self.whole_word_cb.isChecked()


class ReplaceDialog(QDialog):
    """替换对话框"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        
        # 设置窗口标题栏颜色（仅适用于Windows）
        if sys.platform == 'win32':
            try:
                from ctypes import windll, c_int, byref, sizeof
                from ctypes.wintypes import DWORD

                DWMWA_USE_IMMERSIVE_DARK_MODE = 20
                DWMWA_CAPTION_COLOR = 35
                
                hwnd = int(self.winId())
                windll.dwmapi.DwmSetWindowAttribute(
                    hwnd,
                    DWMWA_USE_IMMERSIVE_DARK_MODE,
                    byref(c_int(1)),
                    sizeof(c_int)
                )
                
                caption_color_val = 0x002B2B2B 
                caption_color = DWORD(caption_color_val)
                windll.dwmapi.DwmSetWindowAttribute(
                    hwnd,
                    DWMWA_CAPTION_COLOR,
                    byref(caption_color),
                    sizeof(caption_color)
                )
            except Exception:
                pass  # 忽略设置失败的情况
        
        self.setWindowTitle("替换")
        self.setModal(True)
        self.resize(400, 200)
        
        layout = QGridLayout()
        
        # 查找文本输入
        layout.addWidget(QLabel("查找内容:"), 0, 0)
        self.search_edit = QLineEdit()
        layout.addWidget(self.search_edit, 0, 1, 1, 2)
        
        # 替换文本输入
        layout.addWidget(QLabel("替换为:"), 1, 0)
        self.replace_edit = QLineEdit()
        layout.addWidget(self.replace_edit, 1, 1, 1, 2)
        
        # 选项
        self.case_sensitive_cb = QCheckBox("区分大小写")
        layout.addWidget(self.case_sensitive_cb, 2, 0)
        
        self.whole_word_cb = QCheckBox("全字匹配")
        layout.addWidget(self.whole_word_cb, 2, 1)
        
        self.replace_all_cb = QCheckBox("替换全部")
        layout.addWidget(self.replace_all_cb, 2, 2)
        
        # 按钮
        self.replace_button = QPushButton("替换")
        self.replace_button.clicked.connect(self.accept)
        layout.addWidget(self.replace_button, 3, 1)
        
        cancel_button = QPushButton("取消")
        cancel_button.clicked.connect(self.reject)
        layout.addWidget(cancel_button, 3, 2)
        
        self.setLayout(layout)
        self.search_edit.setFocus()
    
    def get_search_text(self):
        return self.search_edit.text()
    
    def get_replace_text(self):
        return self.replace_edit.text()
    
    def is_case_sensitive(self):
        return self.case_sensitive_cb.isChecked()
    
    def is_whole_word(self):
        return self.whole_word_cb.isChecked()
    
    def is_replace_all(self):
        return self.replace_all_cb.isChecked()


if __name__ == '__main__':
    app = QApplication(sys.argv)
    
    # 设置应用程序属性
    app.setApplicationName("代码编辑器")
    app.setApplicationVersion("1.0")
    

    
    # 创建并显示主窗口
    window = CodeEditorWindow()
    window.show()
    
    # 运行应用程序
    sys.exit(app.exec_())