"""
VSCode 辅助工具模块
提供查找 VSCode 可执行文件的功能，用于绕过 debugpy 调试保护
用于仅打开单个utf-8文件
"""
import os
import shutil
import sys


def find_vscode_executable():
    """
    查找 VSCode 可执行文件路径（绕过 debugpy）
    
    Returns:
        str: VSCode 可执行文件路径，如果未找到则返回 None
    """
    possible_paths = []
    user_profile = os.path.expanduser('~')

    if sys.platform == 'win32':
        # 与主界面“编辑器”按钮保持一致：只查找 VSCode，不包含 Cursor
        script_dir = os.path.dirname(os.path.abspath(__file__))
        embedded_vscode = os.path.join(script_dir, 'vscode', 'Code.exe')
        possible_paths = [
            embedded_vscode,
            os.path.expandvars(r'%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe'),
            os.path.join(user_profile, r'AppData\Local\Programs\Microsoft VS Code\Code.exe'),
            os.path.expandvars(r'%PROGRAMFILES%\Microsoft VS Code\Code.exe'),
            os.path.expandvars(r'%PROGRAMFILES(X86)%\Microsoft VS Code\Code.exe'),
            r'C:\Program Files\Microsoft VS Code\Code.exe',
            r'C:\Program Files (x86)\Microsoft VS Code\Code.exe',
            r'D:\Program Files\Microsoft VS Code\Code.exe',
            r'D:\Program Files (x86)\Microsoft VS Code\Code.exe',
            r'E:\Program Files\Microsoft VS Code\Code.exe',
            r'F:\Program Files\Microsoft VS Code\Code.exe',
            os.path.expandvars(r'%LOCALAPPDATA%\Programs\Microsoft VS Code Insiders\Code - Insiders.exe'),
            os.path.expandvars(r'%PROGRAMFILES%\Microsoft VS Code Insiders\Code - Insiders.exe'),
            r'D:\Program Files\Microsoft VS Code Insiders\Code - Insiders.exe',
            os.path.join(os.path.dirname(sys.executable), 'vscode', 'Code.exe'),
            os.path.join(os.getcwd(), 'vscode', 'Code.exe'),
            os.path.join(script_dir, 'vscode', 'Code.exe'),
            os.path.join(user_profile, r'scoop\apps\vscode\current\Code.exe'),
            r'C:\tools\vscode\Code.exe',
            r'D:\tools\vscode\Code.exe',
        ]
    elif sys.platform == 'darwin':
        possible_paths = [
            '/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code',
            os.path.expanduser('~/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code'),
            '/Applications/Visual Studio Code - Insiders.app/Contents/Resources/app/bin/code-insiders',
            '/usr/local/bin/code',
            '/opt/homebrew/bin/code',
        ]
    else:
        possible_paths = [
            '/usr/bin/code',
            '/usr/local/bin/code',
            os.path.expanduser('~/.local/bin/code'),
            '/snap/bin/code',
            '/opt/visual-studio-code/bin/code',
            '/usr/share/code/bin/code',
        ]

    for path in possible_paths:
        if os.path.exists(path):
            return path

    # 最后再从 PATH 中查找，并尽量转换为实际的 Code.exe
    for command in ("code", "code.cmd"):
        executable = shutil.which(command)
        if not executable:
            continue

        normalized_path = executable.replace('/', '\\')
        if sys.platform == 'win32' and 'bin\\code' in normalized_path.lower() and not normalized_path.lower().endswith('.exe'):
            vscode_dir = os.path.dirname(os.path.dirname(executable))
            code_exe = os.path.join(vscode_dir, 'Code.exe')
            if os.path.exists(code_exe):
                return code_exe

        return executable

    return None
