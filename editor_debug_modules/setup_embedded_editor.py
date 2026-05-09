#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
看海量化内置编辑器安装和配置脚本
"""

import os
import sys
import json
import shutil
import subprocess
import urllib.request
import zipfile
import logging
from pathlib import Path


class EmbeddedEditorSetup:
    """内置编辑器安装器"""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.setup_logging()
        
        # 路径配置
        self.base_dir = Path(__file__).parent
        self.vscode_dir = self.base_dir / 'vscode'
        self.electron_dir = self.base_dir / 'electron_vscode'
        self.extensions_dir = self.base_dir / 'vscode_extensions'
        self.userdata_dir = self.base_dir / 'vscode_userdata'
        
        # 下载配置
        self.vscode_download_urls = {
            'win32': 'https://code.visualstudio.com/sha/download?build=stable&os=win32-x64-archive',
            'darwin': 'https://code.visualstudio.com/sha/download?build=stable&os=darwin-universal',
            'linux': 'https://code.visualstudio.com/sha/download?build=stable&os=linux-x64'
        }
        
        # 推荐扩展列表
        self.recommended_extensions = [
            'ms-python.python',
            'ms-python.debugpy',
            'ms-python.pylance',
            'ms-toolsai.jupyter',
            'ms-vscode.vscode-json',
            'redhat.vscode-yaml',
            'ms-vscode.theme-tomorrow-night-blue'
        ]
    
    def setup_logging(self):
        """设置日志"""
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[
                logging.StreamHandler(sys.stdout),
                logging.FileHandler('editor_setup.log', encoding='utf-8')
            ]
        )
    
    def run_setup(self):
        """运行完整安装流程"""
        self.logger.info("开始安装看海量化内置编辑器...")
        
        try:
            # 1. 检查系统环境
            self.check_system_requirements()
            
            # 2. 创建必要目录
            self.create_directories()
            
            # 3. 安装Node.js和Electron（如果需要）
            self.setup_nodejs_electron()
            
            # 4. 设置Electron编辑器应用
            self.setup_electron_editor()
            
            # 5. 下载并配置VSCode便携版（可选）
            self.setup_portable_vscode()
            
            # 6. 安装推荐扩展
            self.install_extensions()
            
            # 7. 配置编辑器设置
            self.configure_editor_settings()
            
            # 8. 验证安装
            self.verify_installation()
            
            self.logger.info("内置编辑器安装完成！")
            return True
            
        except Exception as e:
            self.logger.error(f"安装失败: {e}")
            return False
    
    def check_system_requirements(self):
        """检查系统要求"""
        self.logger.info("检查系统要求...")
        
        # 检查Python版本
        if sys.version_info < (3, 7):
            raise RuntimeError("需要Python 3.7或更高版本")
        
        # 检查操作系统
        if sys.platform not in ['win32', 'darwin', 'linux']:
            raise RuntimeError(f"不支持的操作系统: {sys.platform}")
        
        # 检查磁盘空间（至少需要500MB）
        free_space = shutil.disk_usage(self.base_dir).free
        if free_space < 500 * 1024 * 1024:  # 500MB
            raise RuntimeError("磁盘空间不足，至少需要500MB")
        
        self.logger.info("系统要求检查通过")
    
    def create_directories(self):
        """创建必要目录"""
        self.logger.info("创建目录结构...")
        
        directories = [
            self.vscode_dir,
            self.electron_dir,
            self.extensions_dir,
            self.userdata_dir,
            self.base_dir / 'strategies',
            self.base_dir / 'temp'
        ]
        
        for directory in directories:
            directory.mkdir(parents=True, exist_ok=True)
            self.logger.debug(f"创建目录: {directory}")
    
    def setup_nodejs_electron(self):
        """设置Node.js和Electron环境"""
        self.logger.info("设置Node.js和Electron环境...")
        
        # 检查是否已安装Node.js
        try:
            result = subprocess.run(['node', '--version'], capture_output=True, text=True)
            if result.returncode == 0:
                self.logger.info(f"检测到Node.js版本: {result.stdout.strip()}")
                return
        except FileNotFoundError:
            pass
        
        # 如果没有Node.js，提供安装指南
        self.logger.warning("未检测到Node.js，请手动安装")
        self._show_nodejs_installation_guide()
    
    def setup_electron_editor(self):
        """设置Electron编辑器应用"""
        self.logger.info("设置Electron编辑器应用...")
        
        # 检查Electron应用目录是否存在
        if not self.electron_dir.exists():
            self.logger.error("Electron编辑器目录不存在")
            return
        
        # 检查package.json是否存在
        package_json = self.electron_dir / 'package.json'
        if not package_json.exists():
            self.logger.error("package.json文件不存在")
            return
        
        # 安装依赖
        try:
            self.logger.info("安装Electron应用依赖...")
            subprocess.run(
                ['npm', 'install'],
                cwd=self.electron_dir,
                check=True,
                capture_output=True
            )
            self.logger.info("Electron应用依赖安装完成")
        except subprocess.CalledProcessError as e:
            self.logger.error(f"安装Electron依赖失败: {e}")
        except FileNotFoundError:
            self.logger.warning("npm未找到，跳过依赖安装")
    
    def setup_portable_vscode(self):
        """设置VSCode便携版"""
        self.logger.info("设置VSCode便携版...")
        
        # 检查是否已存在VSCode
        vscode_exe = self._get_vscode_executable()
        if vscode_exe and os.path.exists(vscode_exe):
            self.logger.info(f"检测到VSCode: {vscode_exe}")
            return
        
        # 询问是否下载便携版VSCode
        if self._should_download_vscode():
            self._download_portable_vscode()
    
    def _get_vscode_executable(self):
        """获取VSCode可执行文件路径"""
        if sys.platform == 'win32':
            possible_paths = [
                self.vscode_dir / 'Code.exe',
                Path(os.path.expandvars(r'%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe')),
                Path(os.path.expandvars(r'%PROGRAMFILES%\Microsoft VS Code\Code.exe'))
            ]
        elif sys.platform == 'darwin':
            possible_paths = [
                Path('/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code')
            ]
        else:  # Linux
            possible_paths = [
                Path('/usr/bin/code'),
                Path('/usr/local/bin/code')
            ]
        
        for path in possible_paths:
            if path.exists():
                return str(path)
        
        return None
    
    def _should_download_vscode(self):
        """询问是否下载VSCode"""
        try:
            response = input("是否下载VSCode便携版？(y/N): ").strip().lower()
            return response in ['y', 'yes', '是']
        except (EOFError, KeyboardInterrupt):
            return False
    
    def _download_portable_vscode(self):
        """下载VSCode便携版"""
        self.logger.info("下载VSCode便携版...")
        
        platform = sys.platform
        if platform not in self.vscode_download_urls:
            self.logger.error(f"不支持的平台: {platform}")
            return
        
        download_url = self.vscode_download_urls[platform]
        temp_file = self.base_dir / 'temp' / 'vscode.zip'
        
        try:
            # 下载文件
            self.logger.info("正在下载VSCode...")
            urllib.request.urlretrieve(download_url, temp_file)
            
            # 解压文件
            self.logger.info("正在解压VSCode...")
            with zipfile.ZipFile(temp_file, 'r') as zip_ref:
                zip_ref.extractall(self.vscode_dir)
            
            # 清理临时文件
            temp_file.unlink()
            
            self.logger.info("VSCode便携版下载完成")
            
        except Exception as e:
            self.logger.error(f"下载VSCode失败: {e}")
    
    def install_extensions(self):
        """安装推荐扩展"""
        self.logger.info("安装推荐扩展...")
        
        vscode_exe = self._get_vscode_executable()
        if not vscode_exe:
            self.logger.warning("未找到VSCode，跳过扩展安装")
            return
        
        for extension in self.recommended_extensions:
            try:
                self.logger.info(f"安装扩展: {extension}")
                subprocess.run([
                    vscode_exe,
                    '--install-extension', extension,
                    '--extensions-dir', str(self.extensions_dir),
                    '--user-data-dir', str(self.userdata_dir)
                ], check=True, capture_output=True)
                
            except subprocess.CalledProcessError as e:
                self.logger.error(f"安装扩展 {extension} 失败: {e}")
    
    def configure_editor_settings(self):
        """配置编辑器设置"""
        self.logger.info("配置编辑器设置...")
        
        # VSCode设置
        settings_dir = self.userdata_dir / 'User'
        settings_dir.mkdir(parents=True, exist_ok=True)
        
        settings = {
            "python.defaultInterpreterPath": sys.executable,
            "python.terminal.activateEnvironment": True,
            "editor.fontSize": 14,
            "editor.fontFamily": "Consolas, 'Courier New', monospace",
            "editor.tabSize": 4,
            "editor.insertSpaces": True,
            "editor.wordWrap": "on",
            "editor.minimap.enabled": True,
            "workbench.colorTheme": "Tomorrow Night Blue",
            "files.autoSave": "afterDelay",
            "files.autoSaveDelay": 1000,
            "python.linting.enabled": True,
            "python.linting.pylintEnabled": True,
            "python.formatting.provider": "black",
            "debug.console.fontSize": 14,
            "terminal.integrated.fontSize": 14,
            "extensions.autoUpdate": False,
            "telemetry.telemetryLevel": "off",
            "update.mode": "none"
        }
        
        settings_file = settings_dir / 'settings.json'
        with open(settings_file, 'w', encoding='utf-8') as f:
            json.dump(settings, f, indent=2, ensure_ascii=False)
        
        self.logger.info("编辑器设置配置完成")
    
    def verify_installation(self):
        """验证安装"""
        self.logger.info("验证安装...")
        
        # 检查文件是否存在
        required_files = [
            self.base_dir / 'MonacoEditorWidget.py',
            self.base_dir / 'EmbeddedVSCodeManager.py',
            self.base_dir / 'monaco_editor.html',
            self.base_dir / 'EditorIPCBridge.py'
        ]
        
        for file_path in required_files:
            if not file_path.exists():
                raise RuntimeError(f"必需文件不存在: {file_path}")
        
        # 检查Electron应用
        if self.electron_dir.exists():
            package_json = self.electron_dir / 'package.json'
            if package_json.exists():
                self.logger.info("Electron编辑器应用检查通过")
        
        # 检查VSCode
        vscode_exe = self._get_vscode_executable()
        if vscode_exe:
            self.logger.info(f"VSCode检查通过: {vscode_exe}")
        
        self.logger.info("安装验证完成")
    
    def _show_nodejs_installation_guide(self):
        """显示Node.js安装指南"""
        guide = """
Node.js安装指南：

1. 访问 https://nodejs.org/
2. 下载LTS版本
3. 运行安装程序
4. 重新运行此安装脚本

或者使用包管理器：
- Windows: choco install nodejs
- macOS: brew install node
- Ubuntu: sudo apt install nodejs npm
        """
        print(guide)
    
    def create_launcher_script(self):
        """创建启动脚本"""
        self.logger.info("创建启动脚本...")
        
        if sys.platform == 'win32':
            # Windows批处理文件
            launcher_content = f'''@echo off
cd /d "{self.base_dir}"
python GUIkhQuant.py
pause
'''
            launcher_path = self.base_dir / 'start_kanhai.bat'
            
        else:
            # Unix shell脚本
            launcher_content = f'''#!/bin/bash
cd "{self.base_dir}"
python3 GUIkhQuant.py
'''
            launcher_path = self.base_dir / 'start_kanhai.sh'
        
        with open(launcher_path, 'w', encoding='utf-8') as f:
            f.write(launcher_content)
        
        # 设置执行权限（Unix系统）
        if sys.platform != 'win32':
            os.chmod(launcher_path, 0o755)
        
        self.logger.info(f"启动脚本已创建: {launcher_path}")


def main():
    """主函数"""
    print("看海量化内置编辑器安装程序")
    print("=" * 50)
    
    setup = EmbeddedEditorSetup()
    
    try:
        success = setup.run_setup()
        
        if success:
            print("\n✅ 安装成功！")
            print("\n使用说明：")
            print("1. 启动看海量化回测系统")
            print("2. 点击工具栏中的'编辑器'按钮")
            print("3. 选择合适的编辑器方案")
            print("\n推荐使用内置VSCode编辑器获得最佳体验。")
            
            # 创建启动脚本
            setup.create_launcher_script()
            
        else:
            print("\n❌ 安装失败，请查看日志文件 editor_setup.log")
            
    except KeyboardInterrupt:
        print("\n安装被用户取消")
    except Exception as e:
        print(f"\n安装过程中出现错误: {e}")
        logging.error("安装失败", exc_info=True)


if __name__ == '__main__':
    main()
