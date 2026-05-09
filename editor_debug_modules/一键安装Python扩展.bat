@echo off
chcp 65001 >nul
echo.
echo ╔════════════════════════════════════════════════════════════════╗
echo ║                                                                ║
echo ║           VSCode Python扩展一键安装工具                        ║
echo ║                                                                ║
echo ╚════════════════════════════════════════════════════════════════╝
echo.

python setup_vscode_python_extension.py

echo.
echo 按任意键退出...
pause >nul

