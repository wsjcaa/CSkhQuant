# -*- coding: utf-8 -*-
"""
回测历史结果管理模块
功能：
1. 列出所有历史回测结果
2. 查看回测结果详情
3. 删除指定回测结果
4. 批量删除回测结果
5. 回测结果对比分析
6. 导出回测结果
"""

import os
import sys
import shutil
import json
import pandas as pd
from datetime import datetime
from typing import List, Dict, Optional, Tuple
from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, 
    QTableWidgetItem, QPushButton, QLabel, QMessageBox, QHeaderView,
    QCheckBox, QLineEdit, QComboBox, QDateEdit, QGroupBox, QSplitter,
    QTextEdit, QProgressBar, QFileDialog, QTabWidget, QFrame, QDialog
)
from PyQt5.QtCore import Qt, QDate, pyqtSignal, QThread, pyqtSlot
from PyQt5.QtGui import QFont, QIcon
import json
import logging
from khQTTools import KhQuTools

class BacktestHistoryManager(QMainWindow):
    """回测历史结果管理器"""
    
    # 信号定义已移除，因为详情面板功能已被移除
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        self.backtest_results_dir = "backtest_results"
        self.results_data = []  # 存储回测结果数据
        
        self.init_ui()
        self.load_results()
        self.apply_dark_theme()
        
    def init_ui(self):
        """初始化用户界面"""
        # 设置窗口标题栏颜色（仅适用于Windows）
        if sys.platform == 'win32':
            try:
                from ctypes import windll, c_int, byref, sizeof, create_string_buffer, create_unicode_buffer, Structure, POINTER
                from ctypes.wintypes import DWORD, HWND, BOOL

                # 定义必要的Windows API常量和结构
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
                caption_color = DWORD(0x2b2b2b)  # 使用与主界面相同的颜色
                windll.dwmapi.DwmSetWindowAttribute(
                    int(self.winId()),
                    DWMWA_CAPTION_COLOR,
                    byref(caption_color),
                    sizeof(caption_color)
                )

            except Exception as e:
                logging.warning(f"设置标题栏深色模式失败: {str(e)}")
        
        self.setWindowTitle("回测历史结果管理器")
        # 根据表格列的实际宽度设置窗口宽度
        # 选择列80px + 操作列320px + 9个数据列(每列约120px) = 80+320+1080 = 1480px
        # 加上边距和滚动条等，设置为1620px
        self.setGeometry(100, 100, 1620, 800)
        
        # 设置窗口图标
        self.load_icon()
        
        # 创建中央窗口部件
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # 创建主布局
        main_layout = QVBoxLayout(central_widget)
        
        # 创建工具栏
        self.create_toolbar(main_layout)
        
        # 创建结果列表
        self.create_results_panel(main_layout)
        
        # 创建状态栏
        self.create_status_bar()
        
    def load_icon(self):
        """加载窗口图标"""
        icon_paths = [
            os.path.join("icons", "stock_icon.ico"),
            os.path.join("icons", "stock_icon.png"),
            "stock_icon.ico",
            "stock_icon.png"
        ]
        
        for icon_path in icon_paths:
            if os.path.exists(icon_path):
                self.setWindowIcon(QIcon(icon_path))
                break
                
    def create_toolbar(self, parent_layout):
        """创建工具栏"""
        toolbar_frame = QFrame()
        toolbar_layout = QHBoxLayout(toolbar_frame)
        
        # 刷新按钮
        self.refresh_btn = QPushButton("刷新列表")
        self.refresh_btn.clicked.connect(self.load_results)
        toolbar_layout.addWidget(self.refresh_btn)
        
        # 删除选中按钮
        self.delete_selected_btn = QPushButton("删除选中")
        self.delete_selected_btn.clicked.connect(self.delete_selected_results)
        toolbar_layout.addWidget(self.delete_selected_btn)
        
        # 导出按钮和对比分析按钮已移除
        
        # 搜索框
        toolbar_layout.addWidget(QLabel("搜索:"))
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("输入策略名称或日期范围...")
        self.search_edit.textChanged.connect(self.filter_results)
        toolbar_layout.addWidget(self.search_edit)
        
        # 筛选下拉框
        toolbar_layout.addWidget(QLabel("筛选:"))
        self.filter_combo = QComboBox()
        self.filter_combo.addItems(["全部", "最近7天", "最近30天", "最近90天", "自定义日期"])
        self.filter_combo.currentTextChanged.connect(self.filter_by_date)
        toolbar_layout.addWidget(self.filter_combo)
        
        toolbar_layout.addStretch()
        parent_layout.addWidget(toolbar_frame)
        
    def create_results_panel(self, parent):
        """创建结果列表面板"""
        results_widget = QWidget()
        results_layout = QVBoxLayout(results_widget)
        
        # 标题
        title_label = QLabel("回测历史结果")
        title_label.setFont(QFont("Arial", 12, QFont.Bold))
        results_layout.addWidget(title_label)
        
        # 创建表格
        self.results_table = QTableWidget()
        self.setup_results_table()
        results_layout.addWidget(self.results_table)
        
        parent.addWidget(results_widget)
        
    def setup_results_table(self):
        """设置结果表格"""
        headers = [
            "选择", "策略名称", "开始日期", "结束日期", "初始资金", 
            "最终资产", "总收益率", "年化收益率", "最大回撤", 
            "创建时间", "操作"
        ]
        
        self.results_table.setColumnCount(len(headers))
        self.results_table.setHorizontalHeaderLabels(headers)
        
        # 设置表格属性
        self.results_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.results_table.setAlternatingRowColors(True)
        self.results_table.setSortingEnabled(True)
        
        # 设置列宽随窗口缩放
        header = self.results_table.horizontalHeader()
        
        # 设置选择列为固定宽度
        header.setSectionResizeMode(0, QHeaderView.Fixed)  # 选择列固定宽度
        self.results_table.setColumnWidth(0, 80)
        
        # 操作列也设置为固定宽度
        header.setSectionResizeMode(10, QHeaderView.Fixed)  # 操作列固定宽度
        self.results_table.setColumnWidth(10, 320)
        
        # 创建时间列设置为根据内容自动调整宽度
        header.setSectionResizeMode(9, QHeaderView.ResizeToContents)  # 创建时间列自动调整
        
        # 其他数据列设置为拉伸模式，随窗口大小等比例缩放
        for col in range(1, 9):  # 列1-8设置为拉伸模式
            header.setSectionResizeMode(col, QHeaderView.Stretch)
            
        # 移除详情面板相关的信号连接
    def create_status_bar(self):
        """创建状态栏"""
        self.status_label = QLabel("就绪")
        self.statusBar().addWidget(self.status_label)
        
        # 进度条
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.statusBar().addPermanentWidget(self.progress_bar)
        
    def load_results(self):
        """加载回测结果"""
        self.status_label.setText("正在加载回测结果...")
        self.progress_bar.setVisible(True)
        
        try:
            self.results_data = []
            
            if not os.path.exists(self.backtest_results_dir):
                self.status_label.setText("回测结果目录不存在")
                return
                
            # 获取所有回测结果目录
            result_dirs = [d for d in os.listdir(self.backtest_results_dir) 
                          if os.path.isdir(os.path.join(self.backtest_results_dir, d))]
            
            self.progress_bar.setMaximum(len(result_dirs))
            
            for i, dir_name in enumerate(result_dirs):
                self.progress_bar.setValue(i)
                
                result_path = os.path.join(self.backtest_results_dir, dir_name)
                result_info = self.parse_result_directory(result_path, dir_name)
                
                if result_info:
                    self.results_data.append(result_info)
                    
            # 按创建时间排序（最新的在前）
            self.results_data.sort(key=lambda x: x.get('create_time', ''), reverse=True)
            
            # 更新表格显示
            self.update_results_table()
            
            self.status_label.setText(f"已加载 {len(self.results_data)} 个回测结果")
            
        except Exception as e:
            self.status_label.setText(f"加载失败: {str(e)}")
            QMessageBox.critical(self, "错误", f"加载回测结果时出错:\n{str(e)}")
            
        finally:
            self.progress_bar.setVisible(False)
            
    def parse_result_directory(self, result_path: str, dir_name: str) -> Optional[Dict]:
        """解析回测结果目录"""
        try:
            config_file = os.path.join(result_path, "config.csv")
            daily_stats_file = os.path.join(result_path, "daily_stats.csv")
            trades_file = os.path.join(result_path, "trades.csv")
            
            # 从文件夹名中提取回测时间戳
            backtest_time = self.extract_backtest_time(dir_name)
            
            result_info = {
                'dir_name': dir_name,
                'path': result_path,
                'create_time': backtest_time if backtest_time else datetime.fromtimestamp(os.path.getctime(result_path)).strftime('%Y-%m-%d %H:%M:%S')
            }
            
            # 解析配置信息
            if os.path.exists(config_file):
                config_df = pd.read_csv(config_file, encoding='utf-8-sig')
                if len(config_df) > 0:
                    config = config_df.iloc[0]
                    result_info.update({
                        'strategy_name': self.extract_strategy_name(dir_name),
                        'start_date': config.get('start_time', ''),
                        'end_date': config.get('end_time', ''),
                        'init_capital': config.get('init_capital', 0),
                        'benchmark': config.get('benchmark', ''),
                        'runtime': config.get('total_runtime_formatted', '')
                    })
            
            # 尝试读取汇总数据
            summary_file = os.path.join(result_path, "summary.csv")
            if os.path.exists(summary_file):
                try:
                    summary_df = pd.read_csv(summary_file, encoding='utf-8-sig')
                    if len(summary_df) > 0:
                        summary = summary_df.iloc[0]
                        result_info.update({
                            'final_asset': summary.get('final_capital', 0),
                            'total_return': summary.get('total_return', 0),
                            'annual_return': summary.get('annual_return', 0),
                            'max_drawdown': summary.get('max_drawdown', 0)
                        })
                except Exception as e:
                    logging.warning(f"读取 {summary_file} 失败: {str(e)}")
            
            # 如果没有从 summary.csv 中获取到数据，再尝试从 daily_stats.csv 中计算（兼容旧版本）
            if 'final_asset' not in result_info and os.path.exists(daily_stats_file):
                try:
                    daily_stats_df = pd.read_csv(daily_stats_file, encoding='utf-8-sig')
                    if len(daily_stats_df) > 0:
                        final_asset = daily_stats_df['total_asset'].iloc[-1]
                        init_capital = result_info.get('init_capital', 1000000)
                        
                        # 修正总收益率计算
                        total_return = (final_asset - init_capital) / init_capital * 100
                        
                        # 修正年化收益率计算 - 使用交易日数而非自然日数
                        tools = KhQuTools()
                        first_date = pd.to_datetime(daily_stats_df['date'].iloc[0]).strftime('%Y-%m-%d')
                        last_date = pd.to_datetime(daily_stats_df['date'].iloc[-1]).strftime('%Y-%m-%d')
                        trading_days = tools.get_trade_days_count(first_date, last_date)
                        if trading_days <= 0:
                            trading_days = (pd.to_datetime(last_date) - pd.to_datetime(first_date)).days
                        if trading_days > 0:
                            annual_return = ((final_asset / init_capital) ** (250 / trading_days) - 1) * 100
                        else:
                            annual_return = 0
                        
                        # 修正最大回撤计算
                        max_drawdown = self.calculate_max_drawdown(daily_stats_df['total_asset'])
                        
                        result_info.update({
                            'final_asset': final_asset,
                            'total_return': total_return,
                            'annual_return': annual_return,
                            'max_drawdown': max_drawdown
                        })
                except Exception as e:
                    logging.warning(f"从 {daily_stats_file} 计算指标失败: {str(e)}")
            
            return result_info
            
        except Exception as e:
            logging.error(f"解析回测结果目录 {result_path} 时出错: {str(e)}")
            return None
            
    def extract_strategy_name(self, dir_name: str) -> str:
        """从目录名提取策略名称"""
        # 目录名格式: 策略名_开始日期_结束日期_时间戳
        parts = dir_name.split('_')
        if len(parts) >= 5:  # 新格式: 策略名_开始日期_结束日期_日期_时间
            return '_'.join(parts[:-4])  # 去掉最后四个部分（日期和时间戳）
        elif len(parts) >= 3:  # 旧格式: 策略名_开始日期_结束日期
            return '_'.join(parts[:-2])  # 去掉最后两个部分（日期）
        return dir_name
        
    def extract_backtest_time(self, dir_name: str) -> str:
        """从目录名中提取回测时间戳"""
        # 目录名格式: 策略名_开始日期_结束日期_时间戳(YYYYMMDD_HHMMSS)
        parts = dir_name.split('_')
        if len(parts) >= 5:  # 策略名_开始日期_结束日期_日期_时间
            date_part = parts[-2]  # YYYYMMDD
            time_part = parts[-1]  # HHMMSS
            try:
                # 将时间戳转换为可读格式
                timestamp_str = f"{date_part}_{time_part}"
                timestamp = datetime.strptime(timestamp_str, "%Y%m%d_%H%M%S")
                return timestamp.strftime('%Y-%m-%d %H:%M:%S')
            except ValueError:
                pass
        return None
        
    def calculate_max_drawdown(self, asset_series) -> float:
        """计算最大回撤"""
        try:
            peak = asset_series.expanding().max()
            drawdown = (asset_series - peak) / peak * 100
            return abs(drawdown.min())
        except:
            return 0.0
            
    def calculate_sharpe_ratio(self, daily_stats_df) -> float:
        """计算夏普比率"""
        try:
            if len(daily_stats_df) < 2:
                return 0.0
                
            # 计算每日收益率
            total_assets = daily_stats_df['total_asset'].values
            daily_returns = []
            
            for i in range(1, len(total_assets)):
                if total_assets[i-1] != 0:
                    daily_return = (total_assets[i] - total_assets[i-1]) / total_assets[i-1]
                    daily_returns.append(daily_return)
            
            if len(daily_returns) < 2:
                return 0.0
                
            daily_returns = pd.Series(daily_returns)
            
            # 计算年化夏普比率
            # 假设无风险利率为3%年化，转换为日收益率
            risk_free_rate_daily = 0.03 / 252
            
            excess_returns = daily_returns - risk_free_rate_daily
            
            if daily_returns.std() == 0:
                return 0.0
                
            sharpe_ratio = (excess_returns.mean() / daily_returns.std()) * (252 ** 0.5)
            return sharpe_ratio
            
        except Exception as e:
            return 0.0
            
    def update_results_table(self):
        """更新结果表格"""
        self.results_table.setRowCount(len(self.results_data))
        
        for row, result in enumerate(self.results_data):
            # 选择框
            checkbox = QCheckBox()
            self.results_table.setCellWidget(row, 0, checkbox)
            
            # 填充数据
            items = [
                result.get('strategy_name', ''),
                result.get('start_date', ''),
                result.get('end_date', ''),
                f"{result.get('init_capital', 0):,.0f}",
                f"{result.get('final_asset', 0):,.0f}",
                f"{result.get('total_return', 0):.2f}%",
                f"{result.get('annual_return', 0):.2f}%",
                f"{result.get('max_drawdown', 0):.2f}%",
                result.get('create_time', ''),
            ]
            
            for col, item in enumerate(items, 1):
                self.results_table.setItem(row, col, QTableWidgetItem(str(item)))
                
            # 操作按钮
            self.create_action_buttons(row)
            
    def create_action_buttons(self, row):
        """创建操作按钮"""
        button_widget = QWidget()
        button_layout = QHBoxLayout(button_widget)
        button_layout.setContentsMargins(2, 2, 2, 2)
        
        # 按钮样式
        button_style = """
        QPushButton {
            background-color: #0078d4;
            color: #ffffff;
            border: none;
            padding: 4px 8px;
            border-radius: 3px;
            font-size: 16px;
            font-weight: bold;
        }
        QPushButton:hover {
            background-color: #106ebe;
        }
        QPushButton:pressed {
            background-color: #005a9e;
        }
        """
        
        # 查看报告按钮
        report_btn = QPushButton("报告")
        report_btn.setMaximumSize(50, 25)
        report_btn.setStyleSheet(button_style)
        report_btn.clicked.connect(lambda: self.show_backtest_report(row))
        report_btn.setToolTip("显示回测报告")
        button_layout.addWidget(report_btn)
        
        # 还原按钮
        restore_btn = QPushButton("还原")
        restore_btn.setMaximumSize(50, 25)
        restore_btn.setStyleSheet(button_style)
        restore_btn.clicked.connect(lambda: self.restore_to_main(row))
        restore_btn.setToolTip("还原策略文件和配置到主界面")
        button_layout.addWidget(restore_btn)
        
        # 删除按钮样式（红色）
        delete_button_style = """
        QPushButton {
            background-color: #d13438;
            color: #ffffff;
            border: none;
            padding: 4px 8px;
            border-radius: 3px;
            font-size: 16px;
            font-weight: bold;
        }
        QPushButton:hover {
            background-color: #b71c1c;
        }
        QPushButton:pressed {
            background-color: #8b0000;
        }
        """
        
        delete_btn = QPushButton("删除")
        delete_btn.setMaximumSize(50, 25)
        delete_btn.setStyleSheet(delete_button_style)
        delete_btn.clicked.connect(lambda: self.delete_result(row))
        button_layout.addWidget(delete_btn)
        
        self.results_table.setCellWidget(row, 10, button_widget)
        

            

            

        
    def filter_results(self):
        """根据搜索条件筛选结果"""
        search_text = self.search_edit.text().lower()
        
        for row in range(self.results_table.rowCount()):
            show_row = True
            
            if search_text:
                # 检查策略名称和日期
                strategy_name = self.results_table.item(row, 1)
                start_date = self.results_table.item(row, 2)
                end_date = self.results_table.item(row, 3)
                
                if not any(search_text in (item.text().lower() if item else '') 
                          for item in [strategy_name, start_date, end_date]):
                    show_row = False
                    
            self.results_table.setRowHidden(row, not show_row)
            
    def filter_by_date(self):
        """根据日期筛选结果"""
        filter_type = self.filter_combo.currentText()
        
        if filter_type == "全部":
            for row in range(self.results_table.rowCount()):
                self.results_table.setRowHidden(row, False)
            return
            
        # 计算日期范围
        now = datetime.now()
        if filter_type == "最近7天":
            cutoff_date = now - pd.Timedelta(days=7)
        elif filter_type == "最近30天":
            cutoff_date = now - pd.Timedelta(days=30)
        elif filter_type == "最近90天":
            cutoff_date = now - pd.Timedelta(days=90)
        else:
            return  # 自定义日期暂不实现
            
        for row in range(self.results_table.rowCount()):
            if row < len(self.results_data):
                result = self.results_data[row]
                create_time = datetime.strptime(result.get('create_time', ''), '%Y-%m-%d %H:%M:%S')
                show_row = create_time >= cutoff_date
                self.results_table.setRowHidden(row, not show_row)
                

            
    def delete_result(self, row):
        """删除单个回测结果"""
        if row < len(self.results_data):
            result = self.results_data[row]
            
            reply = QMessageBox.question(
                self, "确认删除", 
                f"确定要删除回测结果 '{result['strategy_name']}' 吗？\n\n"
                f"回测期间: {result.get('start_date', 'N/A')} 至 {result.get('end_date', 'N/A')}\n"
                f"此操作不可撤销！",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            
            if reply == QMessageBox.Yes:
                try:
                    shutil.rmtree(result['path'])
                    self.load_results()  # 重新加载列表
                    QMessageBox.information(self, "成功", "回测结果已删除")
                except Exception as e:
                    QMessageBox.critical(self, "错误", f"删除失败:\n{str(e)}")
                    
    def delete_selected_results(self):
        """删除选中的回测结果"""
        selected_rows = []
        
        for row in range(self.results_table.rowCount()):
            checkbox = self.results_table.cellWidget(row, 0)
            if checkbox and checkbox.isChecked():
                selected_rows.append(row)
                
        if not selected_rows:
            QMessageBox.information(self, "提示", "请先选择要删除的回测结果")
            return
            
        reply = QMessageBox.question(
            self, "确认删除", 
            f"确定要删除选中的 {len(selected_rows)} 个回测结果吗？\n\n"
            f"此操作不可撤销！",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            try:
                deleted_count = 0
                for row in selected_rows:
                    if row < len(self.results_data):
                        result = self.results_data[row]
                        shutil.rmtree(result['path'])
                        deleted_count += 1
                        
                self.load_results()  # 重新加载列表
                QMessageBox.information(self, "成功", f"已删除 {deleted_count} 个回测结果")
            except Exception as e:
                QMessageBox.critical(self, "错误", f"删除失败:\n{str(e)}")
                

    def export_results(self):
        """导出回测结果"""
        if not self.results_data:
            QMessageBox.information(self, "提示", "没有可导出的回测结果")
            return
            
        file_path, _ = QFileDialog.getSaveFileName(
            self, "导出回测结果", "backtest_results.csv", "CSV Files (*.csv)"
        )
        
        if file_path:
            try:
                # 准备导出数据
                export_data = []
                for result in self.results_data:
                    export_data.append({
                        '策略名称': result.get('strategy_name', ''),
                        '开始日期': result.get('start_date', ''),
                        '结束日期': result.get('end_date', ''),
                        '初始资金': result.get('init_capital', 0),
                        '最终资产': result.get('final_asset', 0),
                        '总收益率(%)': result.get('total_return', 0),
                        '年化收益率(%)': result.get('annual_return', 0),
                        '最大回撤(%)': result.get('max_drawdown', 0),
                        '夏普比率': result.get('sharpe_ratio', 0),
                        '基准指数': result.get('benchmark', ''),
                        '创建时间': result.get('create_time', ''),
                        '运行时长': result.get('runtime', ''),
                        '结果路径': result.get('path', '')
                    })
                    
                df = pd.DataFrame(export_data)
                df.to_csv(file_path, index=False, encoding='utf-8-sig')
                
                QMessageBox.information(self, "成功", f"回测结果已导出到:\n{file_path}")
                
            except Exception as e:
                QMessageBox.critical(self, "错误", f"导出失败:\n{str(e)}")
                
    def compare_results(self):
        """对比分析回测结果"""
        selected_rows = []
        
        for row in range(self.results_table.rowCount()):
            checkbox = self.results_table.cellWidget(row, 0)
            if checkbox and checkbox.isChecked():
                selected_rows.append(row)
                
        if len(selected_rows) < 2:
            QMessageBox.information(self, "提示", "请至少选择2个回测结果进行对比")
            return
            
        # 这里可以实现回测结果对比功能
        QMessageBox.information(self, "提示", "回测结果对比功能开发中...")
        
    def restore_to_main(self, row):
        """还原策略文件和配置到主界面"""
        if row < len(self.results_data):
            result = self.results_data[row]
            
            reply = QMessageBox.question(
                self, "确认还原", 
                f"确定要还原回测结果 '{result['strategy_name']}' 到主界面吗？\n\n"
                f"回测期间: {result.get('start_date', 'N/A')} 至 {result.get('end_date', 'N/A')}\n\n"
                f"⚠️ 重要提醒：\n"
                f"• 这将覆盖当前主界面的策略配置\n"
                f"• 如果目标路径存在同名策略文件，将被覆盖\n"
                f"• 建议在还原前备份当前的策略文件\n\n"
                f"是否继续还原？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            
            if reply == QMessageBox.Yes:
                try:
                    success_msg = self.restore_strategy_config(result)
                    QMessageBox.information(self, "成功", success_msg)
                except Exception as e:
                    QMessageBox.critical(self, "错误", f"还原失败:\n{str(e)}")
                    logging.error(f"还原失败: {str(e)}")
                    
    def restore_strategy_config(self, result):
        """还原策略配置"""
        result_path = result['path']
        config_file = os.path.join(result_path, "config.csv")
        
        if not os.path.exists(config_file):
            raise Exception(f"配置文件不存在: {config_file}")
            
        # 读取配置文件
        try:
            config_df = pd.read_csv(config_file, encoding='utf-8-sig')
        except Exception as e:
            raise Exception(f"读取配置文件失败: {str(e)}")
            
        if len(config_df) == 0:
            raise Exception("配置文件为空")
            
        config = config_df.iloc[0]
        config_dict = config.to_dict()
        
        restored_files = []
        warnings = []
        
        # 还原策略文件
        original_strategy_file = config_dict.get('strategy_file', '')
        if original_strategy_file:
            # 查找备份的策略文件
            strategy_filename = os.path.basename(original_strategy_file)
            backup_strategy_path = os.path.join(result_path, strategy_filename)
            
            if os.path.exists(backup_strategy_path):
                try:
                    # 确保目标目录存在
                    os.makedirs(os.path.dirname(original_strategy_file), exist_ok=True)
                    
                    # 还原.py文件
                    shutil.copy2(backup_strategy_path, original_strategy_file)
                    restored_files.append(f"策略文件: {original_strategy_file}")
                    logging.info(f"策略文件已还原: {original_strategy_file}")
                    
                    # 还原对应的.kh文件
                    kh_filename = os.path.splitext(strategy_filename)[0] + ".kh"
                    backup_kh_path = os.path.join(result_path, kh_filename)
                    original_kh_path = os.path.splitext(original_strategy_file)[0] + ".kh"
                    
                    if os.path.exists(backup_kh_path):
                        shutil.copy2(backup_kh_path, original_kh_path)
                        restored_files.append(f"配置文件: {original_kh_path}")
                        logging.info(f"策略配置文件已还原: {original_kh_path}")
                    else:
                        warnings.append(f"未找到备份的.kh文件: {backup_kh_path}")
                        
                except Exception as e:
                    warnings.append(f"还原策略文件时出错: {str(e)}")
                    logging.warning(f"还原策略文件时出错: {str(e)}")
            else:
                warnings.append(f"未找到备份的策略文件: {backup_strategy_path}")
        
        # 尝试读取完整的配置文件（.kh文件）以获取触发器等完整信息
        full_config_dict = config_dict.copy()  # 先使用CSV中的基本配置
        
        # 查找并读取.kh配置文件
        kh_files = ["full_temp_running_config.kh", f"{os.path.splitext(os.path.basename(original_strategy_file))[0]}.kh"]
        for kh_filename in kh_files:
            kh_file_path = os.path.join(result_path, kh_filename)
            if os.path.exists(kh_file_path):
                try:
                    with open(kh_file_path, 'r', encoding='utf-8') as f:
                        kh_config = json.load(f)
                    
                    # 合并配置，优先使用.kh文件中的完整配置
                    full_config_dict.update(kh_config)
                    
                    # 特别处理嵌套的配置结构
                    if "data" in kh_config:
                        full_config_dict.update({
                            "kline_period": kh_config["data"].get("kline_period", full_config_dict.get("kline_period")),
                            "dividend_type": kh_config["data"].get("dividend_type", full_config_dict.get("dividend_type"))
                        })
                    
                    logging.info(f"已读取完整配置文件: {kh_file_path}")
                    break
                except Exception as e:
                    logging.warning(f"读取.kh配置文件失败 {kh_file_path}: {str(e)}")
                    continue
        
        # 尝试还原配置到界面
        config_restored = False
        if self.parent and hasattr(self.parent, 'restore_config_from_history'):
            try:
                self.parent.restore_config_from_history(full_config_dict)
                config_restored = True
                restored_files.append("主界面配置已更新")
            except Exception as e:
                warnings.append(f"还原到主界面失败: {str(e)}")
                logging.warning(f"还原到主界面失败: {str(e)}")
        
        if not config_restored:
            # 如果没有父窗口或还原失败，保存配置到默认位置
            try:
                default_config_path = os.path.join(os.getcwd(), "restored_config.json")
                with open(default_config_path, 'w', encoding='utf-8') as f:
                    json.dump(config_dict, f, ensure_ascii=False, indent=2)
                restored_files.append(f"配置已保存到: {default_config_path}")
                logging.info(f"配置已保存到 {default_config_path}")
            except Exception as e:
                warnings.append(f"保存配置文件失败: {str(e)}")
        
        # 构建返回消息
        success_msg = "还原完成！\n\n"
        if restored_files:
            success_msg += "已还原:\n" + "\n".join([f"• {item}" for item in restored_files])
        
        if warnings:
            success_msg += "\n\n警告:\n" + "\n".join([f"• {warning}" for warning in warnings])
            
        return success_msg

    def show_backtest_report(self, row):
        """显示回测报告"""
        try:
            if row >= len(self.results_data):
                QMessageBox.warning(self, "错误", "无效的行索引")
                return
                
            result = self.results_data[row]
            result_path = result['path']
            
            # 检查回测结果文件是否存在
            daily_stats_file = os.path.join(result_path, "daily_stats.csv")
            trades_file = os.path.join(result_path, "trades.csv")
            config_file = os.path.join(result_path, "config.csv")
            
            if not os.path.exists(daily_stats_file) and not os.path.exists(trades_file):
                QMessageBox.warning(self, "错误", "未找到回测结果文件")
                return
            
            # 调用BacktestResultWindow显示回测报告
            from backtest_result_window import BacktestResultWindow
            self.result_window = BacktestResultWindow(result_path)
            
            # 将窗口居中显示在主显示器
            from PyQt5.QtWidgets import QDesktopWidget
            desktop = QDesktopWidget()
            screen_geometry = desktop.screenGeometry(desktop.primaryScreen())
            window_geometry = self.result_window.frameGeometry()
            center_point = screen_geometry.center()
            window_geometry.moveCenter(center_point)
            self.result_window.move(window_geometry.topLeft())
            
            self.result_window.show()
            
        except Exception as e:
            QMessageBox.critical(self, "错误", f"显示回测报告失败:\n{str(e)}")
            logging.error(f"显示回测报告失败: {str(e)}")


    def apply_dark_theme(self):
        """应用深色主题"""
        dark_style = """
        QMainWindow {
            background-color: #2b2b2b;
            color: #ffffff;
        }
        QWidget {
            background-color: #2b2b2b;
            color: #ffffff;
        }
        QTableWidget {
            background-color: #3c3c3c;
            alternate-background-color: #404040;
            gridline-color: #555555;
            selection-background-color: #0078d4;
        }
        QHeaderView::section {
            background-color: #404040;
            color: #ffffff;
            border: 1px solid #555555;
            padding: 4px;
        }
        QPushButton {
            background-color: #0078d4;
            color: #ffffff;
            border: none;
            padding: 6px 12px;
            border-radius: 3px;
        }
        QPushButton:hover {
            background-color: #106ebe;
        }
        QPushButton:pressed {
            background-color: #005a9e;
        }
        QLineEdit, QComboBox {
            background-color: #404040;
            color: #ffffff;
            border: 1px solid #555555;
            padding: 4px;
            border-radius: 3px;
        }
        QTextEdit {
            background-color: #2b2b2b;
            color: #ffffff;
            border: 1px solid #555555;
        }
        QTabWidget::pane {
            border: 1px solid #555555;
            background-color: #3c3c3c;
        }
        QTabBar::tab {
            background-color: #404040;
            color: #ffffff;
            padding: 8px 16px;
            margin-right: 2px;
        }
        QTabBar::tab:selected {
            background-color: #0078d4;
        }
        QLabel {
            color: #ffffff;
        }
        QStatusBar {
            background-color: #404040;
            color: #ffffff;
        }
        QProgressBar {
            border: 1px solid #555555;
            border-radius: 3px;
            text-align: center;
        }
        QProgressBar::chunk {
            background-color: #0078d4;
            border-radius: 2px;
        }
        QCheckBox {
            color: #ffffff;
            background-color: transparent;
        }
        QCheckBox::indicator {
            width: 32px;
            height: 32px;
            background-color: #404040;
            border: 1px solid #666666;
            border-radius: 2px;
        }
        QCheckBox::indicator:unchecked {
            background-color: #404040;
            border: 1px solid #666666;
        }
        QCheckBox::indicator:checked {
            background-color: #0078d4;
            border: 1px solid #0078d4;
            image: url(data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iMTIiIGhlaWdodD0iMTIiIHZpZXdCb3g9IjAgMCAxMiAxMiIgZmlsbD0ibm9uZSIgeG1sbnM9Imh0dHA6Ly93d3cudzMub3JnLzIwMDAvc3ZnIj4KPHBhdGggZD0iTTEwIDNMNC41IDguNUwyIDYiIHN0cm9rZT0id2hpdGUiIHN0cm9rZS13aWR0aD0iMiIgc3Ryb2tlLWxpbmVjYXA9InJvdW5kIiBzdHJva2UtbGluZWpvaW49InJvdW5kIi8+Cjwvc3ZnPgo=);
        }
        QCheckBox::indicator:hover {
            border: 1px solid #0078d4;
        }
        """
        
        self.setStyleSheet(dark_style)


if __name__ == "__main__":
    import sys
    from PyQt5.QtWidgets import QApplication
    
    app = QApplication(sys.argv)
    
    # 创建并显示回测历史管理器
    manager = BacktestHistoryManager()
    manager.show()
    
    sys.exit(app.exec_())
