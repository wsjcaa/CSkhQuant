#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
一键检查调试环境

快速检查所有调试功能是否正确配置
"""

import os
import sys
import json

print("\n" + "="*60)
print("调试环境检查")
print("="*60)

# 检查1: debugpy是否安装
print("\n[1/6] 检查debugpy...")
try:
    import debugpy
    print(f"  ✓ debugpy已安装，版本: {debugpy.__version__}")
except ImportError:
    print(f"  ✗ debugpy未安装")
    print(f"  请运行: pip install debugpy")
    sys.exit(1)

# 检查2: DebugModeIntegration是否存在
print("\n[2/6] 检查DebugModeIntegration...")
if os.path.exists("DebugModeIntegration.py"):
    print(f"  ✓ DebugModeIntegration.py 存在")
    try:
        from DebugModeIntegration import DebugModeManager
        print(f"  ✓ DebugModeManager可以导入")
    except Exception as e:
        print(f"  ✗ DebugModeManager导入失败: {e}")
        sys.exit(1)
else:
    print(f"  ✗ DebugModeIntegration.py 不存在")
    sys.exit(1)

# 检查3: GUIkhQuant.py中的修复
print("\n[3/6] 检查GUIkhQuant.py修复...")
with open("GUIkhQuant.py", "r", encoding="utf-8") as f:
    content = f.read()
    
    # 检查update_status修复
    if "logging.info(message)" in content:
        print(f"  ✓ update_status()方法已修复")
    else:
        print(f"  ✗ update_status()方法未修复")
        print(f"  需要在update_status()中添加: logging.info(message)")
    
    # 检查debug_message信号连接
    if "debug_message.connect(lambda msg: logging.info(msg))" in content:
        print(f"  ✓ debug_message信号已连接")
    else:
        print(f"  ✗ debug_message信号未连接")
        print(f"  需要添加: self.debug_manager.debug_message.connect(lambda msg: logging.info(msg))")

# 检查4: strategies/.vscode/launch.json
print("\n[4/6] 检查strategies/.vscode/launch.json...")
launch_json_path = "strategies/.vscode/launch.json"
if os.path.exists(launch_json_path):
    print(f"  ✓ {launch_json_path} 存在")
    
    try:
        with open(launch_json_path, "r", encoding="utf-8") as f:
            config = json.load(f)
            
        # 检查配置
        if "configurations" in config:
            configs = config["configurations"]
            found_attach = False
            
            for cfg in configs:
                if cfg.get("name") == "看海策略调试 - 附加到进程":
                    found_attach = True
                    if cfg.get("type") == "debugpy":
                        print(f"  ✓ 调试配置正确（type: debugpy）")
                    else:
                        print(f"  ✗ 调试配置类型错误: {cfg.get('type')}")
                        print(f"  应该是: debugpy")
                    
                    if cfg.get("request") == "attach":
                        print(f"  ✓ 请求类型正确（attach）")
                    
                    port = cfg.get("connect", {}).get("port")
                    if port == 5678:
                        print(f"  ✓ 端口配置正确（5678）")
                    else:
                        print(f"  ✗ 端口配置错误: {port}")
                        print(f"  应该是: 5678")
            
            if not found_attach:
                print(f"  ✗ 未找到'看海策略调试 - 附加到进程'配置")
        else:
            print(f"  ✗ launch.json格式错误")
    except Exception as e:
        print(f"  ✗ 读取launch.json失败: {e}")
else:
    print(f"  ✗ {launch_json_path} 不存在")
    print(f"  这是关键问题！内置VSCode需要这个文件")

# 检查5: code/.vscode/launch.json（备用）
print("\n[5/6] 检查code/.vscode/launch.json（备用）...")
backup_launch_json = ".vscode/launch.json"
if os.path.exists(backup_launch_json):
    print(f"  ✓ {backup_launch_json} 存在（备用）")
else:
    print(f"  ⚠ {backup_launch_json} 不存在（不影响功能）")

# 检查6: 测试调试服务器启动
print("\n[6/6] 测试调试服务器启动...")
try:
    from DebugModeIntegration import DebugModeManager
    manager = DebugModeManager()
    
    if manager.is_available():
        print(f"  ✓ debugpy可用")
        
        port = manager.find_available_port()
        if port:
            print(f"  ✓ 找到可用端口: {port}")
            
            # 尝试启动服务器
            if manager.start_debug_server(port=port, wait_for_client=False):
                print(f"  ✓ 调试服务器启动成功")
                print(f"  ✓ 服务器运行状态: {manager.is_debug_server_running}")
            else:
                print(f"  ✗ 调试服务器启动失败")
        else:
            print(f"  ✗ 无法找到可用端口")
    else:
        print(f"  ✗ debugpy不可用")
except Exception as e:
    print(f"  ✗ 测试失败: {e}")
    import traceback
    traceback.print_exc()

# 总结
print("\n" + "="*60)
print("检查完成")
print("="*60)

print("\n下一步:")
print("1. 如果所有检查都通过（✓），请重启主程序")
print("2. 勾选'调试模式'复选框")
print("3. 点击'编辑器'按钮")
print("4. 在VSCode中设置断点")
print("5. 点击'开始运行'")
print("6. 在VSCode中按Ctrl+Shift+D，选择'看海策略调试 - 附加到进程'，按F5")
print("\n详细步骤请查看: 断点调试完整解决方案.md")
print("="*60 + "\n")

