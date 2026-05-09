"""
安装VSCode自动调试功能所需的依赖库

这个脚本会安装：
1. pyautogui - 键盘鼠标自动化库（必需）
2. pywin32 - Windows窗口管理库（Windows平台推荐）
"""

import sys
import subprocess
import platform

def install_package(package_name):
    """安装Python包"""
    print(f"\n正在安装 {package_name}...")
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", package_name])
        print(f"✓ {package_name} 安装成功")
        return True
    except subprocess.CalledProcessError as e:
        print(f"✗ {package_name} 安装失败: {e}")
        return False

def check_package(package_name):
    """检查包是否已安装"""
    try:
        __import__(package_name)
        return True
    except ImportError:
        return False

def main():
    """主函数"""
    print("=" * 60)
    print("VSCode自动调试功能 - 依赖库安装工具")
    print("=" * 60)
    print()
    
    # 检测操作系统
    os_name = platform.system()
    print(f"检测到操作系统: {os_name}")
    print()
    
    # 必需的包
    required_packages = ["pyautogui"]
    
    # Windows平台推荐的包
    recommended_packages = []
    if os_name == "Windows":
        recommended_packages = ["pywin32"]
    
    # 检查并安装必需的包
    print("=" * 60)
    print("安装必需的依赖库")
    print("=" * 60)
    
    for package in required_packages:
        if check_package(package):
            print(f"✓ {package} 已安装")
        else:
            print(f"⚠ {package} 未安装")
            install_package(package)
    
    # 检查并安装推荐的包
    if recommended_packages:
        print()
        print("=" * 60)
        print("安装推荐的依赖库（用于改善体验）")
        print("=" * 60)
        
        for package in recommended_packages:
            if check_package(package):
                print(f"✓ {package} 已安装")
            else:
                print(f"⚠ {package} 未安装")
                install_package(package)
    
    # 验证安装
    print()
    print("=" * 60)
    print("验证安装")
    print("=" * 60)
    
    all_ok = True
    
    # 验证pyautogui
    try:
        import pyautogui
        print(f"✓ pyautogui 版本: {pyautogui.__version__}")
    except ImportError:
        print("✗ pyautogui 未正确安装")
        all_ok = False
    
    # 验证pywin32（仅Windows）
    if os_name == "Windows":
        try:
            import win32gui
            import win32con
            import win32api
            print("✓ pywin32 已正确安装")
        except ImportError:
            print("⚠ pywin32 未正确安装（可选，但推荐安装）")
    
    print()
    print("=" * 60)
    if all_ok:
        print("✓ 所有必需的依赖库已安装完成！")
        print()
        print("现在您可以使用VSCode自动调试功能了：")
        print("1. 打开编辑器")
        print("2. 设置断点")
        print("3. 点击'开始运行'")
        print("4. VSCode会自动启动调试会话（无需按F5）")
    else:
        print("✗ 部分依赖库安装失败")
        print()
        print("请手动安装：")
        print("  pip install pyautogui")
        if os_name == "Windows":
            print("  pip install pywin32")
    print("=" * 60)

if __name__ == "__main__":
    main()

