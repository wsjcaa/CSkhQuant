# 看海量化内置编辑器使用指南

## 概述

看海量化内置编辑器为量化交易策略开发提供了专业的代码编辑和调试环境。系统提供两种编辑器方案：

1. **内置VSCode编辑器**（推荐）- 完整的VSCode功能，支持插件系统
2. **Monaco编辑器** - 轻量级Web编辑器，内置基本功能

## 功能特性

### 🎨 代码编辑功能
- **语法高亮** - Python代码语法高亮显示
- **智能补全** - 基于Pylance的智能代码补全
- **代码格式化** - 支持Black、autopep8等格式化工具
- **错误检查** - 实时语法错误和类型检查
- **代码折叠** - 支持函数、类、注释块折叠
- **多文件编辑** - 标签页式多文件管理

### 🐛 调试功能
- **断点调试** - 设置/移除断点（F9）
- **单步执行** - 逐行执行代码（F10）
- **步入/步出** - 函数调用跟踪（F11/Shift+F11）
- **变量监视** - 实时查看变量值
- **调用堆栈** - 查看函数调用链
- **表达式求值** - 调试时计算表达式

### 🔌 插件系统（VSCode编辑器）
- **Python扩展包** - 完整的Python开发支持
- **Jupyter支持** - 笔记本文件编辑
- **GitHub Copilot** - AI辅助编程（需单独安装）
- **Git集成** - 版本控制支持
- **主题定制** - 多种编辑器主题

## 安装和配置

### 自动安装

运行安装脚本：

```bash
python setup_embedded_editor.py
```

安装脚本将自动：
1. 检查系统环境
2. 创建必要目录
3. 配置编辑器设置
4. 安装推荐扩展（如果有VSCode）
5. 创建启动脚本

### 手动安装VSCode

如果需要完整的VSCode功能：

1. **下载VSCode**
   - 访问：https://code.visualstudio.com/
   - 下载适合您系统的版本

2. **安装推荐扩展**
   ```bash
   code --install-extension ms-python.python
   code --install-extension ms-python.pylance
   code --install-extension ms-python.debugpy
   code --install-extension ms-toolsai.jupyter
   ```

3. **便携版配置**
   - 下载VSCode便携版
   - 解压到程序目录下的`vscode`文件夹
   - 重启看海量化系统

## 使用方法

### 启动编辑器

1. **从主界面启动**
   - 点击工具栏中的"编辑器"按钮
   - 选择编辑器类型（VSCode或Monaco）

2. **命令行启动**
   ```bash
   # 启动主程序
   python GUIkhQuant.py
   
   # 或使用启动脚本
   ./start_kanhai.sh    # Linux/Mac
   start_kanhai.bat     # Windows
   ```

### 编辑策略文件

1. **新建策略**
   - 文件 → 新建文件 (Ctrl+N)
   - 选择策略模板
   - 保存到strategies目录

2. **打开现有策略**
   - 文件 → 打开文件 (Ctrl+O)
   - 或直接从文件管理器拖拽

3. **策略模板**
   ```python
   #!/usr/bin/env python3
   # -*- coding: utf-8 -*-
   """
   看海量化交易策略
   """
   
   def initialize(context):
       """策略初始化"""
       context.stocks = ['000001.SZ', '000002.SZ']
       context.benchmark = 'sh.000300'
   
   def handle_data(context, data):
       """数据处理函数"""
       for stock in context.stocks:
           price = data.current(stock, 'close')
           # 添加您的交易逻辑
   ```

### 调试策略

1. **设置断点**
   - 点击行号左侧设置断点
   - 或按F9在当前行切换断点

2. **启动调试**
   - 按F5开始调试
   - 或点击调试按钮

3. **调试控制**
   - **F5** - 开始/继续调试
   - **F9** - 切换断点
   - **F10** - 单步执行
   - **F11** - 步入函数
   - **Shift+F11** - 步出函数
   - **Shift+F5** - 停止调试

4. **查看变量**
   - 调试时悬停鼠标查看变量值
   - 使用变量监视窗口
   - 在调试控制台计算表达式

## 快捷键参考

### 编辑快捷键
| 快捷键 | 功能 |
|--------|------|
| Ctrl+N | 新建文件 |
| Ctrl+O | 打开文件 |
| Ctrl+S | 保存文件 |
| Ctrl+Shift+S | 另存为 |
| Ctrl+F | 查找 |
| Ctrl+H | 替换 |
| Ctrl+/ | 切换注释 |
| Ctrl+Shift+F | 格式化代码 |

### 调试快捷键
| 快捷键 | 功能 |
|--------|------|
| F5 | 开始/继续调试 |
| Shift+F5 | 停止调试 |
| F9 | 切换断点 |
| F10 | 单步执行 |
| F11 | 步入 |
| Shift+F11 | 步出 |

### 视图快捷键
| 快捷键 | 功能 |
|--------|------|
| Ctrl+Plus | 放大 |
| Ctrl+Minus | 缩小 |
| Ctrl+0 | 重置缩放 |
| F11 | 全屏 |
| Ctrl+Shift+I | 开发者工具 |

## 配置选项

### 编辑器设置

编辑器设置文件位置：
- **VSCode**: `vscode_userdata/User/settings.json`
- **Monaco**: 通过界面设置

常用设置：
```json
{
    "python.defaultInterpreterPath": "python路径",
    "editor.fontSize": 14,
    "editor.fontFamily": "Consolas, Monaco, 'Courier New'",
    "editor.tabSize": 4,
    "editor.wordWrap": "on",
    "files.autoSave": "afterDelay",
    "python.formatting.provider": "black"
}
```

### 调试配置

调试配置文件：`.vscode/launch.json`

```json
{
    "version": "0.2.0",
    "configurations": [
        {
            "name": "看海策略调试",
            "type": "python",
            "request": "launch",
            "program": "${file}",
            "console": "integratedTerminal",
            "cwd": "${workspaceFolder}",
            "env": {
                "PYTHONPATH": "${workspaceFolder}"
            }
        }
    ]
}
```

## AI辅助编程

### GitHub Copilot集成

1. **安装Copilot扩展**
   ```bash
   code --install-extension GitHub.copilot
   ```

2. **登录GitHub账户**
   - 在VSCode中登录GitHub
   - 激活Copilot订阅

3. **使用AI建议**
   - 输入注释描述功能
   - Copilot自动生成代码建议
   - Tab键接受建议

### 示例：AI辅助策略开发

```python
# 创建一个基于移动平均线的交易策略
def moving_average_strategy(context, data):
    # AI会根据注释生成相应代码
    pass

# 计算技术指标
def calculate_indicators(prices):
    # AI建议技术指标计算代码
    pass
```

## 故障排除

### 常见问题

1. **编辑器无法启动**
   - 检查VSCode是否正确安装
   - 查看日志文件：`editor_setup.log`
   - 尝试重新运行安装脚本

2. **调试功能不工作**
   - 确认DAP服务器正在运行
   - 检查防火墙设置
   - 查看调试日志

3. **扩展无法安装**
   - 检查网络连接
   - 使用离线扩展包
   - 手动下载扩展文件

4. **性能问题**
   - 关闭不必要的扩展
   - 减少同时打开的文件数量
   - 增加系统内存

### 日志文件

- **主程序日志**: `logs/app.log`
- **编辑器日志**: `editor_setup.log`
- **调试日志**: `logs/debug.log`

### 技术支持

如遇到问题，请：
1. 查看相关日志文件
2. 检查系统环境
3. 联系看海量化技术支持

## 更新和维护

### 编辑器更新

1. **VSCode更新**
   - VSCode会自动检查更新
   - 或手动下载新版本覆盖

2. **扩展更新**
   - 在扩展面板中更新
   - 或使用命令行更新

3. **配置备份**
   - 定期备份`vscode_userdata`目录
   - 导出扩展列表

### 性能优化

1. **定期清理**
   - 清理临时文件
   - 删除不用的扩展

2. **配置优化**
   - 调整内存使用限制
   - 优化搜索索引设置

## 开发者信息

- **版本**: 1.0.0
- **开发团队**: 看海量化
- **技术支持**: support@kanhai.com
- **更新日期**: 2024年10月

---

*本文档将随着功能更新持续完善，请关注最新版本。*
