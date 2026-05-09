# -*- coding: utf-8 -*-
"""
DuckDB数据管理器

管理所有股票的数据存储，提供统一的读写接口
支持自定义数据存储路径
"""

import os
import threading
import logging
import time
from typing import Dict, List, Optional, Callable
from datetime import datetime

import duckdb
import pandas as pd

from .config import DuckDBConfig
from .stock_db import StockDB


class DuckDBManager:
    """
    DuckDB数据管理器
    
    管理所有股票的数据存储，提供统一的读写接口
    使用单例模式（可通过reset_instance重置）
    """
    
    _instance = None
    _lock = threading.Lock()
    
    def __new__(cls, *args, **kwargs):
        """单例模式"""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance
    
    @classmethod
    def reset_instance(cls):
        """重置单例实例（用于切换数据目录）"""
        with cls._lock:
            if cls._instance is not None:
                # 先关闭所有连接
                try:
                    cls._instance.close_all()
                except Exception as e:
                    logging.warning(f"关闭连接时出错: {e}")

                # 标记为未初始化
                cls._instance._initialized = False

                # 清除所有属性，确保完全释放
                cls._instance._stock_dbs = {}
                cls._instance._metadata_conn = None

            # 重置单例为 None
            cls._instance = None

            # 强制垃圾回收
            import gc
            gc.collect()
    
    def __init__(self, data_root: str = None, config: DuckDBConfig = None, max_connections: int = 100):
        """
        初始化DuckDB管理器
        
        Args:
            data_root: 数据存储根目录，默认 './stock_data'
            config: 配置对象
            max_connections: 最大连接数限制，默认100。回测场景建议100，数据补充场景建议20
        """
        if self._initialized:
            return
        
        # 加载配置
        self.config = config or DuckDBConfig()
        
        # 设置数据根目录（优先使用参数）
        if data_root:
            self.data_root = os.path.abspath(data_root)
            self.config.data_root = self.data_root
        else:
            self.data_root = os.path.abspath(self.config.data_root)
        
        # 确保目录存在
        os.makedirs(self.data_root, exist_ok=True)
        for market in ['SH', 'SZ', 'BJ']:
            os.makedirs(os.path.join(self.data_root, market), exist_ok=True)
        
        # 保存配置
        self.config.save()
        
        # 股票数据库连接池
        self._stock_dbs: Dict[str, StockDB] = {}
        self._db_lock = threading.Lock()
        self._max_connections = max_connections  # 最大连接数限制（降低以减少内存占用和线程竞争）
        self._connection_access_time: Dict[str, float] = {}  # 记录每个连接的最后访问时间
        
        # 元数据库
        self._metadata_conn: Optional[duckdb.DuckDBPyConnection] = None
        self._init_metadata_db()
        
        self._initialized = True
        logging.info(f"DuckDBManager 初始化完成，数据目录: {self.data_root}")
    
    def _init_metadata_db(self):
        """初始化元数据库"""
        metadata_path = os.path.join(self.data_root, 'metadata.db')
        self._metadata_conn = duckdb.connect(metadata_path)

        # 创建股票列表表
        self._metadata_conn.execute("""
            CREATE TABLE IF NOT EXISTS stock_list (
                stock_code    VARCHAR PRIMARY KEY,
                stock_name    VARCHAR,
                market        VARCHAR,
                has_1d        BOOLEAN DEFAULT FALSE,
                has_1m        BOOLEAN DEFAULT FALSE,
                has_5m        BOOLEAN DEFAULT FALSE,
                has_tick      BOOLEAN DEFAULT FALSE,
                last_sync     TIMESTAMP,
                update_time   TIMESTAMP
            )
        """)

        # 创建同步日志表（使用序列自增）
        self._metadata_conn.execute("""
            CREATE SEQUENCE IF NOT EXISTS sync_log_seq START 1
        """)

        self._metadata_conn.execute("""
            CREATE TABLE IF NOT EXISTS sync_log (
                id            INTEGER DEFAULT nextval('sync_log_seq'),
                stock_code    VARCHAR,
                period        VARCHAR,
                records_count INTEGER,
                sync_status   VARCHAR,
                error_message VARCHAR,
                sync_time     TIMESTAMP
            )
        """)
    
    def get_stock_db(self, stock_code: str) -> StockDB:
        """获取股票数据库实例（带连接池限制，驱逐close在锁外执行）"""
        to_close = None  # 被驱逐的连接，在锁外关闭
        with self._db_lock:
            # 如果连接已存在,更新访问时间并返回
            if stock_code in self._stock_dbs:
                self._connection_access_time[stock_code] = time.time()
                return self._stock_dbs[stock_code]

            # 如果超过最大连接数,从字典中移除最久未使用的连接（锁外关闭）
            if len(self._stock_dbs) >= self._max_connections:
                if self._connection_access_time:
                    oldest_code = min(self._connection_access_time.items(), key=lambda x: x[1])[0]
                    to_close = self._stock_dbs.pop(oldest_code, None)
                    self._connection_access_time.pop(oldest_code, None)

            # 创建新连接
            self._stock_dbs[stock_code] = StockDB(stock_code, self.data_root)
            self._connection_access_time[stock_code] = time.time()

            result = self._stock_dbs[stock_code]

        # 在锁外关闭被驱逐的连接（conn.close耗时~240ms，不阻塞其他线程）
        if to_close is not None:
            try:
                to_close.close(skip_checkpoint=True)
            except Exception:
                pass

        return result
    
    # ============ 数据写入接口 ============

    def save_kline_data(
        self,
        df: pd.DataFrame,
        stock_code: str,
        period: str,
        dividend_type: str = 'none',
        skip_metadata: bool = False
    ) -> int:
        """
        保存K线数据

        Args:
            df: K线数据
            stock_code: 股票代码
            period: 周期类型 ('1d', '1m', '5m', 'tick')
            dividend_type: 复权类型
            skip_metadata: 批量导入时跳过逐条元数据更新

        Returns:
            写入记录数
        """
        stock_db = self.get_stock_db(stock_code)

        # 根据周期类型调用不同的保存方法
        if period == 'tick':
            records = stock_db.save_tick(df)
        else:
            records = stock_db.save_kline(df, period, dividend_type)

        # 更新元数据（批量导入时跳过，结束后统一扫描更新）
        if records > 0 and not skip_metadata:
            self._update_stock_metadata(stock_code, period)
            self._log_sync(stock_code, period, records, 'success')

        return records

    def save_tick_data(
        self,
        df: pd.DataFrame,
        stock_code: str
    ) -> int:
        """
        保存Tick数据

        Args:
            df: Tick数据
            stock_code: 股票代码

        Returns:
            写入记录数
        """
        return self.save_kline_data(df, stock_code, 'tick')

    def batch_save_kline(
        self,
        data_dict: Dict[str, pd.DataFrame],
        period: str,
        dividend_type: str = 'none',
        progress_callback: Callable[[int], None] = None
    ) -> Dict[str, int]:
        """
        批量保存多只股票数据

        Args:
            data_dict: {stock_code: DataFrame}
            period: 周期类型
            dividend_type: 复权类型
            progress_callback: 进度回调函数，参数为百分比

        Returns:
            {stock_code: records_count}，-1表示失败
        """
        results = {}
        total = len(data_dict)

        for i, (stock_code, df) in enumerate(data_dict.items()):
            try:
                records = self.save_kline_data(df, stock_code, period, dividend_type)
                results[stock_code] = records

                # 释放DataFrame内存
                del df
            except Exception as e:
                logging.error(f"保存失败 {stock_code}: {e}")
                results[stock_code] = -1
                self._log_sync(stock_code, period, 0, 'failed', str(e))

            if progress_callback:
                progress_callback(int((i + 1) / total * 100))

            # v3.1.6: 减少清理频率，从每5个改为每20个
            # 每处理20只股票后，执行清理
            if (i + 1) % 20 == 0:
                # 关闭不活跃的连接
                self._cleanup_idle_connections(keep_recent=2)
                import gc
                gc.collect()

        return results

    # ============ 数据读取接口 ============

    def get_kline_data(
        self,
        stock_code: str,
        period: str,
        start_time: str = None,
        end_time: str = None,
        dividend_type: str = None,
        fields: List[str] = None
    ) -> pd.DataFrame:
        """读取单只股票K线数据"""
        stock_db = self.get_stock_db(stock_code)
        if period == 'tick':
            return stock_db.get_tick(start_time, end_time, fields)
        return stock_db.get_kline(period, start_time, end_time, dividend_type, fields)

    def get_tick_data(
        self,
        stock_code: str,
        start_time: str = None,
        end_time: str = None,
        fields: List[str] = None
    ) -> pd.DataFrame:
        """读取单只股票Tick数据"""
        stock_db = self.get_stock_db(stock_code)
        return stock_db.get_tick(start_time, end_time, fields)

    def get_kline_data_batch(
        self,
        stock_codes: List[str],
        period: str,
        start_time: str = None,
        end_time: str = None,
        dividend_type: str = None
    ) -> Dict[str, pd.DataFrame]:
        """批量读取多只股票数据"""
        results = {}
        for code in stock_codes:
            results[code] = self.get_kline_data(
                code, period, start_time, end_time, dividend_type
            )
        return results

    # ============ 元数据管理 ============

    def _update_stock_metadata(self, stock_code: str, period: str):
        """更新股票元数据 - v3.1.6 性能优化版本"""
        # 解析市场
        if '.' in stock_code:
            _, market = stock_code.split('.')
        else:
            market = 'SZ'

        period_col = f"has_{period}"
        now = datetime.now()

        try:
            # 检查连接是否有效
            if self._metadata_conn is None:
                self._init_metadata_db()
                if self._metadata_conn is None:
                    return

            # v3.1.6: 使用 INSERT OR REPLACE 替代 SELECT + UPDATE/INSERT
            # 大幅减少数据库操作次数，提升性能
            self._metadata_conn.execute(f"""
                INSERT OR REPLACE INTO stock_list (stock_code, market, {period_col}, last_sync, update_time)
                VALUES (?, ?, TRUE, ?, ?)
            """, [stock_code, market, now, now])

        except Exception as e:
            logging.warning(f"更新元数据失败 {stock_code} {period}: {e}")

    def _get_stock_name(self, stock_code: str) -> str:
        """获取股票名称"""
        try:
            # 优先从 khQTTools 获取（从本地股票列表文件）
            import sys
            import os
            parent_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            if parent_dir not in sys.path:
                sys.path.insert(0, parent_dir)
            import khQTTools
            name = khQTTools.get_stock_name(stock_code)
            if name:
                return name
        except Exception:
            pass

        # 备选：从 xtquant 获取
        try:
            from xtquant import xtdata
            instrument_detail = xtdata.get_instrument_detail(stock_code)
            if instrument_detail:
                return instrument_detail.get('InstrumentName', '')
        except Exception:
            pass

        return ''

    def batch_update_metadata(self, stock_period_pairs: list):
        """批量更新元数据 - 用于导入结束后统一刷新（事务批量写入）
        Args:
            stock_period_pairs: [(stock_code, period), ...] 列表
        """
        if not stock_period_pairs:
            return
        try:
            if self._metadata_conn is None:
                self._init_metadata_db()
                if self._metadata_conn is None:
                    return
            self._metadata_conn.execute("BEGIN TRANSACTION")
            try:
                for stock_code, period in stock_period_pairs:
                    self._update_stock_metadata(stock_code, period)
                self._metadata_conn.execute("COMMIT")
            except Exception:
                try:
                    self._metadata_conn.execute("ROLLBACK")
                except Exception:
                    pass
                raise
        except Exception as e:
            logging.warning(f"批量更新元数据失败: {e}")

    def _log_sync(self, stock_code: str, period: str, records: int,
                  status: str, error_msg: str = None):
        """记录同步日志"""
        try:
            now = datetime.now()
            self._metadata_conn.execute("""
                INSERT INTO sync_log (stock_code, period, records_count, sync_status, error_message, sync_time)
                VALUES (?, ?, ?, ?, ?, ?)
            """, [stock_code, period, records, status, error_msg, now])
        except Exception as e:
            logging.warning(f"记录同步日志失败: {e}")

    def get_all_stocks(self) -> List[Dict]:
        """返回 stock_list 元数据行列表（供 khDataSource 等使用）。"""
        if self._metadata_conn is None:
            self._init_metadata_db()
            if self._metadata_conn is None:
                return []
        try:
            df = self._metadata_conn.execute("SELECT * FROM stock_list").fetchdf()
            if df is None or df.empty:
                return []
            return df.to_dict("records")
        except Exception as e:
            logging.warning(f"get_all_stocks 失败: {e}")
            return []

    def get_available_stocks(self, period: str = None, market: str = None) -> List[str]:
        """
        获取有数据的股票列表

        Args:
            period: 周期筛选
            market: 市场筛选 ('SH', 'SZ', 'BJ')
        """
        if self._metadata_conn is None:
            self._init_metadata_db()
            if self._metadata_conn is None:
                logging.warning("元数据库连接无效，无法获取股票列表")
                return []
        sql = "SELECT stock_code FROM stock_list WHERE 1=1"
        params = []

        if period:
            period_col = f"has_{period}"
            sql += f" AND {period_col} = TRUE"

        if market:
            sql += " AND market = ?"
            params.append(market)

        sql += " ORDER BY stock_code"

        result = self._metadata_conn.execute(sql, params).fetchall()
        return [r[0] for r in result]

    def get_stock_info(self, stock_code: str) -> dict:
        """获取股票信息"""
        try:
            result = self._metadata_conn.execute("""
                SELECT * FROM stock_list WHERE stock_code = ?
            """, [stock_code]).fetchdf()

            if len(result) > 0:
                return result.iloc[0].to_dict()
        except:
            pass
        return {}

    def delete_stock_metadata(self, stock_code: str):
        """删除股票的元数据记录

        Args:
            stock_code: 股票代码
        """
        try:
            # 检查连接是否有效
            if self._metadata_conn is None:
                self._init_metadata_db()
                if self._metadata_conn is None:
                    logging.warning(f"元数据库连接无效，无法删除 {stock_code}")
                    return

            # 删除股票列表中的记录
            self._metadata_conn.execute("""
                DELETE FROM stock_list WHERE stock_code = ?
            """, [stock_code])

            # 删除同步日志中的记录
            self._metadata_conn.execute("""
                DELETE FROM sync_log WHERE stock_code = ?
            """, [stock_code])

            # 提交事务
            self._metadata_conn.commit()

            logging.info(f"已删除 {stock_code} 的元数据")

        except Exception as e:
            logging.error(f"删除元数据失败 {stock_code}: {e}")
            import traceback
            traceback.print_exc()

    # ============ 统计与维护 ============

    def get_statistics(self) -> Dict:
        """获取存储统计信息"""
        stats = {
            'data_root': self.data_root,
            'total_stocks': 0,
            'total_size_mb': 0,
            'markets': {},
            'by_period': {'1d': 0, '1m': 0, '5m': 0, 'tick': 0}
        }

        for market in ['SH', 'SZ', 'BJ']:
            market_dir = os.path.join(self.data_root, market)
            if os.path.exists(market_dir):
                files = [f for f in os.listdir(market_dir) if f.endswith('.db')]
                size_mb = sum(
                    os.path.getsize(os.path.join(market_dir, f))
                    for f in files
                ) / (1024 * 1024)

                stats['markets'][market] = {
                    'stocks': len(files),
                    'size_mb': round(size_mb, 2)
                }
                stats['total_stocks'] += len(files)
                stats['total_size_mb'] += size_mb

        # 统计各周期股票数量
        try:
            for period in ['1d', '1m', '5m', 'tick']:
                count = self._metadata_conn.execute(f"""
                    SELECT COUNT(*) FROM stock_list WHERE has_{period} = TRUE
                """).fetchone()[0]
                stats['by_period'][period] = count
        except:
            pass

        stats['total_size_mb'] = round(stats['total_size_mb'], 2)
        return stats

    def scan_and_update_metadata(self, progress_callback: Callable = None):
        """
        扫描数据目录并更新元数据

        优化版本：直接使用临时连接查询，避免缓存过多连接
        """
        total_files = 0
        processed = 0

        # 先统计总数
        for market in ['SH', 'SZ', 'BJ']:
            market_dir = os.path.join(self.data_root, market)
            if os.path.exists(market_dir):
                total_files += len([f for f in os.listdir(market_dir) if f.endswith('.db')])

        # 扫描并更新
        for market in ['SH', 'SZ', 'BJ']:
            market_dir = os.path.join(self.data_root, market)
            if not os.path.exists(market_dir):
                continue

            for filename in os.listdir(market_dir):
                if not filename.endswith('.db'):
                    continue

                code = filename[:-3]  # 去掉 .db
                stock_code = f"{code}.{market}"
                db_path = os.path.join(market_dir, filename)

                # 使用连接池获取数据库实例，避免锁冲突
                try:
                    stock_db = self.get_stock_db(stock_code)
                    conn = stock_db.conn

                    # 获取各周期数据数量
                    for period, table_name in [('1d', 'kline_1d'), ('1m', 'kline_1m'),
                                               ('5m', 'kline_5m'), ('tick', 'tick')]:
                        try:
                            count = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
                            if count > 0:
                                self._update_stock_metadata(stock_code, period)
                        except:
                            pass  # 表不存在

                except Exception as e:
                    logging.warning(f"扫描 {stock_code} 失败: {e}")

                processed += 1
                if progress_callback and total_files > 0:
                    progress_callback(int(processed / total_files * 100))

                # 每处理 20 个文件，执行一次垃圾回收
                if processed % 20 == 0:
                    import gc
                    gc.collect()

    def close_all(self):
        """关闭所有连接"""
        with self._db_lock:
            for stock_db in self._stock_dbs.values():
                stock_db.close()
            self._stock_dbs.clear()

        if self._metadata_conn:
            self._metadata_conn.close()
            self._metadata_conn = None

        logging.info("DuckDBManager 所有连接已关闭")

    def checkpoint_all(self):
        """对所有打开的连接执行CHECKPOINT，将WAL数据写入磁盘"""
        with self._db_lock:
            for stock_db in self._stock_dbs.values():
                stock_db.checkpoint()

    def checkpoint_and_close_all(self):
        """批量 checkpoint 并关闭所有股票DB连接，释放资源"""
        with self._db_lock:
            for stock_db in self._stock_dbs.values():
                stock_db.checkpoint()
                stock_db.close(skip_checkpoint=True)  # checkpoint 已做过，直接关闭
            self._stock_dbs.clear()
            self._connection_access_time.clear()

    def close_all_no_checkpoint(self):
        """仅关闭所有连接释放资源，不做CHECKPOINT（靠WAL自动恢复）
        
        适用于批量导入期间的中间批次，减少I/O开销。
        数据已写入WAL文件，下次打开时DuckDB自动恢复。
        """
        with self._db_lock:
            for stock_db in self._stock_dbs.values():
                stock_db.close(skip_checkpoint=True)
            self._stock_dbs.clear()
            self._connection_access_time.clear()

    def _cleanup_oldest_connection(self):
        """清理最久未使用的连接（单个）"""
        if not self._connection_access_time:
            return

        # 找到最久未使用的连接
        oldest_code = min(self._connection_access_time.items(), key=lambda x: x[1])[0]

        # 关闭并删除
        if oldest_code in self._stock_dbs:
            try:
                self._stock_dbs[oldest_code].close()
                del self._stock_dbs[oldest_code]
                del self._connection_access_time[oldest_code]
            except Exception as e:
                logging.warning(f"清理连接失败 {oldest_code}: {e}")

    def _cleanup_idle_connections(self, keep_recent: int = 10):
        """
        清理不活跃的数据库连接，释放内存

        Args:
            keep_recent: 保留最近使用的连接数量
        """
        with self._db_lock:
            if len(self._stock_dbs) <= keep_recent:
                return

            # 根据访问时间排序,保留最近使用的连接
            if self._connection_access_time:
                sorted_codes = sorted(
                    self._connection_access_time.items(),
                    key=lambda x: x[1],
                    reverse=True
                )
                to_keep = set([code for code, _ in sorted_codes[:keep_recent]])
                to_remove = [code for code in self._stock_dbs.keys() if code not in to_keep]
            else:
                # 如果没有访问时间记录,使用原有逻辑
                items = list(self._stock_dbs.items())
                to_remove = [code for code, _ in items[:-keep_recent]]

            # 关闭并移除连接
            for stock_code in to_remove:
                try:
                    if stock_code in self._stock_dbs:
                        self._stock_dbs[stock_code].close()
                        del self._stock_dbs[stock_code]
                    if stock_code in self._connection_access_time:
                        del self._connection_access_time[stock_code]
                except Exception as e:
                    logging.warning(f"关闭连接失败 {stock_code}: {e}")

    def cleanup_connections_aggressive(self):
        """
        激进地清理所有数据库连接，释放最大内存

        用于大批量数据导入时定期调用，确保内存不会持续增长
        v3.1.5: 增强版本，更彻底地释放内存
        """
        with self._db_lock:
            closed_count = 0
            for stock_code, stock_db in list(self._stock_dbs.items()):
                try:
                    stock_db.close()
                    closed_count += 1
                except Exception as e:
                    logging.warning(f"关闭连接失败 {stock_code}: {e}")

            self._stock_dbs.clear()
            self._connection_access_time.clear()

            # 强制垃圾回收
            import gc
            gc.collect()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close_all()

    def get_missing_dates(self, stock_code: str, period: str,
                          target_start: str, target_end: str,
                          use_temp_conn: bool = True) -> List[str]:
        """
        检测指定股票在目标时间范围内缺失的交易日

        Args:
            stock_code: 股票代码
            period: 数据周期 ('1d', '1m', '5m', 'tick')
            target_start: 目标开始日期 (YYYYMMDD)
            target_end: 目标结束日期 (YYYYMMDD)
            use_temp_conn: 是否使用临时连接（减少内存占用）

        Returns:
            缺失日期列表 ['20240101', '20240102', ...]
        """
        try:
            # 导入交易日历函数
            import sys
            sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            from khQTTools import is_trade_day
            from datetime import datetime, timedelta

            # 1. 生成目标范围内的所有交易日
            start_dt = datetime.strptime(target_start, '%Y%m%d')
            end_dt = datetime.strptime(target_end, '%Y%m%d')

            all_trade_days = set()
            current = start_dt
            while current <= end_dt:
                date_str = current.strftime('%Y%m%d')
                if is_trade_day(date_str):
                    all_trade_days.add(date_str)
                current += timedelta(days=1)

            # 2. 获取数据库中已有的日期
            if use_temp_conn:
                # 使用临时连接，避免缓存连接占用内存
                existing_dates = self._get_existing_dates_temp(stock_code, period)
            else:
                stock_db = self.get_stock_db(stock_code)
                existing_dates = stock_db.get_existing_dates(period)

            # 3. 计算差集
            missing = all_trade_days - existing_dates
            return sorted(list(missing))

        except Exception as e:
            logging.error(f"检测缺失数据失败 {stock_code}/{period}: {e}")
            # 出错时返回整个范围（作为安全回退）
            return [target_start]

    def _get_existing_dates_temp(self, stock_code: str, period: str) -> set:
        """
        使用临时连接获取已有数据的日期集合（内存友好版本）

        Args:
            stock_code: 股票代码
            period: 周期类型

        Returns:
            日期集合
        """
        table_map = {'1d': 'kline_1d', '1m': 'kline_1m', '5m': 'kline_5m', 'tick': 'tick'}
        table_name = table_map.get(period)
        if not table_name:
            return set()

        # 解析股票代码获取数据库路径
        if '.' in stock_code:
            code, market = stock_code.split('.')
        else:
            code = stock_code
            market = 'SH' if code.startswith(('6', '5')) else 'SZ'

        db_path = os.path.join(self.data_root, market, f"{code}.db")

        if not os.path.exists(db_path):
            return set()

        # 复用 StockDB 连接池，避免文件锁冲突
        try:
            stock_db = self.get_stock_db(stock_code)
            conn = stock_db.conn

            # 检查表是否存在
            tables = conn.execute("""
                SELECT table_name FROM information_schema.tables
                WHERE table_name = ?
            """, [table_name]).fetchall()

            if not tables:
                return set()

            # 查询所有不重复的日期
            result = conn.execute(f"""
                SELECT DISTINCT strftime(time, '%Y%m%d') as date_str
                FROM {table_name}
                WHERE time IS NOT NULL
            """).fetchall()

            return {row[0] for row in result if row[0]}
        except Exception as e:
            logging.warning(f"获取已有日期失败 {stock_code}/{period}: {e}")
            return set()

    def get_existing_dates_batch(self, stock_code: str, periods: List[str]) -> Dict[str, set]:
        """
        批量获取一只股票多个周期的已有日期（性能优化版本）

        只打开一次数据库连接，查询所有周期

        Args:
            stock_code: 股票代码
            periods: 周期列表 ['1d', '1m', '5m']

        Returns:
            {period: set(日期)} 字典
        """
        table_map = {'1d': 'kline_1d', '1m': 'kline_1m', '5m': 'kline_5m', 'tick': 'tick'}
        result = {p: set() for p in periods}

        # 解析股票代码获取数据库路径
        if '.' in stock_code:
            code, market = stock_code.split('.')
        else:
            code = stock_code
            market = 'SH' if code.startswith(('6', '5')) else 'SZ'

        db_path = os.path.join(self.data_root, market, f"{code}.db")

        if not os.path.exists(db_path):
            return result

        # 复用 StockDB 连接池，避免文件锁冲突
        try:
            stock_db = self.get_stock_db(stock_code)
            conn = stock_db.conn

            # 一次性获取所有表名
            existing_tables = set()
            try:
                tables_result = conn.execute("""
                    SELECT table_name FROM information_schema.tables
                """).fetchall()
                existing_tables = {row[0] for row in tables_result}
            except:
                pass

            # 批量查询每个周期
            for period in periods:
                table_name = table_map.get(period)
                if not table_name or table_name not in existing_tables:
                    continue

                try:
                    dates_result = conn.execute(f"""
                        SELECT DISTINCT strftime(time, '%Y%m%d') as date_str
                        FROM {table_name}
                        WHERE time IS NOT NULL
                    """).fetchall()
                    result[period] = {row[0] for row in dates_result if row[0]}
                except:
                    pass

        except Exception as e:
            logging.warning(f"批量获取已有日期失败 {stock_code}: {e}")

        return result

    def get_missing_dates_batch(self, stock_code: str, periods_config: Dict[str, tuple],
                                 trade_days_cache: Dict[str, set] = None) -> Dict[str, List[str]]:
        """
        批量检测一只股票多个周期的缺失日期（性能优化版本）

        Args:
            stock_code: 股票代码
            periods_config: {period: (start, end)} 周期配置
            trade_days_cache: 交易日缓存，避免重复生成

        Returns:
            {period: [缺失日期列表]}
        """
        result = {p: [] for p in periods_config.keys()}

        try:
            # 导入交易日历函数
            import sys
            sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            from khQTTools import is_trade_day
            from datetime import datetime, timedelta

            # 批量获取所有周期的已有日期（只打开一次数据库）
            existing_dates = self.get_existing_dates_batch(stock_code, list(periods_config.keys()))

            for period, (target_start, target_end) in periods_config.items():
                # 使用缓存的交易日列表
                cache_key = f"{target_start}_{target_end}"
                if trade_days_cache and cache_key in trade_days_cache:
                    all_trade_days = trade_days_cache[cache_key]
                else:
                    # 生成交易日列表
                    start_dt = datetime.strptime(target_start, '%Y%m%d')
                    end_dt = datetime.strptime(target_end, '%Y%m%d')

                    all_trade_days = set()
                    current = start_dt
                    while current <= end_dt:
                        date_str = current.strftime('%Y%m%d')
                        if is_trade_day(date_str):
                            all_trade_days.add(date_str)
                        current += timedelta(days=1)

                    # 存入缓存
                    if trade_days_cache is not None:
                        trade_days_cache[cache_key] = all_trade_days

                # 计算缺失日期
                missing = all_trade_days - existing_dates.get(period, set())
                result[period] = sorted(list(missing))

        except Exception as e:
            logging.error(f"批量检测缺失数据失败 {stock_code}: {e}")

        return result

    def group_consecutive_dates(self, dates: List[str]) -> List[tuple]:
        """
        将日期列表分组为连续日期范围

        Args:
            dates: 已排序的日期列表 ['20240101', '20240102', '20240103', '20240108', '20240109']

        Returns:
            连续日期范围列表 [('20240101', '20240103'), ('20240108', '20240109')]
        """
        if not dates:
            return []

        from datetime import datetime, timedelta

        groups = []
        dates = sorted(dates)

        group_start = dates[0]
        prev_date = dates[0]

        for date_str in dates[1:]:
            # 检查是否连续（下一个自然日）
            prev_dt = datetime.strptime(prev_date, '%Y%m%d')
            curr_dt = datetime.strptime(date_str, '%Y%m%d')

            # 如果间隔超过1天，则开始新的分组
            if (curr_dt - prev_dt).days > 1:
                groups.append((group_start, prev_date))
                group_start = date_str

            prev_date = date_str

        # 添加最后一个分组
        groups.append((group_start, prev_date))

        return groups
