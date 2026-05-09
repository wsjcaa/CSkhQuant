# -*- coding: utf-8 -*-
"""
从 miniQMT 本地数据迁移到 DuckDB

功能：从 miniQMT 本地数据库读取数据并写入 DuckDB，无需预先下载
使用 xtdata.get_local_data() 直接读取本地文件
"""

import logging
from typing import List, Optional, Dict
from datetime import datetime
import pandas as pd

try:
    from xtquant import xtdata
    XTDATA_AVAILABLE = True
except ImportError:
    XTDATA_AVAILABLE = False
    logging.warning("xtquant 未安装，无法使用 miniQMT 数据迁移功能")

from .manager import DuckDBManager


class MiniQMTToDuckDB:
    """miniQMT 数据迁移到 DuckDB"""
    
    def __init__(self, data_dir: Optional[str] = None):
        """
        初始化
        
        Args:
            data_dir: miniQMT 数据目录（userdata_mini路径）
                     如果为 None，将自动从 MiniQMT 获取
        """
        if not XTDATA_AVAILABLE:
            raise ImportError("需要安装 xtquant 才能使用此功能")
        
        self.data_dir = data_dir
        self.manager = DuckDBManager()
        
        # 设置 xtdata 数据目录（如果指定）
        if data_dir:
            xtdata.data_dir = data_dir
    
    def migrate_stocks(
        self,
        stock_list: List[str],
        periods: List[str],
        start_date: str,
        end_date: str,
        dividend_types: Optional[List[str]] = None,
        progress_callback=None
    ) -> Dict[str, any]:
        """
        迁移多只股票的数据
        
        Args:
            stock_list: 股票代码列表
            periods: 周期列表
            start_date: 开始日期，格式 'YYYYMMDD'
            end_date: 结束日期，格式 'YYYYMMDD'
            dividend_types: 复权类型列表，默认 ['front']
            progress_callback: 进度回调函数
        
        Returns:
            dict: 结果统计
        """
        if dividend_types is None:
            dividend_types = ['front']
        
        results = {
            'success': 0,
            'failed': 0,
            'total_records': 0,
            'errors': []
        }
        
        total_tasks = len(stock_list) * len(periods)
        current_task = 0
        
        logging.info(f"开始迁移：{len(stock_list)} 只股票 × {len(periods)} 个周期")
        
        for stock in stock_list:
            for period in periods:
                current_task += 1
                
                if progress_callback:
                    progress_callback(current_task, total_tasks, f"处理 {stock} {period}")
                
                try:
                    records = self.migrate_single_stock(
                        stock, period, start_date, end_date, dividend_types
                    )
                    
                    if records > 0:
                        results['success'] += 1
                        results['total_records'] += records
                        logging.info(f"✓ {stock} {period}: {records} 条")
                    else:
                        results['failed'] += 1
                        logging.warning(f"✗ {stock} {period}: 无数据")
                
                except Exception as e:
                    results['failed'] += 1
                    error_msg = f"{stock} {period}: {str(e)}"
                    results['errors'].append(error_msg)
                    logging.error(f"✗ {error_msg}")
        
        logging.info(f"完成：成功 {results['success']}/{total_tasks}")

        return results

    def migrate_single_stock(
        self,
        stock_code: str,
        period: str,
        start_date: str,
        end_date: str,
        dividend_types: List[str]
    ) -> int:
        """
        迁移单只股票的数据

        Args:
            stock_code: 股票代码
            period: 周期
            start_date: 开始日期
            end_date: 结束日期
            dividend_types: 复权类型列表

        Returns:
            int: 保存的记录数
        """
        # 1. 从 miniQMT 本地读取不复权数据
        data_none = xtdata.get_local_data(
            field_list=[],
            stock_list=[stock_code],
            period=period,
            start_time=start_date,
            end_time=end_date,
            count=-1,
            dividend_type='none',
            fill_data=False,
            data_dir=self.data_dir
        )

        if stock_code not in data_none or data_none[stock_code] is None or len(data_none[stock_code]) == 0:
            logging.warning(f"{stock_code} {period} 本地无数据")
            return 0

        # 2. 获取基础数据
        df = data_none[stock_code].copy()

        # 3. 获取各种复权数据并合并
        for div_type in dividend_types:
            try:
                data_adj = xtdata.get_local_data(
                    field_list=['time', 'open', 'high', 'low', 'close'],
                    stock_list=[stock_code],
                    period=period,
                    start_time=start_date,
                    end_time=end_date,
                    count=-1,
                    dividend_type=div_type,
                    fill_data=False,
                    data_dir=self.data_dir
                )

                if stock_code in data_adj and data_adj[stock_code] is not None:
                    df_adj = data_adj[stock_code]

                    # 重命名复权字段
                    rename_map = {
                        'open': f'open_{div_type}',
                        'high': f'high_{div_type}',
                        'low': f'low_{div_type}',
                        'close': f'close_{div_type}'
                    }
                    df_adj = df_adj.rename(columns=rename_map)

                    # 只保留复权字段
                    adj_columns = list(rename_map.values())
                    df_adj = df_adj[adj_columns]

                    # 合并到主 DataFrame
                    df = df.merge(df_adj, left_index=True, right_index=True, how='left')

            except Exception as e:
                logging.warning(f"获取 {stock_code} {div_type} 复权数据失败: {e}")

        # 4. 保存到 DuckDB
        records = self.manager.save_kline_data(df, stock_code, period, 'none')

        return records

