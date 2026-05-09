# 编辑器和调试模块

这个文件夹包含了看海量化系统的编辑器和调试功能相关的所有模块。

## 📁 目录结构

```
editor_debug_modules/
├── __init__.py                      # 包初始化文件
├── README.md                        # 本文件
│
├── 核心模块/
│   ├── EmbeddedVSCodeManager.py     # 内置VSCode编辑器管理器
│   └── DebugModeIntegration.py      # 调试模式集成（debugpy）
│
├── 安装和设置脚本/
│   ├── install_auto_debug_deps.py   # 安装自动调试依赖
│   ├── setup_embedded_editor.py     # 设置内置编辑器
│   ├── setup_vscode_python_extension.py  # 设置VSCode Python扩展
│   └── 一键安装Python扩展.bat       # 一键安装批处理脚本
│
├── docs/                            # 文档目录
│   ├── VSCode自动调试功能说明.md
│   ├── 自动调试模式功能说明.md
│   ├── 编辑器调试提示功能说明.md
│   ├── 内置VSCode断点调试使用说明.md
│   ├── 调试功能完整使用指南.md
│   └── ... (其他文档)
│
└── tests/                           # 测试目录
    ├── test_debug_breakpoint.py
    ├── test_debug_fix.py
    ├── test_debug_full_flow.py
    ├── test_debug_start.py
    ├── test_debug_wait.py
    ├── test_editor_open_strategy.py
    ├── test_vscode_new_window.py
    └── ... (其他测试文件)
```

## ⚠️ 重要说明

**简易代码编辑器已废弃**

以下模块已移至 `temp/` 文件夹，不再使用：
- `CodeEditorWindow.py` - 简易代码编辑器窗口
- `EnhancedCodeEditorWindow.py` - 增强版代码编辑器
- `MonacoEditorWidget.py` - Monaco编辑器组件
- `CodeEditorModule.py` - 代码编辑器模块
- `DebuggerModule.py` - 简易调试器模块
- `DebuggerUI.py` - 简易调试器UI
- `DAPClient.py` - DAP客户端
- `DAPDebugServer.py` - DAP调试服务器
- `SimpleDebugger.py` - 简易调试器
- `EditorIPCBridge.py` - 编辑器进程间通信
- `EditorPluginManager.py` - 编辑器插件管理器

**原因**：
- ✅ 现在系统使用内置VSCode作为主要编辑器
- ✅ VSCode提供了更强大的编辑和调试功能
- ✅ 与debugpy集成更好，支持完整的断点调试
- ✅ 用户体验更好

## 🚀 主要功能

### 1. 内置VSCode编辑器
- **EmbeddedVSCodeManager**: 管理内置VSCode编辑器的生命周期
- 支持打开、关闭、刷新编辑器
- 自动配置工作区和调试环境
- 防止重复打开（debugpy限制）

### 2. 调试功能
- **DebugModeIntegration**: 集成debugpy调试功能
- 自动启动调试服务器
- 自动连接VSCode调试器
- 支持断点、单步执行、变量查看等完整调试功能

### 3. 自动化调试
- 打开编辑器时自动启用调试模式
- 点击"开始运行"时自动启动VSCode调试会话
- 使用键盘模拟（pyautogui）自动按F5
- 关闭编辑器时自动禁用调试模式

## 📦 依赖库

### 必需
```bash
pip install PyQt5
pip install debugpy
pip install pyautogui  # 用于自动调试
```

### 推荐（Windows）
```bash
pip install pywin32  # 用于窗口管理
```

### 安装方法
运行安装脚本：
```bash
python install_auto_debug_deps.py
```

或使用批处理文件：
```bash
一键安装Python扩展.bat
```

## 🔧 使用方法

### 在主程序中导入

```python
from editor_debug_modules.EmbeddedVSCodeManager import EmbeddedVSCodeManager
from editor_debug_modules.DebugModeIntegration import DebugModeManager

# 创建编辑器管理器
editor_manager = EmbeddedVSCodeManager(parent_window=self)

# 创建调试管理器
debug_manager = DebugModeManager(parent_window=self)

# 打开编辑器
editor_manager.open_editor(workspace_path="path/to/workspace")

# 启用调试模式
debug_manager.start_debug_server(port=15678)
```

### 完整的调试流程

1. **打开编辑器**
   ```python
   editor_manager.open_editor()
   # 自动启用调试模式
   ```

2. **在VSCode中设置断点**
   - 点击行号左侧设置断点

3. **运行策略**
   ```python
   # 点击"开始运行"按钮
   # 系统会自动：
   # - 启动调试服务器
   # - 激活VSCode窗口
   # - 模拟按下F5键
   # - 连接调试器
   ```

4. **调试**
   - 程序在断点处暂停
   - 可以查看变量、单步执行等

5. **关闭编辑器**
   ```python
   editor_manager.close_editor()
   # 自动禁用调试模式
   # 自动停止调试服务器
   ```

## 📝 注意事项

### 1. debugpy限制
- `debugpy.listen()` 只能在每个进程中调用一次
- 因此编辑器在每次启动程序后只能打开一次
- 如需再次使用编辑器，必须重启看海量化系统

### 2. 自动调试要求
- 必须安装 `pyautogui` 库
- VSCode窗口必须可见
- 某些安全软件可能阻止键盘模拟

### 3. 端口占用
- 默认使用端口15678
- 如果端口被占用，会自动查找其他可用端口

## 🐛 故障排除

### Q1: 提示"pyautogui未安装"
**解决方法**：
```bash
pip install pyautogui
pip install pywin32  # Windows推荐
```

### Q2: VSCode没有自动进入调试模式
**可能原因**：
- pyautogui未安装
- VSCode窗口未激活
- 安全软件阻止

**解决方法**：
1. 安装依赖库
2. 确保VSCode窗口可见
3. 手动按F5启动调试
4. 将Python添加到安全软件白名单

### Q3: 编辑器无法再次打开
**原因**：debugpy限制，每个进程只能启动一次

**解决方法**：
1. 完全退出看海量化系统
2. 重新启动系统
3. 再次打开编辑器

## 📚 相关文档

详细文档请查看 `docs/` 目录：

- **VSCode自动调试功能说明.md** - 自动调试功能的详细说明
- **自动调试模式功能说明.md** - 自动调试模式的实现原理
- **编辑器调试提示功能说明.md** - 编辑器提示功能说明
- **内置VSCode断点调试使用说明.md** - 断点调试使用指南
- **调试功能完整使用指南.md** - 完整的调试功能使用指南

## 🔄 版本历史

### v1.0.0 (2025-10-18)
- 初始版本
- 整理所有编辑器和调试相关模块到独立文件夹
- 更新导入路径
- 创建包结构和文档

## 👥 维护者

看海量化团队

## 📄 许可证

本模块是看海量化系统的一部分，遵循主项目的许可证。

