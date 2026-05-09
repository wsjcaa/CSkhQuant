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
import subprocess
import shutil
from typing import Optional, Dict
from PyQt5.QtCore import QObject, pyqtSignal

if getattr(sys, 'frozen', False):
    os.environ.setdefault("MPLBACKEND", "Agg")
    os.environ.setdefault("PYDEVD_DISABLE_MATPLOTLIB_GHOOK", "1")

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
        self._debugpy_configured = False

        # 打包环境下优先使用内置Python环境，不依赖外部Python
        if getattr(sys, 'frozen', False):
            self.python_executable = None  # 使用内置环境
            self.debugpy_env = None
            self.logger.info("打包环境：将使用内置Python环境进行调试")
        else:
            # 开发环境使用当前Python
            self.python_executable = sys.executable
            self.debugpy_env = self._build_debugpy_env()
            self.logger.info(f"开发环境：使用当前Python: {self.python_executable}")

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
                        self.debug_server_started.emit(self.debug_port)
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
            # 导入debugpy（使用内置的debugpy模块）
            self.logger.info("[DEBUG-STEP-1] 开始导入debugpy模块...")

            try:
                import debugpy
                self.logger.info("[DEBUG-STEP-1] debugpy模块导入成功")
            except ImportError as e:
                self.logger.error(f"[DEBUG-STEP-1] 无法导入debugpy: {e}")
                self.debug_message.emit("❌ 无法初始化调试器")
                self.debug_message.emit("   debugpy模块不可用")
                return False

            # 检测Python环境信息
            import platform
            python_arch = platform.architecture()[0]
            python_version = platform.python_version()
            self.logger.info(f"[DEBUG-ENV] 当前Python版本: {python_version}, 架构: {python_arch}")
            self.logger.info(f"[DEBUG-ENV] 运行环境: {'打包环境' if getattr(sys, 'frozen', False) else '开发环境'}")

            # 配置debugpy运行时（打包环境使用内置Python，无需额外配置）
            self.logger.info("[DEBUG-STEP-2] 准备配置debugpy运行时...")
            self._prepare_debugpy_runtime(debugpy)
            self.logger.info("[DEBUG-STEP-2] debugpy运行时配置完成")

            # 确定端口
            if port is None:
                self.logger.info("[DEBUG-STEP-3] 查找可用端口...")
                port = self.find_available_port()
                if port is None:
                    self.logger.error("[DEBUG-STEP-3] 无法找到可用端口")
                    self.debug_message.emit("错误: 无法找到可用端口")
                    return False
                self.logger.info(f"[DEBUG-STEP-3] 找到可用端口: {port}")

            self.debug_port = port
            self.logger.info(f"Starting debug server on port {self.debug_port}, wait_for_client={wait_for_client}")
            self.debug_message.emit(f"🔧 准备启动调试服务器（端口: {self.debug_port}）")

            # 启动debugpy服务器
            try:
                import os
                pid = os.getpid()

                self.logger.info(f"[DEBUG-STEP-4] 准备调用 debugpy.listen(('127.0.0.1', {self.debug_port}))...")
                debugpy.listen(('127.0.0.1', self.debug_port))
                self.logger.info(f"[DEBUG-STEP-4] debugpy.listen() 调用成功!")

                self.is_debug_server_running = True
                self.debug_server_started.emit(self.debug_port)

                self.debug_message.emit(f"✓ Debugpy服务器已启动")
                self.debug_message.emit(f"   进程ID (PID): {pid}")
                self.debug_message.emit(f"   监听端口: {self.debug_port}")
                self.debug_message.emit(f"   连接地址: 127.0.0.1:{self.debug_port}")
                self.logger.info(f"Debug server started on port {self.debug_port}, PID: {pid}")
            except RuntimeError as e:
                error_msg = str(e).lower()
                self.logger.warning(f"[DEBUG-STEP-4] debugpy.listen() 抛出 RuntimeError: {e}")

                # 如果已经调用过listen()，说明服务器已在运行
                if "already been called" in error_msg:
                    self.logger.info("[DEBUG-STEP-4] 检测到debugpy已调用过listen()，服务器已在运行")
                    self.debug_message.emit(f"⚠ Debugpy服务器已在运行")
                    self.is_debug_server_running = True
                    if wait_for_client and self.debug_port:
                        self.debug_server_started.emit(self.debug_port)
                elif "timed out waiting for adapter" in error_msg:
                    # 适配器连接超时 - 通常是Python版本不兼容
                    self.logger.error("[DEBUG-STEP-4] 调试适配器连接超时，可能是Python版本不兼容")
                    self.debug_message.emit("❌ 调试适配器连接超时")
                    self.debug_message.emit("   这通常是因为系统Python版本与debugpy不兼容")
                    self.debug_message.emit(f"   当前系统Python: {self.python_executable}")
                    self.debug_message.emit("")
                    self.debug_message.emit("💡 解决方案:")
                    self.debug_message.emit("   请安装 Python 3.11 或 3.12 (稳定版)")
                    self.debug_message.emit("   Python 3.14 等预览版可能不被支持")
                    raise
                else:
                    self.logger.error(f"[DEBUG-STEP-4] 未知的RuntimeError，将重新抛出: {e}")
                    raise
            except Exception as listen_err:
                self.logger.error(f"[DEBUG-STEP-4] debugpy.listen() 抛出异常: {type(listen_err).__name__}: {listen_err}")
                import traceback
                self.logger.error(f"[DEBUG-STEP-4] 异常堆栈:\n{traceback.format_exc()}")
                raise

            # 是否等待客户端连接
            if wait_for_client:
                self.logger.info("[DEBUG-STEP-5] 开始等待调试器连接...")
                self.debug_message.emit("⏸ 等待调试器连接...")
                self.debug_message.emit("📍 请在内置VSCode中：")
                self.debug_message.emit("   1. 按 Ctrl+Shift+D 打开调试面板")
                self.debug_message.emit("   2. 选择 '看海策略调试 - 附加到进程'")
                self.debug_message.emit("   3. 按 F5 连接调试器")
                self.logger.info("Waiting for debugger to attach...")

                self.logger.info("[DEBUG-STEP-5] 调用 debugpy.wait_for_client()...")
                debugpy.wait_for_client()
                self.logger.info("[DEBUG-STEP-5] debugpy.wait_for_client() 返回，调试器已连接!")

                self.is_debugger_attached = True
                self.debugger_attached.emit()
                self.debug_message.emit("✓ 调试器已连接，继续运行策略")
                self.logger.info("Debugger attached successfully")

            self.logger.info("[DEBUG-STEP-6] start_debug_server() 成功完成，返回True")
            return True

        except Exception as e:
            self.logger.error(f"启动调试服务器失败: {e}")
            self.logger.error(f"[DEBUG-ERROR] 异常类型: {type(e).__name__}")
            import traceback
            self.logger.error(f"[DEBUG-ERROR] 完整堆栈:\n{traceback.format_exc()}")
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

    def _prepare_debugpy_runtime(self, debugpy_module):
        """配置debugpy运行时环境

        打包环境下使用内置Python，无需额外配置
        开发环境下使用当前Python
        """
        self.logger.info("[PREPARE-DEBUGPY] 开始配置debugpy运行时...")

        if self._debugpy_configured:
            self.logger.info("[PREPARE-DEBUGPY] debugpy已配置过，跳过")
            return

        try:
            is_frozen = getattr(sys, 'frozen', False)
            self.logger.info(f"[PREPARE-DEBUGPY] 运行环境: {'打包环境' if is_frozen else '开发环境'}")

            if is_frozen:
                # 打包环境：使用内置Python，不需要配置外部解释器
                self.logger.info("[PREPARE-DEBUGPY] 打包环境使用内置Python环境，无需额外配置")
                self._debugpy_configured = True
                return

            # 开发环境：配置当前Python
            if self.python_executable:
                self.logger.info(f"[PREPARE-DEBUGPY] 开发环境Python: {self.python_executable}")
            else:
                self.logger.info("[PREPARE-DEBUGPY] 开发环境无需特殊配置")

        except Exception as err:
            self.logger.warning(f"[PREPARE-DEBUGPY] 配置过程出现问题: {err}")
        finally:
            self._debugpy_configured = True
            self.logger.info("[PREPARE-DEBUGPY] debugpy运行时配置流程结束")

    def _build_debugpy_env(self) -> Optional[Dict[str, str]]:
        """构建用于 debugpy 适配器的环境变量。"""
        if not getattr(sys, 'frozen', False):
            return None

        if not DEBUGPY_AVAILABLE:
            return None

        try:
            import debugpy  # type: ignore

            python_env = dict(os.environ)

            extra_paths = []
            debugpy_dir = os.path.dirname(debugpy.__file__)
            if debugpy_dir:
                extra_paths.append(debugpy_dir)

            if hasattr(sys, '_MEIPASS'):
                extra_paths.append(sys._MEIPASS)

            existing = python_env.get('PYTHONPATH', '')
            composed = os.pathsep.join([p for p in extra_paths + [existing] if p])
            python_env['PYTHONPATH'] = composed

            return python_env
        except Exception as e:
            self.logger.debug(f"构建debugpy环境变量失败: {e}")
            return None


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

