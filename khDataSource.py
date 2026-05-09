# coding: utf-8
"""
数据源管理器 - 统一管理回测数据获取

支持三种数据源：
1. xtdata (miniQMT) - 默认，需要QMT客户端运行
2. duckdb - 本地 DuckDB 数据库，需要先导入数据
3. dolphindb - DolphinDB 远程/集群表，需网络可达且表结构符合约定

使用方法：
    from khDataSource import DataSourceManager

    ds = DataSourceManager(data_source='duckdb', duckdb_path='I:/khData')
    ds = DataSourceManager(data_source='dolphindb', dolphindb_config={'host':'127.0.0.1','port':8848,...})
"""

import logging
from typing import Any, Dict, List, Optional

import pandas as pd


def _settings_dolphindb_dict(settings) -> dict:
    """从 QSettings 组装 DolphinDBConfig 所需字典。"""
    port_raw = settings.value("dolphindb_port", 8848)
    try:
        port = int(port_raw)
    except (TypeError, ValueError):
        port = 8848
    return {
        "host": settings.value("dolphindb_host", "127.0.0.1") or "127.0.0.1",
        "port": port,
        "userid": settings.value("dolphindb_userid", "admin") or "admin",
        "password": settings.value("dolphindb_password", "") or "",
        "database": settings.value("dolphindb_database", "dfs://khquant") or "dfs://khquant",
        "symbol_column": settings.value("dolphindb_symbol_column", "code") or "code",
        "time_column": settings.value("dolphindb_time_column", "bar_time") or "bar_time",
        "table_1d": settings.value("dolphindb_table_1d", "kline_1d") or "kline_1d",
        "table_1m": settings.value("dolphindb_table_1m", "kline_1m") or "kline_1m",
        "table_5m": settings.value("dolphindb_table_5m", "kline_5m") or "kline_5m",
        "table_tick": settings.value("dolphindb_table_tick", "kline_tick") or "kline_tick",
    }


def build_dolphindb_config_from_ui(ui: Optional[dict]) -> dict:
    """从 KhQuantFramework 传入的 ui_settings 扁平字典组装 DolphinDB 配置。"""
    ui = ui or {}
    port_raw = ui.get("dolphindb_port", 8848)
    try:
        port = int(port_raw)
    except (TypeError, ValueError):
        port = 8848
    return {
        "host": ui.get("dolphindb_host") or "127.0.0.1",
        "port": port,
        "userid": ui.get("dolphindb_userid") or "admin",
        "password": ui.get("dolphindb_password") or "",
        "database": ui.get("dolphindb_database") or "dfs://khquant",
        "symbol_column": ui.get("dolphindb_symbol_column") or "code",
        "time_column": ui.get("dolphindb_time_column") or "bar_time",
        "table_1d": ui.get("dolphindb_table_1d") or "kline_1d",
        "table_1m": ui.get("dolphindb_table_1m") or "kline_1m",
        "table_5m": ui.get("dolphindb_table_5m") or "kline_5m",
        "table_tick": ui.get("dolphindb_table_tick") or "kline_tick",
    }


class DataSourceManager:
    """数据源管理器 - 提供统一的数据获取接口"""

    def __init__(
        self,
        data_source: str = "xtdata",
        duckdb_path: str = None,
        dolphindb_config: dict = None,
    ):
        self.data_source = (data_source or "xtdata").lower()
        if self.data_source == "miniqmt":
            self.data_source = "xtdata"
        self.duckdb_path = duckdb_path or ""
        self.dolphindb_config = dict(dolphindb_config or {})
        self._xtdata = None
        self._duckdb_adapter = None
        self._dolphindb_adapter = None

        if self.data_source == "duckdb":
            if not self.duckdb_path:
                raise ValueError("使用DuckDB数据源时必须提供duckdb_path参数")
            self._init_duckdb()
        elif self.data_source == "dolphindb":
            self._init_dolphindb()
        else:
            self._init_xtdata()

    def _init_xtdata(self):
        try:
            from xtquant import xtdata

            self._xtdata = xtdata
            logging.info("数据源初始化完成: xtdata (miniQMT)")
        except ImportError as e:
            logging.error(f"导入xtdata失败: {e}")
            raise ImportError("无法导入xtquant模块，请确保已安装并配置正确")

    def _init_duckdb(self):
        try:
            from duckdb_storage import xtdata_adapter

            xtdata_adapter.set_data_root(self.duckdb_path)
            self._duckdb_adapter = xtdata_adapter
            logging.info(f"数据源初始化完成: DuckDB ({self.duckdb_path})")
        except ImportError as e:
            logging.error(f"导入duckdb_storage失败: {e}")
            raise ImportError("无法导入duckdb_storage模块")
        except Exception as e:
            logging.error(f"初始化DuckDB适配器失败: {e}")
            raise

    def _init_dolphindb(self):
        try:
            from dolphindb_storage import xtdata_adapter as ddb_adapt

            ddb_adapt.set_connection(self.dolphindb_config)
            self._dolphindb_adapter = ddb_adapt
            h = self.dolphindb_config.get("host", "")
            p = self.dolphindb_config.get("port", "")
            logging.info(f"数据源初始化完成: DolphinDB ({h}:{p})")
        except ImportError as e:
            logging.error(f"导入dolphindb_storage失败: {e}")
            raise ImportError("无法导入dolphindb_storage模块，请确认已安装 dolphindb 库")
        except Exception as e:
            logging.error(f"初始化DolphinDB适配器失败: {e}")
            raise

    @property
    def source_name(self) -> str:
        if self.data_source == "duckdb":
            return f"DuckDB ({self.duckdb_path})"
        if self.data_source == "dolphindb":
            h = self.dolphindb_config.get("host", "")
            p = self.dolphindb_config.get("port", "")
            return f"DolphinDB ({h}:{p})"
        return "miniQMT (xtdata)"

    def get_market_data_ex(
        self,
        field_list: List[str] = [],
        stock_list: List[str] = [],
        period: str = "1d",
        start_time: str = "",
        end_time: str = "",
        count: int = -1,
        dividend_type: str = "none",
        fill_data: bool = True,
    ) -> Dict[str, pd.DataFrame]:
        if self.data_source == "duckdb":
            return self._duckdb_adapter.get_market_data_ex(
                field_list=field_list,
                stock_list=stock_list,
                period=period,
                start_time=start_time,
                end_time=end_time,
                count=count,
                dividend_type=dividend_type,
                fill_data=fill_data,
            )
        if self.data_source == "dolphindb":
            return self._dolphindb_adapter.get_market_data_ex(
                field_list=field_list,
                stock_list=stock_list,
                period=period,
                start_time=start_time,
                end_time=end_time,
                count=count,
                dividend_type=dividend_type,
                fill_data=fill_data,
            )
        return self._xtdata.get_market_data_ex(
            field_list=field_list,
            stock_list=stock_list,
            period=period,
            start_time=start_time,
            end_time=end_time,
            count=count,
            dividend_type=dividend_type,
            fill_data=fill_data,
        )

    def get_market_data(
        self,
        field_list: List[str] = [],
        stock_list: List[str] = [],
        period: str = "1d",
        start_time: str = "",
        end_time: str = "",
        count: int = -1,
        dividend_type: str = "none",
        fill_data: bool = True,
    ) -> Dict[str, pd.DataFrame]:
        if self.data_source == "duckdb":
            return self._duckdb_adapter.get_market_data(
                field_list=field_list,
                stock_list=stock_list,
                period=period,
                start_time=start_time,
                end_time=end_time,
                count=count,
                dividend_type=dividend_type,
                fill_data=fill_data,
            )
        if self.data_source == "dolphindb":
            return self._dolphindb_adapter.get_market_data(
                field_list=field_list,
                stock_list=stock_list,
                period=period,
                start_time=start_time,
                end_time=end_time,
                count=count,
                dividend_type=dividend_type,
                fill_data=fill_data,
            )
        return self._xtdata.get_market_data(
            field_list=field_list,
            stock_list=stock_list,
            period=period,
            start_time=start_time,
            end_time=end_time,
            count=count,
            dividend_type=dividend_type,
            fill_data=fill_data,
        )

    def get_local_data(
        self,
        field_list: List[str] = [],
        stock_list: List[str] = [],
        period: str = "1d",
        start_time: str = "",
        end_time: str = "",
        count: int = -1,
        dividend_type: str = "none",
        fill_data: bool = True,
    ) -> Dict[str, pd.DataFrame]:
        return self.get_market_data_ex(
            field_list=field_list,
            stock_list=stock_list,
            period=period,
            start_time=start_time,
            end_time=end_time,
            count=count,
            dividend_type=dividend_type,
            fill_data=fill_data,
        )

    def download_history_data(
        self,
        stock_code: str,
        period: str = "1d",
        start_time: str = "",
        end_time: str = "",
        incrementally: bool = True,
    ) -> bool:
        if self.data_source in ("duckdb", "dolphindb"):
            return True
        try:
            self._xtdata.download_history_data(
                stock_code=stock_code,
                period=period,
                start_time=start_time,
                end_time=end_time,
                incrementally=incrementally,
            )
            return True
        except Exception as e:
            logging.warning(f"下载{stock_code}数据失败: {e}")
            return False

    def download_history_data2(
        self,
        stock_list: List[str],
        period: str = "1d",
        start_time: str = "",
        end_time: str = "",
        incrementally: bool = True,
        callback: Any = None,
    ) -> bool:
        if self.data_source in ("duckdb", "dolphindb"):
            label = "DuckDB" if self.data_source == "duckdb" else "DolphinDB"
            logging.info(f"{label}模式: 跳过批量下载 {len(stock_list)} 只股票")
            if callback:
                callback({"finished": len(stock_list), "total": len(stock_list)})
            return True
        try:
            self._xtdata.download_history_data2(
                stock_list,
                period=period,
                start_time=start_time,
                end_time=end_time,
                incrementally=incrementally,
                callback=callback,
            )
            return True
        except Exception as e:
            logging.error(f"批量下载数据失败: {e}")
            return False

    def is_duckdb_mode(self) -> bool:
        return self.data_source == "duckdb"

    def is_dolphindb_mode(self) -> bool:
        return self.data_source == "dolphindb"

    def is_local_database_mode(self) -> bool:
        """DuckDB / DolphinDB 等本地或自建库模式（跳过 miniQMT 下载）。"""
        return self.data_source in ("duckdb", "dolphindb")

    def is_xtdata_mode(self) -> bool:
        return self.data_source == "xtdata"

    def get_available_stocks(self) -> List[str]:
        if self.data_source == "duckdb":
            try:
                from duckdb_storage.manager import DuckDBManager

                manager = DuckDBManager(self.duckdb_path, max_connections=100)
                stocks = manager.get_all_stocks()
                return [s["stock_code"] for s in stocks]
            except Exception as e:
                logging.error(f"获取DuckDB股票列表失败: {e}")
                return []
        if self.data_source == "dolphindb":
            try:
                from dolphindb_storage.manager import DolphinDBManager
                from dolphindb_storage.config import DolphinDBConfig

                cfg = DolphinDBConfig.from_dict(self.dolphindb_config)
                manager = DolphinDBManager(cfg, max_connections=100)
                stocks = manager.get_all_stocks()
                return [s["stock_code"] for s in stocks]
            except Exception as e:
                logging.error(f"获取DolphinDB股票列表失败: {e}")
                return []
        return []

    def check_data_availability(self, stock_list: List[str], period: str = "1d") -> Dict[str, bool]:
        result: Dict[str, bool] = {}
        if self.data_source == "duckdb":
            try:
                from duckdb_storage.manager import DuckDBManager

                manager = DuckDBManager(self.duckdb_path, max_connections=100)
                all_stocks = manager.get_all_stocks()
                period_field_map = {
                    "1d": "has_1d",
                    "1m": "has_1m",
                    "5m": "has_5m",
                    "tick": "has_tick",
                }
                field = period_field_map.get(period, "has_1d")
                stock_info = {s["stock_code"]: s.get(field, False) for s in all_stocks}
                for code in stock_list:
                    result[code] = stock_info.get(code, False)
            except Exception as e:
                logging.error(f"检查DuckDB数据可用性失败: {e}")
                for code in stock_list:
                    result[code] = False
            return result
        if self.data_source == "dolphindb":
            try:
                from dolphindb_storage.manager import DolphinDBManager
                from dolphindb_storage.config import DolphinDBConfig

                cfg = DolphinDBConfig.from_dict(self.dolphindb_config)
                manager = DolphinDBManager(cfg, max_connections=100)
                all_stocks = manager.get_all_stocks()
                period_field_map = {
                    "1d": "has_1d",
                    "1m": "has_1m",
                    "5m": "has_5m",
                    "tick": "has_tick",
                }
                field = period_field_map.get(period, "has_1d")
                stock_info = {s["stock_code"]: s.get(field, False) for s in all_stocks}
                for code in stock_list:
                    result[code] = stock_info.get(code, False)
            except Exception as e:
                logging.error(f"检查DolphinDB数据可用性失败: {e}")
                for code in stock_list:
                    result[code] = False
            return result
        for code in stock_list:
            result[code] = True
        return result


_data_source_manager: Optional[DataSourceManager] = None


def get_data_source_manager() -> Optional[DataSourceManager]:
    return _data_source_manager


def init_data_source_manager(
    data_source: str = "xtdata",
    duckdb_path: str = None,
    dolphindb_config: dict = None,
) -> DataSourceManager:
    global _data_source_manager
    _data_source_manager = DataSourceManager(
        data_source=data_source,
        duckdb_path=duckdb_path,
        dolphindb_config=dolphindb_config,
    )
    return _data_source_manager


def init_from_settings() -> DataSourceManager:
    from PyQt5.QtCore import QSettings

    settings = QSettings("KHQuant", "StockAnalyzer")
    data_source = (settings.value("backtest_data_source", "xtdata") or "xtdata").lower()
    duckdb_path = settings.value("duckdb_data_path", "") or ""
    dolphindb_config = _settings_dolphindb_dict(settings)
    return init_data_source_manager(
        data_source=data_source,
        duckdb_path=duckdb_path if data_source == "duckdb" else None,
        dolphindb_config=dolphindb_config if data_source == "dolphindb" else None,
    )
