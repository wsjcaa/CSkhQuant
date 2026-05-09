# -*- coding: utf-8 -*-
"""
单股票数据库操作类

每只股票对应一个独立的 .db 文件
"""

import os
import logging
from typing import Optional, List, Tuple
from datetime import datetime

import duckdb
import pandas as pd


class StockDB:
    """
    单只股票的数据库操作类
    
    每只股票对应一个 .db 文件，包含该股票所有周期的K线数据
    """
    
    # 周期到表名的映射
    PERIOD_TABLE_MAP = {
        '1d': 'kline_1d',
        '1m': 'kline_1m', 
        '5m': 'kline_5m',
        'tick': 'tick',
    }
    
    def __init__(self, stock_code: str, data_root: str):
        """
        初始化股票数据库
        
        Args:
            stock_code: 股票代码，如 '000001.SZ'
            data_root: 数据根目录
        """
        self.stock_code = stock_code
        self.data_root = data_root
        
        # 解析股票代码
        if '.' in stock_code:
            self.code, self.market = stock_code.split('.')
        else:
            self.code = stock_code
            # 根据代码推断市场
            if stock_code.startswith(('6', '5')):
                self.market = 'SH'
            elif stock_code.startswith(('0', '3')):
                self.market = 'SZ'
            else:
                self.market = 'SZ'
        
        # 数据库文件路径
        self.db_path = os.path.join(data_root, self.market, f"{self.code}.db")
        
        # 确保目录存在
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        
        # 检查是否是新数据库（文件不存在则是新建的）
        self._is_new_db = not os.path.exists(self.db_path)
        
        # 连接（延迟创建）
        self._conn: Optional[duckdb.DuckDBPyConnection] = None
        # 已验证过结构的表名缓存，避免重复 DESCRIBE
        self._verified_tables: set = set()
        # 已在本次连接中创建过的表（避免重复 CREATE TABLE IF NOT EXISTS）
        self._created_tables: set = set()
    
    @property
    def conn(self) -> duckdb.DuckDBPyConnection:
        """获取数据库连接（延迟初始化）"""
        if self._conn is None:
            self._conn = duckdb.connect(self.db_path)
            # 设置内存限制，防止缓存过多
            self._conn.execute("SET threads=1")
            self._conn.execute("SET memory_limit='256MB'")
            self._conn.execute("SET temp_directory='temp'")
            self._init_tables()
        return self._conn
    
    def _init_tables(self):
        """初始化基础表结构（仅 stock_info）。K线/Tick 表按需延迟创建。"""
        # 已存在的数据库无需重复初始化 stock_info（表已存在）
        if not self._is_new_db:
            return
        # 股票信息表（轻量，仅新数据库创建）
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS stock_info (
                key           VARCHAR PRIMARY KEY,
                value         VARCHAR,
                update_time   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # 插入股票代码信息
        self._conn.execute("""
            INSERT OR REPLACE INTO stock_info (key, value, update_time)
            VALUES ('stock_code', ?, CURRENT_TIMESTAMP)
        """, [self.stock_code])

    def _ensure_period_table(self, period: str):
        """
        按需创建特定周期的数据表（延迟创建，只在首次写入/读取时触发）。
        对于新数据库，创建后直接标记为已验证（跳过后续 DESCRIBE）。
        """
        if period == 'tick':
            table_name = 'tick'
        else:
            table_name = self.PERIOD_TABLE_MAP.get(period)
        if not table_name or table_name in self._created_tables:
            return

        if period in ('1d', '1m', '5m'):
            indicator_columns = ""
            if period == '1d':
                indicator_columns = """
                    turn              DOUBLE,
                    pctChg            DOUBLE,
                    peTTM             DOUBLE,
                    psTTM             DOUBLE,
                    pcfNcfTTM         DOUBLE,
                    pbMRQ             DOUBLE,
                    isST              DOUBLE,
                """
            self.conn.execute(f"""
                CREATE TABLE IF NOT EXISTS {table_name} (
                    time              TIMESTAMP PRIMARY KEY,
                    open              DOUBLE,
                    high              DOUBLE,
                    low               DOUBLE,
                    close             DOUBLE,
                    volume            BIGINT,
                    amount            DOUBLE,
                    settelementPrice  DOUBLE,
                    openInterest      BIGINT,
                    preClose          DOUBLE,
                    suspendFlag       INTEGER DEFAULT 0,
                    open_front        DOUBLE,
                    high_front        DOUBLE,
                    low_front         DOUBLE,
                    close_front       DOUBLE,
                    open_back         DOUBLE,
                    high_back         DOUBLE,
                    low_back          DOUBLE,
                    close_back        DOUBLE,
                    open_front_ratio  DOUBLE,
                    high_front_ratio  DOUBLE,
                    low_front_ratio   DOUBLE,
                    close_front_ratio DOUBLE,
                    open_back_ratio   DOUBLE,
                    high_back_ratio   DOUBLE,
                    low_back_ratio    DOUBLE,
                    close_back_ratio  DOUBLE,
                    {indicator_columns}
                    dividend_type     VARCHAR DEFAULT 'none',
                    update_time       TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
        elif period == 'tick':
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS tick (
                    time                  TIMESTAMP PRIMARY KEY,
                    lastPrice             DOUBLE,
                    open                  DOUBLE,
                    high                  DOUBLE,
                    low                   DOUBLE,
                    lastClose             DOUBLE,
                    amount                DOUBLE,
                    volume                BIGINT,
                    pvolume               BIGINT,
                    stockStatus           INTEGER,
                    openInt               BIGINT,
                    lastSettlementPrice   DOUBLE,
                    askPrice1             DOUBLE,
                    askPrice2             DOUBLE,
                    askPrice3             DOUBLE,
                    askPrice4             DOUBLE,
                    askPrice5             DOUBLE,
                    bidPrice1             DOUBLE,
                    bidPrice2             DOUBLE,
                    bidPrice3             DOUBLE,
                    bidPrice4             DOUBLE,
                    bidPrice5             DOUBLE,
                    askVol1               BIGINT,
                    askVol2               BIGINT,
                    askVol3               BIGINT,
                    askVol4               BIGINT,
                    askVol5               BIGINT,
                    bidVol1               BIGINT,
                    bidVol2               BIGINT,
                    bidVol3               BIGINT,
                    bidVol4               BIGINT,
                    bidVol5               BIGINT,
                    transactionNum        BIGINT,
                    update_time           TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

        self._created_tables.add(table_name)
        # 新数据库的表一定拥有完整 schema，跳过后续 DESCRIBE
        if self._is_new_db:
            self._verified_tables.add(table_name)
    
    def _ensure_table_columns(self, table_name: str, expected_columns: List[str], period: str = None):
        """确保表结构包含所有必需的列（带缓存，同一连接只检查一次）"""
        if table_name in self._verified_tables:
            return

        # 触发 conn 初始化（如果尚未初始化），并按需创建此表
        _ = self.conn
        if period:
            self._ensure_period_table(period)

        # _ensure_period_table 可能已把表标记为已验证（新数据库的情况）
        if table_name in self._verified_tables:
            return

        try:
            result = self.conn.execute(f"DESCRIBE {table_name}").fetchall()
            existing_columns = {row[0] for row in result}
            
            for col in expected_columns:
                if col not in existing_columns:
                    if col == 'dividend_type':
                        self.conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {col} VARCHAR DEFAULT 'none'")
                    elif col == 'update_time':
                        self.conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {col} TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
                    elif col == 'suspendFlag':
                        self.conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {col} INTEGER DEFAULT 0")
                    elif col in ['volume', 'openInterest']:
                        self.conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {col} BIGINT")
                    elif col == 'time':
                        continue
                    else:
                        self.conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {col} DOUBLE")
                    logging.info(f"已为表 {table_name} 添加列 {col}")
            self._verified_tables.add(table_name)
        except Exception as e:
            logging.warning(f"检查表结构时出错: {e}")

    @staticmethod
    def _normalize_string_dtypes_for_duckdb(df: pd.DataFrame) -> pd.DataFrame:
        """将新字符串扩展类型降级为 object，兼容打包环境中的 DuckDB。"""
        if df is None or df.empty:
            return df

        df = df.copy()
        for col in df.columns:
            dtype_name = str(df[col].dtype).lower()
            if dtype_name == 'str' or dtype_name.startswith('string'):
                # 部分打包环境下 DuckDB 无法识别 pandas/numpy 的新字符串 dtype，
                # 降级为普通 Python 字符串列可避免 "Data type 'str' not recognized"。
                df[col] = df[col].astype(object)
        return df

    def _drop_invalid_time_rows(self, df: pd.DataFrame, period: str) -> pd.DataFrame:
        """过滤 time 为空或无效的记录，避免整批写入失败。"""
        if df is None or df.empty or 'time' not in df.columns:
            return df

        invalid_mask = df['time'].isna()
        invalid_count = int(invalid_mask.sum())
        if invalid_count <= 0:
            return df

        logging.warning(
            f"{self.stock_code} {period} 跳过 {invalid_count} 条 time 为空或无效的数据"
        )
        return df.loc[~invalid_mask].copy()

    def save_kline(
        self,
        df: pd.DataFrame,
        period: str,
        dividend_type: str = 'none'
    ) -> int:
        """
        保存K线数据

        Args:
            df: K线数据DataFrame
            period: 周期类型 ('1d', '1m', '5m')
            dividend_type: 复权类型

        Returns:
            写入记录数
        """
        if df is None or len(df) == 0:
            return 0

        table_name = self.PERIOD_TABLE_MAP.get(period)
        if not table_name:
            raise ValueError(f"不支持的周期类型: {period}")

        # 准备数据
        df_save = df.copy()

        # 首先处理索引 - MiniQMT返回的数据time通常在索引中
        if df_save.index.name == 'time' or isinstance(df_save.index, pd.DatetimeIndex):
            df_save = df_save.reset_index()

        # 如果索引被重置后变成了'index'列，重命名为'time'
        if 'index' in df_save.columns and 'time' not in df_save.columns:
            df_save = df_save.rename(columns={'index': 'time'})

        # 如果还没有time列，尝试从索引创建
        if 'time' not in df_save.columns:
            df_save = df_save.reset_index()
            first_col = df_save.columns[0]
            if first_col != 'time':
                df_save = df_save.rename(columns={first_col: 'time'})

        # 处理时间列 - 支持多种格式
        if 'time' in df_save.columns:
            time_col = df_save['time']

            # 检查是否是数值类型（毫秒时间戳）
            if time_col.dtype in ['int64', 'float64', 'int32', 'float32']:
                time_series = pd.Series(time_col).dropna()
                if time_series.empty:
                    df_save['time'] = pd.to_datetime(time_col, errors='coerce')
                else:
                    sample_val = int(abs(time_series.iloc[0]))
                    digits = len(str(sample_val))
                    if digits == 8:
                        df_save['time'] = pd.to_datetime(time_col.astype('int64').astype(str), format='%Y%m%d', errors='coerce')
                    elif digits == 12:
                        df_save['time'] = pd.to_datetime(time_col.astype('int64').astype(str), format='%Y%m%d%H%M', errors='coerce')
                    elif digits == 14:
                        df_save['time'] = pd.to_datetime(time_col.astype('int64').astype(str), format='%Y%m%d%H%M%S', errors='coerce')
                    else:
                        df_save['time'] = pd.to_datetime(
                            time_col.astype(float), unit='ms', errors='coerce'
                        ) + pd.Timedelta(hours=8)
            elif time_col.dtype == 'object':
                # 字符串格式
                df_save['time'] = pd.to_datetime(time_col, errors='coerce')
            elif not pd.api.types.is_datetime64_any_dtype(time_col):
                # 其他格式尝试转换
                df_save['time'] = pd.to_datetime(time_col, errors='coerce')

        base_columns = [
            'time', 'open', 'high', 'low', 'close', 'volume', 'amount',
            'settelementPrice', 'openInterest', 'preClose', 'suspendFlag',
            'open_front', 'high_front', 'low_front', 'close_front',
            'open_back', 'high_back', 'low_back', 'close_back',
            'open_front_ratio', 'high_front_ratio', 'low_front_ratio', 'close_front_ratio',
            'open_back_ratio', 'high_back_ratio', 'low_back_ratio', 'close_back_ratio'
        ]
        indicator_columns = []
        if period == '1d':
            indicator_columns = ['turn', 'pctChg', 'peTTM', 'psTTM', 'pcfNcfTTM', 'pbMRQ', 'isST']
        table_columns = base_columns + indicator_columns + ['dividend_type', 'update_time']

        # 字段名映射（处理可能的字段名差异）
        field_mapping = {
            'settlementPrice': 'settelementPrice',  # 可能的拼写差异
            'settlement': 'settelementPrice',
            'openInt': 'openInterest',
            'oi': 'openInterest',
            'prevClose': 'preClose',
            'lastClose': 'preClose',
        }

        # 应用字段名映射
        for old_name, new_name in field_mapping.items():
            if old_name in df_save.columns and new_name not in df_save.columns:
                df_save[new_name] = df_save[old_name]

        # 确保所有需要的列都存在，缺失的填充None
        for col in table_columns:
            if col not in df_save.columns:
                if col == 'dividend_type':
                    df_save[col] = dividend_type
                elif col == 'update_time':
                    df_save[col] = datetime.now()
                else:
                    df_save[col] = None

        # 只保留表结构中的列，并按照表结构顺序排列
        df_save = df_save[table_columns]
        df_save = self._normalize_string_dtypes_for_duckdb(df_save)

        # 确保time列是datetime类型
        if not pd.api.types.is_datetime64_any_dtype(df_save['time']):
            df_save['time'] = pd.to_datetime(df_save['time'], errors='coerce')

        df_save = self._drop_invalid_time_rows(df_save, period)
        if df_save.empty:
            logging.warning(f"{self.stock_code} {period} 所有记录的 time 都无效，已跳过保存")
            return 0

        columns_to_insert = table_columns
        df_to_insert = df_save
        columns_str = ', '.join(columns_to_insert)

        # 预计算时间范围（DELETE + INSERT 需要）
        min_time = pd.Timestamp(df_save['time'].min()).to_pydatetime()
        max_time = pd.Timestamp(df_save['time'].max()).to_pydatetime()

        try:
            # 预热连接
            _ = self.conn
            # 乐观路径: 新数据库先创建表; 已有数据库跳过 schema 检查直接写入
            if self._is_new_db and table_name not in self._created_tables:
                self._ensure_period_table(period)

            # DELETE + INSERT 合并为单个事务（减少 WAL 写入次数）
            # 表主键为 time（单列），同一时间戳只有一行，覆盖整行即可，不过滤 dividend_type
            self.conn.execute("BEGIN TRANSACTION")
            self.conn.execute(f"""
                DELETE FROM {table_name}
                WHERE time >= ? AND time <= ?
            """, [min_time, max_time])
            self.conn.execute(f"""
                INSERT INTO {table_name} ({columns_str})
                SELECT {columns_str} FROM df_to_insert
            """)
            self.conn.execute("COMMIT")

        except Exception as _first_err:
            # 回滚可能未完成的事务
            try:
                self.conn.execute("ROLLBACK")
            except Exception:
                pass
            # 表或列缺失 -> 完整 schema 检查修复后重试
            self._ensure_period_table(period)
            self._ensure_table_columns(table_name, table_columns, period=period)

            try:
                self.conn.execute("BEGIN TRANSACTION")
                self.conn.execute(f"""
                    DELETE FROM {table_name}
                    WHERE time >= ? AND time <= ?
                """, [min_time, max_time])
                self.conn.execute(f"""
                    INSERT INTO {table_name} ({columns_str})
                    SELECT {columns_str} FROM df_to_insert
                """)
                self.conn.execute("COMMIT")
            except Exception as _retry_err:
                try:
                    self.conn.execute("ROLLBACK")
                except Exception:
                    pass
                logging.error(f"保存K线数据失败 {self.stock_code}: {_retry_err}")
                raise

        return len(df_save)

    def checkpoint(self):
        """显式执行CHECKPOINT，将WAL数据写入磁盘"""
        if self._conn is not None:
            try:
                self._conn.execute("CHECKPOINT")
            except Exception:
                pass

    def save_tick(self, df: pd.DataFrame) -> int:
        """
        保存Tick数据

        Args:
            df: Tick数据DataFrame

        Returns:
            写入记录数
        """
        if df is None or len(df) == 0:
            return 0

        # 准备数据
        df_save = df.copy()

        # 处理索引
        if df_save.index.name == 'time' or isinstance(df_save.index, pd.DatetimeIndex):
            df_save = df_save.reset_index()

        if 'index' in df_save.columns and 'time' not in df_save.columns:
            df_save = df_save.rename(columns={'index': 'time'})

        if 'time' not in df_save.columns:
            df_save = df_save.reset_index()
            first_col = df_save.columns[0]
            if first_col != 'time':
                df_save = df_save.rename(columns={first_col: 'time'})

        # 处理时间列
        if 'time' in df_save.columns:
            time_col = df_save['time']
            if time_col.dtype in ['int64', 'float64', 'int32', 'float32']:
                df_save['time'] = pd.to_datetime(
                    time_col.astype(float), unit='ms', errors='coerce'
                ) + pd.Timedelta(hours=8)
            elif time_col.dtype == 'object':
                df_save['time'] = pd.to_datetime(time_col, errors='coerce')
            elif not pd.api.types.is_datetime64_any_dtype(time_col):
                df_save['time'] = pd.to_datetime(time_col, errors='coerce')

        df_save['update_time'] = datetime.now()

        # 处理askPrice和bidPrice数组字段（MiniQMT返回的是数组）
        for prefix in ['askPrice', 'bidPrice', 'askVol', 'bidVol']:
            if prefix in df_save.columns:
                # 如果是数组列，展开为5个独立列
                arr_col = df_save[prefix]
                if arr_col.dtype == 'object' and len(arr_col) > 0:
                    try:
                        for i in range(5):
                            df_save[f'{prefix}{i+1}'] = arr_col.apply(
                                lambda x: x[i] if isinstance(x, (list, tuple)) and len(x) > i else None
                            )
                    except:
                        pass
                df_save = df_save.drop(columns=[prefix], errors='ignore')

        # Tick表完整字段列表
        table_columns = [
            'time', 'lastPrice', 'open', 'high', 'low', 'lastClose',
            'amount', 'volume', 'pvolume', 'stockStatus', 'openInt',
            'lastSettlementPrice',
            'askPrice1', 'askPrice2', 'askPrice3', 'askPrice4', 'askPrice5',
            'bidPrice1', 'bidPrice2', 'bidPrice3', 'bidPrice4', 'bidPrice5',
            'askVol1', 'askVol2', 'askVol3', 'askVol4', 'askVol5',
            'bidVol1', 'bidVol2', 'bidVol3', 'bidVol4', 'bidVol5',
            'transactionNum', 'update_time'
        ]

        # 确保所有需要的列都存在
        for col in table_columns:
            if col not in df_save.columns:
                if col == 'update_time':
                    pass
                else:
                    df_save[col] = None

        # 只保留表结构中的列
        df_save = df_save[[c for c in table_columns if c in df_save.columns]]
        df_save = self._normalize_string_dtypes_for_duckdb(df_save)

        # 确保time列是datetime类型
        if not pd.api.types.is_datetime64_any_dtype(df_save['time']):
            df_save['time'] = pd.to_datetime(df_save['time'], errors='coerce')

        df_save = self._drop_invalid_time_rows(df_save, 'tick')
        if df_save.empty:
            logging.warning(f"{self.stock_code} tick 所有记录的 time 都无效，已跳过保存")
            return 0

        # 去除重复时间戳，保留最后一条（避免PRIMARY KEY冲突）
        df_save = df_save.drop_duplicates(subset=['time'], keep='last')

        try:
            # 按需创建 tick 表
            self._ensure_period_table('tick')

            # 获取所有要插入的时间点
            times_to_insert = df_save['time'].tolist()

            # 删除这些时间点的旧数据
            if times_to_insert:
                self.conn.execute("""
                    DELETE FROM tick
                    WHERE time IN (SELECT UNNEST(?::TIMESTAMP[]))
                """, [times_to_insert])

            self.conn.execute("""
                INSERT INTO tick
                SELECT * FROM df_save
            """)

            # CHECKPOINT 已移至批量导入结束后统一执行，不再逐次写盘

            return len(df_save)
        except Exception as e:
            logging.error(f"保存Tick数据失败 {self.stock_code}: {e}")
            raise

    def get_kline(
        self,
        period: str,
        start_time: str = None,
        end_time: str = None,
        dividend_type: str = None,
        fields: List[str] = None
    ) -> pd.DataFrame:
        """
        读取K线数据

        Args:
            period: 周期类型
            start_time: 开始时间 (YYYYMMDD 或 YYYY-MM-DD)
            end_time: 结束时间
            dividend_type: 复权类型筛选
            fields: 需要的字段列表，None表示获取所有字段

        Returns:
            K线数据DataFrame
        """
        table_name = self.PERIOD_TABLE_MAP.get(period)
        if not table_name:
            return pd.DataFrame()

        # 按需创建表（延迟初始化）
        self._ensure_period_table(period)

        # 构建字段 - 默认获取所有字段（不含内部字段）
        if fields:
            field_str = ', '.join(['time'] + [f for f in fields if f != 'time'])
        else:
            # 获取所有业务字段
            field_str = '*'

        # 构建查询
        sql = f"SELECT {field_str} FROM {table_name} WHERE 1=1"
        params = []

        if start_time:
            sql += " AND time >= ?"
            params.append(self._parse_time(start_time))

        if end_time:
            sql += " AND time <= ?"
            params.append(self._parse_time(end_time, is_end_time=True))

        if dividend_type:
            sql += " AND dividend_type = ?"
            params.append(dividend_type)

        sql += " ORDER BY time"

        try:
            df = self.conn.execute(sql, params).fetchdf()
            # 移除内部字段
            internal_cols = ['dividend_type', 'update_time']
            for col in internal_cols:
                if col in df.columns:
                    df = df.drop(columns=[col])
            return df
        except Exception as e:
            logging.error(f"查询失败 {self.stock_code}: {e}")
            return pd.DataFrame()

    def get_tick(
        self,
        start_time: str = None,
        end_time: str = None,
        fields: List[str] = None
    ) -> pd.DataFrame:
        """
        读取Tick数据

        Args:
            start_time: 开始时间
            end_time: 结束时间
            fields: 需要的字段列表，None表示获取所有字段

        Returns:
            Tick数据DataFrame
        """
        # 按需创建 tick 表（延迟初始化）
        self._ensure_period_table('tick')

        # 构建字段
        if fields:
            field_str = ', '.join(['time'] + [f for f in fields if f != 'time'])
        else:
            field_str = '*'

        # 构建查询
        sql = f"SELECT {field_str} FROM tick WHERE 1=1"
        params = []

        if start_time:
            sql += " AND time >= ?"
            params.append(self._parse_time(start_time))

        if end_time:
            sql += " AND time <= ?"
            params.append(self._parse_time(end_time, is_end_time=True))

        sql += " ORDER BY time"

        try:
            df = self.conn.execute(sql, params).fetchdf()
            # 移除内部字段
            if 'update_time' in df.columns:
                df = df.drop(columns=['update_time'])
            return df
        except Exception as e:
            logging.error(f"查询Tick失败 {self.stock_code}: {e}")
            return pd.DataFrame()

    def _parse_time(self, time_str: str, is_end_time: bool = False) -> str:
        """解析时间字符串

        Args:
            time_str: 时间字符串
            is_end_time: 是否是结束时间。如果是结束时间且只有日期，则设置为当天23:59:59
        """
        time_str = str(time_str).strip()
        if len(time_str) == 8 and time_str.isdigit():  # YYYYMMDD
            date_str = f"{time_str[:4]}-{time_str[4:6]}-{time_str[6:8]}"
            if is_end_time:
                return f"{date_str} 23:59:59"
            return date_str
        elif len(time_str) == 10 and '-' in time_str:  # YYYY-MM-DD
            if is_end_time:
                return f"{time_str} 23:59:59"
            return time_str
        return time_str

    def get_data_range(self, period: str) -> Tuple[Optional[datetime], Optional[datetime]]:
        """获取数据时间范围（不区分复权类型）"""
        table_name = self.PERIOD_TABLE_MAP.get(period)
        if not table_name:
            return None, None

        try:
            self._ensure_period_table(period)
            result = self.conn.execute(f"""
                SELECT MIN(time), MAX(time) FROM {table_name}
            """).fetchone()
            return result
        except:
            return None, None

    def get_data_range_by_type(
        self, period: str, dividend_type: str
    ) -> Tuple[Optional[datetime], Optional[datetime]]:
        """获取指定复权类型的数据时间范围（供增量导入使用）"""
        table_name = self.PERIOD_TABLE_MAP.get(period)
        if not table_name:
            return None, None

        try:
            self._ensure_period_table(period)
            result = self.conn.execute(f"""
                SELECT MIN(time), MAX(time) FROM {table_name}
                WHERE dividend_type = ?
            """, [dividend_type]).fetchone()
            return result
        except:
            return None, None

    def get_record_count(self, period: str) -> int:
        """获取记录数"""
        table_name = self.PERIOD_TABLE_MAP.get(period)
        if not table_name:
            return 0

        try:
            self._ensure_period_table(period)
            return self.conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
        except:
            return 0

    def get_all_counts(self) -> dict:
        """获取所有周期的记录数"""
        counts = {}
        for period in self.PERIOD_TABLE_MAP.keys():
            counts[period] = self.get_record_count(period)
        return counts

    def execute_sql(self, sql: str, params: list = None) -> pd.DataFrame:
        """执行自定义SQL查询"""
        try:
            if params:
                return self.conn.execute(sql, params).fetchdf()
            else:
                return self.conn.execute(sql).fetchdf()
        except Exception as e:
            logging.error(f"SQL执行失败: {e}")
            return pd.DataFrame()

    def close(self, skip_checkpoint=False):
        """关闭连接"""
        if self._conn:
            if not skip_checkpoint:
                try:
                    self._conn.execute("CHECKPOINT")
                except:
                    pass
            self._conn.close()
            self._conn = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def get_existing_dates(self, period: str) -> set:
        """
        获取指定周期已有数据的日期集合

        Args:
            period: 周期类型 ('1d', '1m', '5m', 'tick')

        Returns:
            日期集合，格式 {'20240101', '20240102', ...}
        """
        table_name = self.PERIOD_TABLE_MAP.get(period)
        if not table_name:
            return set()

        try:
            # 检查表是否存在
            tables = self.conn.execute("""
                SELECT table_name FROM information_schema.tables
                WHERE table_name = ?
            """, [table_name]).fetchall()

            if not tables:
                return set()

            # 查询所有不重复的日期（只取日期部分）
            result = self.conn.execute(f"""
                SELECT DISTINCT strftime(time, '%Y%m%d') as date_str
                FROM {table_name}
                WHERE time IS NOT NULL
            """).fetchall()

            return {row[0] for row in result if row[0]}
        except Exception as e:
            logging.warning(f"获取已有日期失败 {self.stock_code}/{period}: {e}")
            return set()
