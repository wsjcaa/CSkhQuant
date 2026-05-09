import sys
import os
import io
import traceback
from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                             QLineEdit, QPushButton, QTextEdit, QMessageBox, QApplication,
                             QSizePolicy, QProgressBar)
from PyQt5.QtCore import QThread, pyqtSignal

class StreamInterceptor(io.StringIO):
    def __init__(self, signal, original_stream=None):
        super().__init__()
        self.signal = signal
        self.original_stream = original_stream

    def write(self, text):
        res = super().write(text)
        self.signal.emit(text)
        if self.original_stream:
            try:
                self.original_stream.write(text)
                self.original_stream.flush()
            except Exception:
                pass
        return res
        
    def flush(self):
        if self.original_stream:
            try:
                self.original_stream.flush()
            except Exception:
                pass

class PackageInstallThread(QThread):
    output_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(bool, str)

    def __init__(self, package_name, target_dir):
        super().__init__()
        self.package_name = package_name
        self.target_dir = target_dir

    @staticmethod
    def _parse_pkgs(raw: str):
        import shlex
        try:
            return shlex.split(raw, posix=False)
        except Exception:
            return raw.split()

    @staticmethod
    def _first_non_option(tokens):
        for token in tokens:
            if not token.startswith("-"):
                return token
        return ""

    @staticmethod
    def _normalize_req_name(token: str) -> str:
        """提取 requirement 中的基础包名（忽略版本、extras、环境标记等）。"""
        if not token:
            return ""
        name = token.strip().strip("\"'").rstrip(".,;:!?)】）")
        if "@" in name:
            name = name.split("@", 1)[0].strip()
        for sep in ("==", ">=", "<=", "~=", "!=", ">", "<", "[", ";"):
            if sep in name:
                name = name.split(sep, 1)[0].strip()
        return name.replace("_", "-").lower()

    @classmethod
    def _is_stdlib_module(cls, req_name: str) -> bool:
        normalized = cls._normalize_req_name(req_name)
        if not normalized:
            return False
        try:
            stdmods = {m.lower().replace("_", "-") for m in getattr(sys, "stdlib_module_names", set())}
            return normalized in stdmods
        except Exception:
            # Python 3.11 一般都有 stdlib_module_names；这里保底
            return normalized in {"pickle", "json", "re", "math", "datetime", "os", "sys"}

    def run(self):
        try:
            self.output_signal.emit(f"准备安装包: {self.package_name}...\n")
            self.output_signal.emit(f"目标目录: {self.target_dir}\n")
            self.output_signal.emit("提示: 建议安装不需要C++编译的纯Python包（即提供wheel的包）。\n\n")
            
            # 由于在打包环境中，即使添加了 pip_hidden_imports，有时底层某些子命令仍会报错
            # 此外 sys.executable 在 PyInstaller 中启动的是主程序，不能用 -m pip
            # 所以针对打包环境，我们回退到使用 ensurepip -> 安装完整的 pip 到独立目录，或者自带一个预制好的 pip 环境
            # 但为了最大兼容且不改变环境，我们直接通过 subprocess 调用系统 Python （或独立分发的 python 环境）
            import subprocess
            import sys
            import os
            
            # 解析用户输入参数
            pkgs = self._parse_pkgs(self.package_name)
            first_pkg = self._first_non_option(pkgs)
            first_pkg_normalized = self._normalize_req_name(first_pkg)
            if self._is_stdlib_module(first_pkg):
                hint = ""
                if first_pkg_normalized == "pickle":
                    hint = "\n提示：你可能是想安装 `pandas`，而不是 `pickle`。"
                self.finished_signal.emit(
                    True,
                    f"`{first_pkg}` 是 Python 标准库，已内置，无需安装。{hint}"
                )
                return
            if not pkgs or not first_pkg_normalized:
                self.finished_signal.emit(False, "未识别到有效包名，请输入如 `requests` 或 `pandas==2.2.2`。")
                return
                
            # 判断运行环境，选择调用的 Python 解释器
            if getattr(sys, 'frozen', False):
                # 打包环境优先使用系统 Python 调用 pip，避免 PyInstaller 下 pip 内部动态导入缺模块
                result = -1
                creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
                py_version = f"{sys.version_info.major}.{sys.version_info.minor}"
                candidate_cmds = [
                    ["python", "-m", "pip"],
                    ["py", "-3", "-m", "pip"],
                    ["py", "-m", "pip"],
                ]
                for idx, cmd in enumerate(candidate_cmds, start=1):
                    args_sys = [
                        *cmd, "install",
                        *pkgs,
                        "--target", self.target_dir,
                        "--python-version", py_version,
                        "--only-binary=:all:"
                    ]
                    self.output_signal.emit(f"尝试 pip 命令 {idx}/{len(candidate_cmds)}: {' '.join(cmd)}\n")
                    try:
                        process = subprocess.Popen(
                            args_sys,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT,
                            text=True,
                            bufsize=1,
                            creationflags=creationflags
                        )
                        for line in process.stdout:
                            self.output_signal.emit(line)
                        process.wait()
                        result = process.returncode
                        if result == 0:
                            break
                    except Exception as ex2:
                        self.output_signal.emit(f"命令启动失败: {str(ex2)}\n")
                if result != 0:
                    self.output_signal.emit(
                        "\n外部 pip 调用失败。当前打包环境下已禁用内置 pip 回退，"
                        "以避免 `pip._vendor.distlib` 相关崩溃。\n"
                    )

            else:
                # 源码环境，直接用子进程调用更干净
                args = [sys.executable, '-m', 'pip', 'install'] + pkgs + ['--target', self.target_dir]
                try:
                    creationflags = 0
                    if sys.platform == "win32":
                        creationflags = subprocess.CREATE_NO_WINDOW
                        
                    process = subprocess.Popen(
                        args, 
                        stdout=subprocess.PIPE, 
                        stderr=subprocess.STDOUT,
                        text=True,
                        bufsize=1,
                        creationflags=creationflags
                    )
                    
                    for line in process.stdout:
                        self.output_signal.emit(line)
                        
                    process.wait()
                    result = process.returncode
                except Exception as e:
                    result = -1
                    self.output_signal.emit(f"\n执行 pip 失败: {str(e)}\n{traceback.format_exc()}")
                
            if result == 0 or result is None:
                self.finished_signal.emit(True, "安装成功！\n注意：如果有些包未生效，请尝试重启软件。")
            else:
                self.finished_signal.emit(False, f"安装失败，退出码: {result}")
                
        except Exception as e:
            self.finished_signal.emit(False, f"发生未捕获异常: {str(e)}")

class GUIPackageManager(QWidget):
    _is_installing = False  # 追踪是否正在安装

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Python 包管理器 (pip)")
        self.resize(650, 450)
        
        # 确定包安装目录
        if getattr(sys, 'frozen', False):
            base_dir = os.path.dirname(sys.executable)
        else:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            
        self.user_packages_dir = os.path.join(base_dir, 'user_packages')
        os.makedirs(self.user_packages_dir, exist_ok=True)
        
        # 确保该目录在 sys.path 中
        if self.user_packages_dir not in sys.path:
            sys.path.insert(0, self.user_packages_dir)
            
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        
        # 判断运行环境，给出更准确的提示
        is_frozen = getattr(sys, 'frozen', False)
        env_note = "注意：当前运行在打包环境，部分需要 C/C++ 编译的包可能会安装失败，建议安装纯 Python 包。" if is_frozen else "提示：建议安装提供预编译(wheel)的包。"
        
        # 提示信息
        info_label = QLabel(
            "说明：在此可以安装自定义 Python 包，供策略中 import 使用。\n"
            f"安装目录：{os.path.normpath(self.user_packages_dir)}\n"
            f"{env_note}"
        )
        # 在暗色主题下，#444 太暗可能看不清，改为 #A0A0A0
        info_label.setStyleSheet("color: #A0A0A0; margin-bottom: 10px;")
        layout.addWidget(info_label)
        
        # 输入区域
        input_layout = QHBoxLayout()
        self.package_input = QLineEdit()
        self.package_input.setPlaceholderText("输入包名，例如: requests 或 pandas==2.0.0")
        self.package_input.returnPressed.connect(self.start_install)
        input_layout.addWidget(self.package_input)
        
        self.install_btn = QPushButton("安装/更新")
        btn_width = max(110, self.install_btn.fontMetrics().horizontalAdvance(self.install_btn.text()) + 28)
        self.install_btn.setMinimumWidth(btn_width)
        self.install_btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.install_btn.clicked.connect(self.start_install)
        input_layout.addWidget(self.install_btn)
        
        layout.addLayout(input_layout)

        # 安装过程提示：显示循环进度条，避免用户误以为没有响应
        self.install_status_label = QLabel("就绪")
        self.install_status_label.setStyleSheet("color: #A0A0A0;")
        layout.addWidget(self.install_status_label)

        self.install_progress = QProgressBar()
        self.install_progress.setRange(0, 100)
        self.install_progress.setValue(0)
        self.install_progress.setTextVisible(False)
        self.install_progress.hide()
        layout.addWidget(self.install_progress)
        
        # 输出区域
        self.output_text = QTextEdit()
        self.output_text.setReadOnly(True)
        # 设置单行字体等宽
        font = self.output_text.font()
        font.setFamily("Consolas")
        self.output_text.setFont(font)
        layout.addWidget(self.output_text)
        
        # 关闭按钮 (默认隐藏，如果在设置内的话会由外部隐藏，但保留属性)
        self.close_btn = QPushButton("关闭")
        self.close_btn.clicked.connect(self.close)
        self.close_btn.hide()
        
    def start_install(self):
        if GUIPackageManager._is_installing:
            QMessageBox.warning(self, "提示", "后台已有安装任务正在进行中，请稍后再试！")
            return
            
        package_name = self.package_input.text().strip()
        if not package_name:
            QMessageBox.warning(self, "提示", "请输入要安装的包名！")
            return
            
        GUIPackageManager._is_installing = True
        self.install_btn.setEnabled(False)
        self.install_btn.setText("安装中...")
        self.package_input.setEnabled(False)
        self.output_text.clear()
        self.install_status_label.setText(f"正在安装/更新 `{package_name}`，请稍候...")
        self.install_progress.setRange(0, 0)  # 0,0 为循环进度条
        self.install_progress.show()
        
        self.thread = PackageInstallThread(package_name, self.user_packages_dir)
        self.thread.output_signal.connect(self.append_output)
        self.thread.finished_signal.connect(self.on_install_finished)
        self.thread.start()
        
    def append_output(self, text):
        try:
            self.output_text.insertPlainText(text)
            self.output_text.verticalScrollBar().setValue(self.output_text.verticalScrollBar().maximum())
        except RuntimeError:
            pass
        
    def on_install_finished(self, success, message):
        GUIPackageManager._is_installing = False
        try:
            self.install_btn.setEnabled(True)
            self.install_btn.setText("安装/更新")
            self.package_input.setEnabled(True)
            self.install_progress.hide()
            self.install_progress.setRange(0, 100)
            self.install_progress.setValue(100 if success else 0)
            self.install_status_label.setText("安装完成" if success else "安装失败")
            if success:
                QMessageBox.information(self, "安装成功", message)
            else:
                QMessageBox.warning(self, "安装失败", message)
        except RuntimeError:
            pass
            
if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = GUIPackageManager()
    window.show()
    sys.exit(app.exec_())
