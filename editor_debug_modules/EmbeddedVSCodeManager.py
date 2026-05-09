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
        self.client_buffers = {}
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
            self.client_buffers[client_socket] = ""
            
            while self.running:
                data = client_socket.recv(4096)
                if not data:
                    break
                
                try:
                    buffer = self.client_buffers.get(client_socket, "")
                    buffer += data.decode('utf-8')

                    while buffer:
                        line, separator, remainder = buffer.partition('\n')
                        if separator:
                            payload = line.strip()
                            buffer = remainder
                            if not payload:
                                continue
                            message = json.loads(payload)
                            self.message_received.emit(message)
                            continue

                        stripped = buffer.strip()
                        if not stripped:
                            buffer = ""
                            break

                        try:
                            message = json.loads(stripped)
                            self.message_received.emit(message)
                            buffer = ""
                        except json.JSONDecodeError:
                            break

                    self.client_buffers[client_socket] = buffer
                except json.JSONDecodeError as e:
                    self.logger.error(f"解析客户端消息失败: {e}")
                    
        except Exception as e:
            self.logger.error(f"处理客户端 {addr} 时出错: {e}")
        finally:
            if client_socket in self.clients:
                self.clients.remove(client_socket)
            self.client_buffers.pop(client_socket, None)
            client_socket.close()
    
    def send_message(self, message: dict):
        """向所有客户端发送消息"""
        message_str = json.dumps(message, ensure_ascii=False) + '\n'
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
        self.extension_bridge_ready = False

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

    def _reset_editor_runtime_state(self, preserve_workspace: bool = True):
        """重置编辑器运行时状态，便于重新打开编辑器"""
        self.vscode_process = None
        self.is_running = False
        self.current_file = None
        self.extension_bridge_ready = False
        if not preserve_workspace:
            self.current_workspace = None

    def _get_bridge_extension_root(self) -> str:
        """获取桥接扩展目录"""
        if getattr(sys, 'frozen', False):
            base_dir = os.path.dirname(sys.executable)
        else:
            base_dir = os.path.dirname(__file__)
        return os.path.join(base_dir, 'vscode_extensions', 'khquant.vscode-debug-bridge-0.0.1')

    def _ensure_debug_bridge_extension(self):
        """确保调试桥接扩展存在"""
        try:
            extension_root = self._get_bridge_extension_root()
            os.makedirs(extension_root, exist_ok=True)

            package_json_path = os.path.join(extension_root, 'package.json')
            extension_js_path = os.path.join(extension_root, 'extension.js')

            package_json = {
                "name": "vscode-debug-bridge",
                "displayName": "KhQuant Debug Bridge",
                "description": "Bridge extension for KhQuant embedded VSCode debugging.",
                "version": "0.0.1",
                "publisher": "khquant",
                "engines": {
                    "vscode": "^1.85.0"
                },
                "categories": [
                    "Debuggers",
                    "Other"
                ],
                "activationEvents": [
                    "onStartupFinished",
                    "onCommand:khquant.startAttachDebug"
                ],
                "main": "./extension.js",
                "extensionKind": [
                    "ui"
                ],
                "contributes": {
                    "commands": [
                        {
                            "command": "khquant.startAttachDebug",
                            "title": "KhQuant: Start Attach Debugging"
                        }
                    ]
                }
            }

            with open(package_json_path, 'w', encoding='utf-8') as f:
                json.dump(package_json, f, indent=2, ensure_ascii=False)

            with open(extension_js_path, 'w', encoding='utf-8') as f:
                f.write(self._get_bridge_extension_js())

        except Exception as e:
            self.logger.error(f"创建调试桥接扩展失败: {e}")

    def _get_bridge_extension_js(self) -> str:
        """返回桥接扩展源码"""
        return """const vscode = require('vscode');
const net = require('net');

const HOST = '127.0.0.1';
const PORT = 8765;
const RECONNECT_DELAY_MS = 1500;

let socket = null;
let reconnectTimer = null;
let buffer = '';

function activate(context) {
    context.subscriptions.push(
        vscode.commands.registerCommand('khquant.startAttachDebug', async (configName) => {
            await startAttachDebug(configName || '看海策略调试 - 附加到进程');
        })
    );

    context.subscriptions.push(
        vscode.workspace.onDidSaveTextDocument((document) => {
            if (document && document.uri && document.uri.scheme === 'file') {
                sendMessage({ type: 'file_saved', data: { file_path: document.uri.fsPath } });
            }
        })
    );

    context.subscriptions.push(
        vscode.window.onDidChangeActiveTextEditor((editor) => {
            if (editor && editor.document && editor.document.uri.scheme === 'file') {
                sendMessage({ type: 'file_opened', data: { file_path: editor.document.uri.fsPath } });
            }
        })
    );

    context.subscriptions.push(
        vscode.debug.onDidStartDebugSession(() => {
            sendMessage({ type: 'debug_started' });
        })
    );

    context.subscriptions.push(
        vscode.debug.onDidTerminateDebugSession(() => {
            sendMessage({ type: 'debug_stopped' });
        })
    );

    connectToHost();
}

function deactivate() {
    cleanupSocket();
}

function connectToHost() {
    cleanupSocket();
    socket = net.createConnection({ host: HOST, port: PORT }, () => {
        sendMessage({
            type: 'extension_ready',
            data: {
                extension: 'khquant.vscode-debug-bridge',
                version: '0.0.1'
            }
        });
    });

    socket.setEncoding('utf8');

    socket.on('data', async (chunk) => {
        buffer += chunk;
        await processBuffer();
    });

    socket.on('error', () => {
        scheduleReconnect();
    });

    socket.on('close', () => {
        scheduleReconnect();
    });
}

function cleanupSocket() {
    if (reconnectTimer) {
        clearTimeout(reconnectTimer);
        reconnectTimer = null;
    }

    if (socket) {
        try {
            socket.removeAllListeners();
            socket.destroy();
        } catch (_) {
        }
        socket = null;
    }
}

function scheduleReconnect() {
    if (reconnectTimer) {
        return;
    }

    cleanupSocket();
    reconnectTimer = setTimeout(() => {
        reconnectTimer = null;
        connectToHost();
    }, RECONNECT_DELAY_MS);
}

async function processBuffer() {
    while (buffer.length > 0) {
        const newlineIndex = buffer.indexOf('\\n');
        if (newlineIndex === -1) {
            const trimmed = buffer.trim();
            if (!trimmed) {
                buffer = '';
                return;
            }

            try {
                const message = JSON.parse(trimmed);
                buffer = '';
                await handleMessage(message);
            } catch (_) {
                return;
            }
            continue;
        }

        const line = buffer.slice(0, newlineIndex).trim();
        buffer = buffer.slice(newlineIndex + 1);
        if (!line) {
            continue;
        }

        try {
            const message = JSON.parse(line);
            await handleMessage(message);
        } catch (_) {
        }
    }
}

async function handleMessage(message) {
    if (!message || message.type !== 'command') {
        return;
    }

    const command = message.command;
    if (command === 'start_attach_debug') {
        await startAttachDebug(message.config_name || '看海策略调试 - 附加到进程');
        return;
    }

    if (command === 'open_file' && message.file_path) {
        await openFile(message.file_path);
        return;
    }

    if (command === 'focus_editor') {
        await vscode.commands.executeCommand('workbench.action.focusActiveEditorGroup');
    }
}

async function startAttachDebug(configName) {
    try {
        const folder = (vscode.workspace.workspaceFolders && vscode.workspace.workspaceFolders.length > 0)
            ? vscode.workspace.workspaceFolders[0]
            : undefined;

        if (vscode.debug.activeDebugSession) {
            try {
                await vscode.debug.stopDebugging(vscode.debug.activeDebugSession);
                await delay(250);
            } catch (_) {
            }
        }

        await vscode.commands.executeCommand('workbench.view.debug');
        await delay(250);

        const started = await vscode.debug.startDebugging(folder, configName);
        sendMessage({
            type: 'command_result',
            command: 'start_attach_debug',
            success: started,
            data: { config_name: configName }
        });
    } catch (error) {
        sendMessage({
            type: 'command_result',
            command: 'start_attach_debug',
            success: false,
            error: error && error.message ? error.message : String(error)
        });
    }
}

async function openFile(filePath) {
    try {
        const document = await vscode.workspace.openTextDocument(filePath);
        await vscode.window.showTextDocument(document, { preview: false });
        sendMessage({ type: 'file_opened', data: { file_path: filePath } });
    } catch (error) {
        sendMessage({
            type: 'command_result',
            command: 'open_file',
            success: false,
            error: error && error.message ? error.message : String(error)
        });
    }
}

function sendMessage(message) {
    if (!socket || socket.destroyed) {
        return;
    }

    try {
        socket.write(JSON.stringify(message) + '\\n');
    } catch (_) {
    }
}

function delay(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
}

module.exports = {
    activate,
    deactivate,
};
"""
    
    def start_embedded_vscode(self, workspace_path: Optional[str] = None, debug_port: int = 15678):
        """启动内置VSCode编辑器

        Args:
            workspace_path: 工作区路径（策略文件所在目录）
            debug_port: 调试端口，默认15678
        """
        try:
            if self.vscode_process and self.vscode_process.poll() is None:
                self.is_running = True

            if self.is_running:
                self.logger.warning("VSCode编辑器已在运行")
                return True

            if self.vscode_process and self.vscode_process.poll() is not None:
                self._reset_editor_runtime_state(preserve_workspace=True)

            if self.has_been_opened_before:
                self.logger.info("检测到编辑器重新打开请求，将复用现有调试环境")

            # 获取VSCode可执行文件路径
            vscode_path = self._get_vscode_executable()
            if not vscode_path:
                # 不在这里显示提示，由调用方统一处理
                self.logger.warning("未找到VSCode安装")
                return False

            self._ensure_debug_bridge_extension()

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
            # 在Windows上使用DETACHED_PROCESS避免创建新的控制台窗口
            creation_flags = 0
            if sys.platform == 'win32':
                import subprocess
                # DETACHED_PROCESS = 0x00000008
                # CREATE_NO_WINDOW = 0x08000000
                creation_flags = 0x08000000  # CREATE_NO_WINDOW

            self.vscode_process = subprocess.Popen(
                args,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=workspace_path or os.getcwd(),
                creationflags=creation_flags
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

            self._reset_editor_runtime_state(preserve_workspace=True)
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
                debug_port = 15678
                if self.parent_window and getattr(self.parent_window, 'debug_manager', None):
                    debug_port = getattr(self.parent_window.debug_manager, 'debug_port', debug_port)
                if not self.start_embedded_vscode(workspace, debug_port):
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
                # 在Windows上使用CREATE_NO_WINDOW避免创建新的控制台窗口
                creation_flags = 0x08000000 if sys.platform == 'win32' else 0
                subprocess.Popen(args, creationflags=creation_flags,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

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
                # 使用CREATE_NO_WINDOW避免创建新的控制台窗口
                creation_flags = 0x08000000  # CREATE_NO_WINDOW
                result = subprocess.run(['where', 'code'], capture_output=True, text=True,
                                      shell=True, creationflags=creation_flags)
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
                        self._reset_editor_runtime_state(preserve_workspace=True)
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

            if msg_type == 'extension_ready':
                self.extension_bridge_ready = True
                extension_name = data.get('extension', 'unknown')
                self.logger.info(f"VSCode桥接扩展已就绪: {extension_name}")
                return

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

            elif msg_type == 'command_result':
                command = message.get('command')
                success = message.get('success')
                error = message.get('error')
                if success:
                    self.logger.info(f"VSCode桥接命令执行成功: {command}")
                else:
                    self.logger.warning(f"VSCode桥接命令执行失败: {command}, {error}")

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

    def _wait_for_bridge_ready(self, timeout_ms: int = 3000) -> bool:
        """等待VSCode桥接扩展连接就绪"""
        if self.extension_bridge_ready and self.server_thread and self.server_thread.clients:
            return True

        end_time = time.time() + (timeout_ms / 1000.0)
        while time.time() < end_time:
            QApplication.processEvents()
            if self.extension_bridge_ready and self.server_thread and self.server_thread.clients:
                return True
            time.sleep(0.05)
        return False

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

            if self._wait_for_bridge_ready(timeout_ms=3000):
                self.logger.info("检测到VSCode桥接扩展已就绪，优先通过扩展API启动调试")
                self.send_command('start_attach_debug', config_name=config_name)
                return True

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
                            try:
                                import ctypes
                                # 使用AttachThreadInput绕过Windows前台窗口限制
                                foreground_hwnd = win32gui.GetForegroundWindow()
                                if foreground_hwnd:
                                    import win32process
                                    fg_thread = win32process.GetWindowThreadProcessId(foreground_hwnd)[0]
                                    cur_thread = ctypes.windll.kernel32.GetCurrentThreadId()
                                    if fg_thread != cur_thread:
                                        ctypes.windll.user32.AttachThreadInput(fg_thread, cur_thread, True)
                                    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                                    win32gui.BringWindowToTop(hwnd)
                                    win32gui.SetForegroundWindow(hwnd)
                                    if fg_thread != cur_thread:
                                        ctypes.windll.user32.AttachThreadInput(fg_thread, cur_thread, False)
                                else:
                                    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                                    win32gui.SetForegroundWindow(hwnd)
                            except Exception:
                                # 最终回退：至少尝试闪烁任务栏
                                try:
                                    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                                    win32gui.FlashWindow(hwnd, True)
                                except Exception:
                                    pass
                            self.logger.info(f"已激活VSCode窗口: {win32gui.GetWindowText(hwnd)}")
                            time.sleep(0.5)  # 等待窗口激活

                            # 额外点击窗口客户区，确保键盘焦点真正落到VSCode
                            try:
                                left, top, right, bottom = win32gui.GetWindowRect(hwnd)
                                click_x = left + min(220, max(80, (right - left) // 4))
                                click_y = top + min(90, max(60, (bottom - top) // 8))
                                pyautogui.click(click_x, click_y)
                                self.logger.info(f"已点击VSCode窗口以获取焦点: ({click_x}, {click_y})")
                                time.sleep(0.3)
                            except Exception as focus_err:
                                self.logger.warning(f"点击VSCode窗口获取焦点失败: {focus_err}")
                        else:
                            self.logger.warning("未找到VSCode窗口")
                    except ImportError:
                        self.logger.warning("win32gui未安装，无法激活VSCode窗口")
                        self.logger.info("提示：可以安装pywin32来改善体验: pip install pywin32")

                # 先尝试结束可能残留的调试会话，避免F5变成“停止调试”
                self.logger.info("模拟按下Esc清理可能存在的焦点或弹窗...")
                pyautogui.press('esc')
                time.sleep(0.2)

                self.logger.info("模拟按下Shift+F5结束可能残留的调试会话...")
                pyautogui.hotkey('shift', 'f5')
                time.sleep(0.8)

                # 再切换到“运行和调试”视图，并按F5启动调试
                self.logger.info("模拟按下Ctrl+Shift+D切换到调试视图...")
                pyautogui.hotkey('ctrl', 'shift', 'd')
                time.sleep(0.8)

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
            # 获取Python解释器路径
            # 在打包环境中，sys.executable指向.exe文件，需要找到实际的Python解释器
            python_interpreter = self._get_python_interpreter()

            settings_config = {
                "python.defaultInterpreterPath": python_interpreter,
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

    def _get_python_interpreter(self) -> str:
        """获取Python解释器路径

        在打包环境中，sys.executable指向.exe文件，需要找到实际的Python解释器

        Returns:
            Python解释器路径
        """
        # 如果是打包环境
        if getattr(sys, 'frozen', False):
            # 尝试查找系统中安装的Python
            possible_paths = []

            if sys.platform == 'win32':
                # Windows常见Python安装路径
                import winreg

                # 尝试从注册表获取Python路径
                try:
                    # 检查Python 3.11
                    for version in ['3.11', '3.10', '3.9', '3.12']:
                        try:
                            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                               f'SOFTWARE\\Python\\PythonCore\\{version}\\InstallPath')
                            install_path, _ = winreg.QueryValueEx(key, '')
                            python_exe = os.path.join(install_path, 'python.exe')
                            if os.path.exists(python_exe):
                                self.logger.info(f"从注册表找到Python: {python_exe}")
                                return python_exe
                        except:
                            pass

                        # 也检查当前用户的注册表
                        try:
                            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                               f'SOFTWARE\\Python\\PythonCore\\{version}\\InstallPath')
                            install_path, _ = winreg.QueryValueEx(key, '')
                            python_exe = os.path.join(install_path, 'python.exe')
                            if os.path.exists(python_exe):
                                self.logger.info(f"从注册表找到Python: {python_exe}")
                                return python_exe
                        except:
                            pass
                except Exception as e:
                    self.logger.debug(f"从注册表查找Python失败: {e}")

                # 常见安装路径
                possible_paths = [
                    r'C:\Python311\python.exe',
                    r'C:\Python310\python.exe',
                    r'C:\Python39\python.exe',
                    r'C:\Python312\python.exe',
                    os.path.expandvars(r'%LOCALAPPDATA%\Programs\Python\Python311\python.exe'),
                    os.path.expandvars(r'%LOCALAPPDATA%\Programs\Python\Python310\python.exe'),
                    os.path.expandvars(r'%LOCALAPPDATA%\Programs\Python\Python39\python.exe'),
                    os.path.expandvars(r'%LOCALAPPDATA%\Programs\Python\Python312\python.exe'),
                ]

                # 检查这些路径
                for path in possible_paths:
                    if os.path.exists(path):
                        self.logger.info(f"找到Python解释器: {path}")
                        return path

                # 尝试使用where命令查找
                try:
                    creation_flags = 0x08000000  # CREATE_NO_WINDOW
                    result = subprocess.run(['where', 'python'], capture_output=True, text=True,
                                          shell=True, creationflags=creation_flags)
                    if result.returncode == 0:
                        python_path = result.stdout.strip().split('\n')[0]
                        if os.path.exists(python_path):
                            self.logger.info(f"从PATH找到Python: {python_path}")
                            return python_path
                except Exception as e:
                    self.logger.debug(f"使用where命令查找Python失败: {e}")

            # 如果找不到系统Python，VSCode可能无法提供完整的智能提示
            # 但这不影响调试功能（调试使用打包内置的Python）
            self.logger.info("未找到系统Python解释器，VSCode智能提示功能可能受限")
            return "python"
        else:
            # 开发环境，直接使用sys.executable
            return sys.executable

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
            # 假设结构是: project_root/code/editor_debug_modules/EmbeddedVSCodeManager.py
            script_dir = os.path.dirname(os.path.abspath(__file__))
            parent_of_script = os.path.dirname(script_dir)  # 上一级目录
            if os.path.exists(os.path.join(parent_of_script, 'khQuantImport.py')):
                return parent_of_script
            if os.path.exists(os.path.join(script_dir, 'khQuantImport.py')):
                return script_dir

            # 打包环境：检查可执行文件所在目录
            if getattr(sys, 'frozen', False):
                exe_dir = os.path.dirname(sys.executable)
                if os.path.exists(os.path.join(exe_dir, 'khQuantImport.py')):
                    return exe_dir
                # PyInstaller 打包时可能将文件放在 _MEIPASS 目录
                if hasattr(sys, '_MEIPASS'):
                    if os.path.exists(os.path.join(sys._MEIPASS, 'khQuantImport.py')):
                        return sys._MEIPASS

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
