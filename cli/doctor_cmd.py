# coding: utf-8
"""kh doctor - 环境诊断"""
import os
import sys
from cli import settings
from cli.utils import ok, err, warn, info, bold, dim, get_code_dir


def run(args):
    print()
    try:
        from version import get_version
        ver = get_version()
    except Exception:
        ver = "?"
    print(f"  看海量化回测平台 {bold(f'v{ver}')} 环境诊断")
    print(f"  {'═'*42}")

    passed = 0
    warnings = 0

    # Python 版本
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    ok(f"Python {py_ver}")
    passed += 1

    # 核心依赖
    deps = [
        ("PyQt5", "PyQt5"),
        ("numpy", "numpy"),
        ("pandas", "pandas"),
        ("duckdb", "duckdb"),
        ("matplotlib", "matplotlib"),
        ("Pillow", "PIL"),
        ("holidays", "holidays"),
        ("requests", "requests"),
        ("psutil", "psutil"),
    ]
    for name, module in deps:
        try:
            m = __import__(module)
            ver = getattr(m, "__version__", getattr(m, "VERSION", ""))
            ok(f"{name} {ver}")
            passed += 1
        except ImportError:
            if name in ("PyQt5",):
                warn(f"{name} 未安装 (CLI 不需要，但 GUI 需要)")
                warnings += 1
            else:
                err(f"{name} 未安装")
                warnings += 1

    # 可选依赖
    optional = [("xtquant", "xtquant"), ("baostock", "baostock"), ("schedule", "schedule")]
    for name, module in optional:
        try:
            __import__(module)
            ok(f"{name} (可选)")
            passed += 1
        except ImportError:
            if name == "schedule":
                warn(f"{name} 未安装 (仅影响 kh data sync --schedule)")
            else:
                warn(f"{name} 未安装 (仅影响 {name} 数据源)")
            warnings += 1

    print(f"  {'─'*42}")

    # 数据源状态
    cfg = settings.load() if settings.is_initialized() else {}

    if cfg.get("duckdb_data_path"):
        dp = cfg["duckdb_data_path"]
        if os.path.isdir(dp):
            print("  正在扫描数据目录...", end="\r")
            db_count = 0
            for m in ("SH", "SZ", "BJ"):
                md = os.path.join(dp, m)
                if os.path.isdir(md):
                    db_count += sum(1 for f in os.listdir(md) if f.endswith(".db") and f != "metadata.db")
            print(" " * 50, end="\r")
            ok(f"DuckDB 数据目录: {dp} ({db_count} 只)")
            passed += 1
        else:
            warn(f"DuckDB 数据目录不存在: {dp}")
            warnings += 1
    else:
        warn("DuckDB 数据目录未配置")
        warnings += 1

    if cfg.get("tushare_token"):
        ok("Tushare Token 已配置")
        passed += 1
    else:
        info("Tushare 未配置 (可选)")

    if cfg.get("baostock_enabled"):
        ok("BaoStock 已启用")
        passed += 1

    # 配置路径校验
    if cfg.get("qmt_path"):
        qp = cfg["qmt_path"]
        if os.path.isdir(qp):
            ok(f"QMT 路径有效: {qp}")
            passed += 1
        else:
            warn(f"QMT 路径不存在: {qp}")
            warnings += 1

    if cfg.get("tushare_token"):
        import base64
        try:
            base64.b64decode(cfg["tushare_token"])
            ok("Tushare Token 格式正确 (base64)")
            passed += 1
        except Exception:
            warn("Tushare Token 非 base64 编码，将作为明文使用")
            warnings += 1

    # 策略目录
    s_dir = cfg.get("strategy_dir", "")
    if s_dir:
        if os.path.isdir(s_dir):
            py_count = sum(1 for f in os.listdir(s_dir) if f.endswith(".py") and not f.startswith("_"))
            ok(f"策略目录: {s_dir} ({py_count} 个策略)")
            passed += 1
        else:
            warn(f"策略目录不存在: {s_dir}")
            warnings += 1
    else:
        warn("策略目录未配置，请运行: kh init")
        warnings += 1

    # 回测结果
    results_dir = os.path.join(get_code_dir(), "backtest_results")
    if os.path.isdir(results_dir):
        count = len([d for d in os.listdir(results_dir)
                     if os.path.isdir(os.path.join(results_dir, d))])
        ok(f"回测历史: {count} 次")
        passed += 1

    print(f"  {'═'*42}")
    print(f"  总计: {bold(str(passed))} 通过, {bold(str(warnings))} 警告")
    print()
