"""诊断调试器连接问题"""

import subprocess
import sys
import os

def check_python_processes():
    """检查所有Python进程"""
    print("=" * 70)
    print("Python进程检查")
    print("=" * 70)
    print()
    
    try:
        result = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq python.exe", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            check=False
        )
        
        if result.stdout.strip():
            lines = result.stdout.strip().split('\n')
            print(f"找到 {len(lines)} 个Python进程:\n")
            
            processes = []
            for i, line in enumerate(lines, 1):
                parts = line.split(',')
                if len(parts) >= 5:
                    name = parts[0].strip('"')
                    pid = parts[1].strip('"')
                    memory = parts[4].strip('"')
                    processes.append((pid, memory))
                    print(f"{i}. PID: {pid:>8}  内存: {memory:>12}")
            
            print()
            print("提示:")
            print("- 主程序(GUIkhQuant.py)通常占用内存最大")
            print("- 记住主程序的PID，稍后需要确认VSCode是否连接到这个进程")
            print()
            
            return processes
        else:
            print("未找到Python进程")
            return []
    except Exception as e:
        print(f"检查失败: {e}")
        return []

def check_port_usage():
    """检查端口15678占用情况"""
    print("=" * 70)
    print("端口15678占用检查")
    print("=" * 70)
    print()
    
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
            if '15678' in line and 'LISTENING' in line:
                print(f"端口15678正在监听:")
                print(f"  {line.strip()}")
                
                # 提取进程ID
                parts = line.split()
                if len(parts) >= 5:
                    pid = parts[-1]
                    print(f"  占用进程PID: {pid}")
                    print()
                    print("提示:")
                    print(f"- 这个PID应该和主程序的PID一致")
                    print(f"- 如果不一致，说明其他程序占用了端口15678")
                found = True
                break
        
        if not found:
            print("端口15678未被占用")
            print()
            print("提示:")
            print("- 如果主程序已启动且勾选了'调试模式'，应该会占用这个端口")
            print("- 如果没有占用，说明调试服务器没有启动")
        
        print()
    except Exception as e:
        print(f"检查失败: {e}")
        print()

def show_instructions():
    """显示使用说明"""
    print("=" * 70)
    print("诊断步骤")
    print("=" * 70)
    print()
    
    print("第1步: 启动主程序")
    print("  1. 启动 GUIkhQuant.py")
    print("  2. 勾选'调试模式'")
    print("  3. 查看日志中的进程ID (PID)")
    print()
    
    print("第2步: 运行此诊断脚本")
    print("  1. 在命令行运行: python 诊断调试器连接.py")
    print("  2. 记录主程序的PID")
    print("  3. 确认端口15678被主程序占用")
    print()
    
    print("第3步: 连接调试器")
    print("  1. 在内置VSCode中按 Ctrl+Shift+D")
    print("  2. 选择'看海策略调试 - 附加到进程'")
    print("  3. 按 F5")
    print()
    
    print("第4步: 确认连接到正确的进程")
    print("  1. 在VSCode的调试控制台中输入:")
    print("     import os")
    print("     os.getpid()")
    print("  2. 检查返回的PID是否和主程序的PID一致")
    print("  3. 如果一致，说明连接正确")
    print("  4. 如果不一致，说明连接到了错误的进程")
    print()
    
    print("=" * 70)
    print("解决方案")
    print("=" * 70)
    print()
    
    print("方案1: 关闭其他Python进程（推荐）")
    print("  1. 关闭所有不需要的Python程序")
    print("  2. 只保留主程序运行")
    print("  3. 重新连接调试器")
    print()
    
    print("方案2: 使用代码断点（最可靠）")
    print("  在策略文件中添加:")
    print("  ```python")
    print("  def initialize(self):")
    print("      import debugpy")
    print("      debugpy.breakpoint()  # 程序会在这里暂停")
    print("      ")
    print("      self.rsi_period = 14")
    print("      # ...")
    print("  ```")
    print()
    
    print("方案3: 检查VSCode连接的进程")
    print("  1. 连接调试器后，在调试控制台输入: import os; os.getpid()")
    print("  2. 如果PID不匹配，断开调试器")
    print("  3. 关闭其他Python进程")
    print("  4. 重新连接")
    print()

def main():
    """主函数"""
    print()
    print("╔" + "═" * 68 + "╗")
    print("║" + " " * 20 + "调试器连接诊断工具" + " " * 28 + "║")
    print("╚" + "═" * 68 + "╝")
    print()
    
    # 检查Python进程
    processes = check_python_processes()
    
    # 检查端口占用
    check_port_usage()
    
    # 显示使用说明
    show_instructions()
    
    # 分析结果
    print("=" * 70)
    print("分析结果")
    print("=" * 70)
    print()
    
    if len(processes) > 1:
        print("⚠ 警告: 发现多个Python进程")
        print()
        print("这可能导致VSCode连接到错误的进程，从而使断点变成灰色。")
        print()
        print("建议:")
        print("1. 关闭不需要的Python程序")
        print("2. 或者使用代码断点方法（100%可靠）")
        print()
    elif len(processes) == 1:
        print("✓ 只有一个Python进程")
        print()
        print("这是理想情况，VSCode应该能正确连接。")
        print()
        print("如果断点还是变成灰色，可能是其他原因:")
        print("1. 策略文件路径不匹配")
        print("2. 模块加载问题")
        print("3. 建议使用代码断点方法")
        print()
    else:
        print("✓ 未发现Python进程")
        print()
        print("请先启动主程序，然后重新运行此诊断脚本。")
        print()
    
    print("=" * 70)
    print()

if __name__ == "__main__":
    main()
    input("按回车键退出...")

