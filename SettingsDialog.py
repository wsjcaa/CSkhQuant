import base64
import os
import sys
import logging
import webbrowser
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QGroupBox, QPushButton, QLineEdit, QFileDialog,
    QMessageBox, QProgressDialog, QCheckBox, QComboBox,
    QTabWidget, QWidget, QDoubleSpinBox, QSpacerItem, QSizePolicy,
    QFormLayout, QScrollArea,
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QSettings
from PyQt5.QtGui import QFont, QIcon, QDoubleValidator

from khQTTools import get_and_save_stock_list
from khUiScale import get_ui_font_scale

# 导入正确的版本信息获取函数
try:
    from version import get_version_info
except ImportError:
    # 如果无法导入，定义一个备用函数
    def get_version_info():
        """获取版本信息（备用）"""
        return {
            "version": "1.0.0",
            "build_date": "2023-01-01",
            "channel": "stable",
            "app_name": "看海量化交易平台"
        }

class SettingsDialog(QDialog):
    """设置对话框类"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.settings = QSettings('KHQuant', 'StockAnalyzer')
        self.font_scale = get_ui_font_scale(self.settings)
        self.small_font_size = max(11, int(12 * self.font_scale))
        self._initial_ui_font_scale = self.settings.value('ui_font_scale', 0.0, type=float)
        self.confirmed_exit = False
        
        # 设置窗口标志
        self.setWindowFlags(Qt.Dialog | Qt.WindowStaysOnTopHint)
        self.setWindowModality(Qt.ApplicationModal)
        
        self.initUI()
    
    def initUI(self):
        """设置对话框UI初始化"""
        # 设置窗口标题栏颜色（仅适用于Windows）
        if sys.platform == 'win32':
            try:
                from ctypes import windll, c_int, byref, sizeof
                from ctypes.wintypes import DWORD

                # 定义必要的Windows API常量
                DWMWA_USE_IMMERSIVE_DARK_MODE = 20
                DWMWA_CAPTION_COLOR = 35  # 标题栏颜色
                
                # 启用深色模式
                windll.dwmapi.DwmSetWindowAttribute(
                    int(self.winId()),
                    DWMWA_USE_IMMERSIVE_DARK_MODE,
                    byref(c_int(2)),  # 2 means true
                    sizeof(c_int)
                )
                
                # 设置标题栏颜色
                caption_color = DWORD(0x333333)  # 使用与主界面相同的颜色
                windll.dwmapi.DwmSetWindowAttribute(
                    int(self.winId()),
                    DWMWA_CAPTION_COLOR,
                    byref(caption_color),
                    sizeof(caption_color)
                )

            except Exception as e:
                logging.warning(f"设置标题栏深色模式失败: {str(e)}")
        
        self.setWindowTitle('软件设置')
        self.setMinimumWidth(500)
        self.resize(760, 700)
        self.setWindowFlags(Qt.Dialog | Qt.WindowCloseButtonHint)
        
        # 主布局
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        # 创建标签页控件
        self.tab_widget = QTabWidget()
        self.tab_widget.setStyleSheet("""
            QTabWidget::pane {
                border: 1px solid #505050;
                background-color: #333333;
                border-radius: 3px;
            }
            QTabBar::tab {
                background-color: #404040;
                color: #E0E0E0;
                padding: 8px 20px;
                border: 1px solid #505050;
                border-bottom: none;
                border-top-left-radius: 3px;
                border-top-right-radius: 3px;
                margin-right: 2px;
            }
            QTabBar::tab:selected {
                background-color: #333333;
                color: #FFFFFF;
                border-bottom: 1px solid #333333;
            }
            QTabBar::tab:hover {
                background-color: #505050;
            }
        """)

        # 创建第一个标签页（基本设置，可滚动）
        basic_tab = QScrollArea()
        basic_tab.setWidgetResizable(True)
        basic_tab.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        basic_tab_content = QWidget()
        basic_tab_layout = QVBoxLayout(basic_tab_content)
        basic_tab_layout.setSpacing(15)
        basic_tab.setWidget(basic_tab_content)

        # 创建第二个标签页（数据设置，可滚动）
        data_tab = QScrollArea()
        data_tab.setWidgetResizable(True)
        data_tab.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        data_tab_content = QWidget()
        data_tab_layout = QVBoxLayout(data_tab_content)
        data_tab_layout.setSpacing(15)
        data_tab.setWidget(data_tab_content)

        # 创建第三个标签页（包管理设置，可滚动）
        pkg_tab = QScrollArea()
        pkg_tab.setWidgetResizable(True)
        pkg_tab.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        pkg_tab_content = QWidget()
        pkg_tab_layout = QVBoxLayout(pkg_tab_content)
        pkg_tab_layout.setSpacing(15)
        pkg_tab.setWidget(pkg_tab_content)

        # 尝试将包管理器界面嵌入这个标签页
        try:
            from GUIPackageManager import GUIPackageManager
            
            # 使用一个更轻量的无边框版本，或者直接将其中间布局移植过来
            # 这里为避免修改GUIPackageManager太多逻辑，直接创建一个新的实例并将其核心布局添加进来
            self.pkg_manager = GUIPackageManager(self)
            
            # 隐藏包管理器自带的"关闭"按钮，因为现在它在设置对话框内
            self.pkg_manager.close_btn.hide()
            
            # 将GUIPackageManager实例作为子窗口添加到布局中
            # 这样所有的信号槽连接都不会断开
            pkg_tab_layout.addWidget(self.pkg_manager)
            
        except ImportError:
            error_label = QLabel("无法加载包管理器模块。")
            pkg_tab_layout.addWidget(error_label)
        except Exception as e:
            error_label = QLabel(f"加载包管理器失败: {str(e)}")
            pkg_tab_layout.addWidget(error_label)

        # 添加标签页到TabWidget
        self.tab_widget.addTab(basic_tab, "基本设置")
        self.tab_widget.addTab(data_tab, "数据设置")
        self.tab_widget.addTab(pkg_tab, "包管理")

        # 将TabWidget添加到主布局
        layout.addWidget(self.tab_widget)

        # ============ 第一个标签页：基本设置 ============

        # 添加基本参数设置组
        basic_params_group = QGroupBox("基本参数设置")
        basic_params_group.setStyleSheet("""
            QGroupBox {
                border: 1px solid #505050;
                border-radius: 5px;
                margin-top: 12px;
                padding-top: 15px;
                color: #E0E0E0;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 7px;
                padding: 0 3px;
            }
        """)
        basic_params_layout = QVBoxLayout()
        
        # 添加无风险收益率设置
        risk_free_rate_layout = QHBoxLayout()
        risk_free_rate_label = QLabel("无风险收益率:")
        risk_free_rate_label.setStyleSheet("color: #E0E0E0;")
        self.risk_free_rate_edit = QLineEdit()
        self.risk_free_rate_edit.setStyleSheet("""
            QLineEdit {
                border: 1px solid #505050;
                border-radius: 2px;
                padding: 5px;
                background-color: #404040;
                color: #E0E0E0;
            }
            QLineEdit:focus {
                border: 1px solid #606060;
            }
        """)
        # 从设置中读取无风险收益率，如果不存在则使用默认值0.03
        risk_free_rate_value = self.settings.value('risk_free_rate', '0.03')
        self.risk_free_rate_edit.setText(str(risk_free_rate_value))
        
        # 设置验证器，只允许输入0-1之间的浮点数
        validator = QDoubleValidator(0.0, 1.0, 6)  # 增加精度到小数点后6位
        self.risk_free_rate_edit.setValidator(validator)
        
        risk_free_rate_layout.addWidget(risk_free_rate_label)
        risk_free_rate_layout.addWidget(self.risk_free_rate_edit)
        
        # 添加说明标签
        risk_free_rate_desc = QLabel("用于计算夏普比率、索提诺比率等指标（如0.03表示3%，支持小数点后6位精度）")
        risk_free_rate_desc.setStyleSheet(f"color: #A0A0A0; font-size: {self.small_font_size}px;")
        
        # 添加延迟显示日志设置
        delay_log_layout = QHBoxLayout()
        delay_log_label = QLabel("延迟显示日志:")
        delay_log_label.setStyleSheet("color: #E0E0E0;")
        
        self.delay_log_checkbox = QCheckBox()
        self.delay_log_checkbox.setStyleSheet("""
            QCheckBox {
                color: #E0E0E0;
                spacing: 5px;
                background-color: transparent;
            }
            QCheckBox::indicator {
                width: 16px;
                height: 16px;
                border: 2px solid #505050;
                border-radius: 3px;
                background-color: #404040;
            }
            QCheckBox::indicator:checked {
                background-color: #0078D7;
                border: 2px solid #0078D7;
            }
            QCheckBox::indicator:hover {
                border: 2px solid #606060;
            }
        """)
        # 从设置中读取延迟显示状态，如果不存在则使用默认值False
        delay_log_enabled = self.settings.value('delay_log_display', False, type=bool)
        self.delay_log_checkbox.setChecked(delay_log_enabled)
        
        delay_log_layout.addWidget(delay_log_label)
        delay_log_layout.addWidget(self.delay_log_checkbox)
        delay_log_layout.addStretch()
        
        # 添加说明标签
        delay_log_desc = QLabel("启用后，策略运行期间的日志将在策略完成后统一显示，提升性能并避免干扰")
        delay_log_desc.setStyleSheet(f"color: #A0A0A0; font-size: {self.small_font_size}px;")

        # 添加最大日志显示行数设置
        max_log_lines_layout = QHBoxLayout()
        max_log_lines_label = QLabel("最大日志显示行数:")
        max_log_lines_label.setStyleSheet("color: #E0E0E0;")
        self.max_log_lines_edit = QLineEdit()
        self.max_log_lines_edit.setStyleSheet("""
            QLineEdit {
                border: 1px solid #505050;
                border-radius: 2px;
                padding: 5px;
                background-color: #404040;
                color: #E0E0E0;
            }
            QLineEdit:focus {
                border: 1px solid #606060;
            }
        """)
        self.max_log_lines_edit.setFixedWidth(100)
        # 从设置中读取最大日志行数，默认1000
        max_log_lines = self.settings.value('max_log_lines', 1000, type=int)
        self.max_log_lines_edit.setText(str(max_log_lines))

        # 设置验证器，只允许输入正整数
        from PyQt5.QtGui import QIntValidator
        self.max_log_lines_edit.setValidator(QIntValidator(100, 100000))

        max_log_lines_layout.addWidget(max_log_lines_label)
        max_log_lines_layout.addWidget(self.max_log_lines_edit)
        max_log_lines_layout.addStretch()

        # 添加说明标签
        max_log_lines_desc = QLabel("限制系统日志显示的最大行数，减少UI负担（范围: 100-100000）")
        max_log_lines_desc.setStyleSheet(f"color: #A0A0A0; font-size: {self.small_font_size}px;")

        # 添加界面字号倍率设置
        font_scale_layout = QHBoxLayout()
        font_scale_label = QLabel("界面字号倍率:")
        font_scale_label.setStyleSheet("color: #E0E0E0;")
        self.font_scale_spin = QDoubleSpinBox()
        self.font_scale_spin.setRange(0.0, 2.0)
        self.font_scale_spin.setSingleStep(0.1)
        self.font_scale_spin.setDecimals(2)
        self.font_scale_spin.setSpecialValueText("自动")
        self.font_scale_spin.setFixedWidth(120)
        self.font_scale_spin.setStyleSheet("""
            QDoubleSpinBox {
                border: 1px solid #505050;
                border-radius: 2px;
                padding: 5px;
                background-color: #404040;
                color: #E0E0E0;
            }
            QDoubleSpinBox:focus {
                border: 1px solid #606060;
            }
        """)
        font_scale_value = self.settings.value('ui_font_scale', 0.0, type=float)
        self.font_scale_spin.setValue(font_scale_value if font_scale_value is not None else 0.0)
        self.font_scale_spin.setToolTip("0表示自动（按分辨率），1.0=100%")
        self.font_scale_spin.valueChanged.connect(self._persist_ui_font_scale)

        font_scale_layout.addWidget(font_scale_label)
        font_scale_layout.addWidget(self.font_scale_spin)
        font_scale_layout.addStretch()

        font_scale_desc = QLabel("0为自动，1.0=100%，建议范围 0.8~1.6")
        font_scale_desc.setStyleSheet(f"color: #A0A0A0; font-size: {self.small_font_size}px;")

        # 添加停止后直接退出设置
        stop_exit_layout = QHBoxLayout()
        stop_exit_label = QLabel("停止后直接退出:")
        stop_exit_label.setStyleSheet("color: #E0E0E0;")

        self.stop_exit_checkbox = QCheckBox()
        self.stop_exit_checkbox.setStyleSheet("""
            QCheckBox {
                color: #E0E0E0;
                spacing: 5px;
                background-color: transparent;
            }
            QCheckBox::indicator {
                width: 16px;
                height: 16px;
                border: 2px solid #505050;
                border-radius: 3px;
                background-color: #404040;
            }
            QCheckBox::indicator:checked {
                background-color: #0078D7;
                border: 2px solid #0078D7;
            }
            QCheckBox::indicator:hover {
                border: 2px solid #606060;
            }
        """)
        # 从设置中读取停止后直接退出状态，默认True
        stop_exit_enabled = self.settings.value('stop_exit_immediately', True, type=bool)
        self.stop_exit_checkbox.setChecked(stop_exit_enabled)

        stop_exit_layout.addWidget(stop_exit_label)
        stop_exit_layout.addWidget(self.stop_exit_checkbox)
        stop_exit_layout.addStretch()

        # 添加说明标签
        stop_exit_desc = QLabel("启用后点击停止按钮将直接停止，不显示运行报告，不保存回测记录")
        stop_exit_desc.setStyleSheet(f"color: #A0A0A0; font-size: {self.small_font_size}px;")

        # 添加数据完整性检查设置
        integrity_check_layout = QHBoxLayout()
        integrity_check_label = QLabel("回测前检查数据完整性:")
        integrity_check_label.setStyleSheet("color: #E0E0E0;")

        self.integrity_check_checkbox = QCheckBox()
        self.integrity_check_checkbox.setStyleSheet("""
            QCheckBox {
                color: #E0E0E0;
                spacing: 5px;
                background-color: transparent;
            }
            QCheckBox::indicator {
                width: 16px;
                height: 16px;
                border: 2px solid #505050;
                border-radius: 3px;
                background-color: #404040;
            }
            QCheckBox::indicator:checked {
                background-color: #0078D7;
                border: 2px solid #0078D7;
            }
            QCheckBox::indicator:hover {
                border: 2px solid #606060;
            }
        """)
        # 从设置中读取数据完整性检查状态，默认True
        integrity_check_enabled = self.settings.value('check_data_integrity', True, type=bool)
        self.integrity_check_checkbox.setChecked(integrity_check_enabled)

        integrity_check_layout.addWidget(integrity_check_label)
        integrity_check_layout.addWidget(self.integrity_check_checkbox)
        integrity_check_layout.addStretch()

        # 添加说明标签
        integrity_check_desc = QLabel("启用后，回测前会检查股票数据是否完整，如有缺失会弹窗提示")
        integrity_check_desc.setStyleSheet(f"color: #A0A0A0; font-size: {self.small_font_size}px;")

        # ===== 成交量限制设置 =====
        volume_limit_layout = QHBoxLayout()
        volume_limit_label = QLabel("启用成交量限制:")
        volume_limit_label.setStyleSheet("color: #E0E0E0;")

        self.volume_limit_checkbox = QCheckBox()
        self.volume_limit_checkbox.setStyleSheet("""
            QCheckBox {
                color: #E0E0E0;
                spacing: 5px;
                background-color: transparent;
            }
            QCheckBox::indicator {
                width: 16px;
                height: 16px;
                border: 2px solid #505050;
                border-radius: 3px;
                background-color: #404040;
            }
            QCheckBox::indicator:checked {
                background-color: #0078D7;
                border: 2px solid #0078D7;
            }
            QCheckBox::indicator:hover {
                border: 2px solid #606060;
            }
        """)
        # 从设置中读取，默认False
        volume_limit_enabled = self.settings.value('volume_limit_enabled', False, type=bool)
        self.volume_limit_checkbox.setChecked(volume_limit_enabled)
        self.volume_limit_checkbox.stateChanged.connect(self.on_volume_limit_toggled)

        volume_limit_layout.addWidget(volume_limit_label)
        volume_limit_layout.addWidget(self.volume_limit_checkbox)
        volume_limit_layout.addStretch()

        # 说明标签
        volume_limit_desc = QLabel("限制单笔订单不超过当前Bar成交量的一定比例，适用于大资金策略模拟市场冲击")
        volume_limit_desc.setStyleSheet(f"color: #A0A0A0; font-size: {self.small_font_size}px;")

        # 参与率设置（缩进，只有启用时才可编辑）
        participation_rate_layout = QHBoxLayout()
        participation_rate_layout.addSpacing(20)  # 缩进
        self.participation_rate_label = QLabel("市场参与率:")
        self.participation_rate_label.setStyleSheet("color: #E0E0E0;")
        self.participation_rate_edit = QLineEdit()
        self.participation_rate_edit.setStyleSheet("""
            QLineEdit {
                border: 1px solid #505050;
                border-radius: 2px;
                padding: 5px;
                background-color: #404040;
                color: #E0E0E0;
            }
            QLineEdit:focus {
                border: 1px solid #606060;
            }
        """)
        self.participation_rate_edit.setFixedWidth(100)
        # 从设置中读取，默认0.1
        participation_rate = self.settings.value('participation_rate', 0.1, type=float)
        self.participation_rate_edit.setText(str(participation_rate * 100))  # 转换为百分比显示
        self.participation_rate_edit.setValidator(QDoubleValidator(0.1, 100.0, 2))

        participation_rate_layout.addWidget(self.participation_rate_label)
        participation_rate_layout.addWidget(self.participation_rate_edit)
        self.participation_rate_percent_label = QLabel("%")
        self.participation_rate_percent_label.setStyleSheet("color: #E0E0E0;")
        participation_rate_layout.addWidget(self.participation_rate_percent_label)
        participation_rate_layout.addStretch()

        # 允许部分成交设置（缩进）
        allow_partial_layout = QHBoxLayout()
        allow_partial_layout.addSpacing(20)
        self.allow_partial_label = QLabel("允许部分成交:")
        self.allow_partial_label.setStyleSheet("color: #E0E0E0;")

        self.allow_partial_checkbox = QCheckBox()
        self.allow_partial_checkbox.setStyleSheet("""
            QCheckBox {
                color: #E0E0E0;
                spacing: 5px;
                background-color: transparent;
            }
            QCheckBox::indicator {
                width: 16px;
                height: 16px;
                border: 2px solid #505050;
                border-radius: 3px;
                background-color: #404040;
            }
            QCheckBox::indicator:checked {
                background-color: #0078D7;
                border: 2px solid #0078D7;
            }
            QCheckBox::indicator:hover {
                border: 2px solid #606060;
            }
        """)
        allow_partial_enabled = self.settings.value('allow_partial_fill', True, type=bool)
        self.allow_partial_checkbox.setChecked(allow_partial_enabled)

        allow_partial_layout.addWidget(self.allow_partial_label)
        allow_partial_layout.addWidget(self.allow_partial_checkbox)
        allow_partial_layout.addStretch()

        # ===== 动态数据加载设置 (已禁用) =====
        # 注释说明：动态加载功能已设为内部功能，不再提供UI配置选项
        # 如需启用，请在配置文件中手动添加 "dynamic_load" 部分
        # # 动态数据加载开关
        # dynamic_load_layout = QHBoxLayout()
        # dynamic_load_label = QLabel("动态数据加载:")
        # dynamic_load_label.setStyleSheet("color: #E0E0E0;")
        #
        # self.dynamic_load_checkbox = QCheckBox()
        # self.dynamic_load_checkbox.setStyleSheet("""
        #     QCheckBox {
        #         color: #E0E0E0;
        #         spacing: 5px;
        #         background-color: transparent;
        #     }
        #     QCheckBox::indicator {
        #         width: 16px;
        #         height: 16px;
        #         border: 2px solid #3D3D3D;
        #         border-radius: 3px;
        #         background-color: #2D2D2D;
        #     }
        #     QCheckBox::indicator:checked {
        #         background-color: #0078D7;
        #         border: 2px solid #0078D7;
        #     }
        #     QCheckBox::indicator:hover {
        #         border: 2px solid #5D5D5D;
        #     }
        # """)
        # # 从设置中读取动态加载状态，默认False
        # dynamic_load_enabled = self.settings.value('dynamic_load_enabled', False, type=bool)
        # self.dynamic_load_checkbox.setChecked(dynamic_load_enabled)
        # # 连接信号，控制分段大小输入框的启用状态
        # self.dynamic_load_checkbox.stateChanged.connect(self._on_dynamic_load_changed)
        #
        # dynamic_load_layout.addWidget(dynamic_load_label)
        # dynamic_load_layout.addWidget(self.dynamic_load_checkbox)
        # dynamic_load_layout.addStretch()
        #
        # # 动态加载说明
        # dynamic_load_desc = QLabel("启用后，回测时按时段分批加载数据，降低内存占用（适用于大数据量回测）")
        # dynamic_load_desc.setStyleSheet("color: #A0A0A0; font-size: 12px;")
        #
        # # 分段大小设置
        # chunk_size_layout = QHBoxLayout()
        # chunk_size_label = QLabel("  分段大小(天):")
        # chunk_size_label.setStyleSheet("color: #E0E0E0;")
        #
        # self.chunk_size_edit = QLineEdit()
        # self.chunk_size_edit.setStyleSheet("""
        #     QLineEdit {
        #         border: 1px solid #3D3D3D;
        #         border-radius: 2px;
        #         padding: 5px;
        #         background-color: #2D2D2D;
        #         color: #E0E0E0;
        #     }
        #     QLineEdit:focus {
        #         border: 1px solid #5D5D5D;
        #     }
        #     QLineEdit:disabled {
        #         background-color: #1A1A1A;
        #         color: #666666;
        #     }
        # """)
        # self.chunk_size_edit.setFixedWidth(80)
        # # 从设置中读取分段大小，默认5天
        # chunk_size = self.settings.value('dynamic_load_chunk_size', 5, type=int)
        # self.chunk_size_edit.setText(str(chunk_size))
        # # 设置验证器，只允许输入1-365的整数
        # from PyQt5.QtGui import QIntValidator
        # self.chunk_size_edit.setValidator(QIntValidator(1, 365))
        # # 根据动态加载开关状态设置启用/禁用
        # self.chunk_size_edit.setEnabled(dynamic_load_enabled)
        #
        # chunk_size_layout.addWidget(chunk_size_label)
        # chunk_size_layout.addWidget(self.chunk_size_edit)
        # chunk_size_layout.addStretch()
        #
        # chunk_size_desc = QLabel("  每次加载的交易日数量（建议: tick数据1天，分钟数据5天，日线数据60天）")
        # chunk_size_desc.setStyleSheet("color: #A0A0A0; font-size: 12px;")
        # ===== 动态数据加载设置结束 =====

        # 添加账户设置
        account_label = QLabel("账户设置:")
        account_label.setStyleSheet("color: #E0E0E0; font-weight: bold; margin-top: 10px;")
        
        # 账户名称设置
        account_id_layout = QHBoxLayout()
        account_id_label = QLabel("账户名称:")
        account_id_label.setStyleSheet("color: #E0E0E0;")
        self.account_id_input = QLineEdit()
        self.account_id_input.setStyleSheet("""
            QLineEdit {
                border: 1px solid #505050;
                border-radius: 2px;
                padding: 5px;
                background-color: #404040;
                color: #E0E0E0;
            }
            QLineEdit:focus {
                border: 1px solid #606060;
            }
        """)
        self.account_id_input.setText(self.settings.value('account_id', '8888888888'))
        self.account_id_input.setPlaceholderText("请输入账户名称")
        
        account_id_layout.addWidget(account_id_label)
        account_id_layout.addWidget(self.account_id_input)
        
        # 账户类型设置
        account_type_layout = QHBoxLayout()
        account_type_label = QLabel("账户类型:")
        account_type_label.setStyleSheet("color: #E0E0E0;")
        self.account_type_selector = QComboBox()
        self.account_type_selector.addItems(["STOCK", "CREDIT", "FUTURES"])
        self.account_type_selector.setStyleSheet("""
            QComboBox {
                border: 1px solid #505050;
                border-radius: 2px;
                padding: 5px;
                background-color: #404040;
                color: #E0E0E0;
            }
            QComboBox:focus {
                border: 1px solid #606060;
            }
            QComboBox::drop-down {
                border: none;
            }
            QComboBox::down-arrow {
                width: 12px;
                height: 12px;
            }
        """)
        self.account_type_selector.setCurrentText(self.settings.value('account_type', 'STOCK'))
        
        account_type_layout.addWidget(account_type_label)
        account_type_layout.addWidget(self.account_type_selector)
        
        basic_params_layout.addLayout(risk_free_rate_layout)
        basic_params_layout.addWidget(risk_free_rate_desc)
        basic_params_layout.addLayout(delay_log_layout)
        basic_params_layout.addWidget(delay_log_desc)
        basic_params_layout.addLayout(max_log_lines_layout)
        basic_params_layout.addWidget(max_log_lines_desc)
        basic_params_layout.addLayout(font_scale_layout)
        basic_params_layout.addWidget(font_scale_desc)
        basic_params_layout.addLayout(stop_exit_layout)
        basic_params_layout.addWidget(stop_exit_desc)
        basic_params_layout.addLayout(integrity_check_layout)
        basic_params_layout.addWidget(integrity_check_desc)
        # 成交量限制设置
        basic_params_layout.addLayout(volume_limit_layout)
        basic_params_layout.addWidget(volume_limit_desc)
        basic_params_layout.addLayout(participation_rate_layout)
        basic_params_layout.addLayout(allow_partial_layout)
        # 动态数据加载设置已禁用，不再添加到界面
        # basic_params_layout.addLayout(dynamic_load_layout)
        # basic_params_layout.addWidget(dynamic_load_desc)
        # basic_params_layout.addLayout(chunk_size_layout)
        # basic_params_layout.addWidget(chunk_size_desc)
        # 账户设置
        basic_params_layout.addWidget(account_label)
        basic_params_layout.addLayout(account_id_layout)
        basic_params_layout.addLayout(account_type_layout)
        
        basic_params_group.setLayout(basic_params_layout)
        basic_tab_layout.addWidget(basic_params_group)

        # 股票列表管理组
        stock_list_group = QGroupBox("股票列表管理")
        stock_list_group.setStyleSheet("""
            QGroupBox {
                border: 1px solid #505050;
                border-radius: 5px;
                margin-top: 12px;
                padding-top: 15px;
                color: #E0E0E0;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 7px;
                padding: 0 3px;
            }
        """)
        stock_list_layout = QVBoxLayout()
        
        # 添加更新按钮
        update_stock_list_btn = QPushButton("更新成分股列表（运行时需耐心等待，无需频繁更新")
        update_stock_list_btn.setObjectName("update_stock_list_btn")
        update_stock_list_btn.clicked.connect(self.update_stock_list)
        stock_list_layout.addWidget(update_stock_list_btn)
        
        stock_list_group.setLayout(stock_list_layout)
        basic_tab_layout.addWidget(stock_list_group)

        # 版本信息组
        version_group = QGroupBox("版本信息")
        version_group.setStyleSheet("""
            QGroupBox {
                border: 1px solid #505050;
                border-radius: 5px;
                margin-top: 12px;
                padding-top: 15px;
                color: #E0E0E0;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 7px;
                padding: 0 3px;
            }
        """)
        version_layout = QVBoxLayout()
        # 获取版本信息
        version_info = get_version_info()
        version_label = QLabel(f"当前版本：v{version_info['version']}")
        version_label.setStyleSheet("color: #E0E0E0;")
        version_layout.addWidget(version_label)
        # 添加构建日期信息
        if 'build_date' in version_info:
            build_date_label = QLabel(f"构建日期：{version_info['build_date']}")
            build_date_label.setStyleSheet("color: #E0E0E0;")
            version_layout.addWidget(build_date_label)
        # 添加更新通道信息
        if 'channel' in version_info:
            channel_label = QLabel(f"更新通道：{version_info['channel']}")
            channel_label.setStyleSheet("color: #E0E0E0;")
            version_layout.addWidget(channel_label)

        version_group.setLayout(version_layout)
        basic_tab_layout.addWidget(version_group)

        # 在第一个标签页添加弹性空间
        basic_tab_layout.addStretch()

        # ============ 第二个标签页：数据设置 ============

        # 客户端路径设置组
        client_group = QGroupBox("数据设置")
        client_group.setStyleSheet("""
            QGroupBox {
                border: 1px solid #505050;
                border-radius: 5px;
                margin-top: 12px;
                padding-top: 15px;
                color: #E0E0E0;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 7px;
                padding: 0 3px;
            }
        """)
        path_layout = QVBoxLayout()
        
        # 添加客户端路径设置
        client_label = QLabel("miniQMT客户端路径:")
        client_label.setStyleSheet("color: #E0E0E0;")
        path_layout.addWidget(client_label)
        
        input_layout = QHBoxLayout()
        self.client_path_edit = QLineEdit()
        self.client_path_edit.setStyleSheet("""
            QLineEdit {
                border: 1px solid #505050;
                border-radius: 2px;
                padding: 5px;
                background-color: #404040;
                color: #E0E0E0;
            }
            QLineEdit:focus {
                border: 1px solid #606060;
            }
        """)
        self.client_path_edit.setText(self.settings.value('client_path', ''))
        
        browse_button = QPushButton("浏览...")
        browse_button.setFixedWidth(80)
        browse_button.setStyleSheet("""
            QPushButton {
                background-color: #505050;
                color: #E0E0E0;
                border: none;
                padding: 5px 15px;
                border-radius: 2px;
            }
            QPushButton:hover {
                background-color: #606060;
            }
        """)
        browse_button.clicked.connect(self.browse_client)
        
        input_layout.addWidget(self.client_path_edit)
        input_layout.addWidget(browse_button)
        path_layout.addLayout(input_layout)
        
        # 添加QMT路径设置
        qmt_path_label = QLabel("miniQMT数据路径:")
        qmt_path_label.setStyleSheet("color: #E0E0E0; margin-top: 10px;")
        path_layout.addWidget(qmt_path_label)
        
        qmt_input_layout = QHBoxLayout()
        self.qmt_path_edit = QLineEdit()
        self.qmt_path_edit.setStyleSheet("""
            QLineEdit {
                border: 1px solid #505050;
                border-radius: 2px;
                padding: 5px;
                background-color: #404040;
                color: #E0E0E0;
            }
            QLineEdit:focus {
                border: 1px solid #606060;
            }
        """)
        self.qmt_path_edit.setText(self.settings.value('qmt_path', 'D:\\国金证券QMT交易端\\userdata_mini'))
        self.qmt_path_edit.setPlaceholderText("请选择QMT数据路径")
        
        qmt_browse_button = QPushButton("浏览...")
        qmt_browse_button.setFixedWidth(80)
        qmt_browse_button.setStyleSheet("""
            QPushButton {
                background-color: #505050;
                color: #E0E0E0;
                border: none;
                padding: 5px 15px;
                border-radius: 2px;
            }
            QPushButton:hover {
                background-color: #606060;
            }
        """)
        qmt_browse_button.clicked.connect(self.browse_qmt_path)
        
        qmt_input_layout.addWidget(self.qmt_path_edit)
        qmt_input_layout.addWidget(qmt_browse_button)
        path_layout.addLayout(qmt_input_layout)

        # 添加DuckDB数据路径设置
        duckdb_path_label = QLabel("DuckDB数据路径:")
        duckdb_path_label.setStyleSheet("color: #E0E0E0; margin-top: 10px;")
        path_layout.addWidget(duckdb_path_label)

        duckdb_input_layout = QHBoxLayout()
        self.duckdb_path_edit = QLineEdit()
        self.duckdb_path_edit.setStyleSheet("""
            QLineEdit {
                border: 1px solid #505050;
                border-radius: 2px;
                padding: 5px;
                background-color: #404040;
                color: #E0E0E0;
            }
            QLineEdit:focus {
                border: 1px solid #606060;
            }
        """)
        # 从设置中读取DuckDB数据路径，默认为空
        self.duckdb_path_edit.setText(self.settings.value('duckdb_data_path', ''))
        self.duckdb_path_edit.setPlaceholderText("请选择DuckDB数据存储路径")

        duckdb_browse_button = QPushButton("浏览...")
        duckdb_browse_button.setFixedWidth(80)
        duckdb_browse_button.setStyleSheet("""
            QPushButton {
                background-color: #505050;
                color: #E0E0E0;
                border: none;
                padding: 5px 15px;
                border-radius: 2px;
            }
            QPushButton:hover {
                background-color: #606060;
            }
        """)
        duckdb_browse_button.clicked.connect(self.browse_duckdb_path)

        duckdb_input_layout.addWidget(self.duckdb_path_edit)
        duckdb_input_layout.addWidget(duckdb_browse_button)
        path_layout.addLayout(duckdb_input_layout)

        # 添加DuckDB路径说明
        duckdb_desc = QLabel("用于存储DuckDB本地数据库文件的目录（例如: I:\\qmt5\\code\\stock_data）")
        duckdb_desc.setStyleSheet(f"color: #A0A0A0; font-size: {self.small_font_size}px;")
        path_layout.addWidget(duckdb_desc)

        # 添加回测数据源选择
        data_source_label = QLabel("回测数据源:")
        data_source_label.setStyleSheet("color: #E0E0E0; margin-top: 15px; font-weight: bold;")
        path_layout.addWidget(data_source_label)

        data_source_layout = QHBoxLayout()
        self.data_source_combo = QComboBox()
        self.data_source_combo.addItems(["miniQMT", "DuckDB本地数据库", "DolphinDB"])
        self.data_source_combo.setStyleSheet("""
            QComboBox {
                border: 1px solid #505050;
                border-radius: 2px;
                padding: 5px;
                background-color: #404040;
                color: #E0E0E0;
                min-width: 200px;
            }
            QComboBox:focus {
                border: 1px solid #606060;
            }
            QComboBox::drop-down {
                border: none;
                width: 20px;
            }
            QComboBox::down-arrow {
                image: none;
                border-left: 5px solid transparent;
                border-right: 5px solid transparent;
                border-top: 5px solid #E0E0E0;
                margin-right: 5px;
            }
            QComboBox QAbstractItemView {
                background-color: #404040;
                color: #E0E0E0;
                selection-background-color: #505050;
            }
        """)
        # 从设置中读取数据源，默认为 DuckDB
        current_source = (self.settings.value('backtest_data_source', 'duckdb') or 'duckdb').lower()
        if current_source == 'duckdb':
            self.data_source_combo.setCurrentIndex(1)
        elif current_source == 'dolphindb':
            self.data_source_combo.setCurrentIndex(2)
        else:
            # xtdata / miniqmt 等均视为 miniQMT
            self.data_source_combo.setCurrentIndex(0)

        data_source_layout.addWidget(self.data_source_combo)
        data_source_layout.addStretch()
        path_layout.addLayout(data_source_layout)

        # 数据源说明
        source_desc = QLabel(
            "miniQMT: 使用QMT客户端数据（需要miniQMT运行）\n"
            "DuckDB: 使用本地DuckDB数据库（需要先导入数据）\n"
            "DolphinDB: 使用 DolphinDB 分布式表（需网络可达，表结构见数据管理说明）"
        )
        source_desc.setStyleSheet(f"color: #A0A0A0; font-size: {self.small_font_size}px;")
        path_layout.addWidget(source_desc)

        # DolphinDB 连接与表映射（与 DuckDB 路径区并列配置，选中 DolphinDB 时生效）
        ddb_group = QGroupBox("DolphinDB 连接")
        ddb_group.setStyleSheet("""
            QGroupBox { color: #E0E0E0; border: 1px solid #505050; border-radius: 4px; margin-top: 8px; padding-top: 8px; }
            QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 3px; }
        """)
        ddb_form = QFormLayout(ddb_group)
        ddb_form.setSpacing(8)
        le_style = """
            QLineEdit { border: 1px solid #505050; border-radius: 2px; padding: 5px;
                background-color: #404040; color: #E0E0E0; }
            QLineEdit:focus { border: 1px solid #606060; }
        """

        def _mk_le(skey, default, ph):
            w = QLineEdit()
            w.setStyleSheet(le_style)
            v = self.settings.value(skey, default)
            w.setText(str(v) if v is not None else str(default))
            w.setPlaceholderText(ph)
            return w

        self.dolphindb_host_edit = _mk_le("dolphindb_host", "127.0.0.1", "主机")
        self.dolphindb_port_edit = _mk_le("dolphindb_port", "8848", "端口")
        self.dolphindb_userid_edit = _mk_le("dolphindb_userid", "admin", "用户名")
        self.dolphindb_password_edit = _mk_le("dolphindb_password", "", "密码")
        self.dolphindb_password_edit.setEchoMode(QLineEdit.Password)
        self.dolphindb_database_edit = _mk_le("dolphindb_database", "dfs://khquant", "库路径，如 dfs://khquant")
        self.dolphindb_symbol_column_edit = _mk_le("dolphindb_symbol_column", "code", "股票代码列名")
        self.dolphindb_time_column_edit = _mk_le("dolphindb_time_column", "bar_time", "时间列名")
        self.dolphindb_table_1d_edit = _mk_le("dolphindb_table_1d", "kline_1d", "日线表名")
        self.dolphindb_table_1m_edit = _mk_le("dolphindb_table_1m", "kline_1m", "1分钟表名")
        self.dolphindb_table_5m_edit = _mk_le("dolphindb_table_5m", "kline_5m", "5分钟表名")
        self.dolphindb_table_tick_edit = _mk_le("dolphindb_table_tick", "kline_tick", "Tick表名")

        ddb_form.addRow("主机:", self.dolphindb_host_edit)
        ddb_form.addRow("端口:", self.dolphindb_port_edit)
        ddb_form.addRow("用户:", self.dolphindb_userid_edit)
        ddb_form.addRow("密码:", self.dolphindb_password_edit)
        ddb_form.addRow("库路径:", self.dolphindb_database_edit)
        ddb_form.addRow("代码列:", self.dolphindb_symbol_column_edit)
        ddb_form.addRow("时间列:", self.dolphindb_time_column_edit)
        ddb_form.addRow("表(1d):", self.dolphindb_table_1d_edit)
        ddb_form.addRow("表(1m):", self.dolphindb_table_1m_edit)
        ddb_form.addRow("表(5m):", self.dolphindb_table_5m_edit)
        ddb_form.addRow("表(tick):", self.dolphindb_table_tick_edit)
        path_layout.addWidget(ddb_group)

        client_group.setLayout(path_layout)
        data_tab_layout.addWidget(client_group)

        # ============ Tushare设置 ============

        groupbox_style = """
            QGroupBox {
                border: 1px solid #505050;
                border-radius: 5px;
                margin-top: 12px;
                padding-top: 15px;
                color: #E0E0E0;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 7px;
                padding: 0 3px;
            }
        """
        lineedit_style = """
            QLineEdit {
                border: 1px solid #505050;
                border-radius: 2px;
                padding: 5px;
                background-color: #404040;
                color: #E0E0E0;
            }
            QLineEdit:focus { border: 1px solid #606060; }
        """
        btn_style = """
            QPushButton {
                background-color: #0078d4;
                color: white;
                border: none;
                border-radius: 3px;
                padding: 6px 14px;
                font-size: 13px;
            }
            QPushButton:hover { background-color: #106ebe; }
            QPushButton:pressed { background-color: #005a9e; }
        """

        # --- Tushare Token ---
        tushare_group = QGroupBox("Tushare 接口配置")
        tushare_group.setStyleSheet(groupbox_style)
        tushare_layout = QVBoxLayout(tushare_group)
        tushare_layout.setSpacing(10)

        # API 地址行
        api_url_row = QHBoxLayout()
        api_url_label = QLabel("API地址:")
        api_url_label.setStyleSheet("color: #E0E0E0;")
        api_url_label.setFixedWidth(70)
        self.tushare_api_url_edit = QLineEdit()
        self.tushare_api_url_edit.setPlaceholderText("https://api.tushare.pro")
        self.tushare_api_url_edit.setStyleSheet(lineedit_style)
        self.tushare_api_url_edit.setText(
            str(self.settings.value('tushare_api_url', 'https://api.tushare.pro')).replace("：", ":")
        )
        api_url_row.addWidget(api_url_label)
        api_url_row.addWidget(self.tushare_api_url_edit)
        tushare_layout.addLayout(api_url_row)

        # Token 输入行
        token_row = QHBoxLayout()
        token_label = QLabel("Token:")
        token_label.setStyleSheet("color: #E0E0E0;")
        token_label.setFixedWidth(70)
        self.tushare_token_edit = QLineEdit()
        self.tushare_token_edit.setEchoMode(QLineEdit.Password)
        self.tushare_token_edit.setPlaceholderText("在 https://tushare.pro 注册后获取")
        self.tushare_token_edit.setStyleSheet(lineedit_style)
        # 读取已存储的 token（base64 解码）
        _token_b64 = self.settings.value('tushare_token', '')
        if _token_b64:
            try:
                self.tushare_token_edit.setText(base64.b64decode(_token_b64.encode()).decode())
            except Exception:
                self.tushare_token_edit.setText(_token_b64)

        # 显示/隐藏切换按钮
        self.tushare_token_toggle_btn = QPushButton("显示")
        self.tushare_token_toggle_btn.setCheckable(True)
        self.tushare_token_toggle_btn.setFixedWidth(50)
        self.tushare_token_toggle_btn.setStyleSheet(btn_style)
        self.tushare_token_toggle_btn.toggled.connect(self._toggle_token_visibility)

        # 测试连接按钮
        self.tushare_test_btn = QPushButton("测试连接")
        self.tushare_test_btn.setStyleSheet(btn_style)
        self.tushare_test_btn.clicked.connect(self._test_tushare_connection)

        token_row.addWidget(token_label)
        token_row.addWidget(self.tushare_token_edit)
        token_row.addWidget(self.tushare_token_toggle_btn)
        token_row.addWidget(self.tushare_test_btn)
        tushare_layout.addLayout(token_row)

        hint_label = QLabel(
            "Token 以加密方式保存，界面上以星号显示。"
            "  分钟线数据需在 tushare.pro 单独开通 stk_mins 权限；"
            "复权因子接口需约 2000 积分。"
        )
        hint_label.setStyleSheet("color: #888888; font-size: 12px;")
        hint_label.setWordWrap(True)
        tushare_layout.addWidget(hint_label)

        data_tab_layout.addWidget(tushare_group)

        # --- 代理设置 ---
        proxy_group = QGroupBox("网络代理（可选）")
        proxy_group.setStyleSheet(groupbox_style)
        proxy_layout = QVBoxLayout(proxy_group)
        proxy_layout.setSpacing(8)

        self.tushare_proxy_check = QCheckBox("使用代理访问 Tushare")
        self.tushare_proxy_check.setStyleSheet("color: #E0E0E0;")
        self.tushare_proxy_check.setChecked(
            self.settings.value('tushare_use_proxy', False, type=bool)
        )
        proxy_layout.addWidget(self.tushare_proxy_check)

        proxy_url_row = QHBoxLayout()
        proxy_url_label = QLabel("代理地址:")
        proxy_url_label.setStyleSheet("color: #E0E0E0;")
        proxy_url_label.setFixedWidth(70)
        self.tushare_proxy_url_edit = QLineEdit()
        self.tushare_proxy_url_edit.setPlaceholderText("如：http://127.0.0.1:7890")
        self.tushare_proxy_url_edit.setStyleSheet(lineedit_style)
        self.tushare_proxy_url_edit.setText(
            self.settings.value('tushare_proxy_url', '')
        )
        proxy_url_row.addWidget(proxy_url_label)
        proxy_url_row.addWidget(self.tushare_proxy_url_edit)
        proxy_layout.addLayout(proxy_url_row)

        proxy_note = QLabel(
            "代理为可选项，大多数情况无需配置。"
            "不勾选时程序自动绕过系统代理，直连 tushare 服务器。"
            "仅当网络环境无法直连 tushare 时，才需勾选并填写代理地址（如 http://127.0.0.1:7890）。"
        )
        proxy_note.setStyleSheet("color: #888888; font-size: 12px;")
        proxy_note.setWordWrap(True)
        proxy_layout.addWidget(proxy_note)

        data_tab_layout.addWidget(proxy_group)
        data_tab_layout.addStretch()

        # ============ 底部按钮布局(所有标签页共用) ============

        # 底部按钮布局
        button_layout = QHBoxLayout()
        
        # 添加反馈问题按钮（靠左）
        feedback_button = QPushButton("反馈问题")
        feedback_button.setStyleSheet("""
            QPushButton {
                background-color: #404040;
                color: #E0E0E0;
                border: none;
                padding: 5px 15px;
                border-radius: 2px;
            }
            QPushButton:hover {
                background-color: #505050;
            }
        """)
        feedback_button.clicked.connect(self.open_feedback_page)
        button_layout.addWidget(feedback_button)
        
        # 添加弹性空间，使保存和关闭按钮靠右
        button_layout.addStretch()
        
        # 保存和关闭按钮（靠右）
        save_button = QPushButton("保存设置")
        save_button.setStyleSheet("""
            QPushButton {
                background-color: #0078D7;
                color: white;
                border: none;
                padding: 5px 15px;
                border-radius: 2px;
            }
            QPushButton:hover {
                background-color: #1984D8;
            }
        """)
        save_button.clicked.connect(self.save_settings)
        
        close_button = QPushButton("关闭")
        close_button.setStyleSheet("""
            QPushButton {
                background-color: #505050;
                color: #E0E0E0;
                border: none;
                padding: 5px 15px;
                border-radius: 2px;
            }
            QPushButton:hover {
                background-color: #606060;
            }
        """)
        close_button.clicked.connect(self.close)
        
        button_layout.addWidget(save_button)
        button_layout.addWidget(close_button)
        
        layout.addLayout(button_layout)

        # 初始化成交量限制控件的启用状态
        self.on_volume_limit_toggled()

        # 设置整体背景色
        self.setStyleSheet("""
            QDialog {
                background-color: #333333;
            }
        """)

    def browse_client(self):
        """浏览选择客户端路径"""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择miniQMT客户端程序",  # 更新这里的提示文字
            self.client_path_edit.text(),
            "可执行文件 (*.exe)"
        )
        if file_path:
            self.client_path_edit.setText(file_path)

    def _toggle_token_visibility(self, checked: bool):
        """切换 token 明文/密文显示。"""
        self.tushare_token_edit.setEchoMode(
            QLineEdit.Normal if checked else QLineEdit.Password
        )
        self.tushare_token_toggle_btn.setText("隐藏" if checked else "显示")

    @staticmethod
    def _normalize_url_text(url: str) -> str:
        """将 URL 中误填的中文冒号规范化为英文冒号。"""
        if not isinstance(url, str):
            return ""
        return url.replace("：", ":").strip()

    def _test_tushare_connection(self):
        """测试 Tushare token 连接（在后台线程执行，不阻塞 GUI）。"""
        token = self.tushare_token_edit.text().strip()
        if not token:
            QMessageBox.warning(self, "提示", "请先填写 Token")
            return
        use_proxy = self.tushare_proxy_check.isChecked()
        proxy_url = self._normalize_url_text(self.tushare_proxy_url_edit.text())
        api_url   = self._normalize_url_text(self.tushare_api_url_edit.text())
        self.tushare_proxy_url_edit.setText(proxy_url)
        self.tushare_api_url_edit.setText(api_url)
        self.tushare_test_btn.setEnabled(False)
        self.tushare_test_btn.setText("测试中...")

        # 定义局部 QThread 类
        class TestThread(QThread):
            finished_signal = pyqtSignal(bool, str)

            def __init__(self, t, up, pu, au):
                super().__init__()
                self.t = t
                self.up = up
                self.pu = pu
                self.au = au

            def run(self):
                try:
                    from duckdb_storage.tushare_importer import TushareImporter
                    importer = TushareImporter(
                        token=self.t, use_proxy=self.up,
                        proxy_url=self.pu, api_url=self.au,
                    )
                    ok, msg = importer.test_connection()
                except Exception as e:
                    ok, msg = False, str(e)
                self.finished_signal.emit(ok, msg)

        def _on_done(ok: bool, msg: str):
            try:
                self.tushare_test_btn.setEnabled(True)
                self.tushare_test_btn.setText("测试连接")
                if ok:
                    QMessageBox.information(self, "连接成功", f"Token 有效！{msg}")
                else:
                    QMessageBox.warning(self, "连接失败", msg)
            except RuntimeError:
                pass  # 对话框已在结果返回前关闭

        self._tushare_test_thread = TestThread(token, use_proxy, proxy_url, api_url)
        self._tushare_test_thread.finished_signal.connect(_on_done)
        self._tushare_test_thread.start()

    def _persist_ui_font_scale(self):
        """即时保存界面字号倍率，避免未点击保存时丢失"""
        try:
            ui_font_scale = float(self.font_scale_spin.value())
            if ui_font_scale < 0 or ui_font_scale > 2.0:
                return
            self.settings.setValue('ui_font_scale', ui_font_scale)
            self.settings.sync()
            self._initial_ui_font_scale = ui_font_scale
        except Exception:
            pass

    def closeEvent(self, event):
        """关闭时至少保存字号倍率"""
        self._persist_ui_font_scale()
        super().closeEvent(event)
            
    def save_settings(self):
        """保存设置"""
        try:
            # 保存客户端路径
            client_path = self.client_path_edit.text().strip()
            if client_path and not os.path.exists(client_path):
                QMessageBox.warning(self, "警告", "指定的客户端路径不存在")
                return
                
            self.settings.setValue('client_path', client_path)
            
            # 保存无风险收益率
            risk_free_rate = self.risk_free_rate_edit.text().strip()
            try:
                risk_free_rate_value = float(risk_free_rate)
                if risk_free_rate_value < 0 or risk_free_rate_value > 1:
                    QMessageBox.warning(self, "警告", "无风险收益率应在0到1之间")
                    return
                self.settings.setValue('risk_free_rate', risk_free_rate)
            except ValueError:
                QMessageBox.warning(self, "警告", "无风险收益率必须是有效的数字")
                return
                
            # 保存延迟显示日志状态
            delay_log_enabled = self.delay_log_checkbox.isChecked()
            self.settings.setValue('delay_log_display', delay_log_enabled)

            # 保存最大日志显示行数
            max_log_lines_text = self.max_log_lines_edit.text().strip()
            try:
                max_log_lines = int(max_log_lines_text)
                if max_log_lines < 100 or max_log_lines > 100000:
                    QMessageBox.warning(self, "警告", "最大日志显示行数应在100到100000之间")
                    return
                self.settings.setValue('max_log_lines', max_log_lines)
            except ValueError:
                QMessageBox.warning(self, "警告", "最大日志显示行数必须是有效的整数")
                return

            # 保存界面字号倍率（0表示自动）
            ui_font_scale = float(self.font_scale_spin.value())
            if ui_font_scale < 0 or ui_font_scale > 2.0:
                QMessageBox.warning(self, "警告", "界面字号倍率应在0到2.0之间")
                return
            self.settings.setValue('ui_font_scale', ui_font_scale)
            ui_scale_changed = abs(ui_font_scale - float(self._initial_ui_font_scale or 0.0)) > 1e-6

            # 保存停止后直接退出状态
            stop_exit_enabled = self.stop_exit_checkbox.isChecked()
            self.settings.setValue('stop_exit_immediately', stop_exit_enabled)

            # 保存数据完整性检查状态
            integrity_check_enabled = self.integrity_check_checkbox.isChecked()
            self.settings.setValue('check_data_integrity', integrity_check_enabled)

            # 保存成交量限制设置
            volume_limit_enabled = self.volume_limit_checkbox.isChecked()
            self.settings.setValue('volume_limit_enabled', volume_limit_enabled)

            # 保存参与率（将百分比转换为小数）
            participation_rate_text = self.participation_rate_edit.text().strip()
            try:
                participation_rate = float(participation_rate_text) / 100.0  # 转换为小数
                if participation_rate < 0.001 or participation_rate > 1.0:
                    QMessageBox.warning(self, "警告", "市场参与率应在0.1%到100%之间")
                    return
                self.settings.setValue('participation_rate', participation_rate)
            except ValueError:
                QMessageBox.warning(self, "警告", "市场参与率必须是有效的数字")
                return

            # 保存允许部分成交状态
            allow_partial_enabled = self.allow_partial_checkbox.isChecked()
            self.settings.setValue('allow_partial_fill', allow_partial_enabled)

            # 保存动态数据加载设置（已禁用UI，但保留代码以防万一）
            # dynamic_load_enabled = self.dynamic_load_checkbox.isChecked()
            # self.settings.setValue('dynamic_load_enabled', dynamic_load_enabled)

            # chunk_size_text = self.chunk_size_edit.text().strip()
            # try:
            #     chunk_size = int(chunk_size_text) if chunk_size_text else 5
            #     if chunk_size < 1 or chunk_size > 365:
            #         QMessageBox.warning(self, "警告", "分段大小应在1到365之间")
            #         return
            #     self.settings.setValue('dynamic_load_chunk_size', chunk_size)
            # except ValueError:
            #     QMessageBox.warning(self, "警告", "分段大小必须是有效的整数")
            #     return

            # 保存账户设置
            account_id = self.account_id_input.text().strip()
            self.settings.setValue('account_id', account_id)
            
            account_type = self.account_type_selector.currentText()
            self.settings.setValue('account_type', account_type)
            
            # 保存QMT路径
            qmt_path = self.qmt_path_edit.text().strip()
            self.settings.setValue('qmt_path', qmt_path)

            # 保存DuckDB数据路径
            duckdb_path = self.duckdb_path_edit.text().strip()
            self.settings.setValue('duckdb_data_path', duckdb_path)

            # 保存回测数据源设置
            data_source_index = self.data_source_combo.currentIndex()
            if data_source_index == 0:
                data_source = 'xtdata'
            elif data_source_index == 1:
                data_source = 'duckdb'
            else:
                data_source = 'dolphindb'
            self.settings.setValue('backtest_data_source', data_source)

            # DolphinDB 各字段
            self.settings.setValue('dolphindb_host', self.dolphindb_host_edit.text().strip())
            self.settings.setValue('dolphindb_port', self.dolphindb_port_edit.text().strip() or '8848')
            self.settings.setValue('dolphindb_userid', self.dolphindb_userid_edit.text().strip())
            self.settings.setValue('dolphindb_password', self.dolphindb_password_edit.text())
            self.settings.setValue('dolphindb_database', self.dolphindb_database_edit.text().strip())
            self.settings.setValue('dolphindb_symbol_column', self.dolphindb_symbol_column_edit.text().strip() or 'code')
            self.settings.setValue('dolphindb_time_column', self.dolphindb_time_column_edit.text().strip() or 'bar_time')
            self.settings.setValue('dolphindb_table_1d', self.dolphindb_table_1d_edit.text().strip() or 'kline_1d')
            self.settings.setValue('dolphindb_table_1m', self.dolphindb_table_1m_edit.text().strip() or 'kline_1m')
            self.settings.setValue('dolphindb_table_5m', self.dolphindb_table_5m_edit.text().strip() or 'kline_5m')
            self.settings.setValue('dolphindb_table_tick', self.dolphindb_table_tick_edit.text().strip() or 'kline_tick')

            # 验证：如果选择DuckDB但未设置路径，给出警告
            if data_source == 'duckdb' and not duckdb_path:
                QMessageBox.warning(self, "警告", "您选择了DuckDB作为回测数据源，但未设置DuckDB数据路径。\n请设置路径或切换回miniQMT数据源。")
            if data_source == 'dolphindb' and not self.dolphindb_host_edit.text().strip():
                QMessageBox.warning(self, "警告", "您选择了 DolphinDB 数据源，但未填写主机地址。\n请填写主机或切换数据源。")

            # 保存 Tushare Token（base64 混淆，防止明文存储）
            token_plain = self.tushare_token_edit.text().strip()
            if token_plain:
                token_b64 = base64.b64encode(token_plain.encode()).decode()
            else:
                token_b64 = ''
            self.settings.setValue('tushare_token', token_b64)

            # 保存 API 地址（留空则保存默认值）
            api_url = self._normalize_url_text(self.tushare_api_url_edit.text())
            self.tushare_api_url_edit.setText(api_url)
            self.settings.setValue('tushare_api_url', api_url or 'https://api.tushare.pro')

            # 保存代理设置
            self.settings.setValue('tushare_use_proxy', self.tushare_proxy_check.isChecked())
            proxy_url = self._normalize_url_text(self.tushare_proxy_url_edit.text())
            self.tushare_proxy_url_edit.setText(proxy_url)
            self.settings.setValue('tushare_proxy_url', proxy_url)

            success_message = "设置已保存"
            if ui_scale_changed:
                success_message += "（界面字号已更新，部分窗口需重新打开）"
            QMessageBox.information(self, "成功", success_message)
            # 保存成功后关闭对话框
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "错误", f"保存设置时出错: {str(e)}")

    def _on_dynamic_load_changed(self, state):
        """动态数据加载开关状态变化时的处理

        Args:
            state: 复选框状态（Qt.Checked 或 Qt.Unchecked）
        """
        enabled = state == Qt.Checked
        self.chunk_size_edit.setEnabled(enabled)

    def on_volume_limit_toggled(self):
        """成交量限制开关切换"""
        enabled = self.volume_limit_checkbox.isChecked()

        # 控制输入框的启用状态
        self.participation_rate_edit.setEnabled(enabled)
        self.allow_partial_checkbox.setEnabled(enabled)

        # 控制标签的颜色（启用时正常色，禁用时灰色）
        label_color = "#E0E0E0" if enabled else "#808080"
        self.participation_rate_label.setStyleSheet(f"color: {label_color};")
        self.participation_rate_percent_label.setStyleSheet(f"color: {label_color};")
        self.allow_partial_label.setStyleSheet(f"color: {label_color};")

    def open_feedback_page(self):
        """打开反馈问题页面"""
        url = "https://khsci.com/khQuant/suggestions.php"
        webbrowser.open(url)
        
    def update_stock_list(self):
        """更新股票列表"""
        try:
            # 禁用按钮
            update_stock_list_btn = self.findChild(QPushButton, "update_stock_list_btn")
            if update_stock_list_btn:
                update_stock_list_btn.setEnabled(False)
            # 创建进度对话框
            self.progress_dialog = QProgressDialog("正在更新股票列表...", None, 0, 0, self)
            self.progress_dialog.setWindowModality(Qt.WindowModal)
            self.progress_dialog.setCancelButton(None)
            self.progress_dialog.show()
            
            # 修改这里：使用code目录下的data文件夹
            data_dir = os.path.join(os.path.dirname(__file__), 'data')
            os.makedirs(data_dir, exist_ok=True)
            
            # 获取更新管理器（多进程版本）
            update_manager = get_and_save_stock_list(data_dir)
            
            # 连接信号
            update_manager.progress.connect(self.show_update_progress)
            update_manager.finished.connect(self.handle_update_finished)
            
            # 启动多进程更新
            update_manager.start()
            
            # 保存管理器引用
            self.update_manager = update_manager
            
        except Exception as e:
            # 恢复按钮
            if update_stock_list_btn:
                update_stock_list_btn.setEnabled(True)
            self.progress_dialog.close()
            logging.error(f"更新股票列表时出错: {str(e)}", exc_info=True)
            QMessageBox.critical(self, "错误", f"更新股票列表时出错: {str(e)}")

    def show_update_progress(self, message):
        """显示更新进度"""
        if hasattr(self, 'progress_dialog'):
            self.progress_dialog.setLabelText(message)

    def handle_update_finished(self, success, message):
        """处理更新完成"""
        if hasattr(self, 'progress_dialog'):
            self.progress_dialog.close()
        
        if success:
            QMessageBox.information(self, "成功", "股票列表更新成功！")
        else:
            QMessageBox.warning(self, "失败", f"更新股票列表失败：{message}")
        
        # 清理管理器
        if hasattr(self, 'update_manager'):
            self.update_manager.stop()
            self.update_manager = None
            
        # 恢复按钮
        update_stock_list_btn = self.findChild(QPushButton, "update_stock_list_btn")
        if update_stock_list_btn:
            update_stock_list_btn.setEnabled(True)

    def browse_qmt_path(self):
        """浏览选择QMT路径"""
        qmt_path = QFileDialog.getExistingDirectory(
            self,
            "选择QMT数据路径",
            self.qmt_path_edit.text()
        )
        if qmt_path:
            self.qmt_path_edit.setText(qmt_path)

    def browse_duckdb_path(self):
        """浏览选择DuckDB数据路径"""
        duckdb_path = QFileDialog.getExistingDirectory(
            self,
            "选择DuckDB数据存储路径",
            self.duckdb_path_edit.text() or os.path.expanduser("~")
        )
        if duckdb_path:
            self.duckdb_path_edit.setText(duckdb_path)