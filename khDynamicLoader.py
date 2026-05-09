# coding: utf-8
"""
动态数据加载器模块

功能：
1. 按时段分批加载历史数据，降低内存占用
2. 自动清理已用完的数据释放内存
3. 支持不同数据周期的智能分段策略
4. 支持 xtdata、DuckDB、DolphinDB 等数据源（由 khDataSource 统一调度）

作者: 看海量化
版本: V1.1.0
"""

import datetime
import logging
import gc
from typing import Dict, List, Optional, Tuple
import pandas as pd

try:
    from xtquant import xtdata
except ImportError:
    xtdata = None
    logging.warning("xtquant模块未安装，动态加载器将仅支持DuckDB数据源")

# 导入数据源管理器
try:
    from khDataSource import get_data_source_manager
except ImportError:
    get_data_source_manager = None
    logging.warning("khDataSource模块未导入，动态加载器将使用默认xtdata")


class DynamicDataLoader:
    """动态数据加载器

    按时段分批加载回测数据，降低内存占用。
    支持按天分段，自动管理数据生命周期。

    使用示例:
        loader = DynamicDataLoader(
            config=config,
            stock_codes=['000001.SZ', '600000.SH'],
            data_period='1m',
            start_date='20240101',
            end_date='20241231',
            chunk_size=5
        )

        # 在回测主循环中
        for current_time in all_times:
            chunk_data = loader.ensure_data_loaded(current_time)
            # ... 使用数据

        # 回测结束清理
        loader.cleanup()
    """

    # 不同数据周期的默认分段策略（交易日数量）
    # 默认都设为1天，实现真正的边回测边加载，用完即释放
    DEFAULT_CHUNK_STRATEGIES = {
        'tick': 1,     # tick数据每1天加载
        '1m': 1,       # 1分钟数据每1天加载
        '5m': 1,       # 5分钟数据每1天加载
        '15m': 1,      # 15分钟数据每1天加载
        '30m': 1,      # 30分钟数据每1天加载
        '1h': 1,       # 1小时数据每1天加载
        '1d': 1,       # 日线数据每1天加载
    }

    def __init__(self,
                 config,
                 stock_codes: List[str],
                 data_period: str,
                 start_date: str,
                 end_date: str,
                 enabled: bool = True,
                 chunk_size: int = None,
                 field_list: List[str] = None,
                 dividend_type: str = 'front',
                 tools = None,
                 callback = None):
        """初始化动态数据加载器

        Args:
            config: KhConfig配置对象
            stock_codes: 股票代码列表
            data_period: 数据周期 (tick/1m/5m/1d等)
            start_date: 回测开始日期 (YYYYMMDD格式)
            end_date: 回测结束日期 (YYYYMMDD格式)
            enabled: 是否启用动态加载
            chunk_size: 分段大小（交易日数量），None则使用默认策略
            field_list: 数据字段列表
            dividend_type: 复权类型
            tools: KhQuTools实例（用于判断交易日）
            callback: 日志回调对象（trader_callback）
        """
        self.config = config
        self.stock_codes = stock_codes
        self.data_period = data_period
        self.start_date = start_date
        self.end_date = end_date
        self.enabled = enabled
        self.field_list = field_list or ['time', 'open', 'high', 'low', 'close', 'volume']
        self.dividend_type = dividend_type
        self.tools = tools
        self.callback = callback

        # 确保field_list中包含必要字段
        if 'time' not in self.field_list:
            self.field_list = ['time'] + self.field_list
        if 'close' not in self.field_list:
            self.field_list.append('close')

        # 确定分段大小
        if chunk_size is not None and chunk_size > 0:
            self.chunk_size = chunk_size
        else:
            # 使用默认策略（默认1天）
            self.chunk_size = self.DEFAULT_CHUNK_STRATEGIES.get(data_period, 1)

        # 数据状态
        self.loaded_chunks: Dict[int, Dict[str, pd.DataFrame]] = {}  # chunk_idx -> {code: DataFrame}
        self.current_chunk_idx: int = -1
        self.time_segments: List[Tuple[str, str]] = []  # [(start_date, end_date), ...]
        self.trading_days: List[str] = []  # 所有交易日列表 (YYYYMMDD格式)

        # 初始化时间分段
        self._init_time_segments()

        self._log(f"动态数据加载器初始化完成: enabled={enabled}, chunk_size={self.chunk_size}天, "
                  f"period={data_period}, 总分段数={len(self.time_segments)}, 交易日数={len(self.trading_days)}")

    def _log(self, message: str, level: str = "INFO"):
        """输出日志

        Args:
            message: 日志消息
            level: 日志级别 (INFO/WARNING/ERROR)
        """
        full_message = f"[动态加载] {message}"
        if self.callback and hasattr(self.callback, 'gui'):
            logging.log(getattr(logging, level.upper(), logging.INFO), full_message)
        else:
            print(f"[{level}] {full_message}")

    def _init_time_segments(self):
        """初始化时间分段列表

        将回测时段按chunk_size个交易日分成多个分段
        """
        # 解析日期
        try:
            start = datetime.datetime.strptime(self.start_date, "%Y%m%d").date()
            end = datetime.datetime.strptime(self.end_date, "%Y%m%d").date()
        except ValueError as e:
            self._log(f"日期解析失败: {e}", "ERROR")
            return

        # 获取所有交易日
        current = start
        self.trading_days = []

        while current <= end:
            date_str = current.strftime("%Y-%m-%d")
            date_str_compact = current.strftime("%Y%m%d")

            is_trading_day = False
            if self.tools and hasattr(self.tools, 'is_trade_day'):
                # 使用KhQuTools判断交易日
                is_trading_day = self.tools.is_trade_day(date_str)
            else:
                # 简单判断：非周末即为交易日（不考虑节假日）
                is_trading_day = current.weekday() < 5

            if is_trading_day:
                self.trading_days.append(date_str_compact)

            current += datetime.timedelta(days=1)

        # 按chunk_size分段
        self.time_segments = []
        for i in range(0, len(self.trading_days), self.chunk_size):
            segment_days = self.trading_days[i:i + self.chunk_size]
            if segment_days:
                self.time_segments.append((segment_days[0], segment_days[-1]))

        if self.time_segments:
            self._log(f"时间分段完成: {len(self.time_segments)}个分段, "
                     f"首段={self.time_segments[0]}, 末段={self.time_segments[-1]}")

    def load_all_at_once(self) -> Dict[str, pd.DataFrame]:
        """一次性加载所有数据（用于非动态加载模式或向后兼容）

        Returns:
            Dict[str, pd.DataFrame]: {股票代码: DataFrame}
        """
        self._log("传统模式：一次性加载所有数据")
        return self._load_data_for_period(self.start_date, self.end_date)

    def load_chunk(self, chunk_idx: int) -> Dict[str, pd.DataFrame]:
        """加载指定分段的数据

        Args:
            chunk_idx: 分段索引 (从0开始)

        Returns:
            Dict[str, pd.DataFrame]: {股票代码: DataFrame}
        """
        if chunk_idx < 0 or chunk_idx >= len(self.time_segments):
            self._log(f"无效的分段索引: {chunk_idx} (有效范围: 0-{len(self.time_segments)-1})", "WARNING")
            return {}

        # 检查是否已加载
        if chunk_idx in self.loaded_chunks:
            return self.loaded_chunks[chunk_idx]

        segment = self.time_segments[chunk_idx]
        self._log(f"加载分段 {chunk_idx + 1}/{len(self.time_segments)}: {segment[0]} ~ {segment[1]}")

        data = self._load_data_for_period(segment[0], segment[1])
        self.loaded_chunks[chunk_idx] = data
        self.current_chunk_idx = chunk_idx

        # 统计加载的数据量
        total_rows = sum(len(df) for df in data.values() if isinstance(df, pd.DataFrame))
        self._log(f"分段 {chunk_idx + 1} 加载完成: {len(data)}只股票, {total_rows}条数据")

        return data

    def _load_data_for_period(self, start: str, end: str) -> Dict[str, pd.DataFrame]:
        """加载指定时间段的数据

        Args:
            start: 开始日期 (YYYYMMDD)
            end: 结束日期 (YYYYMMDD)

        Returns:
            Dict[str, pd.DataFrame]: {股票代码: DataFrame}
        """
        # 优先使用全局数据源管理器
        data_source_mgr = None
        if get_data_source_manager is not None:
            data_source_mgr = get_data_source_manager()

        # 如果没有数据源管理器，回退到xtdata
        if data_source_mgr is None:
            if xtdata is None:
                self._log("xtdata模块不可用且无数据源管理器，无法加载数据", "ERROR")
                return {}
            # 使用xtdata
            return self._load_data_with_xtdata(start, end)

        # 使用数据源管理器
        historical_data = {}

        for code in self.stock_codes:
            try:
                data = data_source_mgr.get_market_data_ex(
                    field_list=self.field_list,
                    stock_list=[code],
                    period=self.data_period,
                    start_time=start,
                    end_time=end,
                    dividend_type=self.dividend_type,
                    fill_data=True
                )

                if data and code in data:
                    df = data[code]
                    if isinstance(df, pd.DataFrame) and len(df) > 0:
                        historical_data[code] = df

            except Exception as e:
                self._log(f"加载 {code} 数据失败: {str(e)}", "ERROR")

        return historical_data

    def _load_data_with_xtdata(self, start: str, end: str) -> Dict[str, pd.DataFrame]:
        """使用xtdata加载数据（后备方法）

        Args:
            start: 开始日期 (YYYYMMDD)
            end: 结束日期 (YYYYMMDD)

        Returns:
            Dict[str, pd.DataFrame]: {股票代码: DataFrame}
        """
        historical_data = {}

        for code in self.stock_codes:
            try:
                data = xtdata.get_market_data_ex(
                    field_list=self.field_list,
                    stock_list=[code],
                    period=self.data_period,
                    start_time=start,
                    end_time=end,
                    dividend_type=self.dividend_type,
                    fill_data=True
                )

                if data and code in data:
                    df = data[code]
                    if isinstance(df, pd.DataFrame) and len(df) > 0:
                        historical_data[code] = df

            except Exception as e:
                self._log(f"加载 {code} 数据失败: {str(e)}", "ERROR")

        return historical_data

    def unload_chunk(self, chunk_idx: int):
        """卸载指定分段的数据，释放内存

        Args:
            chunk_idx: 分段索引
        """
        if chunk_idx in self.loaded_chunks:
            # 计算释放的内存大小
            chunk_size_mb = sum(
                df.memory_usage(deep=True).sum()
                for df in self.loaded_chunks[chunk_idx].values()
                if isinstance(df, pd.DataFrame)
            ) / (1024 * 1024)

            self._log(f"卸载分段 {chunk_idx + 1}: 释放约 {chunk_size_mb:.2f} MB")

            del self.loaded_chunks[chunk_idx]
            gc.collect()  # 强制垃圾回收

    def get_chunk_for_time(self, current_time) -> int:
        """获取指定时间点对应的分段索引

        Args:
            current_time: 时间点（时间戳或日期字符串）

        Returns:
            int: 分段索引，-1表示未找到
        """
        # 转换时间为日期字符串 (YYYYMMDD)
        current_date = self._time_to_date_str(current_time)

        if not current_date:
            return -1

        for idx, (start, end) in enumerate(self.time_segments):
            if start <= current_date <= end:
                return idx

        return -1

    def _time_to_date_str(self, current_time) -> str:
        """将时间转换为日期字符串 (YYYYMMDD)

        Args:
            current_time: 时间戳(int/float)或日期字符串

        Returns:
            str: 日期字符串 (YYYYMMDD格式)
        """
        try:
            if isinstance(current_time, (int, float)):
                # 时间戳处理
                if current_time > 1e10:
                    # 毫秒级时间戳
                    dt = datetime.datetime.fromtimestamp(current_time / 1000)
                else:
                    # 秒级时间戳
                    dt = datetime.datetime.fromtimestamp(current_time)
                return dt.strftime("%Y%m%d")
            else:
                # 假设是字符串，取前8位
                return str(current_time)[:8].replace("-", "")
        except Exception:
            return ""

    def ensure_data_loaded(self, current_time) -> Dict[str, pd.DataFrame]:
        """确保当前时间点的数据已加载

        这是主要的数据获取接口，会自动：
        1. 检查当前时间所属分段
        2. 加载所需分段（如果未加载）
        3. 卸载已完成的旧分段（释放内存）- 只保留当前分段

        Args:
            current_time: 当前时间点

        Returns:
            Dict[str, pd.DataFrame]: 当前分段的数据
        """
        chunk_idx = self.get_chunk_for_time(current_time)

        if chunk_idx < 0:
            return {}

        # 如果当前分段未加载，加载它
        if chunk_idx not in self.loaded_chunks:
            self.load_chunk(chunk_idx)

        # 检查是否切换了分段
        if chunk_idx != self.current_chunk_idx:
            old_chunk = self.current_chunk_idx
            self.current_chunk_idx = chunk_idx

            # 卸载旧分段（只保留当前分段，释放所有其他分段）
            if old_chunk >= 0:
                for i in list(self.loaded_chunks.keys()):
                    if i != chunk_idx:  # 只保留当前分段
                        self.unload_chunk(i)

        return self.loaded_chunks.get(chunk_idx, {})

    def get_all_times_for_chunk(self, chunk_idx: int) -> List:
        """获取指定分段的所有时间点

        Args:
            chunk_idx: 分段索引

        Returns:
            List: 时间点列表
        """
        chunk_data = self.load_chunk(chunk_idx)
        all_times = []

        for code, df in chunk_data.items():
            if isinstance(df, pd.DataFrame) and 'time' in df.columns:
                times = df['time'].values.tolist()
                all_times.extend(times)

        # 去重并排序
        return sorted(list(set(all_times)))

    def get_all_times(self) -> List:
        """获取所有时间点（用于主循环）

        优化策略：
        - 日线数据：直接根据交易日列表生成时间戳，不需要加载数据
        - 分钟数据：只加载第一个分段获取时间格式，然后推算其他分段的时间点
        - 这样可以大大减少初始化时的数据加载量

        Returns:
            List: 所有时间点列表（已去重排序）
        """
        # 对于日线数据，可以直接根据交易日生成时间戳，不需要加载数据
        if self.data_period == '1d':
            all_times = []
            for date_str in self.trading_days:
                # 日线数据的时间戳通常是当天0点或收盘时间
                # 转换为毫秒级时间戳
                try:
                    dt = datetime.datetime.strptime(date_str, "%Y%m%d")
                    timestamp = int(dt.timestamp() * 1000)  # 毫秒级时间戳
                    all_times.append(timestamp)
                except Exception as e:
                    self._log(f"日期转换失败 {date_str}: {e}", "WARNING")

            self._log(f"获取所有时间点完成（日线优化模式）: 共 {len(all_times)} 个时间点")
            return sorted(all_times)

        # 对于分钟级数据，需要加载第一个分段来确定准确的时间点格式
        # 然后可以推算后续分段的时间点
        all_times = []

        # 加载第一个分段以获取时间格式示例
        first_chunk = self.load_chunk(0)

        if not first_chunk:
            self._log("无法加载第一个分段", "WARNING")
            return []

        # 获取第一个分段的时间点
        sample_code = list(first_chunk.keys())[0]
        if 'time' in first_chunk[sample_code].columns:
            first_chunk_times = first_chunk[sample_code]['time'].values.tolist()
            all_times.extend(first_chunk_times)

        # 如果只有一个分段，直接返回
        if len(self.time_segments) == 1:
            self._log(f"获取所有时间点完成: 共 {len(all_times)} 个时间点（单分段）")
            return sorted(list(set(all_times)))

        # 对于多分段情况，尝试推算时间点而不是加载数据
        # 计算第一个分段每天的时间点数量
        first_segment_days = set()
        times_per_day = {}
        for t in first_chunk_times:
            if isinstance(t, (int, float)):
                if t > 1e10:
                    dt = datetime.datetime.fromtimestamp(t / 1000)
                else:
                    dt = datetime.datetime.fromtimestamp(t)
                day_str = dt.strftime("%Y%m%d")
                first_segment_days.add(day_str)
                if day_str not in times_per_day:
                    times_per_day[day_str] = []
                # 记录每天的时间偏移（相对于0点的毫秒数）
                day_start = datetime.datetime(dt.year, dt.month, dt.day)
                offset = int((dt - day_start).total_seconds() * 1000)
                times_per_day[day_str].append(offset)

        # 获取一天内的典型时间偏移模式（用第一天的模式）
        typical_day = list(times_per_day.keys())[0] if times_per_day else None
        typical_offsets = sorted(times_per_day.get(typical_day, [])) if typical_day else []

        if typical_offsets:
            # 使用推算模式：根据交易日和每天的时间偏移生成时间点
            self._log(f"使用时间推算模式: 每天 {len(typical_offsets)} 个时间点")

            # 为后续分段的每个交易日生成时间点
            for idx in range(1, len(self.time_segments)):
                segment = self.time_segments[idx]
                # 获取该分段内的交易日
                segment_days = [d for d in self.trading_days
                               if segment[0] <= d <= segment[1]]

                for day_str in segment_days:
                    try:
                        day_dt = datetime.datetime.strptime(day_str, "%Y%m%d")
                        day_start_ts = int(day_dt.timestamp() * 1000)
                        for offset in typical_offsets:
                            all_times.append(day_start_ts + offset)
                    except Exception:
                        pass

            # 卸载第一个分段
            self.unload_chunk(0)
        else:
            # 回退到原始方法：逐个加载分段
            self._log("无法使用推算模式，回退到逐个加载")
            for idx in range(1, len(self.time_segments)):
                chunk_data = self.load_chunk(idx)

                for code, df in chunk_data.items():
                    if isinstance(df, pd.DataFrame) and 'time' in df.columns:
                        times = df['time'].values.tolist()
                        all_times.extend(times)
                        break

                # 立即卸载
                self.unload_chunk(idx)

            # 也卸载第一个分段
            if 0 in self.loaded_chunks:
                self.unload_chunk(0)

        # 去重并排序
        all_times = sorted(list(set(all_times)))

        self._log(f"获取所有时间点完成: 共 {len(all_times)} 个时间点")
        return all_times

    def cleanup(self):
        """清理所有数据，释放内存

        应在回测结束时调用
        """
        self._log("清理所有已加载数据...")

        total_size_mb = sum(
            sum(df.memory_usage(deep=True).sum() for df in chunk.values() if isinstance(df, pd.DataFrame))
            for chunk in self.loaded_chunks.values()
        ) / (1024 * 1024)

        self.loaded_chunks.clear()
        self.current_chunk_idx = -1
        gc.collect()

        self._log(f"清理完成，释放约 {total_size_mb:.2f} MB 内存")

    def get_memory_stats(self) -> Dict:
        """获取内存使用统计

        Returns:
            Dict: 内存统计信息
        """
        total_size = 0
        chunk_sizes = {}

        for chunk_idx, data in self.loaded_chunks.items():
            chunk_size = 0
            for code, df in data.items():
                if isinstance(df, pd.DataFrame):
                    chunk_size += df.memory_usage(deep=True).sum()
            chunk_sizes[chunk_idx] = chunk_size
            total_size += chunk_size

        return {
            'total_mb': total_size / (1024 * 1024),
            'loaded_chunks': len(self.loaded_chunks),
            'total_chunks': len(self.time_segments),
            'current_chunk': self.current_chunk_idx,
            'chunk_sizes_mb': {k: v / (1024 * 1024) for k, v in chunk_sizes.items()}
        }

    def get_segment_info(self) -> List[Dict]:
        """获取所有分段信息

        Returns:
            List[Dict]: 分段信息列表
        """
        return [
            {
                'index': idx,
                'start': segment[0],
                'end': segment[1],
                'loaded': idx in self.loaded_chunks
            }
            for idx, segment in enumerate(self.time_segments)
        ]
