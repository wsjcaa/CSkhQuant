# coding: utf-8
"""全局配置管理 (~/.khquant/settings.json)"""
import os
import json

SETTINGS_DIR = os.path.join(os.path.expanduser("~"), ".khquant")
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "settings.json")

DEFAULTS = {
    "backtest_data_source": "duckdb",
    "duckdb_data_path": "",
    "dolphindb_host": "127.0.0.1",
    "dolphindb_port": "8848",
    "dolphindb_userid": "admin",
    "dolphindb_password": "",
    "dolphindb_database": "dfs://khquant",
    "dolphindb_symbol_column": "code",
    "dolphindb_time_column": "bar_time",
    "dolphindb_table_1d": "kline_1d",
    "dolphindb_table_1m": "kline_1m",
    "dolphindb_table_5m": "kline_5m",
    "dolphindb_table_tick": "kline_tick",
    "strategy_dir": "",
    "qmt_path": "",
    "client_path": "",
    "tushare_token": "",
    "tushare_api_url": "https://api.tushare.pro",
    "tushare_use_proxy": False,
    "tushare_proxy_url": "",
    "baostock_enabled": False,
    "risk_free_rate": 0.03,
    "volume_limit_enabled": False,
    "participation_rate": 0.1,
    "allow_partial_fill": True,
    "auto_report": False,
}


def is_initialized():
    return os.path.exists(SETTINGS_FILE)


def load():
    if not os.path.exists(SETTINGS_FILE):
        return dict(DEFAULTS)
    with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    merged = dict(DEFAULTS)
    merged.update(data)
    return merged


def save(cfg: dict):
    os.makedirs(SETTINGS_DIR, exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def get(key: str, default=None):
    return load().get(key, default)


def set_value(key: str, value):
    cfg = load()
    if key in ("risk_free_rate", "participation_rate"):
        value = float(value)
    elif key in ("volume_limit_enabled", "tushare_use_proxy", "allow_partial_fill", "baostock_enabled", "auto_report"):
        value = str(value).lower() in ("true", "1", "yes")
    cfg[key] = value
    save(cfg)
