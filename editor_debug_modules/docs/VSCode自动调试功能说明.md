# VSCode自动调试功能说明

## 功能概述

现在当您在主界面点击"开始运行"后，系统会自动在VSCode中启动调试会话，**无需手动按F5**！

## 主要变化

### 之前的流程

1. 打开编辑器
2. 设置断点
3. 点击"开始运行"
4. 调试服务器启动并等待连接
5. **手动在VSCode中按F5** ← 需要手动操作
6. 调试器连接成功
7. 程序在断点处暂停

### 现在的流程

1. 打开编辑器
2. 设置断点
3. 点击"开始运行"
4. 调试服务器启动并等待连接
5. **VSCode自动启动调试会话** ← 自动完成！
6. 调试器连接成功
7. 程序在断点处暂停

## 实现原理

### 1. **调试服务器启动信号**

在 `StrategyThread` 中添加了新的信号：

```python
debug_server_started = pyqtSignal(int)  # 调试服务器启动信号（传递端口号）
```

当调试服务器启动后，会发出这个信号，通知主界面。

### 2. **自动启动调试会话**

主界面收到信号后，会调用 `EmbeddedVSCodeManager.auto_start_debug_session()` 方法，该方法通过**模拟F5按键**来自动触发调试：

```python
def auto_start_debug_session(self, config_name: str = "看海策略调试 - 附加到进程"):
    """自动启动VSCode调试会话

    通过模拟F5按键来启动调试会话
    """
    import pyautogui

    # 激活VSCode窗口（Windows）
    if sys.platform == 'win32':
        import win32gui
        import win32con
        # 查找并激活VSCode窗口
        win32gui.SetForegroundWindow(vscode_hwnd)

    # 模拟按下F5键
    pyautogui.press('f5')
```

### 3. **按键模拟技术**

系统使用两种方法来模拟F5按键：

**方法1：使用pyautogui（推荐）**
```python
import pyautogui
pyautogui.press('f5')  # 模拟按下F5键
```

**方法2：使用win32api（Windows备选）**
```python
import win32api
import win32con
VK_F5 = 0x74
win32api.keybd_event(VK_F5, 0, 0, 0)  # 按下
win32api.keybd_event(VK_F5, 0, win32con.KEYEVENTF_KEYUP, 0)  # 释放
```

### 4. **窗口激活**

在Windows上，系统会先尝试激活VSCode窗口，确保F5按键发送到正确的窗口：

```python
import win32gui
import win32con

# 查找VSCode窗口
def find_vscode_window(hwnd, windows):
    title = win32gui.GetWindowText(hwnd)
    if "Visual Studio Code" in title:
        windows.append(hwnd)

# 激活窗口
win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
win32gui.SetForegroundWindow(hwnd)
```

## 代码修改详情

### 修改的文件

#### 1. `code/GUIkhQuant.py`

**添加信号定义**（第167行）：
```python
class StrategyThread(QThread):
    debug_server_started = pyqtSignal(int)  # 新增：调试服务器启动信号
```

**修改run方法**（第179-211行）：
```python
def run(self):
    if self.debug_mode and self.debug_manager:
        debug_port = self.debug_manager.find_available_port()
        if debug_port:
            # 发出调试服务器启动信号（在wait_for_client之前）
            self.debug_server_started.emit(debug_port)
            
            # 启动调试服务器并等待连接
            debug_started = self.debug_manager.start_debug_server(...)
```

**连接信号**（第2387行）：
```python
self.strategy_thread.debug_server_started.connect(self.on_debug_server_started)
```

**添加信号处理方法**（第1423-1460行）：
```python
def on_debug_server_started(self, debug_port):
    """调试服务器启动后的处理"""
    if self.embedded_vscode_manager and self.embedded_vscode_manager.is_running:
        # 延迟500ms后自动启动调试会话
        QTimer.singleShot(500, lambda: self._auto_start_vscode_debug())

def _auto_start_vscode_debug(self):
    """自动启动VSCode调试会话"""
    success = self.embedded_vscode_manager.auto_start_debug_session()
    if success:
        self.log_message("✓ 已发送调试启动命令到VSCode", "INFO")
```

#### 2. `code/EmbeddedVSCodeManager.py`

**添加自动启动调试方法**（第660-754行）：
```python
def auto_start_debug_session(self, config_name: str = "看海策略调试 - 附加到进程"):
    """自动启动VSCode调试会话

    通过模拟F5按键来启动调试会话
    """
    import pyautogui
    import time

    # 在Windows上激活VSCode窗口
    if sys.platform == 'win32':
        import win32gui
        import win32con

        # 查找VSCode窗口
        def find_vscode_window(hwnd, windows):
            if win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd)
                if "Visual Studio Code" in title:
                    windows.append(hwnd)
            return True

        windows = []
        win32gui.EnumWindows(find_vscode_window, windows)

        if windows:
            # 激活VSCode窗口
            hwnd = windows[0]
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(hwnd)
            time.sleep(0.3)  # 等待窗口激活

    # 模拟按下F5键
    pyautogui.press('f5')

    return True
```

**依赖库**：
- `pyautogui`: 跨平台的键盘鼠标自动化库
- `pywin32`: Windows平台的窗口管理库（可选，用于窗口激活）

**安装命令**：
```bash
pip install pyautogui
pip install pywin32  # Windows平台推荐安装
```

## 使用流程

### 完整的调试流程

1. **启动看海量化系统**

2. **点击"编辑器"按钮**
   - 系统自动启用调试模式
   - VSCode编辑器打开

3. **在VSCode中打开策略文件并设置断点**
   - 点击行号左侧设置断点（红色圆点）

4. **点击主界面的"开始运行"按钮**
   - 调试服务器启动
   - 日志显示："调试服务器已启动在端口 15678"
   - 日志显示："正在自动启动VSCode调试会话..."
   - **VSCode自动进入调试模式**（无需按F5）
   - 调试器连接成功
   - 程序在断点处暂停

5. **在VSCode中进行调试**
   - 查看变量值
   - 单步执行
   - 继续运行
   - 等等

6. **调试完成后关闭VSCode编辑器**
   - 系统自动禁用调试模式
   - 调试服务器停止

## 日志输出示例

```
[20:50:00] INFO: 调试模式已自动启用（编辑器打开）
[20:50:05] INFO: 🔧 启动调试服务器...
[20:50:05] INFO: 调试服务器已启动在端口 15678
[20:50:05] INFO: 正在自动启动VSCode调试会话...
[20:50:06] INFO: ✓ 已发送调试启动命令到VSCode
[20:50:06] INFO: 💡 VSCode应该会自动进入调试模式
[20:50:06] INFO: ⏸ 程序已暂停，等待调试器连接...
[20:50:07] INFO: ✓ 调试器已连接，策略开始运行
[20:50:07] INFO: ✓ 当前线程已启用调试
```

## 技术细节

### 按键模拟原理

系统使用键盘模拟技术来自动按下F5键，触发VSCode的调试启动。

#### pyautogui库

`pyautogui`是一个跨平台的GUI自动化库，可以模拟键盘和鼠标操作：

```python
import pyautogui

# 按下单个键
pyautogui.press('f5')

# 按下组合键
pyautogui.hotkey('ctrl', 'shift', 'd')  # 打开调试面板
```

#### Windows窗口激活

在Windows上，使用`win32gui`来查找和激活VSCode窗口：

```python
import win32gui
import win32con

# 枚举所有窗口
def find_window(hwnd, windows):
    if win32gui.IsWindowVisible(hwnd):
        title = win32gui.GetWindowText(hwnd)
        if "Visual Studio Code" in title:
            windows.append(hwnd)
    return True

windows = []
win32gui.EnumWindows(find_window, windows)

# 激活窗口
if windows:
    hwnd = windows[0]
    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)  # 恢复窗口
    win32gui.SetForegroundWindow(hwnd)  # 设置为前台窗口
```

### 时序图

```
主界面                    StrategyThread              DebugManager              VSCode
  |                            |                           |                        |
  | 点击"开始运行"              |                           |                        |
  |--------------------------->|                           |                        |
  |                            | 启动调试服务器             |                        |
  |                            |-------------------------->|                        |
  |                            |                           | debugpy.listen()       |
  |                            |                           |----------------------->|
  |                            | debug_server_started信号   |                        |
  |<---------------------------|                           |                        |
  | on_debug_server_started()  |                           |                        |
  |                            |                           |                        |
  | 延迟500ms                   |                           |                        |
  |                            |                           |                        |
  | auto_start_debug_session() |                           |                        |
  |-------------------------------------------------------------------->|
  |                            |                           |           | 启动调试会话
  |                            |                           |           |
  |                            |                           |<----------|
  |                            |                           | 调试器连接
  |                            | wait_for_client()返回      |                        |
  |                            |<--------------------------|                        |
  |                            | 继续运行策略               |                        |
```

## 优势

### 1. **完全自动化**
- 无需手动按F5
- 无需切换到VSCode窗口
- 一键启动调试

### 2. **用户体验更好**
- 减少操作步骤
- 降低学习成本
- 符合直觉

### 3. **减少错误**
- 避免忘记按F5
- 避免选错调试配置
- 自动化流程更可靠

## 注意事项

### 1. **需要安装依赖库**

**必需**：
```bash
pip install pyautogui
```

**推荐（Windows平台）**：
```bash
pip install pywin32
```

如果不安装这些库，自动启动功能将无法工作，需要手动按F5。

### 2. **VSCode必须已打开**
- 自动启动调试功能需要VSCode编辑器正在运行
- 如果VSCode未打开，会提示手动按F5

### 3. **调试配置必须存在**
- launch.json中必须有"看海策略调试 - 附加到进程"配置
- 系统会在打开编辑器时自动生成此配置

### 4. **端口必须可用**
- 默认使用端口15678
- 如果端口被占用，会自动查找其他可用端口

### 5. **延迟启动**
- 系统会延迟500ms后启动调试会话
- 确保debugpy服务器完全就绪

### 6. **窗口焦点**
- 系统会尝试自动激活VSCode窗口
- 如果VSCode窗口被其他窗口遮挡，可能需要手动切换

### 7. **安全软件**
- 某些安全软件可能会阻止键盘模拟
- 如果遇到问题，请将Python添加到安全软件的白名单

## 故障排除

### Q1: 提示"pyautogui未安装"

**原因**：缺少必需的依赖库

**解决方法**：
```bash
pip install pyautogui
pip install pywin32  # Windows平台推荐
```

### Q2: VSCode没有自动进入调试模式

**可能原因**：
1. pyautogui未安装
2. VSCode窗口未激活
3. 其他窗口遮挡了VSCode
4. 安全软件阻止了键盘模拟

**解决方法**：
1. 安装pyautogui: `pip install pyautogui`
2. 确保VSCode窗口可见
3. 手动在VSCode中按F5启动调试
4. 将Python添加到安全软件白名单
5. 查看日志中的错误信息

### Q3: 提示"VSCode编辑器未运行"

**原因**：编辑器未打开或已关闭

**解决方法**：
1. 点击"编辑器"按钮打开VSCode
2. 确保编辑器窗口没有被关闭

### Q4: 调试器连接失败

**可能原因**：
1. 端口被占用
2. debugpy未安装
3. 防火墙阻止

**解决方法**：
1. 检查端口是否可用
2. 安装debugpy: `pip install debugpy`
3. 检查防火墙设置

### Q5: F5按键没有反应

**可能原因**：
1. VSCode窗口没有焦点
2. 键盘模拟被阻止
3. VSCode快捷键被修改

**解决方法**：
1. 手动点击VSCode窗口使其获得焦点
2. 检查安全软件设置
3. 确认VSCode中F5快捷键未被修改
4. 手动按F5启动调试

## 相关文件

- `code/GUIkhQuant.py` - 主界面，包含自动启动调试的逻辑
- `code/EmbeddedVSCodeManager.py` - VSCode管理器，包含auto_start_debug_session方法
- `code/DebugModeIntegration.py` - 调试模式管理器
- `code/strategies/.vscode/launch.json` - VSCode调试配置

## 总结

这次修改实现了VSCode调试会话的自动启动，用户体验大幅提升：
- ✅ 无需手动按F5
- ✅ 一键启动调试
- ✅ 完全自动化流程
- ✅ 减少操作步骤
- ✅ 降低学习成本

现在您只需要：
1. 打开编辑器
2. 设置断点
3. 点击"开始运行"

系统会自动完成剩余的所有步骤！

