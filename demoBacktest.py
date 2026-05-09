#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
纯代码(Headless)回测入口 —— 完全脱离GUI运行
=============================================
用法:
  python demoBacktest.py                              # 使用脚本底部配置的默认路径
  python demoBacktest.py strategies/your_config.kh   # 指定 .kh 配置文件

适用场景:
  - 在命令行 / 服务器 / 无界面环境中跑回测
  - 批量参数扫描 / 网格搜索

★ 需要修改的地方：底部 __main__ 块里的 default_config 路径，
                  以及下方 headless_settings 字典中标注 ← 的几行。
"""

import sys
import os
import json
import glob
import logging

# ── 日志格式 ──────────────────────────────────────────────────────────────────
# 可改 level=logging.DEBUG 获取更详细的调试输出
# 可改 level=logging.WARNING 只看警告/错误，减少噪音
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%H:%M:%S'
)

# ── 路径初始化（不要动）──────────────────────────────────────────────────────
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from khFrame import KhQuantFramework, MyTraderCallback


# ─────────────────────────────────────────────────────────────────────────────
# 辅助函数（不需要修改）
# ─────────────────────────────────────────────────────────────────────────────

def get_latest_backtest_dir(base_dir: str = "backtest_results") -> str:
    """获取最新的回测结果目录"""
    if not os.path.exists(base_dir):
        return None
    subdirs = [d for d in glob.glob(os.path.join(base_dir, "*")) if os.path.isdir(d)]
    if not subdirs:
        return None
    subdirs.sort(key=os.path.getmtime, reverse=True)
    return subdirs[0]


def print_backtest_summary(backtest_dir: str):
    """打印回测结果摘要"""
    import pandas as pd
    if not backtest_dir or not os.path.exists(backtest_dir):
        return
    summary_path = os.path.join(backtest_dir, "summary.csv")
    if not os.path.exists(summary_path):
        return
    try:
        df = pd.read_csv(summary_path)
        if len(df) == 0:
            return
        stats = df.iloc[0].to_dict()
    except Exception:
        return

    print(f"\n{'='*60}")
    print(f"[ 回测结果摘要 ]")
    print(f"{'='*60}")
    print(f"  回测目录:   {os.path.basename(backtest_dir)}")
    print(f"  交易天数:   {stats.get('trade_days', 0)} 天")
    print(f"  初始资金:   {stats.get('init_capital', 0):,.2f}")
    print(f"  最终资金:   {stats.get('final_capital', 0):,.2f}")
    print(f"  总收益率:   {stats.get('total_return', 0):+.2f}%")
    print(f"  年化收益率: {stats.get('annual_return', 0):+.2f}%")
    print(f"  最大回撤:   {stats.get('max_drawdown', 0):.2f}%")
    print(f"{'='*60}\n")


# ─────────────────────────────────────────────────────────────────────────────
# 核心回测函数
# ─────────────────────────────────────────────────────────────────────────────

def run_headless_backtest(config_path: str):
    if not os.path.exists(config_path):
        logging.error(f"配置文件不存在: {config_path}")
        return False

    with open(config_path, "r", encoding="utf-8") as f:
        config = json.load(f)

    strategy_file = config.get('strategy_file', '')

    print(f"{'='*60}")
    print(f" >>> 开始运行纯代码(Headless)回测")
    print(f" 配置文件: {config_path}")
    print(f" 策略文件: {strategy_file}")
    print(f" 回测区间: {config.get('backtest', {}).get('start_time', '')} ~ {config.get('backtest', {}).get('end_time', '')}")
    print(f"{'='*60}")

    try:
        # GUI 回调传 None —— 纯代码模式不需要界面（不要改这行）
        callback = MyTraderCallback(gui=None)

        # ── ★ 在这里修改回测运行参数 ★ ──────────────────────────────────────
        #
        # 这些参数对应 GUI「设置」页面里的选项。
        # 纯代码运行时 GUI 不存在，所以必须在这里手动写死。
        # 保持与你在 GUI 中使用的设置一致，结果才会相同。
        #
        headless_settings = {

            # ── 数据源 ────────────────────────────────────────────────────────
            # 'xtdata' / 'miniqmt' : 从 QMT 客户端拉取（需要 QMT 已登录）
            # 'duckdb'  : 从本地 DuckDB 数据库读取（离线/更快）
            # 'dolphindb': 从 DolphinDB DFS 表读取（需配置 host/port/表名等，与 GUI 设置一致）
            'backtest_data_source': 'duckdb',   # ← 按实际选择

            # DuckDB 数据库根目录（仅 backtest_data_source='duckdb' 时生效）
            # 路径下应有 SH/ SZ/ BJ/ 子目录，每只股票一个 .db 文件
            'duckdb_data_path': 'I:/khData',    # ← 改成你本地的路径

            # DolphinDB（仅 backtest_data_source='dolphindb' 时生效，键名与 Settings 一致）
            # 'dolphindb_host': '127.0.0.1',
            # 'dolphindb_port': '8848',
            # 'dolphindb_userid': 'admin',
            # 'dolphindb_password': '',
            # 'dolphindb_database': 'dfs://khquant',
            # 'dolphindb_table_1d': 'kline_1d',

            # ── 数据初始化 ────────────────────────────────────────────────────
            # True  : 回测前先从 QMT 拉取/更新历史数据（首次使用时建议开启）
            # False : 跳过初始化，直接读现有数据（日常使用推荐，更快）
            'init_data_enabled': False,         # ← 按需开关

            # ── 成交量限制（冲击成本模拟）────────────────────────────────────
            # True  : 启用参与率限制，模拟大资金对市场的冲击
            # False : 不限制，适合小资金策略或快速验证逻辑
            'volume_limit_enabled': False,      # ← 按需开关

            # 参与率：单笔委托量不超过当日该时段成交量的 N%（仅限制开启时生效）
            # 典型值：0.1（10%）；大资金可调低，如 0.05
            'participation_rate': 0.1,

            # 是否允许部分成交（成交量不足时先成交一部分，剩余挂单）
            # True  : 允许（更贴近真实市场）
            # False : 全成或全撤
            'allow_partial_fill': True,
        }
        # ── 参数区结束 ────────────────────────────────────────────────────────

        # 创建框架并运行（不要修改以下几行）
        framework = KhQuantFramework(
            config_path,
            strategy_file,
            trader_callback=callback,
            ui_settings=headless_settings
        )
        framework.run()

        backtest_dir = get_latest_backtest_dir()
        if not backtest_dir:
            logging.error("回测未生成结果目录")
            return False
        summary_path = os.path.join(backtest_dir, "summary.csv")
        if not os.path.exists(summary_path):
            logging.error(f"回测未生成 summary.csv: {backtest_dir}")
            return False
        print_backtest_summary(backtest_dir)

        return True

    except Exception as e:
        logging.error(f"回测执行失败: {e}", exc_info=True)
        return False


# ─────────────────────────────────────────────────────────────────────────────
# ★ 入口：修改 default_config 指向你的 .kh 配置文件 ★
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # 默认 .kh 配置文件路径（命令行未传参时使用）
    # ← 改成你自己的策略配置文件路径
    default_config = os.path.join("strategies", "【1-MA策略案例】双均线精简_使用khMA函数.kh")

    config_path = sys.argv[1] if len(sys.argv) > 1 else default_config
    success = run_headless_backtest(config_path)

    # 强制退出：防止 xtdata 等第三方库的后台线程让进程挂起（不要删）
    os._exit(0 if success else 1)
