#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VSCode Python扩展安装工具

用于在内置VSCode中安装Python扩展，以支持断点调试功能
"""

import os
import sys
import subprocess
import logging
from pathlib import Path

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class VSCodeExtensionInstaller:
    """VSCode扩展安装器"""
    
    def __init__(self):
        self.vscode_path = None
        self.extensions_dir = None
        self.user_data_dir = None
        
    def find_vscode(self):
        """查找VSCode可执行文件"""
        logger.info("正在查找VSCode...")
        
        # Windows常见安装路径
        possible_paths = [
            r"C:\Program Files\Microsoft VS Code\Code.exe",
            r"C:\Program Files (x86)\Microsoft VS Code\Code.exe",
            os.path.expanduser(r"~\AppData\Local\Programs\Microsoft VS Code\Code.exe"),
        ]
        
        # 检查常见路径
        for path in possible_paths:
            if os.path.exists(path):
                logger.info(f"✓ 找到VSCode: {path}")
                self.vscode_path = path
                return True
        
        # 尝试从PATH查找
        try:
            result = subprocess.run(['where', 'code'], capture_output=True, text=True, shell=True)
            if result.returncode == 0:
                path = result.stdout.strip().split('\n')[0]
                
                # 如果找到的是bin\code脚本，找到实际的Code.exe
                if 'bin\\code' in path and not path.endswith('.exe'):
                    vscode_dir = os.path.dirname(os.path.dirname(path))
                    code_exe = os.path.join(vscode_dir, 'Code.exe')
                    if os.path.exists(code_exe):
                        logger.info(f"✓ 找到VSCode: {code_exe}")
                        self.vscode_path = code_exe
                        return True
                
                logger.info(f"✓ 找到VSCode: {path}")
                self.vscode_path = path
                return True
        except Exception as e:
            logger.debug(f"从PATH查找失败: {e}")
        
        logger.error("✗ 未找到VSCode安装")
        return False
    
    def setup_directories(self):
        """设置扩展和用户数据目录"""
        base_dir = os.path.dirname(__file__)
        
        self.extensions_dir = os.path.join(base_dir, 'vscode_extensions')
        self.user_data_dir = os.path.join(base_dir, 'vscode_userdata')
        
        os.makedirs(self.extensions_dir, exist_ok=True)
        os.makedirs(self.user_data_dir, exist_ok=True)
        
        logger.info(f"扩展目录: {self.extensions_dir}")
        logger.info(f"用户数据目录: {self.user_data_dir}")
    
    def install_extension(self, extension_id):
        """安装VSCode扩展
        
        Args:
            extension_id: 扩展ID，如 'ms-python.python'
        """
        logger.info(f"\n正在安装扩展: {extension_id}")
        
        cmd = [
            self.vscode_path,
            '--install-extension', extension_id,
            '--extensions-dir', self.extensions_dir,
            '--user-data-dir', self.user_data_dir,
            '--force'
        ]
        
        logger.info(f"执行命令: {' '.join(cmd)}")
        
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300  # 5分钟超时
            )
            
            if result.returncode == 0:
                logger.info(f"✓ 扩展 {extension_id} 安装成功")
                if result.stdout:
                    logger.debug(f"输出: {result.stdout}")
                return True
            else:
                logger.error(f"✗ 扩展 {extension_id} 安装失败")
                if result.stderr:
                    logger.error(f"错误: {result.stderr}")
                return False
                
        except subprocess.TimeoutExpired:
            logger.error(f"✗ 安装超时")
            return False
        except Exception as e:
            logger.error(f"✗ 安装失败: {e}")
            return False
    
    def list_installed_extensions(self):
        """列出已安装的扩展"""
        logger.info("\n正在检查已安装的扩展...")
        
        cmd = [
            self.vscode_path,
            '--list-extensions',
            '--extensions-dir', self.extensions_dir,
            '--user-data-dir', self.user_data_dir
        ]
        
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            
            if result.returncode == 0:
                extensions = result.stdout.strip().split('\n')
                if extensions and extensions[0]:
                    logger.info("已安装的扩展:")
                    for ext in extensions:
                        logger.info(f"  • {ext}")
                    return extensions
                else:
                    logger.info("未安装任何扩展")
                    return []
            else:
                logger.error("无法列出扩展")
                return []
                
        except Exception as e:
            logger.error(f"列出扩展失败: {e}")
            return []
    
    def install_python_extensions(self):
        """安装Python相关扩展"""
        logger.info("\n" + "="*60)
        logger.info("开始安装Python调试所需的扩展")
        logger.info("="*60)
        
        # 必需的扩展
        required_extensions = [
            'ms-python.python',  # Python扩展（包含调试功能）
        ]
        
        # 推荐的扩展
        recommended_extensions = [
            'ms-python.vscode-pylance',  # Pylance语言服务器
            'ms-python.debugpy',  # Python调试器
        ]
        
        success_count = 0
        
        # 安装必需扩展
        logger.info("\n安装必需扩展:")
        for ext in required_extensions:
            if self.install_extension(ext):
                success_count += 1
        
        # 安装推荐扩展
        logger.info("\n安装推荐扩展:")
        for ext in recommended_extensions:
            if self.install_extension(ext):
                success_count += 1
        
        logger.info("\n" + "="*60)
        logger.info(f"安装完成: {success_count}/{len(required_extensions) + len(recommended_extensions)} 个扩展安装成功")
        logger.info("="*60)
        
        return success_count > 0
    
    def create_settings_json(self):
        """创建VSCode设置文件，启用Python调试"""
        settings_dir = os.path.join(self.user_data_dir, 'User')
        os.makedirs(settings_dir, exist_ok=True)
        
        settings_file = os.path.join(settings_dir, 'settings.json')
        
        settings = {
            "python.defaultInterpreterPath": sys.executable,
            "python.languageServer": "Pylance",
            "python.analysis.typeCheckingMode": "basic",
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
            "debug.showInlineBreakpointCandidates": True,
            "python.terminal.activateEnvironment": True,
            "python.formatting.provider": "autopep8"
        }
        
        import json
        with open(settings_file, 'w', encoding='utf-8') as f:
            json.dump(settings, f, indent=4, ensure_ascii=False)
        
        logger.info(f"\n✓ 创建设置文件: {settings_file}")
        logger.info(f"  Python解释器: {sys.executable}")


def main():
    """主函数"""
    print("\n" + "="*60)
    print("VSCode Python扩展安装工具")
    print("="*60)
    
    installer = VSCodeExtensionInstaller()
    
    # 1. 查找VSCode
    if not installer.find_vscode():
        print("\n错误: 未找到VSCode安装")
        print("请先安装VSCode: https://code.visualstudio.com/")
        return 1
    
    # 2. 设置目录
    installer.setup_directories()
    
    # 3. 列出已安装的扩展
    installed = installer.list_installed_extensions()
    
    # 4. 检查是否已安装Python扩展
    if 'ms-python.python' in installed:
        print("\n✓ Python扩展已安装")
        choice = input("是否重新安装？(y/n): ")
        if choice.lower() != 'y':
            print("跳过安装")
            installer.create_settings_json()
            print("\n完成！")
            return 0
    
    # 5. 安装Python扩展
    if installer.install_python_extensions():
        # 6. 创建设置文件
        installer.create_settings_json()
        
        # 7. 再次列出扩展确认
        print("\n" + "="*60)
        installer.list_installed_extensions()
        
        print("\n" + "="*60)
        print("✓ 安装完成！")
        print("="*60)
        print("\n现在你可以在内置VSCode中:")
        print("1. 打开Python文件")
        print("2. 点击行号左侧设置断点（会出现红点）")
        print("3. 按F5启动调试")
        print("4. 选择调试配置")
        print("\n提示: 如果看不到断点，请重启VSCode")
        print("="*60)
        
        return 0
    else:
        print("\n✗ 安装失败")
        return 1


if __name__ == "__main__":
    sys.exit(main())

