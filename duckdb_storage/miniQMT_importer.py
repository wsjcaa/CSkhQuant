# -*- coding: utf-8 -*-
"""
从 miniQMT 本地数据库导入数据到 DuckDB

该模块提供从 miniQMT 本地数据读取并写入 DuckDB 的功能
"""

import os
import json
import logging
from typing import List, Optional, Callable
from datetime import datetime

import pandas as pd
import numpy as np

try:
    from xtquant.xtdata import get_local_data
    XTDATA_AVAILABLE = True
except ImportError:
    XTDATA_AVAILABLE = False
    logging.warning("xtquant 未安装，无法使用 miniQMT 导入功能")

from .manager import DuckDBManager


class MiniQMTImporter:
    """从 miniQMT 导入数据到 DuckDB"""

    def __init__(self, duckdb_root: str, miniQMT_path: str = None, storage_manager=None):
        """
        初始化导入器

        Args:
            duckdb_root: DuckDB 数据存储根目录（仅在不传 storage_manager 时用于创建 DuckDBManager）
            miniQMT_path: miniQMT 用户数据路径（userdata_mini）
            storage_manager: 可选，外部存储管理器（如 DolphinDataManager），写入时走该实例
        """
        self.duckdb_root = duckdb_root
        self.miniQMT_path = miniQMT_path
        if storage_manager is not None:
            self.manager = storage_manager
        else:
            self.manager = DuckDBManager(data_root=duckdb_root)

        if not XTDATA_AVAILABLE:
            raise ImportError("xtquant 模块未安装，无法使用 miniQMT 导入功能")

    def _normalize_time_range(self, period: str, start_time: str, end_time: str) -> tuple:
        start_str = str(start_time).strip() if start_time is not None else ''
        end_str = str(end_time).strip() if end_time is not None else ''

        if period not in ('1m', '5m', 'tick'):
            return start_str, end_str

        if len(start_str) == 8 and start_str.isdigit():
            start_str = f"{start_str}000000"
        if len(end_str) == 8 and end_str.isdigit():
            end_str = f"{end_str}235959"
        return start_str, end_str

    def import_stock_data(
        self,
        stock_list: List[str],
        period: str,
        start_time: str,
        end_time: str,
        dividend_types: List[str] = None,
        progress_callback: Optional[Callable] = None
    ) -> dict:
        """
        从 miniQMT 本地数据库导入数据到 DuckDB

        Args:
            stock_list: 股票代码列表，如 ['000001.SZ', '600000.SH']
            period: 数据周期，'tick', '1m', '5m', '1d'
            start_time: 开始时间，格式 'YYYYMMDD' 或 'YYYYMMDDHHmmss'
            end_time: 结束时间，格式同上
            dividend_types: 复权类型列表，默认 ['none', 'front', 'back', 'front_ratio', 'back_ratio']
            progress_callback: 进度回调函数，接收 (当前进度, 总数, 当前股票代码) 参数

        Returns:
            dict: 导入结果统计
                {
                    'success': 成功数量,
                    'failed': 失败数量,
                    'total_records': 总记录数,
                    'details': {股票代码: 记录数}
                }
        """
        if not dividend_types:
            dividend_types = ['none', 'front', 'back', 'front_ratio', 'back_ratio']

        result = {
            'success': 0,
            'failed': 0,
            'total_records': 0,
            'details': {},
            'errors': []
        }

        total = len(stock_list)
        normalized_start, normalized_end = self._normalize_time_range(period, start_time, end_time)

        for idx, stock_code in enumerate(stock_list, 1):
            try:
                # 更新进度
                if progress_callback:
                    progress_callback(idx, total, stock_code)

                logging.info(f"[{idx}/{total}] 正在导入 {stock_code} {period} 数据...")

                # 处理 tick 数据（不需要复权）
                if period == 'tick':
                    records = self._import_tick_data(stock_code, normalized_start, normalized_end)
                    result['details'][stock_code] = records
                    result['total_records'] += records
                    if records > 0:
                        result['success'] += 1
                    else:
                        logging.warning(f"{stock_code} {period} 数据为空")
                        result['failed'] += 1
                        result['errors'].append(f"{stock_code}: no data")
                else:
                    # 处理 K 线数据（需要各种复权类型）
                    records = self._import_kline_data(
                        stock_code, period, normalized_start, normalized_end, dividend_types
                    )
                    result['details'][stock_code] = records
                    result['total_records'] += records
                    if records > 0:
                        result['success'] += 1
                    else:
                        logging.warning(f"{stock_code} {period} 数据为空")
                        result['failed'] += 1
                        result['errors'].append(f"{stock_code}: no data")

            except Exception as e:
                logging.error(f"导入 {stock_code} 失败: {e}")
                result['failed'] += 1
                result['errors'].append(f"{stock_code}: {str(e)}")

        return result

    def _import_tick_data(
        self,
        stock_code: str,
        start_time: str,
        end_time: str
    ) -> int:
        """
        导入 tick 数据

        Returns:
            int: 导入的记录数
        """
        # 从 miniQMT 读取 tick 数据
        kwargs = {
            'field_list': [],  # 空列表表示所有字段
            'stock_list': [stock_code],
            'period': 'tick',
            'start_time': start_time,
            'end_time': end_time,
            'dividend_type': 'none',
            'fill_data': False
        }

        # 如果指定了 miniQMT 路径，添加到参数中
        if self.miniQMT_path:
            kwargs['data_dir'] = self.miniQMT_path

        data_dict = get_local_data(**kwargs)

        if not data_dict or stock_code not in data_dict:
            logging.warning(f"未获取到 {stock_code} 的 tick 数据")
            return 0

        df = data_dict[stock_code]

        if df is None or df.empty:
            logging.warning(f"{stock_code} tick 数据为空")
            return 0

        # 写入 DuckDB
        count = self.manager.save_tick_data(df, stock_code)

        logging.info(f"  ✓ {stock_code} tick: {count} 条记录")
        return count

    def _import_kline_data(
        self,
        stock_code: str,
        period: str,
        start_time: str,
        end_time: str,
        dividend_types: List[str]
    ) -> int:
        """
        导入 K 线数据（包含多种复权类型）

        处理流程:
        1. 读取不复权数据作为基准（包含 time, open, high, low, close, volume, amount 等）
        2. 读取各种复权类型的数据，提取复权价格字段
        3. 将所有复权字段合并到基准 DataFrame
        4. 写入 DuckDB（save_kline 会自动处理所有字段）

        Returns:
            int: 导入的记录数
        """
        # 先获取不复权数据作为基准
        df_base = self._read_kline_from_miniQMT(
            stock_code, period, start_time, end_time, 'none'
        )

        if df_base is None or df_base.empty:
            logging.warning(f"{stock_code} {period} 基础数据为空")
            return 0

        # 准备合并所有复权数据的 DataFrame
        df_merged = df_base.copy()

        # 确保有 time 列（如果是索引，需要转为列）
        if 'time' not in df_merged.columns:
            if isinstance(df_merged.index, pd.DatetimeIndex):
                df_merged['time'] = df_merged.index
            else:
                # 尝试将索引转换为时间
                df_merged['time'] = pd.to_datetime(df_merged.index)

        # 获取其他复权类型的数据并合并
        # 优化: 将 df_merged 以 time 为索引，一次 set_index 完成所有合并
        has_time_col = 'time' in df_merged.columns
        if has_time_col:
            df_merged = df_merged.set_index('time')

        for div_type in dividend_types:
            if div_type == 'none':
                continue  # 基础数据已经有了

            df_adj = self._read_kline_from_miniQMT(
                stock_code, period, start_time, end_time, div_type
            )

            if df_adj is None or df_adj.empty:
                logging.warning(f"  未获取到 {stock_code} {period} {div_type} 复权数据")
                for field in ['open', 'high', 'low', 'close']:
                    df_merged[f'{field}_{div_type}'] = pd.NA
                continue

            # 确保复权数据也有 time 列或索引
            if 'time' not in df_adj.columns:
                if isinstance(df_adj.index, pd.DatetimeIndex):
                    df_adj['time'] = df_adj.index
                else:
                    df_adj['time'] = pd.to_datetime(df_adj.index)

            # 优化: 对 df_adj 也只做一次 set_index，然后一次性复制所有 4 个字段
            if 'time' in df_adj.columns:
                adj_indexed = df_adj.set_index('time')
            else:
                adj_indexed = df_adj

            for field in ['open', 'high', 'low', 'close']:
                if field in adj_indexed.columns:
                    df_merged[f'{field}_{div_type}'] = adj_indexed[field]

        # 恢复 time 列
        if has_time_col:
            df_merged = df_merged.reset_index()

        # 写入 DuckDB
        # save_kline 会自动处理所有复权字段（open_front, close_front 等）
        count = self.manager.save_kline_data(df_merged, stock_code, period, dividend_type='none', skip_metadata=True)

        return count

    def _read_kline_from_miniQMT(
        self,
        stock_code: str,
        period: str,
        start_time: str,
        end_time: str,
        dividend_type: str
    ) -> Optional[pd.DataFrame]:
        """
        从 miniQMT 读取 K 线数据

        Returns:
            DataFrame 或 None
        """
        kwargs = {
            'field_list': [],  # 空列表表示所有字段
            'stock_list': [stock_code],
            'period': period,
            'start_time': start_time,
            'end_time': end_time,
            'dividend_type': dividend_type,
            'fill_data': False
        }

        # 如果指定了 miniQMT 路径，添加到参数中
        if self.miniQMT_path:
            kwargs['data_dir'] = self.miniQMT_path

        try:
            data_dict = get_local_data(**kwargs)

            if not data_dict:
                return None

            df = None
            if stock_code in data_dict and isinstance(data_dict.get(stock_code), pd.DataFrame):
                df = data_dict[stock_code]
            else:
                field_frames = {}
                sample_frame = None
                for field, frame in data_dict.items():
                    if not isinstance(frame, pd.DataFrame):
                        continue
                    if stock_code not in frame.index:
                        continue
                    if sample_frame is None:
                        sample_frame = frame
                    field_frames[field] = frame.loc[stock_code]

                if sample_frame is None or not field_frames:
                    return None

                time_values = sample_frame.columns
                if isinstance(time_values, pd.DatetimeIndex):
                    time_index = time_values
                else:
                    time_arr = np.asarray(time_values)
                    if np.issubdtype(time_arr.dtype, np.number):
                        time_series = pd.Series(time_arr).dropna()
                        if time_series.empty:
                            time_index = pd.to_datetime(time_arr, errors='coerce')
                        else:
                            sample_val = int(abs(time_series.iloc[0]))
                            digits = len(str(sample_val))
                            if digits == 8:
                                time_index = pd.to_datetime(time_arr.astype('int64').astype(str), format='%Y%m%d', errors='coerce')
                            elif digits == 12:
                                time_index = pd.to_datetime(time_arr.astype('int64').astype(str), format='%Y%m%d%H%M', errors='coerce')
                            elif digits == 14:
                                time_index = pd.to_datetime(time_arr.astype('int64').astype(str), format='%Y%m%d%H%M%S', errors='coerce')
                            else:
                                max_abs = float(np.nanmax(np.abs(time_arr))) if time_arr.size else 0.0
                                if max_abs > 1e14:
                                    unit = 'ns'
                                elif max_abs > 1e11:
                                    unit = 'ms'
                                else:
                                    unit = 's'
                                time_index = pd.to_datetime(time_arr, unit=unit, errors='coerce') + pd.Timedelta(hours=8)
                    else:
                        time_index = pd.to_datetime(time_arr, errors='coerce')

                df = pd.DataFrame({k: v.values for k, v in field_frames.items()}, index=time_index)

            # 检查索引是否是时间索引
            if not isinstance(df.index, pd.DatetimeIndex):
                # 尝试将索引转换为 datetime
                if df.index.dtype in ['int64', 'float64']:
                    # 可能是毫秒时间戳
                    df.index = pd.to_datetime(df.index, unit='ms') + pd.Timedelta(hours=8)
                elif df.index.dtype == 'object':
                    # 可能是字符串格式的日期
                    df.index = pd.to_datetime(df.index)

            # 确保有 time 列
            if 'time' not in df.columns:
                df['time'] = df.index

            return df

        except Exception as e:
            logging.error(f"读取 {stock_code} {period} {dividend_type} 数据失败: {e}")
            return None


def import_from_miniQMT(
    stock_list: List[str],
    period: str,
    start_time: str,
    end_time: str,
    duckdb_root: str,
    miniQMT_path: str = None,
    dividend_types: List[str] = None,
    progress_callback: Optional[Callable] = None
) -> dict:
    """
    从 miniQMT 导入数据到 DuckDB（便捷函数）

    Args:
        stock_list: 股票代码列表
        period: 数据周期 ('tick', '1m', '5m', '1d')
        start_time: 开始时间 'YYYYMMDD'
        end_time: 结束时间 'YYYYMMDD'
        duckdb_root: DuckDB 数据根目录
        miniQMT_path: miniQMT 用户数据路径（可选）
        dividend_types: 复权类型列表（可选）
        progress_callback: 进度回调函数（可选）

    Returns:
        dict: 导入结果统计

    Example:
        >>> result = import_from_miniQMT(
        ...     stock_list=['000001.SZ', '600000.SH'],
        ...     period='1d',
        ...     start_time='20240101',
        ...     end_time='20241231',
        ...     duckdb_root='I:/khData'
        ... )
        >>> print(f"成功: {result['success']}, 失败: {result['failed']}")
    """
    importer = MiniQMTImporter(duckdb_root, miniQMT_path)
    return importer.import_stock_data(
        stock_list=stock_list,
        period=period,
        start_time=start_time,
        end_time=end_time,
        dividend_types=dividend_types,
        progress_callback=progress_callback
    )
