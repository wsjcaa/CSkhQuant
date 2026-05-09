#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
调试模式集成模块

功能：
- 为GUIkhQuant添加调试模式支持
- 集成debugpy调试器
- 自动配置VSCode调试环境
- 管理调试会话生命周期
"""

import os
import sys
import json
import socket
import logging
from typing import Optional
from PyQt5.QtCore import QObject, pyqtSignal

try:
    import debugpy
    DEBUGPY_AVAILABLE = True
except ImportError:
    DEBUGPY_AVAILABLE = False
    print("Warning: debugpy not available. Install with: pip install debugpy")


class DebugModeManager(QObject):
    """调试模式管理器"""
    
    # 信号定义
    debug_server_started = pyqtSignal(int)  # 端口号
    debug_server_stopped = pyqtSignal()
    debugger_attached = pyqtSignal()
    debugger_detached = pyqtSignal()
    debug_message = pyqtSignal(str)  # 调试消息
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.logger = logging.getLogger(__name__)
        self.debug_port = 15678  # 使用15678避免和开发环境VSCode冲突
        self.is_debug_server_running = False
        self.is_debugger_attached = False

    def is_available(self) -> bool:
        """检查debugpy是否可用"""
        return DEBUGPY_AVAILABLE

    def find_available_port(self, start_port: int = 15678, max_attempts: int = 10) -> Optional[int]:
        """查找可用端口"""
        for port in range(start_port, start_port + max_attempts):
            if self._is_port_available(port):
                return port
        return None
    
    def _is_port_available(self, port: int) -> bool:
        """检查端口是否可用"""
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(1)
            result = sock.connect_ex(('127.0.0.1', port))
            sock.close()
            return result != 0
        except Exception as e:
            self.logger.error(f"检查端口失败: {e}")
            return False
    
    def start_debug_server(self, port: Optional[int] = None, wait_for_client: bool = False) -> bool:
        """启动调试服务器

        Args:
            port: 监听端口，None则自动查找
            wait_for_client: 是否等待客户端连接

        Returns:
            是否成功启动
        """
        if not DEBUGPY_AVAILABLE:
            self.debug_message.emit("错误: debugpy未安装，请运行: pip install debugpy")
            return False

        # 检查 debugpy 是否真的在运行（通过检查端口）
        # 这样可以避免状态标志不一致的问题
        if self.is_debug_server_running and self.debug_port:
            # 验证端口是否真的被占用
            if not self._is_port_available(self.debug_port):
                # 端口确实被占用，说明服务器在运行
                pass
            else:
                # 端口没被占用，说明服务器实际上没运行，重置状态
                self.debug_message.emit("⚠ 检测到状态不一致，重置调试服务器状态")
                self.is_debug_server_running = False
                self.is_debugger_attached = False
                self.debug_port = None

        # 如果调试服务器已在运行，检查是否需要重新连接
        if self.is_debug_server_running:
            self.debug_message.emit(f"✓ 调试服务器已在运行（端口: {self.debug_port}）")
            self.logger.info(f"Debug server already running on port {self.debug_port}")

            # 检查调试器是否仍然连接
            try:
                import debugpy
                is_connected = debugpy.is_client_connected()
                self.logger.info(f"Debugger connection status: {is_connected}")

                if is_connected:
                    self.debug_message.emit("✓ 调试器仍然连接中")
                    self.is_debugger_attached = True

                    # 如果需要等待客户端，给一个提示但不阻塞
                    if wait_for_client:
                        self.debug_message.emit("💡 提示：调试器已连接，策略将继续运行")
                        self.debug_message.emit("   如果需要在新位置设置断点，请在VSCode中设置后继续")

                    return True
                else:
                    # 调试器已断开，需要重新连接
                    self.debug_message.emit("⚠ 调试器已断开连接")

                    if wait_for_client:
                        self.debug_message.emit("⏸ 等待调试器重新连接...")
                        self.debug_message.emit("📍 请在内置VSCode中：")
                        self.debug_message.emit("   1. 按 Ctrl+Shift+D 打开调试面板")
                        self.debug_message.emit("   2. 选择 '看海策略调试 - 附加到进程'")
                        self.debug_message.emit("   3. 按 F5 连接调试器")
                        self.debug_message.emit("")
                        self.debug_message.emit(f"   端口: {self.debug_port}")

                        # 等待重新连接（设置超时）
                        import time
                        timeout = 30  # 30秒超时
                        start_time = time.time()

                        while time.time() - start_time < timeout:
                            if debugpy.is_client_connected():
                                self.is_debugger_attached = True
                                self.debugger_attached.emit()
                                self.debug_message.emit("✓ 调试器已重新连接，继续运行策略")
                                self.logger.info("Debugger reconnected successfully")
                                return True
                            time.sleep(0.5)

                        # 超时未连接
                        self.debug_message.emit("⚠ 等待超时，调试器未连接")
                        self.debug_message.emit("💡 将以普通模式继续运行")
                        self.is_debugger_attached = False
                        return True  # 返回True但不阻塞，继续运行
                    else:
                        return True

            except Exception as e:
                self.logger.error(f"检查调试器连接状态失败: {e}")
                self.debug_message.emit(f"⚠ 检查调试器状态失败: {e}")
                return True  # 出错时也继续运行

        try:
            # 导入debugpy（确保在函数内部可用）
            import debugpy

            # 确定端口
            if port is None:
                port = self.find_available_port()
                if port is None:
                    self.debug_message.emit("错误: 无法找到可用端口")
                    return False

            self.debug_port = port
            self.logger.info(f"Starting debug server on port {self.debug_port}, wait_for_client={wait_for_client}")
            self.debug_message.emit(f"🔧 准备启动调试服务器（端口: {self.debug_port}）")

            # 启动debugpy服务器
            try:
                import os
                pid = os.getpid()

                debugpy.listen(('127.0.0.1', self.debug_port))
                self.is_debug_server_running = True
                self.debug_server_started.emit(self.debug_port)

                self.debug_message.emit(f"✓ Debugpy服务器已启动")
                self.debug_message.emit(f"   进程ID (PID): {pid}")
                self.debug_message.emit(f"   监听端口: {self.debug_port}")
                self.debug_message.emit(f"   连接地址: 127.0.0.1:{self.debug_port}")
                self.logger.info(f"Debug server started on port {self.debug_port}, PID: {pid}")
            except RuntimeError as e:
                # 如果已经调用过listen()，说明服务器已在运行
                if "already been called" in str(e).lower():
                    self.debug_message.emit(f"⚠ Debugpy服务器已在运行")
                    self.is_debug_server_running = True
                else:
                    raise

            # 是否等待客户端连接
            if wait_for_client:
                self.debug_message.emit("⏸ 等待调试器连接...")
                self.debug_message.emit("📍 请在内置VSCode中：")
                self.debug_message.emit("   1. 按 Ctrl+Shift+D 打开调试面板")
                self.debug_message.emit("   2. 选择 '看海策略调试 - 附加到进程'")
                self.debug_message.emit("   3. 按 F5 连接调试器")
                self.logger.info("Waiting for debugger to attach...")
                debugpy.wait_for_client()
                self.is_debugger_attached = True
                self.debugger_attached.emit()
                self.debug_message.emit("✓ 调试器已连接，继续运行策略")
                self.logger.info("Debugger attached successfully")
            
            return True
            
        except Exception as e:
            self.logger.error(f"启动调试服务器失败: {e}")
            self.debug_message.emit(f"错误: 启动调试服务器失败 - {str(e)}")
            return False
    
    def stop_debug_server(self):
        """停止调试服务器

        注意：debugpy一旦调用listen()就无法真正停止，只能通过重启进程来清理。
        但我们可以断开当前的调试器连接，允许下次运行时重新连接。
        """
        try:
            if DEBUGPY_AVAILABLE and self.is_debug_server_running:
                # 尝试断开调试器连接（如果已连接）
                try:
                    import debugpy
                    if debugpy.is_client_connected():
                        # debugpy 没有提供显式的断开方法
                        # 但我们可以标记为未连接，下次运行时会重新等待连接
                        self.debug_message.emit("调试器连接已断开")
                        self.logger.info("Debugger connection marked as disconnected")
                except Exception as e:
                    self.logger.warning(f"断开调试器连接时出错: {e}")

                # 重置连接状态标志（但保持服务器运行状态）
                self.is_debugger_attached = False

                # 不重置 is_debug_server_running 和 debug_port
                # 因为服务器仍在运行，下次可以重新连接

                self.debug_server_stopped.emit()
                self.debug_message.emit(f"调试会话已结束（服务器仍在端口 {self.debug_port} 运行）")
                self.debug_message.emit("💡 下次运行时可以直接重新连接调试器")
                self.logger.info("Debug session ended, server still running")
        except Exception as e:
            self.logger.error(f"停止调试服务器失败: {e}")
    
    def enable_thread_debugging(self):
        """为当前线程启用调试"""
        if DEBUGPY_AVAILABLE and self.is_debug_server_running:
            try:
                debugpy.debug_this_thread()
                self.logger.info("Thread debugging enabled")
            except Exception as e:
                self.logger.error(f"启用线程调试失败: {e}")
    
    def create_vscode_launch_config(self, workspace_path: str, strategy_file: str) -> bool:
        """创建VSCode调试配置文件
        
        Args:
            workspace_path: 工作区路径
            strategy_file: 策略文件路径
            
        Returns:
            是否成功创建
        """
        try:
            # 创建.vscode目录
            vscode_dir = os.path.join(workspace_path, '.vscode')
            os.makedirs(vscode_dir, exist_ok=True)
            
            # 调试配置
            launch_config = {
                "version": "0.2.0",
                "configurations": [
                    {
                        "name": "看海策略调试 - 附加到进程",
                        "type": "debugpy",
                        "request": "attach",
                        "connect": {
                            "host": "127.0.0.1",
                            "port": self.debug_port
                        },
                        "pathMappings": [
                            {
                                "localRoot": "${workspaceFolder}",
                                "remoteRoot": "."
                            }
                        ],
                        "justMyCode": False,
                        "showReturnValue": True,
                        "redirectOutput": True,
                        "subProcess": True
                    },
                    {
                        "name": "看海策略调试 - 直接启动",
                        "type": "debugpy",
                        "request": "launch",
                        "program": strategy_file,
                        "console": "integratedTerminal",
                        "cwd": "${workspaceFolder}",
                        "env": {
                            "PYTHONPATH": "${workspaceFolder}"
                        },
                        "justMyCode": False,
                        "showReturnValue": True
                    }
                ]
            }
            
            # 保存配置文件
            launch_json_path = os.path.join(vscode_dir, 'launch.json')
            with open(launch_json_path, 'w', encoding='utf-8') as f:
                json.dump(launch_config, f, indent=4, ensure_ascii=False)
            
            self.debug_message.emit(f"✓ 调试配置已创建: {launch_json_path}")
            self.logger.info(f"Created launch.json at {launch_json_path}")
            return True
            
        except Exception as e:
            self.logger.error(f"创建调试配置失败: {e}")
            self.debug_message.emit(f"错误: 创建调试配置失败 - {str(e)}")
            return False
    
    def get_debug_info(self) -> dict:
        """获取调试信息"""
        return {
            'debugpy_available': DEBUGPY_AVAILABLE,
            'server_running': self.is_debug_server_running,
            'debugger_attached': self.is_debugger_attached,
            'debug_port': self.debug_port,
            'client_connected': debugpy.is_client_connected() if DEBUGPY_AVAILABLE else False
        }


class DebugStrategyThread:
    """调试模式策略线程辅助类
    
    这个类提供了在StrategyThread中启用调试的辅助方法
    """
    
    @staticmethod
    def setup_debug_mode(debug_manager: DebugModeManager):
        """在策略线程中设置调试模式
        
        在StrategyThread.run()方法开始时调用此方法
        
        Args:
            debug_manager: 调试模式管理器实例
        """
        if debug_manager and debug_manager.is_debug_server_running:
            debug_manager.enable_thread_debugging()
    
    @staticmethod
    def create_debug_wrapper(original_run_method, debug_manager: DebugModeManager):
        """创建调试包装器
        
        包装StrategyThread的run方法以支持调试
        
        Args:
            original_run_method: 原始的run方法
            debug_manager: 调试模式管理器
            
        Returns:
            包装后的run方法
        """
        def wrapped_run(*args, **kwargs):
            # 启用线程调试
            if debug_manager and debug_manager.is_debug_server_running:
                debug_manager.enable_thread_debugging()
            
            # 执行原始方法
            return original_run_method(*args, **kwargs)
        
        return wrapped_run


def install_debugpy():
    """安装debugpy包"""
    import subprocess
    try:
        print("正在安装debugpy...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "debugpy"])
        print("✓ debugpy安装成功")
        return True
    except Exception as e:
        print(f"✗ debugpy安装失败: {e}")
        return False


# 使用示例
if __name__ == "__main__":
    from PyQt5.QtWidgets import QApplication
    
    # 创建应用
    app = QApplication(sys.argv)
    
    # 创建调试管理器
    debug_mgr = DebugModeManager()
    
    # 连接信号
    debug_mgr.debug_message.connect(lambda msg: print(f"[DEBUG] {msg}"))
    debug_mgr.debug_server_started.connect(lambda port: print(f"[INFO] 服务器启动在端口 {port}"))
    debug_mgr.debugger_attached.connect(lambda: print("[INFO] 调试器已连接"))
    
    # 检查debugpy是否可用
    if not debug_mgr.is_available():
        print("debugpy未安装，是否安装？(y/n)")
        if input().lower() == 'y':
            install_debugpy()
    
    # 启动调试服务器
    if debug_mgr.start_debug_server(wait_for_client=False):
        print(f"\n调试服务器已启动！")
        print(f"在VSCode中使用以下配置连接：")
        print(f"  Host: 127.0.0.1")
        print(f"  Port: {debug_mgr.debug_port}")
        print(f"\n或者运行以下命令启动VSCode调试：")
        print(f"  code --open-url 'vscode://ms-python.python/debug?port={debug_mgr.debug_port}'")
        
        # 创建示例调试配置
        workspace = os.path.dirname(__file__)
        strategy_file = os.path.join(workspace, "strategies", "example_strategy.py")
        debug_mgr.create_vscode_launch_config(workspace, strategy_file)
        
        # 显示调试信息
        info = debug_mgr.get_debug_info()
        print(f"\n调试信息:")
        for key, value in info.items():
            print(f"  {key}: {value}")
    
    sys.exit(0)

