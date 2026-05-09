# coding: utf-8
"""CLI 共享工具函数"""
import os
import sys
import time

# 确保 stdout 支持 UTF-8
if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

# ANSI 颜色
_NO_COLOR = os.environ.get("NO_COLOR") or not sys.stdout.isatty()

def _c(code, text):
    return text if _NO_COLOR else f"\033[{code}m{text}\033[0m"

def green(t):  return _c("32", t)
def red(t):    return _c("31", t)
def yellow(t): return _c("33", t)
def cyan(t):   return _c("36", t)
def dim(t):    return _c("90", t)
def bold(t):   return _c("1", t)

def ok(msg):   print(f"  {green('OK')} {msg}")
def err(msg):  print(f"  {red('ERR')} {msg}")
def warn(msg): print(f"  {yellow('WARN')} {msg}")
def info(msg): print(f"  {cyan('>')} {msg}")


def print_table(headers, rows, indent=2):
    """简单表格打印"""
    if not rows:
        print(" " * indent + dim("(无数据)"))
        return
    cols = len(headers)
    widths = [len(h) for h in headers]
    str_rows = []
    for row in rows:
        sr = [str(v) for v in row]
        while len(sr) < cols:
            sr.append("")
        str_rows.append(sr)
        for i, v in enumerate(sr[:cols]):
            widths[i] = max(widths[i], _display_width(v))

    pad = " " * indent
    sep = pad + "─" * (sum(widths) + 3 * (cols - 1) + 2)
    hdr = pad + "  ".join(h.ljust(widths[i] + len(h) - _display_width(h)) for i, h in enumerate(headers))
    print(sep)
    print(hdr)
    print(sep)
    for sr in str_rows:
        line = pad + "  ".join(sr[i].ljust(widths[i] + len(sr[i]) - _display_width(sr[i])) for i in range(cols))
        print(line)
    print(sep)


def _display_width(s):
    """计算字符串显示宽度（中文占2）"""
    w = 0
    for ch in s:
        w += 2 if '\u4e00' <= ch <= '\u9fff' or '\u3000' <= ch <= '\u303f' or '\uff00' <= ch <= '\uffef' else 1
    return w


def progress_bar(current, total, width=30, prefix="", suffix=""):
    """终端进度条"""
    pct = current / total if total else 0
    filled = int(width * pct)
    bar = "█" * filled + "░" * (width - filled)
    line = f"\r  [{bar}] {pct:>5.1%}  {current}/{total}  {prefix}{suffix}"
    sys.stdout.write(line)
    sys.stdout.flush()
    if current >= total:
        print()


# 预设股票池名称 → (描述, CSV文件名)
POOL_MAP = {
    "a":       ("沪深A股", "沪深A股_股票列表.csv"),
    "sha":     ("上证A股", "上证A股_股票列表.csv"),
    "sza":     ("深证A股", "深证A股_股票列表.csv"),
    "hs300":   ("沪深300", "沪深300成分股_股票列表.csv"),
    "sz50":    ("上证50",  "上证50成分股_股票列表.csv"),
    "zz500":   ("中证500", "中证500成分股_股票列表.csv"),
    "gem":     ("创业板",  "创业板_股票列表.csv"),
    "star":    ("科创板",  "科创板_股票列表.csv"),
    "etf":     ("沪深ETF", "沪深ETF_股票列表.csv"),
    "t0etf":   ("T0型ETF", "T0型ETF_股票列表.csv"),
    "t0stock": ("T0股票型ETF", "T0股票型ETF_股票列表.csv"),
    "bond":    ("沪深转债", "沪深转债_股票列表.csv"),
    "index":   ("常用指数", "常用指数_股票列表.csv"),
}


def resolve_stock_list(stocks=None, pool=None, file=None):
    """从多种来源解析股票列表"""
    result = []
    code_dir = get_code_dir()
    data_dir = os.path.join(code_dir, "data")

    if stocks:
        # 兼容逗号/空白混合分隔（PowerShell 未加引号时可能把逗号表达式转为空白分隔）
        import re
        parts = [s for s in re.split(r"[\s,]+", str(stocks)) if s]
        # 命令行直接输入的代码也统一标准化（如 000001 -> 000001.SZ）
        result.extend([_normalize_code(s.strip()) for s in parts if s.strip()])

    if pool:
        for p in pool.split(","):
            p = p.strip().lower()
            if p not in POOL_MAP:
                err(f"未知股票池: {p}，可用: {', '.join(POOL_MAP.keys())}")
                continue
            desc, csv_name = POOL_MAP[p]
            csv_path = os.path.join(data_dir, csv_name)
            if not os.path.exists(csv_path):
                # 尝试 stock_lists 子目录
                csv_path = os.path.join(data_dir, "stock_lists", csv_name)
            if os.path.exists(csv_path):
                codes = _read_stock_csv(csv_path)
                info(f"股票池 {desc}: {len(codes)} 只")
                result.extend(codes)
            else:
                err(f"股票池文件不存在: {csv_name}")
                err(f"请先运行: kh data update-pool {p}")

    if file:
        if os.path.exists(file):
            codes = _read_stock_csv(file)
            info(f"从文件加载: {len(codes)} 只")
            result.extend(codes)
        else:
            err(f"文件不存在: {file}")

    seen = set()
    deduped = []
    for c in result:
        if c not in seen:
            seen.add(c)
            deduped.append(c)
    return deduped


def _read_stock_csv(path):
    """读取股票列表CSV（支持多种格式）"""
    codes = []
    import csv
    with open(path, "r", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        if not header:
            return codes
        # 尝试找代码列
        code_col = 0
        for i, h in enumerate(header):
            if h.strip().lower() in ("代码", "code", "stock_code", "ts_code", "证券代码"):
                code_col = i
                break
        else:
            first = header[0].strip()
            if "." in first or first.isdigit():
                codes.append(_normalize_code(first))
        for row in reader:
            if row and row[code_col].strip():
                codes.append(_normalize_code(row[code_col].strip()))
    return codes


def _normalize_code(code):
    """标准化股票代码（补市场后缀）"""
    code = code.strip().upper()
    # 兼容 PowerShell 未加引号时前导 0 丢失（如 000001 -> 1）
    if code.isdigit() and len(code) < 6:
        code = code.zfill(6)
    if "." in code:
        return code
    if code.startswith(("6", "5")):
        return code + ".SH"
    elif code.startswith(("0", "3")):
        return code + ".SZ"
    elif code.startswith(("4", "8")):
        return code + ".BJ"
    return code


def ensure_initialized():
    """检查是否已初始化"""
    from cli import settings
    if not settings.is_initialized():
        err("尚未初始化，请先运行: kh init")
        sys.exit(1)


def handle_duckdb_locked(exc):
    """处理 DuckDB 文件被占用的异常，解析 PID 并给出提示。返回 True 表示已处理。"""
    import re
    msg = str(exc)
    if "Cannot open file" not in msg and "已被" not in msg and "is already open" not in msg:
        return False

    err("DuckDB 数据库被其他进程占用，无法打开")

    # 从错误信息中提取文件路径
    file_match = re.search(r'Cannot open file "([^"]+)"', msg)
    if file_match:
        info(f"被锁文件: {file_match.group(1)}")

    # 从错误信息中提取 PID 和进程名
    pid_match = re.search(r'\(PID\s+(\d+)\)', msg)
    proc_match = re.search(r'open in\s+(.+?)\s*\(PID', msg)
    if pid_match:
        pid = pid_match.group(1)
        proc_name = proc_match.group(1).strip() if proc_match else "python.exe"
        info(f"占用进程: {proc_name} (PID {pid})")
        print()
        info("请先关闭占用程序（如 GUI、数据查看器），或手动结束进程:")
        print(f"    {bold(f'taskkill /pid {pid} /f')}")
    else:
        print()
        info("请关闭正在使用数据库的程序（如 GUI、数据查看器）后重试")

    print()
    return True


def get_code_dir():
    """获取项目代码根目录（兼容 PyInstaller 打包）"""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def check_xtquant(exit_on_fail=True):
    """检测 xtquant 是否可连接，不可用时报错退出"""
    try:
        from xtquant import xtdata
        xtdata.enable_hello = False
        days = xtdata.get_trading_dates("SH", "20260101", "20260110")
        if days is not None:
            return True
    except ImportError:
        err("xtquant 未安装，请先安装 xtquant 或切换数据源")
        if exit_on_fail:
            sys.exit(1)
        return False
    except Exception:
        pass
    err("xtquant 无法连接，请确认 QMT 客户端已启动并登录")
    err("若使用 DuckDB / DolphinDB 数据源，请运行: kh config set backtest_data_source duckdb 或 dolphindb")
    if exit_on_fail:
        sys.exit(1)
    return False
