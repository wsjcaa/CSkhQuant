"""
编辑器和调试模块包

这个包包含了看海量化系统的编辑器和调试功能相关的核心模块。

主要模块：
- EmbeddedVSCodeManager: 内置VSCode编辑器管理器
- DebugModeIntegration: 调试模式集成（debugpy集成）

使用方法：
    from editor_debug_modules.EmbeddedVSCodeManager import EmbeddedVSCodeManager
    from editor_debug_modules.DebugModeIntegration import DebugModeManager

注意：
    简易代码编辑器相关模块（CodeEditorWindow、MonacoEditorWidget等）已移至temp文件夹，
    因为现在系统使用内置VSCode作为主要编辑器。
"""

__version__ = "2.0.0"
__author__ = "看海量化团队"

# 导出主要类
__all__ = [
    'EmbeddedVSCodeManager',
    'DebugModeManager',
]

