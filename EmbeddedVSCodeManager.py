#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
内置VSCode编辑器管理器
负责启动、管理和与内置VSCode编辑器通信
"""

import os
import sys
import json
import subprocess
import threading
import time
import socket
import logging
from typing import Optional, Dict, Any, Callable
from PyQt5.QtCore import QObject, pyqtSignal, QTimer, QThread
from PyQt5.QtWidgets import QMessageBox, QApplication


class VSCodeServerThread(QThread):
    """VSCode服务器线程"""
    
    server_started = pyqtSignal(int)  # 端口号
    server_stopped = pyqtSignal()
    client_connected = pyqtSignal(str)  # 客户端地址
    message_received = pyqtSignal(dict)  # 接收到的消息
    
    def __init__(self, port=8765):
        super().__init__()
        self.port = port
        self.server_socket = None
        self.running = False
        self.clients = []
        self.logger = logging.getLogger(__name__)
        
    def run(self):
        """运行服务器"""
        try:
            self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.server_socket.bind(('localhost', self.port))
            self.server_socket.listen(5)
            
            self.running = True
            self.server_started.emit(self.port)
            self.logger.info(f"VSCode通信服务器启动在端口 {self.port}")
            
            while self.running:
                try:
                    client_socket, addr = self.server_socket.accept()
                    self.client_connected.emit(f"{addr[0]}:{addr[1]}")
                    
                    # 为每个客户端创建处理线程
                    client_thread = threading.Thread(
                        target=self._handle_client,
                        args=(client_socket, addr),
                        daemon=True
                    )
                    client_thread.start()
                    
                except Exception as e:
                    if self.running:
                        self.logger.error(f"接受客户端连接时出错: {e}")
                        
        except Exception as e:
            self.logger.error(f"启动VSCode服务器失败: {e}")
        finally:
            self.stop_server()
    
    def _handle_client(self, client_socket, addr):
        """处理客户端连接"""
        try:
            self.clients.append(client_socket)
            
            while self.running:
                data = client_socket.recv(4096)
                if not data:
                    break
                
                try:
                    message = json.loads(data.decode('utf-8'))
                    self.message_received.emit(message)
                except json.JSONDecodeError as e:
                    self.logger.error(f"解析客户端消息失败: {e}")
                    
        except Exception as e:
            self.logger.error(f"处理客户端 {addr} 时出错: {e}")
        finally:
            if client_socket in self.clients:
                self.clients.remove(client_socket)
            client_socket.close()
    
    def send_message(self, message: dict):
        """向所有客户端发送消息"""
        message_str = json.dumps(message)
        for client in self.clients[:]:  # 复制列表避免修改时出错
            try:
                client.send(message_str.encode('utf-8'))
            except Exception as e:
                self.logger.error(f"发送消息到客户端失败: {e}")
                if client in self.clients:
                    self.clients.remove(client)
                client.close()
    
    def stop_server(self):
        """停止服务器"""
        self.running = False
        
        # 关闭所有客户端连接
        for client in self.clients:
            try:
                client.close()
            except:
                pass
        self.clients.clear()
        
        # 关闭服务器socket
        if self.server_socket:
            try:
                self.server_socket.close()
            except:
                pass
        
        self.server_stopped.emit()


class EmbeddedVSCodeManager(QObject):
    """内置VSCode编辑器管理器"""
    
    # 信号定义
    editor_started = pyqtSignal()
    editor_stopped = pyqtSignal()
    file_opened = pyqtSignal(str)
    file_saved = pyqtSignal(str)
    debug_started = pyqtSignal()
    debug_stopped = pyqtSignal()
    breakpoint_hit = pyqtSignal(str, int)  # 文件路径, 行号
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent_window = parent
        self.logger = logging.getLogger(__name__)

        # VSCode进程和通信
        self.vscode_process = None
        self.server_thread = None
        self.communication_port = 8765

        # 编辑器状态
        self.is_running = False
        self.current_workspace = None
        self.current_file = None

        # 跟踪编辑器是否曾经被打开过（用于调试提示）
        self.has_been_opened_before = False

        # 调试相关
        self.dap_server = None
        self.debug_session_active = False

        # 初始化通信服务器
        self._init_communication_server()

        # 初始化调试服务器
        self._init_debug_server()
        
    def _init_communication_server(self):
        """初始化通信服务器"""
        self.server_thread = VSCodeServerThread(self.communication_port)
        self.server_thread.server_started.connect(self._on_server_started)
        self.server_thread.client_connected.connect(self._on_client_connected)
        self.server_thread.message_received.connect(self._on_message_received)
        self.server_thread.start()

    def _init_debug_server(self):
        """初始化调试服务器"""
        try:
            # 导入DAP调试服务器
            from editor_debug_modules.DAPDebugServer import DAPDebugServer

            self.dap_server = DAPDebugServer()

            # 连接调试事件
            if hasattr(self.dap_server, 'breakpoint_hit'):
                self.dap_server.breakpoint_hit.connect(self._on_debug_breakpoint_hit)
            if hasattr(self.dap_server, 'execution_stopped'):
                self.dap_server.execution_stopped.connect(self._on_debug_stopped)
            if hasattr(self.dap_server, 'execution_continued'):
                self.dap_server.execution_continued.connect(self._on_debug_continued)

            # 启动调试服务器
            self.dap_server.start()
            self.logger.info("DAP调试服务器初始化成功")

        except ImportError as e:
            self.logger.warning(f"无法导入DAP调试服务器: {e}")
            self.dap_server = None
        except Exception as e:
            self.logger.error(f"初始化DAP调试服务器失败: {e}")
            self.dap_server = None
    
    def start_embedded_vscode(self, workspace_path: Optional[str] = None, debug_port: int = 15678):
        """启动内置VSCode编辑器

        Args:
            workspace_path: 工作区路径（策略文件所在目录）
            debug_port: 调试端口，默认15678
        """
        try:
            if self.is_running:
                self.logger.warning("VSCode编辑器已在运行")
                return True

            # 如果编辑器曾经被打开过（即第二次或之后打开），显示调试提示并阻止打开
            if self.has_been_opened_before:
                from PyQt5.QtWidgets import QMessageBox
                msg_box = QMessageBox(self.parent_window)
                msg_box.setWindowTitle("调试功能提示")
                msg_box.setIcon(QMessageBox.Warning)

                # 构建提示消息
                msg_lines = []
                msg_lines.append("⚠ 重要提示：无法再次打开编辑器")
                msg_lines.append("")
                msg_lines.append("由于 debugpy 的技术限制，调试服务器一旦启动就无法在同一进程中重新启动。")
                msg_lines.append("")
                msg_lines.append("如果您需要使用编辑器的调试功能，请：")
                msg_lines.append("1. 完全退出看海量化系统（关闭主窗口）")
                msg_lines.append("2. 重新启动看海量化系统")
                msg_lines.append("3. 勾选【调试模式】后再运行策略")
                msg_lines.append("")
                msg_lines.append("编辑器将不会打开，请重启系统后再试。")

                msg_box.setText("\n".join(msg_lines))
                msg_box.setStandardButtons(QMessageBox.Ok)
                msg_box.exec_()

                self.logger.warning("编辑器已被打开过，拒绝再次打开以保护调试功能")
                return False  # 返回 False，阻止编辑器打开

            # 获取VSCode可执行文件路径
            vscode_path = self._get_vscode_executable()
            if not vscode_path:
                # 不在这里显示提示，由调用方统一处理
                self.logger.warning("未找到VSCode安装")
                return False

            # 保存工作区路径
            if workspace_path and os.path.exists(workspace_path):
                self.current_workspace = workspace_path

            # 在启动VSCode之前，动态生成配置文件
            self._setup_workspace_config(workspace_path, debug_port)

            # 准备启动参数
            args = [vscode_path]

            # 添加新窗口参数，强制打开新窗口而不是复用现有窗口
            args.append('--new-window')

            # 添加工作区路径
            if workspace_path and os.path.exists(workspace_path):
                args.append(workspace_path)

            # 添加扩展和配置
            args.extend([
                '--extensions-dir', self._get_extensions_dir(),
                '--user-data-dir', self._get_user_data_dir(),
                '--disable-telemetry',
                '--disable-updates',
                '--disable-crash-reporter'
            ])

            # 启动VSCode进程
            self.vscode_process = subprocess.Popen(
                args,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=workspace_path or os.getcwd()
            )

            self.is_running = True
            self.has_been_opened_before = True  # 标记编辑器已被打开过
            self.editor_started.emit()

            self.logger.info(f"VSCode编辑器启动成功，PID: {self.vscode_process.pid}")

            # 监控进程状态
            self._monitor_process()

            return True

        except Exception as e:
            self.logger.error(f"启动VSCode编辑器失败: {e}")
            if self.parent_window:
                QMessageBox.critical(
                    self.parent_window,
                    "错误",
                    f"启动内置编辑器失败:\n{str(e)}\n\n请确保已正确安装VSCode。"
                )
            return False
    
    def stop_embedded_vscode(self):
        """停止内置VSCode编辑器"""
        try:
            if not self.is_running:
                return True

            # 断开调试器连接（如果有）
            self._disconnect_debugger()

            if self.vscode_process:
                # 尝试优雅关闭
                self.vscode_process.terminate()

                # 等待进程结束
                try:
                    self.vscode_process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    # 强制关闭
                    self.vscode_process.kill()
                    self.vscode_process.wait()

                self.vscode_process = None

            self.is_running = False
            self.editor_stopped.emit()

            self.logger.info("VSCode编辑器已停止")
            return True

        except Exception as e:
            self.logger.error(f"停止VSCode编辑器失败: {e}")
            return False

    def _disconnect_debugger(self):
        """断开调试器连接"""
        try:
            # 尝试断开debugpy客户端连接
            try:
                import debugpy
                if debugpy.is_client_connected():
                    # debugpy没有提供显式的断开方法
                    # 但我们可以记录状态，下次重新等待连接
                    self.logger.info("检测到调试器已连接，关闭编辑器后需要重新连接")
            except Exception as e:
                self.logger.debug(f"检查调试器连接状态失败: {e}")
        except Exception as e:
            self.logger.debug(f"断开调试器失败: {e}")
    
    def open_file(self, file_path: str):
        """在VSCode中打开文件"""
        try:
            if not self.is_running:
                # 如果编辑器未运行，先启动它
                workspace = os.path.dirname(file_path)
                if not self.start_embedded_vscode(workspace):
                    return False

            # 通过命令行打开文件，使用相同的user-data-dir确保在同一个VSCode实例中打开
            if self.vscode_process:
                vscode_path = self._get_vscode_executable()
                args = [
                    vscode_path,
                    '--reuse-window',  # 复用已打开的内置VSCode窗口
                    '--user-data-dir', self._get_user_data_dir(),  # 使用相同的用户数据目录
                    '--goto', file_path
                ]
                subprocess.run(args, check=False)

            self.current_file = file_path
            self.file_opened.emit(file_path)

            self.logger.info(f"在VSCode中打开文件: {file_path}")
            return True

        except Exception as e:
            self.logger.error(f"在VSCode中打开文件失败: {e}")
            return False
    
    def _get_vscode_executable(self) -> Optional[str]:
        """获取VSCode可执行文件路径"""
        # 常见的VSCode安装路径
        possible_paths = []

        if sys.platform == 'win32':
            # Windows路径 - 添加更多可能的安装位置
            user_profile = os.path.expanduser('~')
            possible_paths = [
                # 用户安装路径
                os.path.expandvars(r'%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe'),
                os.path.join(user_profile, r'AppData\Local\Programs\Microsoft VS Code\Code.exe'),

                # 系统安装路径 - 包括所有可能的驱动器
                os.path.expandvars(r'%PROGRAMFILES%\Microsoft VS Code\Code.exe'),
                os.path.expandvars(r'%PROGRAMFILES(X86)%\Microsoft VS Code\Code.exe'),
                r'C:\Program Files\Microsoft VS Code\Code.exe',
                r'C:\Program Files (x86)\Microsoft VS Code\Code.exe',
                r'D:\Program Files\Microsoft VS Code\Code.exe',
                r'D:\Program Files (x86)\Microsoft VS Code\Code.exe',
                r'E:\Program Files\Microsoft VS Code\Code.exe',
                r'F:\Program Files\Microsoft VS Code\Code.exe',

                # VSCode Insiders
                os.path.expandvars(r'%LOCALAPPDATA%\Programs\Microsoft VS Code Insiders\Code - Insiders.exe'),
                os.path.expandvars(r'%PROGRAMFILES%\Microsoft VS Code Insiders\Code - Insiders.exe'),
                r'D:\Program Files\Microsoft VS Code Insiders\Code - Insiders.exe',

                # 便携版路径
                os.path.join(os.path.dirname(sys.executable), 'vscode', 'Code.exe'),
                os.path.join(os.getcwd(), 'vscode', 'Code.exe'),
                os.path.join(os.path.dirname(__file__), 'vscode', 'Code.exe'),

                # Scoop安装路径
                os.path.join(user_profile, r'scoop\apps\vscode\current\Code.exe'),

                # Chocolatey安装路径
                r'C:\tools\vscode\Code.exe',
                r'D:\tools\vscode\Code.exe',
            ]
        elif sys.platform == 'darwin':
            # macOS路径
            possible_paths = [
                '/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code',
                '/Applications/Visual Studio Code - Insiders.app/Contents/Resources/app/bin/code-insiders',
                '/usr/local/bin/code',
                '/opt/homebrew/bin/code'
            ]
        else:
            # Linux路径
            possible_paths = [
                '/usr/bin/code',
                '/usr/local/bin/code',
                '/snap/bin/code',
                '/opt/visual-studio-code/bin/code',
                '/usr/share/code/bin/code'
            ]

        # 检查路径是否存在
        for path in possible_paths:
            if os.path.exists(path):
                self.logger.info(f"找到VSCode: {path}")
                return path

        # 尝试从PATH环境变量中查找
        try:
            if sys.platform == 'win32':
                # Windows使用where命令
                result = subprocess.run(['where', 'code'], capture_output=True, text=True, shell=True)
                if result.returncode == 0:
                    path = result.stdout.strip().split('\n')[0]  # 取第一个结果
                    self.logger.info(f"从PATH找到VSCode: {path}")

                    # 如果找到的是bin\code脚本，尝试找到实际的Code.exe
                    if 'bin\\code' in path and not path.endswith('.exe'):
                        # 从 D:\Program Files\Microsoft VS Code\bin\code
                        # 转换为 D:\Program Files\Microsoft VS Code\Code.exe
                        vscode_dir = os.path.dirname(os.path.dirname(path))
                        code_exe = os.path.join(vscode_dir, 'Code.exe')
                        if os.path.exists(code_exe):
                            self.logger.info(f"找到实际的VSCode可执行文件: {code_exe}")
                            return code_exe

                    return path
            else:
                # Unix系统使用which命令
                result = subprocess.run(['which', 'code'], capture_output=True, text=True)
                if result.returncode == 0:
                    path = result.stdout.strip()
                    self.logger.info(f"从PATH找到VSCode: {path}")
                    return path
        except Exception as e:
            self.logger.debug(f"从PATH查找VSCode失败: {e}")

        self.logger.warning("未找到VSCode安装")
        return None
    
    def _get_extensions_dir(self) -> str:
        """获取扩展目录路径"""
        if getattr(sys, 'frozen', False):
            # 打包环境
            base_dir = os.path.dirname(sys.executable)
        else:
            # 开发环境
            base_dir = os.path.dirname(__file__)
        
        extensions_dir = os.path.join(base_dir, 'vscode_extensions')
        os.makedirs(extensions_dir, exist_ok=True)
        return extensions_dir
    
    def _get_user_data_dir(self) -> str:
        """获取用户数据目录路径"""
        if getattr(sys, 'frozen', False):
            # 打包环境
            base_dir = os.path.dirname(sys.executable)
        else:
            # 开发环境
            base_dir = os.path.dirname(__file__)
        
        user_data_dir = os.path.join(base_dir, 'vscode_userdata')
        os.makedirs(user_data_dir, exist_ok=True)
        return user_data_dir
    
    def _show_vscode_installation_guide(self):
        """显示VSCode安装指南"""
        if self.parent_window:
            message = """
未找到VSCode安装。

请按以下步骤安装VSCode：

1. 访问 https://code.visualstudio.com/
2. 下载并安装VSCode
3. 重启看海量化回测系统

安装完成后，即可使用内置编辑器的所有功能，包括代码高亮、智能补全、断点调试等。
            """
            
            QMessageBox.information(
                self.parent_window,
                "需要安装VSCode",
                message
            )
    
    def _monitor_process(self):
        """监控VSCode进程状态"""
        def monitor():
            while self.is_running and self.vscode_process:
                try:
                    # 检查进程是否还在运行
                    if self.vscode_process.poll() is not None:
                        # 进程已结束
                        self.is_running = False
                        self.editor_stopped.emit()
                        break
                    
                    time.sleep(1)
                    
                except Exception as e:
                    self.logger.error(f"监控VSCode进程时出错: {e}")
                    break
        
        monitor_thread = threading.Thread(target=monitor, daemon=True)
        monitor_thread.start()
    
    # 通信服务器事件处理
    def _on_server_started(self, port: int):
        """服务器启动回调"""
        self.logger.info(f"VSCode通信服务器启动在端口 {port}")
    
    def _on_client_connected(self, client_addr: str):
        """客户端连接回调"""
        self.logger.info(f"VSCode客户端连接: {client_addr}")
    
    def _on_message_received(self, message: dict):
        """接收到消息回调"""
        try:
            msg_type = message.get('type')
            data = message.get('data', {})

            if msg_type == 'file_opened':
                file_path = data.get('file_path') or message.get('file_path')
                if file_path:
                    self.current_file = file_path
                    self.file_opened.emit(file_path)

            elif msg_type == 'file_saved':
                file_path = data.get('file_path') or message.get('file_path')
                if file_path:
                    self.file_saved.emit(file_path)

            elif msg_type == 'debug_action':
                action = data.get('action')
                self._handle_debug_action(action, data)

            elif msg_type == 'debug_started':
                self.debug_started.emit()

            elif msg_type == 'debug_stopped':
                self.debug_stopped.emit()

            elif msg_type == 'breakpoint_toggled':
                file_path = data.get('file_path')
                line_number = data.get('line_number')
                is_set = data.get('is_set', True)
                if file_path and line_number:
                    if is_set:
                        self.set_breakpoint(file_path, line_number)
                    else:
                        self.remove_breakpoint(file_path, line_number)

            elif msg_type == 'breakpoint_hit':
                file_path = data.get('file_path') or message.get('file_path')
                line_number = data.get('line_number') or message.get('line_number')
                if file_path and line_number:
                    self.breakpoint_hit.emit(file_path, line_number)

            self.logger.debug(f"处理VSCode消息: {msg_type}")

        except Exception as e:
            self.logger.error(f"处理VSCode消息失败: {e}")

    def _handle_debug_action(self, action: str, data: dict):
        """处理调试动作"""
        try:
            if action == 'start':
                file_path = data.get('file_path')
                self.start_debug_session(file_path)

            elif action == 'stop':
                self.stop_debug_session()

            elif action == 'step_over':
                self.step_over()

            elif action == 'step_into':
                self.step_into()

            elif action == 'step_out':
                self.step_out()

            elif action == 'continue':
                self.continue_execution()

            elif action == 'set_breakpoint':
                file_path = data.get('file_path')
                line_number = data.get('line_number')
                if file_path and line_number:
                    self.set_breakpoint(file_path, line_number)

            elif action == 'remove_breakpoint':
                file_path = data.get('file_path')
                line_number = data.get('line_number')
                if file_path and line_number:
                    self.remove_breakpoint(file_path, line_number)

            else:
                self.logger.warning(f"未知的调试动作: {action}")

        except Exception as e:
            self.logger.error(f"处理调试动作失败: {e}")
    
    def send_command(self, command: str, **kwargs):
        """向VSCode发送命令"""
        if self.server_thread:
            message = {
                'type': 'command',
                'command': command,
                **kwargs
            }
            self.server_thread.send_message(message)

    def auto_start_debug_session(self, config_name: str = "看海策略调试 - 附加到进程"):
        """自动启动VSCode调试会话

        通过模拟F5按键来启动调试会话

        Args:
            config_name: launch.json中的配置名称

        Returns:
            bool: 是否成功触发调试启动
        """
        try:
            if not self.is_running or not self.vscode_process:
                self.logger.warning("VSCode未运行，无法启动调试会话")
                return False

            self.logger.info("尝试通过模拟F5按键启动VSCode调试会话...")

            # 方法1: 使用pyautogui模拟按键（需要安装pyautogui）
            try:
                import pyautogui
                import time

                # 先尝试激活VSCode窗口
                if sys.platform == 'win32':
                    # 在Windows上，尝试通过窗口标题激活VSCode
                    try:
                        import win32gui
                        import win32con

                        def find_vscode_window(hwnd, windows):
                            if win32gui.IsWindowVisible(hwnd):
                                title = win32gui.GetWindowText(hwnd)
                                # VSCode窗口标题通常包含"Visual Studio Code"
                                if "Visual Studio Code" in title or "VSCode" in title:
                                    windows.append(hwnd)
                            return True

                        windows = []
                        win32gui.EnumWindows(find_vscode_window, windows)

                        if windows:
                            # 激活第一个找到的VSCode窗口
                            hwnd = windows[0]
                            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                            win32gui.SetForegroundWindow(hwnd)
                            self.logger.info(f"已激活VSCode窗口: {win32gui.GetWindowText(hwnd)}")
                            time.sleep(0.3)  # 等待窗口激活
                        else:
                            self.logger.warning("未找到VSCode窗口")
                    except ImportError:
                        self.logger.warning("win32gui未安装，无法激活VSCode窗口")
                        self.logger.info("提示：可以安装pywin32来改善体验: pip install pywin32")

                # 按F5键启动调试
                self.logger.info("模拟按下F5键...")
                pyautogui.press('f5')

                self.logger.info("✓ 已发送F5按键到VSCode")
                return True

            except ImportError:
                self.logger.warning("pyautogui未安装，尝试使用备选方法")

                # 方法2: 在Windows上使用win32api（需要安装pywin32）
                if sys.platform == 'win32':
                    try:
                        import win32api
                        import win32con
                        import time

                        # VK_F5 = 0x74
                        VK_F5 = 0x74

                        # 模拟按下F5
                        win32api.keybd_event(VK_F5, 0, 0, 0)
                        time.sleep(0.05)
                        win32api.keybd_event(VK_F5, 0, win32con.KEYEVENTF_KEYUP, 0)

                        self.logger.info("✓ 已通过win32api发送F5按键")
                        return True

                    except ImportError:
                        self.logger.error("pywin32未安装，无法模拟按键")
                        self.logger.info("请安装: pip install pyautogui 或 pip install pywin32")
                        return False
                else:
                    self.logger.error("当前平台不支持自动按键")
                    return False

        except Exception as e:
            self.logger.error(f"自动启动调试会话失败: {e}")
            import traceback
            self.logger.error(traceback.format_exc())
            return False

    def is_editor_running(self) -> bool:
        """检查编辑器是否在运行"""
        return self.is_running and self.vscode_process is not None
    
    def get_current_file(self) -> Optional[str]:
        """获取当前打开的文件"""
        return self.current_file
    
    def get_current_workspace(self) -> Optional[str]:
        """获取当前工作区"""
        return self.current_workspace
    
    def start_debug_session(self, file_path: str = None):
        """启动调试会话"""
        try:
            if not self.dap_server:
                self.logger.error("DAP调试服务器未初始化")
                return False

            if self.debug_session_active:
                self.logger.warning("调试会话已在运行")
                return True

            # 设置调试目标文件
            if file_path:
                self.current_file = file_path

            # 启动调试会话
            if hasattr(self.dap_server, 'start_debug_session'):
                success = self.dap_server.start_debug_session(self.current_file or "")
                if success:
                    self.debug_session_active = True
                    self.debug_started.emit()
                    self.logger.info("调试会话已启动")

                    # 通知编辑器
                    self.send_command('debug_started', file_path=self.current_file)

                return success

            return False

        except Exception as e:
            self.logger.error(f"启动调试会话失败: {e}")
            return False

    def stop_debug_session(self):
        """停止调试会话"""
        try:
            if not self.debug_session_active:
                return True

            if self.dap_server and hasattr(self.dap_server, 'stop_debug_session'):
                self.dap_server.stop_debug_session()

            self.debug_session_active = False
            self.debug_stopped.emit()
            self.logger.info("调试会话已停止")

            # 通知编辑器
            self.send_command('debug_stopped')

            return True

        except Exception as e:
            self.logger.error(f"停止调试会话失败: {e}")
            return False

    def set_breakpoint(self, file_path: str, line_number: int):
        """设置断点"""
        try:
            if self.dap_server and hasattr(self.dap_server, 'set_breakpoint'):
                success = self.dap_server.set_breakpoint(file_path, line_number)
                if success:
                    self.logger.info(f"设置断点: {file_path}:{line_number}")
                    # 通知编辑器
                    self.send_command('breakpoint_set',
                                    file_path=file_path,
                                    line_number=line_number)
                return success
            return False
        except Exception as e:
            self.logger.error(f"设置断点失败: {e}")
            return False

    def remove_breakpoint(self, file_path: str, line_number: int):
        """移除断点"""
        try:
            if self.dap_server and hasattr(self.dap_server, 'remove_breakpoint'):
                success = self.dap_server.remove_breakpoint(file_path, line_number)
                if success:
                    self.logger.info(f"移除断点: {file_path}:{line_number}")
                    # 通知编辑器
                    self.send_command('breakpoint_removed',
                                    file_path=file_path,
                                    line_number=line_number)
                return success
            return False
        except Exception as e:
            self.logger.error(f"移除断点失败: {e}")
            return False

    def step_over(self):
        """单步执行"""
        try:
            if self.dap_server and hasattr(self.dap_server, 'step_over'):
                return self.dap_server.step_over()
            return False
        except Exception as e:
            self.logger.error(f"单步执行失败: {e}")
            return False

    def step_into(self):
        """步入"""
        try:
            if self.dap_server and hasattr(self.dap_server, 'step_into'):
                return self.dap_server.step_into()
            return False
        except Exception as e:
            self.logger.error(f"步入失败: {e}")
            return False

    def step_out(self):
        """步出"""
        try:
            if self.dap_server and hasattr(self.dap_server, 'step_out'):
                return self.dap_server.step_out()
            return False
        except Exception as e:
            self.logger.error(f"步出失败: {e}")
            return False

    def continue_execution(self):
        """继续执行"""
        try:
            if self.dap_server and hasattr(self.dap_server, 'continue_execution'):
                return self.dap_server.continue_execution()
            return False
        except Exception as e:
            self.logger.error(f"继续执行失败: {e}")
            return False

    # 调试事件处理
    def _on_debug_breakpoint_hit(self, file_path: str, line_number: int):
        """断点命中处理"""
        self.logger.info(f"断点命中: {file_path}:{line_number}")
        self.breakpoint_hit.emit(file_path, line_number)

        # 通知编辑器高亮当前行
        self.send_command('highlight_debug_line',
                         file_path=file_path,
                         line_number=line_number)

    def _on_debug_stopped(self, reason: str):
        """调试停止处理"""
        self.logger.info(f"调试停止: {reason}")
        # 通知编辑器清除高亮
        self.send_command('clear_debug_highlight')

    def _on_debug_continued(self):
        """调试继续处理"""
        self.logger.info("调试继续执行")
        # 通知编辑器清除高亮
        self.send_command('clear_debug_highlight')

    def _setup_workspace_config(self, workspace_path: str, debug_port: int = 15678):
        """动态生成工作区配置文件

        Args:
            workspace_path: 工作区路径
            debug_port: 调试端口
        """
        try:
            if not workspace_path or not os.path.exists(workspace_path):
                return

            # 创建.vscode目录
            vscode_dir = os.path.join(workspace_path, '.vscode')
            os.makedirs(vscode_dir, exist_ok=True)

            # 获取项目根目录（khQuantImport.py所在目录）
            # 假设结构是: project_root/code/strategies/
            # 需要找到包含khQuantImport.py的目录
            project_root = self._find_project_root(workspace_path)

            # 1. 生成launch.json（调试配置）
            launch_config = {
                "version": "0.2.0",
                "configurations": [
                    {
                        "name": "看海策略调试 - 附加到进程",
                        "type": "debugpy",
                        "request": "attach",
                        "connect": {
                            "host": "127.0.0.1",
                            "port": debug_port
                        },
                        "pathMappings": [
                            {
                                "localRoot": "${workspaceFolder}",
                                "remoteRoot": "${workspaceFolder}"
                            }
                        ],
                        "justMyCode": False,
                        "showReturnValue": True,
                        "redirectOutput": True,
                        "subProcess": True,
                        "logToFile": True
                    }
                ]
            }

            launch_json_path = os.path.join(vscode_dir, 'launch.json')
            with open(launch_json_path, 'w', encoding='utf-8') as f:
                json.dump(launch_config, f, indent=4, ensure_ascii=False)

            self.logger.info(f"已生成调试配置: {launch_json_path}")

            # 2. 生成settings.json（工作区设置）
            settings_config = {
                "python.defaultInterpreterPath": sys.executable,
                "python.analysis.extraPaths": [project_root] if project_root else [],
                "python.autoComplete.extraPaths": [project_root] if project_root else [],
                "python.languageServer": "Pylance",
                "python.analysis.typeCheckingMode": "off",  # 关闭严格类型检查
                "python.analysis.diagnosticMode": "workspace",
                "python.analysis.useLibraryCodeForTypes": True,
                "python.analysis.autoImportCompletions": True,
                "python.analysis.autoSearchPaths": True,
                "python.analysis.stubPath": project_root if project_root else "",
                "python.analysis.diagnosticSeverityOverrides": {
                    "reportMissingImports": "none",  # 不报告缺失导入
                    "reportUndefinedVariable": "none",  # 不报告未定义变量（from * import导致）
                    "reportGeneralTypeIssues": "none",  # 不报告一般类型问题
                    "reportOptionalMemberAccess": "none",  # 不报告可选成员访问
                    "reportOptionalSubscript": "none",  # 不报告可选下标
                    "reportPrivateImportUsage": "none",  # 不报告私有导入使用
                    "reportWildcardImportFromLibrary": "none"  # 不报告通配符导入
                },
                "editor.fontSize": 14,
                "editor.fontFamily": "Consolas, 'Courier New', monospace",
                "editor.tabSize": 4,
                "editor.insertSpaces": True,
                "files.autoSave": "afterDelay",
                "files.autoSaveDelay": 1000,
                "workbench.colorTheme": "Default Dark+",
                "debug.console.fontSize": 14,
                "debug.internalConsoleOptions": "openOnSessionStart",
                "debug.showBreakpointsInOverviewRuler": True,
                "debug.showInlineBreakpointCandidates": True
            }

            settings_json_path = os.path.join(vscode_dir, 'settings.json')
            with open(settings_json_path, 'w', encoding='utf-8') as f:
                json.dump(settings_config, f, indent=4, ensure_ascii=False)

            self.logger.info(f"已生成工作区设置: {settings_json_path}")

        except Exception as e:
            self.logger.error(f"生成工作区配置失败: {e}")

    def _find_project_root(self, workspace_path: str) -> Optional[str]:
        """查找项目根目录（包含khQuantImport.py的目录）

        Args:
            workspace_path: 当前工作区路径

        Returns:
            项目根目录路径，如果找不到返回None
        """
        try:
            # 从workspace_path向上查找，直到找到khQuantImport.py
            current_path = os.path.abspath(workspace_path)

            # 最多向上查找5层
            for _ in range(5):
                # 检查当前目录
                if os.path.exists(os.path.join(current_path, 'khQuantImport.py')):
                    return current_path

                # 检查父目录
                parent_path = os.path.dirname(current_path)
                if parent_path == current_path:  # 已到根目录
                    break
                current_path = parent_path

            # 如果没找到，尝试使用当前文件所在目录的父目录
            # 假设结构是: project_root/code/EmbeddedVSCodeManager.py
            script_dir = os.path.dirname(os.path.abspath(__file__))
            if os.path.exists(os.path.join(script_dir, 'khQuantImport.py')):
                return script_dir

            self.logger.warning(f"未找到khQuantImport.py，从 {workspace_path} 开始查找")
            return None

        except Exception as e:
            self.logger.error(f"查找项目根目录失败: {e}")
            return None

    def cleanup(self):
        """清理资源"""
        try:
            # 停止调试会话
            self.stop_debug_session()

            # 停止DAP调试服务器
            if self.dap_server and hasattr(self.dap_server, 'stop'):
                self.dap_server.stop()

            # 停止VSCode编辑器
            self.stop_embedded_vscode()

            # 停止通信服务器
            if self.server_thread:
                self.server_thread.stop_server()
                self.server_thread.wait(3000)  # 等待3秒

        except Exception as e:
            self.logger.error(f"清理资源时出错: {e}")


if __name__ == '__main__':
    # 测试代码
    import sys
    from PyQt5.QtWidgets import QApplication
    
    app = QApplication(sys.argv)
    
    # 创建VSCode管理器
    manager = EmbeddedVSCodeManager()
    
    # 启动编辑器
    if manager.start_embedded_vscode():
        print("VSCode编辑器启动成功")
    else:
        print("VSCode编辑器启动失败")
    
    # 运行应用
    try:
        sys.exit(app.exec_())
    finally:
        manager.cleanup()
