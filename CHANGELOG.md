# 看海量化回测平台 更新日志

> 详细功能介绍见官网：https://khsci.com/khQuant/

---

## v3.3.0 (2026-04-16)

本次版本的核心是**从 GUI 走向 GUI + CLI 双形态**，同时面向 AI 编程助手（Claude Code / Cursor 等）提供原生集成，让看海量化既能点点鼠标回测，也能一行命令跑通，还能用自然语言驱动。

### 🚀 全面支持 CLI 命令行

新增 `kh` 命令行入口（`kh.py` / `kh.bat`），覆盖回测全流程，服务器环境、定时任务、脚本化批量回测从此不再依赖 GUI。

十大子命令一览：

| 命令 | 功能 |
|------|------|
| `kh init` | 5 步交互式首次配置向导 |
| `kh config` | 查看 / 修改 / 重置全局配置 |
| `kh run` | 执行回测，支持命令行参数覆盖 `.kh` 配置 |
| `kh data` | 数据管理：list / stats / info / download / scan / export / repair / update-pool / sync |
| `kh result` | 回测结果管理：list / show / report / compare / clean |
| `kh strategy` | 策略管理：list / create / validate / info |
| `kh tool` | 小工具：交易日查询、预设股票池查询 |
| `kh doctor` | 一键环境诊断（Python、核心/可选依赖、数据目录、配置状态） |
| `kh version` | 版本信息 |
| `kh gui` | 从命令行启动 GUI |

亮点：

- **参数覆盖**：`kh run xxx.kh --start 20250101 --end 20250601 --capital 500000 --stocks 000001.SZ,600519.SH` 无需修改配置文件即可微调回测。
- **JSON 输出**：`--json` 参数让结果可被其他脚本直接消费，方便接入自动化流水线。
- **静默/详细模式**：`-q` / `-v` 适配不同使用场景。
- **PyInstaller 打包兼容**：冻结环境自动切换路径，exe 版可直接调用 `kh` 命令。

### 🤖 AI 编程助手原生集成（khquant-plugin）

新增 `khquant-plugin` 技能包，面向 Claude Code、Cursor 等 AI 编程助手，把 CLI 升级为"自然语言接口"。

- **自然语言驱动**：直接说"帮我跑一下双均线策略"、"下载沪深300日线"、"看看上次回测结果"，AI 助手自动调用对应的 `kh` 命令。
- **分级安全策略**：查询类命令自动执行，修改类命令确认后执行，危险操作（`result clean`、`data repair`、`init` 覆盖配置）必须二次确认。
- **结果智能解读**：AI 会用中文解释年化收益率、最大回撤等指标，并采用 A 股红涨绿跌的配色约定。
- **8 份参考文档**：setup、data-management、strategy-development、backtesting、results-analysis、troubleshooting、command-reference、pools-and-codes，覆盖从环境搭建到策略开发的完整知识体系。
- **故障自动识别**：常见错误匹配已知错误表，给出一键修复命令。

安装方式见 `khquant-plugin/README.md`。

### 📦 多数据源统一下载

`kh data download` 提供三大数据源统一接口，一条命令完成数据落库：

- **xtdata**（miniQMT）：原生行情接口，速度最快
- **baostock**：免费、无需 Token、适合入门
- **tushare**：专业数据，需配置 Token

支持按股票代码、预设股票池、外部文件三种方式批量下载，支持 `--workers` 并行、`--force` 强制覆写、`--adj` 选择复权方式。

### 📊 回测结果集中管理

以往回测结果散落在目录中难以对比，新增一套管理命令：

- `kh result list`：列出所有历史回测，支持按策略名过滤
- `kh result show [--id N]`：查看指定回测摘要
- `kh result report`：一键生成 HTML 可视化报告（收益曲线、交易明细、绩效指标）
- `kh result compare --last 3`：横向对比最近 N 次回测
- `kh result clean --keep 10 --dry-run`：保留最近 N 份，旧结果一键清理

### 🔧 环境诊断 & 策略脚手架

- `kh doctor`：一键体检 Python 版本、9 项核心依赖、3 项可选依赖、数据目录、配置状态、策略目录、回测历史，定位环境问题 30 秒搞定。
- `kh strategy create <name>`：从模板快速创建策略文件，避免手写样板代码。
- `kh strategy validate <path>`：静态校验策略文件是否符合框架约定，提前暴露接口问题。

### ✨ 其他改进

- GUI 与 CLI 共享同一套底层框架（`khFrame` / `khTrade` / `khConfig`），策略、配置、数据完全互通，两种形态之间零迁移成本。
- 新增若干辅助工具命令：交易日查询 `kh tool trade-day`、预设股票池查询 `kh tool pool`。
- 内置编辑器、调试模块、定时同步等 GUI 细节持续打磨。
- 版本信息模块独立为 `version.py`，方便各入口统一读取。

---

## 历史版本

### v3.2.12 (2026-03)
- 交易表格新增持仓资金 / 可用资金 / 总资产列
- 优化 VSCode 编辑器路径查找逻辑
- `demoBacktest` 文件更新

### v3.2.11
- 自选清单、股票池文件改用内置编辑器打开，解决乱码问题
- 补充依赖 txt 中几个重要包

### v3.2.9 (2026-03-07)
- 历史数据查询性能大幅优化（`khHistory` / `khDuckDB` 首次加载全量并缓存）
- 回测主循环时间管理优化，日志改为每日汇总
- 修复 NumPy 2.0 下 `TypeError`、交易日误判、回测耗时统计不准等问题
- 交易日数据支持 CSV 持久化缓存
- 新增纯代码（无 GUI）回测入口
- T+0 警告弹窗新增"不再提醒"

### v3.2.4 (内测)
- 新增 DuckDB 数据库模式
- 新增撮合机制 & 盘前盘后挂单处理

### v3.1.1 (内测)
- 支持 ETF 和 T+0 交易，内置 T+0 股票池
- 精度提升至 0.001
- 新增个股模块，买卖点清晰可见

### v3.1.0
- 内联 VSCode 编辑器
- 新增隐藏回测日志、回测倒计时

### v3.0.5
- 新增回测历史管理模块

### v3.0.3
- 佣金比例精度再增两位
- 修复 CSV 数据下载假死、回测报告画幅、日期乱码等问题

### v3.0.2
- 高分辨率显示屏兼容
- 支持可转债数据下载
- 开始/停止按钮加入颜色
- 修复"更新成分股列表"长时间无响应

---

更早版本略。
