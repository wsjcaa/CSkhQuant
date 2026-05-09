# 内置VSCode调试集成方案

## 功能需求

在主界面点击"运行回测"时，能够进入内置VSCode中设置的断点，实现策略调试功能。

## 可行性分析

✅ **完全可以实现！**

你的系统已经具备了所有必要的基础设施：

### 现有基础设施

1. **调试服务器** - `DAPDebugServer.py`
   - 实现了完整的DAP (Debug Adapter Protocol)
   - 支持断点、单步执行、变量查看等功能
   - 已集成到`EmbeddedVSCodeManager`中

2. **Debugpy集成** - `DebuggerModule.py`
   - 已经实现了debugpy调试器封装
   - 支持远程调试连接
   - 可以启动调试会话并监听端口

3. **策略执行框架** - `khFrame.py`
   - 策略在独立线程中运行 (`StrategyThread`)
   - 通过`KhQuantFramework`加载和执行策略
   - 支持回测、模拟和实盘模式

4. **内置VSCode** - `EmbeddedVSCodeManager.py`
   - 已经可以打开独立的VSCode窗口
   - 支持调试会话管理
   - 有完整的调试事件处理机制

## 实现方案

### 方案概述

```
用户操作流程：
1. 在内置VSCode中打开策略文件
2. 在策略代码中设置断点
3. 在主界面点击"运行回测"
   ↓
系统自动执行：
4. 启动debugpy服务器（监听端口5678）
5. 在调试模式下启动策略线程
6. VSCode自动连接到debugpy服务器
7. 策略执行到断点时暂停
   ↓
调试功能：
8. 查看变量值
9. 单步执行
10. 继续执行
11. 查看调用栈
```

### 技术架构

```
┌─────────────────────────────────────────────────────────────┐
│                      主界面 (GUIkhQuant)                     │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐      │
│  │ 运行回测按钮 │  │ 停止按钮     │  │ 编辑器按钮   │      │
│  └──────┬───────┘  └──────────────┘  └──────┬───────┘      │
└─────────┼──────────────────────────────────┼───────────────┘
          │                                   │
          │ 1. 启动调试模式回测                │ 2. 打开内置VSCode
          ↓                                   ↓
┌─────────────────────────┐      ┌──────────────────────────┐
│   StrategyThread        │      │  EmbeddedVSCodeManager   │
│  (调试模式)              │      │                          │
│  ┌──────────────────┐   │      │  ┌────────────────────┐  │
│  │ KhQuantFramework │   │      │  │  VSCode进程        │  │
│  │  ├─ 策略模块     │   │      │  │  ├─ Python扩展    │  │
│  │  ├─ 数据管理     │   │      │  │  ├─ 断点管理      │  │
│  │  └─ 交易管理     │   │      │  │  └─ 调试UI        │  │
│  └────────┬─────────┘   │      │  └─────────┬──────────┘  │
└───────────┼─────────────┘      └────────────┼─────────────┘
            │                                  │
            │ 3. 通过debugpy启动                │ 4. 连接到debugpy
            ↓                                  ↓
┌───────────────────────────────────────────────────────────┐
│                    Debugpy服务器                           │
│                   (端口: 5678)                             │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐    │
│  │ 断点管理     │  │ 变量监视     │  │ 执行控制     │    │
│  └──────────────┘  └──────────────┘  └──────────────┘    │
└───────────────────────────────────────────────────────────┘
```

### 核心修改点

#### 1. 修改 `GUIkhQuant.py` - 添加调试模式启动

在`start_strategy`方法中添加调试模式检测：

```python
def start_strategy(self):
    """启动策略（支持调试模式）"""
    try:
        # 检查是否启用调试模式
        debug_mode = self.is_debug_mode_enabled()
        
        if debug_mode:
            # 调试模式启动
            self.start_strategy_with_debug()
        else:
            # 正常模式启动（现有代码）
            self.start_strategy_normal()
            
    except Exception as e:
        self.log_error("策略启动失败", e)
```

#### 2. 创建调试模式启动方法

```python
def start_strategy_with_debug(self):
    """以调试模式启动策略"""
    try:
        # 1. 确保内置VSCode已打开
        if not self.embedded_vscode_manager or not self.embedded_vscode_manager.is_running:
            self.log_message("请先打开内置编辑器", "WARNING")
            return
        
        # 2. 获取策略文件路径
        strategy_file = self.config["strategy_file"]
        if not os.path.exists(strategy_file):
            self.log_message(f"策略文件不存在: {strategy_file}", "ERROR")
            return
        
        # 3. 启动debugpy服务器
        import debugpy
        debug_port = 5678
        
        # 检查端口是否已被使用
        if not debugpy.is_client_connected():
            debugpy.listen(('127.0.0.1', debug_port))
            self.log_message(f"Debugpy服务器已启动，监听端口: {debug_port}", "INFO")
        
        # 4. 通知VSCode连接到debugpy
        self._notify_vscode_attach_debugger(debug_port, strategy_file)
        
        # 5. 等待VSCode连接（可选）
        self.log_message("等待调试器连接...", "INFO")
        debugpy.wait_for_client()  # 可选：等待调试器连接
        self.log_message("调试器已连接", "INFO")
        
        # 6. 启动策略线程（在debugpy监控下）
        self.start_strategy_normal()
        
    except Exception as e:
        self.log_error("调试模式启动失败", e)
```

#### 3. 修改 `StrategyThread` - 支持调试模式

```python
class StrategyThread(QThread):
    """策略运行线程（支持调试）"""
    
    def __init__(self, config_path, strategy_file, trader_callback, debug_mode=False):
        super().__init__()
        self.config_path = config_path
        self.strategy_file = strategy_file
        self.trader_callback = trader_callback
        self.framework = None
        self._is_running = True
        self.debug_mode = debug_mode  # 新增：调试模式标志
        
    def run(self):
        """线程运行函数"""
        try:
            if self.debug_mode:
                # 调试模式：确保在debugpy监控下运行
                import debugpy
                debugpy.debug_this_thread()  # 让debugpy监控当前线程
            
            # 创建框架实例
            self.framework = KhQuantFramework(
                self.config_path,
                self.strategy_file,
                trader_callback=self.trader_callback
            )
            
            # 发送状态信号
            self.status_signal.emit("框架实例创建成功")
            
            # 运行策略
            self.framework.run()
            
        except Exception as e:
            # 发送错误信号
            self.error_signal.emit("策略运行异常", e)
            import traceback
            self.trader_callback.gui.log_message(f"错误详情:\n{traceback.format_exc()}", "ERROR")
        finally:
            # 发送完成信号
            self.finished_signal.emit()
            self._is_running = False
```

#### 4. 创建VSCode调试配置

在策略目录下自动创建`.vscode/launch.json`：

```json
{
    "version": "0.2.0",
    "configurations": [
        {
            "name": "看海策略调试 - 附加到进程",
            "type": "python",
            "request": "attach",
            "connect": {
                "host": "127.0.0.1",
                "port": 5678
            },
            "pathMappings": [
                {
                    "localRoot": "${workspaceFolder}",
                    "remoteRoot": "."
                }
            ],
            "justMyCode": false,
            "showReturnValue": true,
            "redirectOutput": true
        }
    ]
}
```

#### 5. 添加调试模式UI控制

在主界面添加调试模式开关：

```python
def create_toolbar(self):
    """创建工具栏"""
    # ... 现有代码 ...
    
    # 添加调试模式开关
    self.debug_mode_checkbox = QCheckBox("调试模式")
    self.debug_mode_checkbox.setToolTip("启用后，运行回测时会等待调试器连接")
    self.debug_mode_checkbox.setChecked(False)
    toolbar.addWidget(self.debug_mode_checkbox)
    
    # 添加分隔符
    toolbar.addSeparator()
```

### 实现步骤

#### 步骤1：安装debugpy

```bash
pip install debugpy
```

#### 步骤2：修改主界面代码

添加调试模式支持到`GUIkhQuant.py`

#### 步骤3：配置VSCode调试

自动生成或手动创建调试配置文件

#### 步骤4：测试调试功能

1. 打开内置VSCode
2. 打开策略文件
3. 设置断点
4. 勾选"调试模式"
5. 点击"运行回测"
6. VSCode自动连接并在断点处暂停

## 调试工作流程

### 完整流程

```
1. 用户准备阶段
   ├─ 点击"打开编辑器"按钮
   ├─ 内置VSCode打开策略文件
   ├─ 在策略代码中设置断点（点击行号左侧）
   └─ 勾选主界面的"调试模式"复选框

2. 启动调试阶段
   ├─ 点击"运行回测"按钮
   ├─ 系统检测到调试模式已启用
   ├─ 启动debugpy服务器（端口5678）
   ├─ 通知VSCode连接到debugpy
   └─ VSCode自动启动调试会话

3. 调试执行阶段
   ├─ 策略开始执行
   ├─ 执行到断点时暂停
   ├─ VSCode高亮当前执行行
   ├─ 显示变量值、调用栈等信息
   └─ 用户可以：
       ├─ 查看变量
       ├─ 单步执行（F10）
       ├─ 步入函数（F11）
       ├─ 步出函数（Shift+F11）
       ├─ 继续执行（F5）
       └─ 停止调试（Shift+F5）

4. 调试结束阶段
   ├─ 策略执行完成或用户停止
   ├─ 关闭debugpy连接
   ├─ 显示回测结果
   └─ 清理调试资源
```

### 断点类型

1. **行断点** - 在指定行暂停
2. **条件断点** - 满足条件时暂停
3. **日志断点** - 不暂停，只输出日志
4. **函数断点** - 进入指定函数时暂停

### 调试功能

1. **变量查看**
   - 局部变量
   - 全局变量
   - 监视表达式

2. **调用栈**
   - 查看函数调用链
   - 切换栈帧
   - 查看不同层级的变量

3. **执行控制**
   - 继续（F5）
   - 单步跳过（F10）
   - 单步进入（F11）
   - 单步跳出（Shift+F11）
   - 重启（Ctrl+Shift+F5）
   - 停止（Shift+F5）

4. **调试控制台**
   - 执行Python表达式
   - 查看变量值
   - 修改变量值（某些情况下）

## 优势

### 1. 无缝集成
- 不需要切换到外部IDE
- 在回测系统内完成所有操作
- 统一的用户体验

### 2. 强大的调试能力
- 完整的VSCode调试功能
- 支持所有Python调试特性
- 可视化的调试界面

### 3. 提高开发效率
- 快速定位问题
- 实时查看策略执行状态
- 理解策略逻辑

### 4. 学习友好
- 可以逐步执行代码
- 观察变量变化
- 理解框架运行机制

## 注意事项

### 1. 性能影响
- 调试模式会降低执行速度
- 建议只在开发阶段使用
- 生产环境关闭调试模式

### 2. 端口冲突
- 确保端口5678未被占用
- 可以配置使用其他端口
- 支持自动查找可用端口

### 3. 线程安全
- 策略在独立线程中运行
- debugpy需要正确处理线程
- 使用`debugpy.debug_this_thread()`

### 4. 断点位置
- 只能在Python代码中设置断点
- 不能在C扩展代码中断点
- 建议在策略逻辑关键点设置

## 后续优化

### 1. 自动配置
- 自动检测并安装debugpy
- 自动生成调试配置文件
- 自动连接调试器

### 2. 调试模板
- 提供常用调试配置模板
- 快速切换调试场景
- 保存调试会话

### 3. 远程调试
- 支持远程服务器调试
- 支持Docker容器调试
- 支持分布式调试

### 4. 调试辅助
- 添加调试日志面板
- 显示调试统计信息
- 提供调试建议

## 总结

这个功能完全可以实现，而且你的系统已经具备了大部分必要的基础设施。主要工作是：

1. ✅ 在主界面添加调试模式开关
2. ✅ 修改策略启动流程支持debugpy
3. ✅ 配置VSCode自动连接调试器
4. ✅ 测试和优化调试体验

实现后，你将拥有一个专业级的策略开发和调试环境！

