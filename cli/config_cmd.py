# coding: utf-8
"""kh config - 查看/修改全局配置"""
import base64
from cli import settings
from cli.utils import ok, err, warn, info, dim, bold


_DISPLAY_MAP = {
    "backtest_data_source": "回测数据源",
    "duckdb_data_path": "DuckDB 路径",
    "dolphindb_host": "DolphinDB 主机",
    "dolphindb_port": "DolphinDB 端口",
    "dolphindb_userid": "DolphinDB 用户",
    "dolphindb_password": "DolphinDB 密码",
    "dolphindb_database": "DolphinDB 库路径",
    "dolphindb_symbol_column": "DolphinDB 代码列",
    "dolphindb_time_column": "DolphinDB 时间列",
    "dolphindb_table_1d": "DolphinDB 日线表",
    "dolphindb_table_1m": "DolphinDB 1m表",
    "dolphindb_table_5m": "DolphinDB 5m表",
    "dolphindb_table_tick": "DolphinDB Tick表",
    "strategy_dir": "策略目录",
    "qmt_path": "miniQMT 数据路径",
    "client_path": "miniQMT 客户端路径",
    "tushare_token": "Tushare Token",
    "tushare_api_url": "Tushare API URL",
    "tushare_use_proxy": "Tushare 代理",
    "tushare_proxy_url": "Tushare 代理地址",
    "baostock_enabled": "BaoStock",
    "risk_free_rate": "无风险利率",
    "volume_limit_enabled": "成交量限制",
    "participation_rate": "参与率",
    "allow_partial_fill": "允许部分成交",
    "auto_report": "自动生成报告",
}


def _format_value_for_show(key, value):
    """格式化配置值用于展示（敏感字段脱敏）"""
    if key == "tushare_token":
        if not value:
            return dim("未配置")
        try:
            decoded = base64.b64decode(str(value)).decode()
            if len(decoded) > 8:
                masked = decoded[:4] + "****" + decoded[-4:]
            else:
                masked = "****"
            return f"已配置 (token: {masked})"
        except Exception:
            return "已配置 (token: ****)"
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None or value == "":
        return dim("未配置")
    return str(value)


def show(args):
    cfg = settings.load()
    print()

    # 完整展示：优先按 DEFAULTS 顺序，再补充自定义字段
    ordered_keys = list(settings.DEFAULTS.keys())
    extra_keys = [k for k in cfg.keys() if k not in settings.DEFAULTS]
    all_keys = ordered_keys + sorted(extra_keys)

    pad = max(len(_DISPLAY_MAP.get(k, k)) for k in all_keys) if all_keys else 0
    for key in all_keys:
        label = _DISPLAY_MAP.get(key, key)
        val = _format_value_for_show(key, cfg.get(key))
        info(f"{label:<{pad}}: {val}")

    print()
    info(f"配置文件: {dim(settings.SETTINGS_FILE)}")
    print()


_VALIDATORS = {
    "risk_free_rate": (float, 0.0, 1.0, "范围 0.0~1.0"),
    "participation_rate": (float, 0.0, 1.0, "范围 0.0~1.0"),
    "backtest_data_source": (
        str,
        ["duckdb", "miniqmt", "xtdata", "dolphindb"],
        "可选值: duckdb, dolphindb, miniqmt, xtdata",
    ),
}


def set_cmd(args):
    key = args.key
    value = args.value

    if key == "tushare_token":
        import base64
        value = base64.b64encode(value.encode()).decode()

    if key not in settings.DEFAULTS and key not in _DISPLAY_MAP:
        err(f"未知配置项: {key}")
        print(f"  可用配置项: {', '.join(settings.DEFAULTS.keys())}")
        return

    # 值域校验
    if key in _VALIDATORS:
        spec = _VALIDATORS[key]
        typ = spec[0]
        try:
            converted = typ(value)
        except (ValueError, TypeError):
            err(f"{key} 类型错误，应为 {typ.__name__}")
            return
        if typ is float:
            lo, hi, msg = spec[1], spec[2], spec[3]
            if not (lo <= converted <= hi):
                err(f"{key} = {converted} 不合法: {msg}")
                return
            value = converted
        elif typ is str:
            choices, msg = spec[1], spec[2]
            if converted not in choices:
                err(f"{key} = {converted} 不合法: {msg}")
                return

    settings.set_value(key, value)
    display_name = _DISPLAY_MAP.get(key, key)
    show_val = value if key != "tushare_token" else "****"
    ok(f"{display_name} 已设为: {show_val}")


def reset_config(args):
    """重置配置为默认值"""
    print()
    warn("此操作将重置所有配置项为默认值")
    try:
        confirm = input("  确认重置? [y/N]: ").strip().lower()
    except EOFError:
        confirm = ""
    if confirm != "y":
        info("已取消")
        return
    settings.save(dict(settings.DEFAULTS))
    ok("配置已重置为默认值")
