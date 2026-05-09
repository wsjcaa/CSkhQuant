"""测试断点路径匹配问题"""

import os
import sys

def test_path_matching():
    """测试路径匹配"""
    print("=" * 70)
    print("断点路径匹配测试")
    print("=" * 70)
    print()
    
    # 模拟策略文件路径
    strategy_file = r"I:\qmt5\code\strategies\看海策略.py"
    
    print("1. 策略文件路径:")
    print(f"   原始路径: {strategy_file}")
    print(f"   绝对路径: {os.path.abspath(strategy_file)}")
    print(f"   规范路径: {os.path.normpath(strategy_file)}")
    print()
    
    # 模拟模块加载
    module_name = os.path.splitext(os.path.basename(strategy_file))[0]
    print("2. 模块信息:")
    print(f"   模块名: {module_name}")
    print(f"   模块__file__: {strategy_file}")
    print()
    
    # VSCode工作区路径
    vscode_workspace = r"I:\qmt5\code\strategies"
    print("3. VSCode工作区:")
    print(f"   工作区路径: {vscode_workspace}")
    print()
    
    # VSCode断点路径
    vscode_breakpoint_path = strategy_file
    print("4. VSCode断点路径:")
    print(f"   断点路径: {vscode_breakpoint_path}")
    print()
    
    # debugpy中的模块路径
    debugpy_module_path = strategy_file
    print("5. debugpy中的模块路径:")
    print(f"   模块路径: {debugpy_module_path}")
    print()
    
    # 路径匹配检查
    print("6. 路径匹配检查:")
    if os.path.normpath(vscode_breakpoint_path) == os.path.normpath(debugpy_module_path):
        print("   ✓ 路径匹配成功")
    else:
        print("   ✗ 路径不匹配")
        print(f"   VSCode: {os.path.normpath(vscode_breakpoint_path)}")
        print(f"   debugpy: {os.path.normpath(debugpy_module_path)}")
    print()
    
    # 检查sys.modules
    print("7. sys.modules检查:")
    print(f"   模块名 '{module_name}' 是否在sys.modules中: {module_name in sys.modules}")
    if module_name in sys.modules:
        module = sys.modules[module_name]
        print(f"   模块__file__: {getattr(module, '__file__', 'N/A')}")
    print()
    
    # 可能的问题
    print("=" * 70)
    print("可能的问题")
    print("=" * 70)
    print()
    
    print("问题1: 路径大小写")
    print("  Windows文件系统不区分大小写，但Python可能区分")
    print(f"  策略文件: {strategy_file}")
    print(f"  实际文件: {os.path.realpath(strategy_file) if os.path.exists(strategy_file) else '文件不存在'}")
    print()
    
    print("问题2: 路径分隔符")
    print("  Windows使用反斜杠(\\)，但Python也支持正斜杠(/)")
    print(f"  原始路径: {strategy_file}")
    print(f"  规范路径: {os.path.normpath(strategy_file)}")
    print()
    
    print("问题3: 相对路径 vs 绝对路径")
    print("  VSCode可能使用相对路径，而debugpy使用绝对路径")
    print(f"  绝对路径: {os.path.abspath(strategy_file)}")
    print(f"  相对路径: {os.path.relpath(strategy_file, vscode_workspace)}")
    print()
    
    print("问题4: 进程匹配")
    print("  VSCode可能连接到了错误的Python进程")
    print(f"  当前进程PID: {os.getpid()}")
    print()
    
    # 解决方案
    print("=" * 70)
    print("解决方案")
    print("=" * 70)
    print()
    
    print("方案1: 确保路径一致")
    print("  在load_strategy()中使用os.path.abspath()获取绝对路径")
    print("  在VSCode中也使用绝对路径设置断点")
    print()
    
    print("方案2: 添加调试日志")
    print("  在debugpy连接后，打印所有加载的模块及其__file__属性")
    print("  检查策略模块是否正确加载")
    print()
    
    print("方案3: 使用debugpy.debug_this_thread()")
    print("  在策略线程中调用debugpy.debug_this_thread()")
    print("  确保debugpy可以调试策略代码")
    print()
    
    print("方案4: 检查进程匹配")
    print("  在VSCode调试控制台中输入: import os; os.getpid()")
    print("  确认PID和主程序的PID一致")
    print()

if __name__ == "__main__":
    test_path_matching()
    input("\n按回车键退出...")

