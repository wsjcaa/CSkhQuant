# coding: utf-8
"""kh strategy - 策略管理"""
import os
import ast
import json
import importlib.util
from cli import settings
from cli.utils import ok, err, warn, info, dim, bold, print_table, get_code_dir


def _get_strategy_dir():
    """获取用户配置的策略目录，未配置时回退到内置目录"""
    cfg = settings.load()
    s_dir = cfg.get("strategy_dir", "")
    if s_dir and os.path.isdir(s_dir):
        return s_dir
    code_dir = get_code_dir()
    for d in ("strategies",):
        p = os.path.join(code_dir, d)
        if os.path.isdir(p):
            if not s_dir:
                warn("策略目录未配置，使用内置目录。建议运行 kh init 设置独立策略目录")
            return p
    return None


# ── 策略模板 ──────────────────────────────────────────────────────────

_STRATEGY_TEMPLATE = '''\
# coding: utf-8
"""策略: {name}"""
from khQuantImport import *


def init():
    """初始化策略状态 - 设置全局变量、参数等"""
    pass


def khPreMarket(data):
    """盘前准备 - 返回信号列表"""
    return []


def khHandlebar(data):
    """每根K线触发（主策略逻辑）

    Args:
        data: 包含行情数据的字典，特殊 key:
            - "__current_time__": {{date, time, datetime, timestamp}}
            - 股票代码作为 key，值为 OHLCV 数据

    Returns:
        信号列表: [{{code, action, price, volume, reason}}, ...]
    """
    return []


def khPostMarket(data):
    """盘后清理 - 返回信号列表"""
    return []
'''

_CONFIG_TEMPLATE = {
    "strategy_file": "",
    "backtest": {
        "start_time": "20240101",
        "end_time": "20241231",
        "init_capital": 1000000,
        "period": "1d",
    },
    "data": {
        "kline_period": "1d",
        "stock_list": ["000001.SZ"],
    },
}


def create_strategy(args):
    """创建策略模板文件"""
    name = args.name
    if hasattr(args, 'dir') and args.dir:
        out_dir = os.path.abspath(args.dir)
    else:
        out_dir = _get_strategy_dir()
        if not out_dir:
            err("策略目录未配置，请先运行: kh init")
            return

    if not os.path.isdir(out_dir):
        os.makedirs(out_dir, exist_ok=True)

    py_path = os.path.join(out_dir, f"{name}.py")
    kh_path = os.path.join(out_dir, f"{name}.kh")

    # 检查文件是否已存在
    if os.path.exists(py_path):
        err(f"文件已存在: {py_path}")
        return
    if os.path.exists(kh_path):
        err(f"文件已存在: {kh_path}")
        return

    # 生成 .py
    py_content = _STRATEGY_TEMPLATE.format(name=name)
    with open(py_path, "w", encoding="utf-8") as f:
        f.write(py_content)

    # 生成 .kh
    cfg = json.loads(json.dumps(_CONFIG_TEMPLATE))
    cfg["strategy_file"] = f"{name}.py"
    with open(kh_path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)

    ok(f"策略文件: {py_path}")
    ok(f"配置文件: {kh_path}")


def validate_strategy(args):
    """校验策略文件"""
    path = os.path.abspath(args.path)
    if not os.path.exists(path):
        err(f"文件不存在: {path}")
        return

    import sys
    sys.path.insert(0, os.path.dirname(path))
    try:
        spec = importlib.util.spec_from_file_location("_strategy_check", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception as e:
        err(f"加载失败: {e}")
        return
    finally:
        sys.path.pop(0)

    # 检查必需函数
    has_handlebar = hasattr(mod, "khHandlebar") and callable(mod.khHandlebar)
    has_init = hasattr(mod, "init") and callable(mod.init)
    has_pre = hasattr(mod, "khPreMarket") and callable(mod.khPreMarket)
    has_post = hasattr(mod, "khPostMarket") and callable(mod.khPostMarket)

    if has_handlebar:
        ok("khHandlebar  (必需)")
    else:
        err("缺少 khHandlebar 函数 (必需)")

    if has_init:
        ok("init         (推荐)")
    else:
        warn("缺少 init 函数 (推荐)")

    if has_pre:
        ok("khPreMarket  (可选)")
    else:
        info("缺少 khPreMarket (可选)")

    if has_post:
        ok("khPostMarket (可选)")
    else:
        info("缺少 khPostMarket (可选)")


def info_strategy(args):
    """查看策略信息（纯静态分析）"""
    path = os.path.abspath(args.path)
    if not os.path.exists(path):
        err(f"文件不存在: {path}")
        return

    with open(path, "r", encoding="utf-8") as f:
        source = f.read()

    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as e:
        err(f"语法错误: {e}")
        return

    # 标准回调函数
    standard_callbacks = {"init", "khPreMarket", "khHandlebar", "khPostMarket"}

    # 收集函数定义
    functions = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            tag = " [回调]" if node.name in standard_callbacks else ""
            functions.append(f"{node.name}{tag}")

    # 收集 import
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            imports.append(module)

    print()
    info(f"策略文件: {bold(os.path.basename(path))}")
    print()
    info("函数列表:")
    for fn in functions:
        print(f"    {fn}")
    print()
    info("导入模块:")
    for imp in imports:
        print(f"    {imp}")

    # 检查配套 .kh
    kh_path = os.path.splitext(path)[0] + ".kh"
    print()
    if os.path.exists(kh_path):
        ok(f"配套配置: {os.path.basename(kh_path)}")
    else:
        info(f"无配套 .kh 文件")


def list_strategies(args):
    """列出可用策略"""
    search_dirs = []

    if args.dir:
        search_dirs.append(os.path.abspath(args.dir))
    else:
        s_dir = _get_strategy_dir()
        if s_dir:
            search_dirs.append(s_dir)

    if not search_dirs:
        err("未找到策略目录，请先运行: kh init")
        return

    print()
    for sdir in search_dirs:
        dirname = os.path.basename(sdir)
        py_files = []
        kh_files = set()

        for f in sorted(os.listdir(sdir)):
            if f.endswith(".py") and not f.startswith("_") and not f.startswith("."):
                py_files.append(f)
            elif f.endswith(".kh"):
                kh_files.add(os.path.splitext(f)[0])

        if not py_files:
            continue

        info(f"{bold(dirname + '/')} ({len(py_files)} 个策略)")
        headers = ["#", "策略文件", "配套.kh"]
        rows = []
        for i, f in enumerate(py_files, 1):
            name = os.path.splitext(f)[0]
            kh_name = f"{name}.kh" if name in kh_files else "-"
            rows.append([str(i), f, kh_name])
        print_table(headers, rows)
        print()
