#!/usr/bin/env python3
# coding: utf-8
"""
KhQuant CLI - 看海量化回测平台命令行工具

用法:
  python kh.py <command> [options]

示例:
  python kh.py init                          # 首次使用配置
  python kh.py run strategies/【1-MA策略案例】双均线精简_使用khMA函数.kh --report  # 运行回测并生成报告
  python kh.py data stats                    # 数据库统计
  python kh.py result report                 # 生成 HTML 报告
"""
import sys
import os
import argparse

# PyInstaller 打包兼容：frozen 时用 _MEIPASS，否则用 __file__ 目录
if getattr(sys, 'frozen', False):
    _APP_DIR = os.path.dirname(sys.executable)
    _BUNDLE_DIR = getattr(sys, '_MEIPASS', _APP_DIR)
    sys.path.insert(0, _BUNDLE_DIR)
else:
    _APP_DIR = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, _APP_DIR)


def main():
    # Windows 启用 ANSI 颜色
    if sys.platform == "win32":
        os.system("")

    parser = argparse.ArgumentParser(
        prog="kh",
        description="看海量化回测平台 CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", help="可用命令")

    # ── kh init ──
    sub.add_parser("init", help="首次使用引导配置")

    # ── kh config ──
    p_cfg = sub.add_parser("config", help="查看/修改全局配置")
    cfg_sub = p_cfg.add_subparsers(dest="config_action")
    cfg_sub.add_parser("show", help="查看当前配置")
    cfg_sub.add_parser("reset", help="重置为默认配置")
    p_cfg_set = cfg_sub.add_parser("set", help="修改配置项")
    p_cfg_set.add_argument("key", help="配置项名称")
    p_cfg_set.add_argument("value", help="配置值")

    # ── kh run ──
    p_run = sub.add_parser("run", help="执行回测")
    p_run.add_argument("config", help=".kh 配置文件路径")
    p_run.add_argument("-s", "--strategy", help="策略 .py 路径 (覆盖配置)")
    p_run.add_argument("--start", help="开始日期 YYYYMMDD")
    p_run.add_argument("--end", help="结束日期 YYYYMMDD")
    p_run.add_argument("-c", "--capital", help="初始资金")
    p_run.add_argument("--stocks", help="股票池，逗号分隔")
    p_run.add_argument("-p", "--period", help="周期: tick/1m/5m/1d")
    p_run.add_argument("-q", "--quiet", action="store_true", help="静默模式")
    p_run.add_argument("-v", "--verbose", action="store_true", help="详细输出")
    p_run.add_argument("--report", action="store_true", help="完成后生成 HTML 报告")
    p_run.add_argument("--no-open", action="store_true", help="不自动打开报告")
    p_run.add_argument("--json", action="store_true", help="JSON 格式输出")

    # ── kh data ──
    p_data = sub.add_parser("data", help="数据库管理")
    data_sub = p_data.add_subparsers(dest="data_action")

    # data list
    p_dl = data_sub.add_parser("list", help="列出已有股票数据")
    p_dl.add_argument("--market", help="按市场过滤: SH/SZ/BJ")
    p_dl.add_argument("--period", help="按周期过滤: 1d/1m/5m/tick")

    # data stats
    data_sub.add_parser("stats", help="数据库统计概览")

    # data info
    p_di = data_sub.add_parser("info", help="查看单只股票详情")
    p_di.add_argument("code", help="股票代码 (如 000001.SZ)")

    # data download
    p_dd = data_sub.add_parser("download", help="从指定数据源下载数据")
    p_dd.add_argument("--source", required=True, choices=["xtdata", "baostock", "tushare"], help="数据源")
    p_dd.add_argument("--stocks", help="股票代码，逗号分隔")
    p_dd.add_argument("--pool", help="预设股票池名称，逗号分隔")
    p_dd.add_argument("--file", help="股票列表文件路径")
    p_dd.add_argument("--period", default="1d", help="周期: 1d,1m,5m,tick (默认 1d)")
    p_dd.add_argument("--start", help="开始日期 (默认 20200101)")
    p_dd.add_argument("--end", help="结束日期 (默认至今)")
    p_dd.add_argument("--adj", default="front", help="复权: none,front,back,front_ratio,back_ratio (默认 front)")
    p_dd.add_argument("--force", action="store_true", help="强制覆写已有数据")
    p_dd.add_argument("--workers", type=int, default=2, help="并行进程数 (默认 2)")

    # data scan
    p_ds = data_sub.add_parser("scan", help="扫描数据缺口")
    p_ds.add_argument("--period", help="周期 (默认 1d)")
    p_ds.add_argument("--stocks", help="只扫描指定股票")
    p_ds.add_argument("--start", help="扫描起始日期")
    p_ds.add_argument("--end", help="扫描结束日期")
    p_ds.add_argument("--fix", action="store_true", help="自动补充缺失数据")
    p_ds.add_argument("--source", help="补充时使用的数据源")

    # data export
    p_de = data_sub.add_parser("export", help="导出为 CSV")
    p_de.add_argument("code", help="股票代码")
    p_de.add_argument("--period", default="1d", help="周期")
    p_de.add_argument("--start", help="开始日期")
    p_de.add_argument("--end", help="结束日期")
    p_de.add_argument("--output", help="输出文件路径")

    # data repair
    p_dr = data_sub.add_parser("repair", help="WAL 修复")
    p_dr.add_argument("--db-path", help="数据目录")
    p_dr.add_argument("--memory-limit", help="内存限制 (默认 256MB)")

    # data update-pool
    data_sub.add_parser("update-pool", help="更新预设板块成分股列表")

    # data sync
    p_sync = data_sub.add_parser("sync", help="同步当日数据")
    p_sync.add_argument("--period", help="周期 (默认 1d)")
    p_sync.add_argument("--schedule", help="定时执行 (如 15:30)")

    # ── kh result ──
    p_res = sub.add_parser("result", help="回测结果管理")
    res_sub = p_res.add_subparsers(dest="result_action")

    # result list
    p_rl = res_sub.add_parser("list", help="列出所有回测")
    p_rl.add_argument("--all", action="store_true", help="显示全部")
    p_rl.add_argument("--strategy", help="按策略名过滤")
    p_rl.add_argument("--json", action="store_true", help="JSON 格式输出")

    # result show
    p_rs = res_sub.add_parser("show", help="查看回测摘要")
    p_rs.add_argument("dir", nargs="?", help="回测目录")
    p_rs.add_argument("--id", help="按序号指定")
    p_rs.add_argument("--json", action="store_true", help="JSON 格式输出")

    # result report
    p_rr = res_sub.add_parser("report", help="生成 HTML 报告")
    p_rr.add_argument("dir", nargs="?", help="回测目录")
    p_rr.add_argument("--id", help="按序号指定")
    p_rr.add_argument("--index", action="store_true", help="生成索引页")
    p_rr.add_argument("--no-open", action="store_true", help="不自动打开")
    p_rr.add_argument("--output", help="输出路径")

    # result compare
    p_rc = res_sub.add_parser("compare", help="对比多次回测")
    p_rc.add_argument("--last", type=int, default=3, help="对比最近 N 次 (默认 3)")

    # result clean
    p_rcl = res_sub.add_parser("clean", help="清理旧回测")
    p_rcl.add_argument("--keep", type=int, default=10, help="保留最近 N 次 (默认 10)")
    p_rcl.add_argument("--dry-run", action="store_true", help="预览不删除")

    # ── kh strategy ──
    p_str = sub.add_parser("strategy", help="策略管理")
    str_sub = p_str.add_subparsers(dest="strategy_action")
    p_sl = str_sub.add_parser("list", help="列出可用策略")
    p_sl.add_argument("--dir", help="指定策略目录")

    p_sc = str_sub.add_parser("create", help="创建策略模板")
    p_sc.add_argument("name", help="策略名称")
    p_sc.add_argument("--dir", help="输出目录 (默认使用配置的策略目录)")

    p_sv = str_sub.add_parser("validate", help="校验策略文件")
    p_sv.add_argument("path", help="策略 .py 文件路径")

    p_si = str_sub.add_parser("info", help="查看策略信息")
    p_si.add_argument("path", help="策略 .py 文件路径")

    # ── kh tool ──
    p_tool = sub.add_parser("tool", help="小工具")
    tool_sub = p_tool.add_subparsers(dest="tool_action")

    p_td = tool_sub.add_parser("trade-day", help="查询交易日")
    p_td.add_argument("date", nargs="?", help="日期 YYYYMMDD (默认今天)")
    p_td.add_argument("--range-start", help="区间起始")
    p_td.add_argument("--range-end", help="区间结束")

    p_tp = tool_sub.add_parser("pool", help="查看预设股票池")
    p_tp.add_argument("name", nargs="?", help="股票池名称")
    p_tp.add_argument("--all", action="store_true", help="列出所有池")

    # ── kh doctor ──
    sub.add_parser("doctor", help="环境诊断")

    # ── kh version ──
    sub.add_parser("version", help="版本信息")

    # ── kh gui ──
    sub.add_parser("gui", help="启动 GUI 界面")

    # 解析参数
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return

    # 不需要初始化的命令
    NO_INIT = {"init", "version", "doctor", "gui"}

    if args.command not in NO_INIT:
        from cli.utils import ensure_initialized
        ensure_initialized()

    # 路由
    if args.command == "init":
        from cli.init_cmd import run
        run(args)

    elif args.command == "config":
        from cli.config_cmd import show, set_cmd, reset_config
        if args.config_action == "set":
            set_cmd(args)
        elif args.config_action == "reset":
            reset_config(args)
        else:
            show(args)

    elif args.command == "run":
        from cli.run_cmd import run
        run(args)

    elif args.command == "data":
        from cli import data_cmd
        actions = {
            "list": data_cmd.list_data,
            "stats": data_cmd.stats,
            "info": data_cmd.info_cmd,
            "download": data_cmd.download,
            "scan": data_cmd.scan,
            "export": data_cmd.export,
            "repair": data_cmd.repair,
            "update-pool": data_cmd.update_pool,
            "sync": data_cmd.sync,
        }
        action = args.data_action
        if action in actions:
            actions[action](args)
        else:
            print("  用法: kh data <list|stats|info|download|scan|export|repair|update-pool|sync>")

    elif args.command == "result":
        from cli import result_cmd
        actions = {
            "list": result_cmd.list_results,
            "show": result_cmd.show,
            "report": result_cmd.report,
            "compare": result_cmd.compare,
            "clean": result_cmd.clean,
        }
        action = args.result_action
        if action in actions:
            actions[action](args)
        else:
            print("  用法: kh result <list|show|report|compare|clean>")

    elif args.command == "strategy":
        from cli.strategy_cmd import list_strategies, create_strategy, validate_strategy, info_strategy
        actions = {
            "list": list_strategies,
            "create": create_strategy,
            "validate": validate_strategy,
            "info": info_strategy,
        }
        action = args.strategy_action
        if action in actions:
            actions[action](args)
        else:
            print("  用法: kh strategy <list|create|validate|info>")

    elif args.command == "tool":
        from cli import tool_cmd
        if args.tool_action == "trade-day":
            tool_cmd.trade_day(args)
        elif args.tool_action == "pool":
            tool_cmd.pool(args)
        else:
            print("  用法: kh tool <trade-day|pool>")

    elif args.command == "doctor":
        from cli.doctor_cmd import run
        run(args)

    elif args.command == "version":
        try:
            from version import get_version, get_version_info
            vi = get_version_info()
            print(f"  看海量化回测平台 v{vi['version']} ({vi['build_date']})")
        except Exception:
            print("  看海量化回测平台 (版本未知)")

    elif args.command == "gui":
        print("  正在启动 GUI...")
        if getattr(sys, 'frozen', False):
            gui_exe = os.path.join(_APP_DIR, "看海量化回测平台.exe")
            if os.path.exists(gui_exe):
                os.startfile(gui_exe)
            else:
                from cli.utils import err
                err(f"找不到 GUI 程序: {gui_exe}")
        else:
            os.system(f'"{sys.executable}" GUIkhQuant.py')


if __name__ == "__main__":
    main()
