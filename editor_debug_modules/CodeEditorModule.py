#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
代码编辑器模块
提供代码编辑器相关的功能和管理
"""

import sys
import os
import logging
from PyQt5.QtWidgets import QMessageBox
from PyQt5.QtCore import QObject, pyqtSignal

class CodeEditorModule(QObject):
    """代码编辑器模块管理类"""
    
    # 信号定义
    editor_opened = pyqtSignal()  # 编辑器打开信号
    editor_closed = pyqtSignal()  # 编辑器关闭信号
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent_window = parent
        self.code_editor_window = None
        self.CodeEditorWindow = None
        
        # 尝试导入CodeEditorWindow类
        self._import_editor_class()
    
    def _import_editor_class(self):
        """导入CodeEditorWindow类

        注意：CodeEditorWindow已废弃，现在使用EmbeddedVSCodeManager
        此方法保留仅为兼容性，但不再实际导入CodeEditorWindow
        """
        # CodeEditorWindow已废弃，不再使用
        # 现在系统使用EmbeddedVSCodeManager作为主要编辑器
        self.CodeEditorWindow = None
        logging.info("CodeEditorModule: CodeEditorWindow已废弃，请使用EmbeddedVSCodeManager")
    
    def is_available(self):
        """检查编辑器模块是否可用"""
        return self.CodeEditorWindow is not None
    
    def open_editor(self, strategy_file_path=None):
        """打开代码编辑器"""
        try:
            # 记录日志
            if self.parent_window and hasattr(self.parent_window, 'log_message'):
                self.parent_window.log_message("正在打开代码编辑器...", "INFO")
            
            # 检查是否已经创建了代码编辑器窗口
            if self.code_editor_window and not self.code_editor_window.isHidden():
                # 如果窗口已存在且可见，最大化显示并激活它
                self.code_editor_window.showMaximized()
                self.code_editor_window.raise_()
                self.code_editor_window.activateWindow()
                if self.parent_window and hasattr(self.parent_window, 'log_message'):
                    self.parent_window.log_message("代码编辑器窗口已激活", "INFO")
                return True
            
            # 检查模块是否可用
            if not self.is_available():
                error_message = "代码编辑器模块未正确导入"
                if self.parent_window and hasattr(self.parent_window, 'log_message'):
                    self.parent_window.log_message(error_message, "ERROR")
                QMessageBox.critical(self.parent_window, "错误", error_message)
                return False
            
            # 创建新的代码编辑器窗口
            self.code_editor_window = self.CodeEditorWindow(parent=self.parent_window, strategy_file_path=strategy_file_path)
            
            # 连接窗口关闭信号
            self.code_editor_window.destroyed.connect(self._on_editor_destroyed)
            
            # 显示窗口
            self.code_editor_window.showMaximized()
            
            # 发送编辑器打开信号
            self.editor_opened.emit()
            
            if self.parent_window and hasattr(self.parent_window, 'log_message'):
                self.parent_window.log_message("代码编辑器已成功打开", "INFO")
            
            return True
            
        except Exception as e:
            error_message = f"打开代码编辑器时出错: {str(e)}"
            if self.parent_window and hasattr(self.parent_window, 'log_message'):
                self.parent_window.log_message(error_message, "ERROR")
            logging.error(error_message, exc_info=True)
            QMessageBox.critical(self.parent_window, "错误", f"打开代码编辑器时出错:\n{str(e)}")
            return False
    
    def close_editor(self):
        """关闭代码编辑器"""
        try:
            if self.code_editor_window:
                self.code_editor_window.close()
                self.code_editor_window = None
                
                # 发送编辑器关闭信号
                self.editor_closed.emit()
                
                if self.parent_window and hasattr(self.parent_window, 'log_message'):
                    self.parent_window.log_message("代码编辑器已关闭", "INFO")
                return True
            return False
        except Exception as e:
            logging.error(f"关闭代码编辑器时出错: {str(e)}", exc_info=True)
            return False
    
    def _on_editor_destroyed(self):
        """编辑器窗口被销毁时的回调"""
        self.code_editor_window = None
        self.editor_closed.emit()
    
    def is_editor_open(self):
        """检查编辑器是否打开"""
        return self.code_editor_window is not None and not self.code_editor_window.isHidden()
    
    def get_editor_window(self):
        """获取编辑器窗口实例"""
        return self.code_editor_window
    
    def reload_editor_module(self):
        """重新加载编辑器模块"""
        try:
            # 如果编辑器正在运行，先关闭它
            if self.is_editor_open():
                self.close_editor()
            
            # 重新导入模块
            self._import_editor_class()
            
            if self.parent_window and hasattr(self.parent_window, 'log_message'):
                if self.is_available():
                    self.parent_window.log_message("代码编辑器模块重新加载成功", "INFO")
                else:
                    self.parent_window.log_message("代码编辑器模块重新加载失败", "ERROR")
            
            return self.is_available()
            
        except Exception as e:
            logging.error(f"重新加载编辑器模块时出错: {str(e)}", exc_info=True)
            return False

# 全局编辑器模块实例
_editor_module_instance = None

def get_editor_module(parent=None):
    """获取全局编辑器模块实例"""
    global _editor_module_instance
    if _editor_module_instance is None:
        _editor_module_instance = CodeEditorModule(parent)
    return _editor_module_instance

def create_editor_module(parent=None):
    """创建新的编辑器模块实例"""
    return CodeEditorModule(parent)