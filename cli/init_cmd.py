# coding: utf-8
"""kh init - 首次使用引导配置"""
import os
import sys
import shutil
import glob
from cli import settings
from cli.utils import ok, err, warn, info, bold, green, dim, get_code_dir


def run(args):
    print()
    print(f"  ╔══════════════════════════════════════════╗")
    print(f"  ║   看海量化回测平台 CLI 初始化向导          ║")
    print(f"  ╚══════════════════════════════════════════╝")

    cfg = dict(settings.DEFAULTS)

    # 步骤1: 回测数据源
    print(f"\n  ── 步骤 1/5: 回测数据源 ────────────────────\n")
    print("  请选择回测数据源:")
    print("    [1] DuckDB 本地数据库 (推荐，离线快速)")
    print("    [2] miniQMT (需 QMT 客户端运行)")
    print("    [3] DolphinDB (远程 DFS 表)")
    choice = _input("  > ", default="1")
    if choice == "2":
        cfg["backtest_data_source"] = "miniqmt"
    elif choice == "3":
        cfg["backtest_data_source"] = "dolphindb"
    else:
        cfg["backtest_data_source"] = "duckdb"

    # 步骤2: 路径配置
    print(f"\n  ── 步骤 2/5: 数据路径 ──────────────────────\n")
    if cfg["backtest_data_source"] == "dolphindb":
        print("  DolphinDB 连接 (默认可直接回车使用本地单机):")
        cfg["dolphindb_host"] = _input("  主机: ", default="127.0.0.1")
        cfg["dolphindb_port"] = _input("  端口: ", default="8848")
        cfg["dolphindb_userid"] = _input("  用户: ", default="admin")
        cfg["dolphindb_password"] = _input("  密码: ", default="")
        cfg["dolphindb_database"] = _input("  库路径 dfs://: ", default="dfs://khquant")
        cfg["dolphindb_table_1d"] = _input("  日线表名: ", default="kline_1d")
        ok("DolphinDB 参数已写入配置，表结构需与 GUI 设置说明一致")
    elif cfg["backtest_data_source"] == "duckdb":
        print("  请输入 DuckDB 数据根目录 (包含 SH/SZ/BJ 子目录):")
        while True:
            path = _input("  > ", default=cfg.get("duckdb_data_path", ""))
            if not path:
                warn("路径不能为空")
                continue
            path = os.path.abspath(path)
            if os.path.isdir(path):
                has_market = any(os.path.isdir(os.path.join(path, m)) for m in ("SH", "SZ", "BJ"))
                if has_market:
                    print("  正在扫描数据目录...", end="\r")
                    stock_count = _count_db_files(path)
                    print(" " * 50, end="\r")
                    ok(f"目录有效，发现 {stock_count} 只股票数据")
                else:
                    warn("目录存在，但未发现 SH/SZ/BJ 子目录，请确认路径正确")
            else:
                warn(f"目录不存在，将在首次下载数据时自动创建")
            cfg["duckdb_data_path"] = path
            break
    else:
        print("  请输入 miniQMT 数据路径 (userdata_mini 目录):")
        path = _input("  > ", default=r"D:\国金证券QMT交易端\userdata_mini")
        cfg["qmt_path"] = path
        if os.path.isdir(path):
            ok("路径有效")
        else:
            warn("路径不存在，请确认 QMT 客户端已安装")
        print("\n  请输入 miniQMT 客户端路径 (可选，按回车跳过):")
        client = _input("  > ", default="")
        cfg["client_path"] = client

    # 步骤3: 策略目录
    print(f"\n  ── 步骤 3/5: 策略目录 ──────────────────────\n")
    code_dir = get_code_dir()
    print("  请设置策略文件存放目录:")
    warn("建议使用独立目录，不要放在程序安装目录或源码目录下")
    info(f"示例: D:\\CLIstrategies")
    print()
    while True:
        s_dir = _input("  > ", default=cfg.get("strategy_dir", ""))
        if not s_dir:
            warn("策略目录不能为空")
            continue
        s_dir = os.path.abspath(s_dir)
        # 检查是否指向了程序自身目录
        if os.path.normcase(s_dir).startswith(os.path.normcase(code_dir)):
            warn("该路径在程序目录下，建议选择独立目录")
            yn = _input("  确定使用此路径? [y/N] ", default="n")
            if yn.lower() not in ("y", "yes"):
                continue
        cfg["strategy_dir"] = s_dir
        break

    # 创建目录并复制内置示例策略
    os.makedirs(s_dir, exist_ok=True)
    builtin_dir = os.path.join(code_dir, "strategies")
    copied = []
    if os.path.isdir(builtin_dir):
        for ext in ("*.py", "*.kh"):
            for src in glob.glob(os.path.join(builtin_dir, ext)):
                fname = os.path.basename(src)
                dst = os.path.join(s_dir, fname)
                if not os.path.exists(dst):
                    shutil.copy2(src, dst)
                    copied.append(fname)

    if copied:
        ok(f"已复制 {len(copied)} 个内置示例到策略目录")
        py_count = sum(1 for f in copied if f.endswith(".py"))
        kh_count = sum(1 for f in copied if f.endswith(".kh"))
        info(f"策略 {py_count} 个, 配置 {kh_count} 个 → {s_dir}")
    else:
        ok(f"策略目录: {s_dir}")
        if os.path.isdir(builtin_dir):
            info("目录中已有同名文件，跳过复制")

    # 步骤4: 数据源配置
    print(f"\n  ── 步骤 4/5: 数据源配置 (可选) ─────────────\n")

    # Tushare
    yn = _input("  是否配置 Tushare? (用于从 Tushare 下载数据) [y/N] ", default="n")
    if yn.lower() in ("y", "yes"):
        token = _input("  请输入 Tushare Token: ")
        if token:
            import base64
            cfg["tushare_token"] = base64.b64encode(token.encode()).decode()
            success = _test_tushare(token, cfg.get("tushare_api_url", ""))
            if success:
                ok("Token 验证成功")
            else:
                warn("Token 验证失败，已保存，可稍后在 kh config set 中修改")

    # BaoStock
    yn = _input("\n  是否启用 BaoStock? (免费数据源，无需 Token) [Y/n] ", default="y")
    if yn.lower() not in ("n", "no"):
        cfg["baostock_enabled"] = True
        try:
            import baostock
            ok("BaoStock 可用")
        except ImportError:
            warn("baostock 未安装，请运行: pip install baostock")
            cfg["baostock_enabled"] = False

    # 步骤5: 其他
    print(f"\n  ── 步骤 5/5: 其他参数 ──────────────────────\n")
    rate = _input("  无风险利率 (默认 0.03): ", default="0.03")
    try:
        cfg["risk_free_rate"] = float(rate)
    except ValueError:
        cfg["risk_free_rate"] = 0.03

    # 保存
    settings.save(cfg)

    # 摘要
    print(f"\n  {'='*46}")
    ok(f"配置已保存到 {settings.SETTINGS_FILE}")
    print()
    print("  配置摘要:")
    src = cfg["backtest_data_source"]
    info(f"回测数据源:  {'DuckDB' if src == 'duckdb' else 'DolphinDB' if src == 'dolphindb' else 'miniQMT'}")
    if src == "duckdb":
        info(f"数据目录:    {cfg['duckdb_data_path']}")
    elif src == "dolphindb":
        info(f"DolphinDB:   {cfg.get('dolphindb_host')}:{cfg.get('dolphindb_port')} {cfg.get('dolphindb_database')}")
    else:
        info(f"QMT路径:     {cfg['qmt_path']}")
    info(f"策略目录:    {cfg.get('strategy_dir', '未配置')}")
    info(f"Tushare:     {'已配置' if cfg.get('tushare_token') else '未配置'}")
    info(f"BaoStock:    {'已启用' if cfg.get('baostock_enabled') else '未启用'}")
    # 5分钟上手提示
    example_kh = "【1-MA策略案例】双均线精简_使用khMA函数.kh"
    print(f"\n  现在可以使用 kh 命令了。5 分钟上手流程:")
    print(f"    {dim('kh data stats')}                            查看数据库概况")
    print(f"    {dim('kh strategy list')}                         查看可用策略")
    print(f"    {dim(f'kh run {example_kh} --report')}  运行回测并生成报告")
    print(f"  {'='*46}\n")


def _input(prompt, default=""):
    try:
        val = input(prompt).strip()
        return val if val else default
    except (EOFError, KeyboardInterrupt):
        print()
        sys.exit(0)


def _count_db_files(path):
    """只统计 SH/SZ/BJ 子目录下的 .db 文件（即 DuckDB 股票数据）"""
    count = 0
    for market in ("SH", "SZ", "BJ"):
        market_dir = os.path.join(path, market)
        if not os.path.isdir(market_dir):
            continue
        for f in os.listdir(market_dir):
            if f.endswith(".db") and f != "metadata.db":
                count += 1
    return count


def _test_tushare(token, api_url=""):
    try:
        from duckdb_storage.tushare_importer import TushareImporter
        imp = TushareImporter(token, api_url=api_url)
        return imp.test_connection()
    except Exception:
        return False
