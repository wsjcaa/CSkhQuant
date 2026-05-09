# -*- coding: utf-8 -*-
"""
xtdata 兼容适配器（基于 DolphinDB）

接口与 duckdb_storage.xtdata_adapter 对齐，供 khDataSource 统一调度。
使用 set_connection(dict) 传入连接与表名配置，而非本地目录路径。
"""
from typing import List, Dict, Optional

import pandas as pd

from .config import DolphinDBConfig
from .manager import DolphinDBManager

_config: Optional[DolphinDBConfig] = None
_manager: Optional[DolphinDBManager] = None
_MAX_BACKTEST_CONNECTIONS = 100


def reset_manager() -> None:
    global _manager
    try:
        if _manager is not None:
            _manager.close_all()
    except Exception:
        pass
    _manager = None


def set_connection(config: Optional[dict] = None, config_obj: Optional[DolphinDBConfig] = None) -> None:
    """设置 DolphinDB 连接参数（二选一）。"""
    global _manager, _config
    reset_manager()
    if config_obj is not None:
        _config = config_obj
    else:
        _config = DolphinDBConfig.from_dict(config or {})
    _manager = DolphinDBManager(_config, max_connections=_MAX_BACKTEST_CONNECTIONS)


def get_connection_config() -> Optional[DolphinDBConfig]:
    return _config


def _get_manager() -> DolphinDBManager:
    global _manager, _config
    if _manager is None:
        if _config is None:
            _config = DolphinDBConfig()
        _manager = DolphinDBManager(_config, max_connections=_MAX_BACKTEST_CONNECTIONS)
    return _manager


def _select_dividend_fields(df: pd.DataFrame, dividend_type: str) -> pd.DataFrame:
    if df is None or df.empty:
        return df
    dt = dividend_type.lower()
    if dt not in ("front", "back", "front_ratio", "back_ratio"):
        return df
    field_map = {
        f"open_{dt}": "open",
        f"high_{dt}": "high",
        f"low_{dt}": "low",
        f"close_{dt}": "close",
    }
    df_result = df.copy()
    missing_fields = [k for k in field_map.keys() if k not in df.columns]
    if missing_fields:
        return df
    for adj_field, std_field in field_map.items():
        if adj_field in df.columns:
            df_result[std_field] = df[adj_field]
    return df_result


def _convert_time_to_xtdata_format(
    df: pd.DataFrame, period: str, keep_time_column: bool = False
) -> pd.DataFrame:
    if df is None or df.empty:
        return df
    if "time" not in df.columns:
        return df
    df = df.copy()
    if not pd.api.types.is_datetime64_any_dtype(df["time"]):
        if df["time"].dtype in ["int64", "int32", "float64"]:
            df["time"] = pd.to_datetime(df["time"], unit="ms") + pd.Timedelta(hours=8)
        else:
            df["time"] = pd.to_datetime(df["time"])
    df["time"] = df["time"].astype("datetime64[ns]")
    if period == "1d":
        df.index = df["time"].dt.strftime("%Y%m%d")
        df.index.name = None
        if keep_time_column:
            df["time"] = (df["time"].astype("int64") // 10**6 - 8 * 3600 * 1000).astype("int64")
        else:
            df = df.drop(columns=["time"])
    elif period in ["1m", "5m"]:
        df.index = df["time"].dt.strftime("%Y%m%d%H%M%S")
        df.index.name = None
        df = df.drop(columns=["time"])
    else:
        df["time"] = (df["time"].astype("int64") // 10**6 - 8 * 3600 * 1000).astype("int64")
        df = df.set_index("time")
        df.index.name = None
    return df


def get_market_data_ex(
    field_list: List[str],
    stock_list: List[str],
    period: str,
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    count: int = -1,
    dividend_type: str = "none",
    fill_data: bool = False,
) -> Dict[str, pd.DataFrame]:
    manager = _get_manager()
    result: Dict[str, pd.DataFrame] = {}
    dt = dividend_type.lower() if dividend_type else "none"
    query_fields = None
    if field_list:
        query_fields = ["time"] + [f for f in field_list if f != "time"]
        if dt in ("front", "back"):
            query_fields += [f"open_{dt}", f"high_{dt}", f"low_{dt}", f"close_{dt}"]
    for stock in stock_list:
        try:
            df = manager.get_kline_data(
                stock, period, start_time, end_time, fields=query_fields
            )
            if df is None or df.empty:
                result[stock] = pd.DataFrame(columns=field_list if field_list else [])
                continue
            if dividend_type and dt != "none":
                df = _select_dividend_fields(df, dividend_type)
            keep_time = not field_list or "time" in field_list
            df = _convert_time_to_xtdata_format(df, period, keep_time_column=keep_time)
            if field_list:
                available = [f for f in field_list if f in df.columns]
                df = df[available].copy()
            else:
                basic_fields = [
                    "time",
                    "open",
                    "high",
                    "low",
                    "close",
                    "volume",
                    "amount",
                    "settelementPrice",
                    "openInterest",
                    "preClose",
                    "suspendFlag",
                ]
                available = [f for f in basic_fields if f in df.columns]
                df = df[available].copy()
            result[stock] = df
        except Exception:
            result[stock] = pd.DataFrame(columns=field_list if field_list else [])
    return result


def get_market_data(
    field_list: List[str],
    stock_list: List[str],
    period: str,
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    count: int = -1,
    dividend_type: str = "none",
    fill_data: bool = False,
) -> Dict[str, pd.DataFrame]:
    data = get_market_data_ex(
        field_list,
        stock_list,
        period,
        start_time,
        end_time,
        count,
        dividend_type,
        fill_data,
    )
    if not data or all(df is None or df.empty for df in data.values()):
        return {field: pd.DataFrame() for field in (field_list or [])}
    result = {}
    fields_to_pivot = field_list if field_list else []
    if not fields_to_pivot and data:
        for df in data.values():
            if df is not None and not df.empty:
                fields_to_pivot = list(df.columns)
                break
    for field in fields_to_pivot:
        field_data = {}
        for stock, df in data.items():
            if df is None or df.empty or field not in df.columns:
                continue
            field_data[stock] = df[field]
        if field_data:
            result[field] = pd.DataFrame(field_data).T
        else:
            result[field] = pd.DataFrame()
    return result


def download_history_data(
    stock_code: str,
    period: str,
    start_time: Optional[str],
    end_time: Optional[str],
    incrementally: bool = False,
) -> bool:
    manager = _get_manager()
    try:
        df = manager.get_kline_data(stock_code, period, start_time, end_time)
        return df is not None and not df.empty
    except Exception:
        return False


def get_local_data(
    field_list: List[str],
    stock_list: List[str],
    period: str,
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    count: Optional[int] = None,
    dividend_type: str = "none",
    fill_data: bool = False,
) -> Dict[str, pd.DataFrame]:
    return get_market_data_ex(
        field_list=field_list,
        stock_list=stock_list,
        period=period,
        start_time=start_time,
        end_time=end_time,
        dividend_type=dividend_type,
        fill_data=fill_data,
    )
