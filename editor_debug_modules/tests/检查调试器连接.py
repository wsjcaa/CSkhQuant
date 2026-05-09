"""检查哪个VSCode连接了调试器"""

import subprocess
import sys

def check_debugger_connection():
    """检查调试器连接情况"""
    
    print("=" * 60)
    print("调试器连接检查工具")
    print("=" * 60)
    print()
    
    # 检查端口15678
    print("1. 检查端口15678占用情况...")
    try:
        result = subprocess.run(
            ["netstat", "-ano"],
            capture_output=True,
            text=True,
            check=False
        )
        
        lines = result.stdout.split('\n')
        found = False
        for line in lines:
            if '15678' in line:
                print(f"   {line.strip()}")
                found = True
                
                # 提取进程ID
                parts = line.split()
                if len(parts) >= 5:
                    pid = parts[-1]
                    print(f"   进程ID: {pid}")
                    
                    # 查找进程名称
                    try:
                        tasklist_result = subprocess.run(
                            ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                            capture_output=True,
                            text=True,
                            check=False
                        )
                        if tasklist_result.stdout:
                            process_info = tasklist_result.stdout.strip().split(',')
                            if len(process_info) > 0:
                                process_name = process_info[0].strip('"')
                                print(f"   进程名称: {process_name}")
                    except Exception as e:
                        print(f"   无法获取进程名称: {e}")
        
        if not found:
            print("   ✓ 端口15678未被占用")
    except Exception as e:
        print(f"   ✗ 检查失败: {e}")
    
    print()
    
    # 检查debugpy是否可用
    print("2. 检查debugpy...")
    try:
        import debugpy
        print(f"   ✓ debugpy已安装，版本: {debugpy.__version__}")
    except ImportError:
        print("   ✗ debugpy未安装")
        return
    
    print()
    
    # 检查VSCode进程
    print("3. 检查VSCode进程...")
    try:
        result = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq Code.exe", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            check=False
        )
        
        if result.stdout.strip():
            lines = result.stdout.strip().split('\n')
            print(f"   找到 {len(lines)} 个VSCode进程:")
            for i, line in enumerate(lines, 1):
                parts = line.split(',')
                if len(parts) >= 2:
                    pid = parts[1].strip('"')
                    print(f"   {i}. PID: {pid}")
        else:
            print("   未找到VSCode进程")
    except Exception as e:
        print(f"   ✗ 检查失败: {e}")
    
    print()
    
    # 提供解决方案
    print("=" * 60)
    print("解决方案")
    print("=" * 60)
    print()
    print("如果端口15678被占用，说明调试服务器已在运行。")
    print()
    print("方法1: 在所有VSCode中停止调试器")
    print("   1. 在你的开发环境VSCode中按 Shift+F5")
    print("   2. 在内置VSCode中按 Shift+F5")
    print("   3. 关闭主程序")
    print("   4. 重新启动主程序")
    print()
    print("方法2: 直接使用已连接的调试器")
    print("   1. 在策略文件中设置断点")
    print("   2. 运行策略")
    print("   3. 代码应该在断点处暂停")
    print()
    print("方法3: 重启所有VSCode")
    print("   1. 关闭所有VSCode窗口")
    print("   2. 关闭主程序")
    print("   3. 重新启动主程序")
    print()

if __name__ == "__main__":
    check_debugger_connection()
    
    print()
    input("按回车键退出...")

