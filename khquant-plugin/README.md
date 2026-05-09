# KhQuant Skill for Claude Code

看海量化回测平台 Claude Code 技能包 — 用自然语言驱动 `kh` 命令完成回测、数据管理、策略开发。

## 功能

- **首次配置** — 引导完成 `kh init` 初始化
- **数据管理** — 下载、查看、导出、扫描、同步股票数据
- **策略开发** — 创建、校验策略，理解回调函数和信号格式
- **回测执行** — 运行回测、参数覆盖、生成 HTML 报告
- **结果分析** — 查看摘要、对比多次回测、解读绩效指标
- **故障排查** — 自动识别常见错误并给出修复方案

## 安装

将 `skills/khquant` 目录复制到 Claude Code 全局技能目录：

```bash
# macOS / Linux
cp -r skills/khquant ~/.claude/skills/

# Windows (CMD)
xcopy /E /I skills\khquant "%USERPROFILE%\.claude\skills\khquant"

# Windows (PowerShell)
Copy-Item -Recurse -Force skills\khquant $env:USERPROFILE\.claude\skills\khquant
```

安装后重新启动 Claude Code 即可生效。

## 使用

安装后在 Claude Code 中用自然语言即可触发，无需手动调用：

```
帮我跑一下双均线策略
下载沪深300日线数据
查看上次回测结果
创建一个新的 RSI 策略
我的环境有什么问题？
```

也可以通过 `/khquant` 手动调用。

## 前提条件

- Claude Code（桌面端、命令行或 VS Code 扩展均可）
- **看海量化回测平台 v3.x**（`kh` 命令可用）— 本 skill 仅适用于 v3 版本，不兼容 v2
- Python 3.8+ 及核心依赖（运行 `kh doctor` 检查）

> 如果尚未安装看海量化回测平台，请前往官网获取：**https://khsci.com/khQuant/**

## 目录结构

```
khquant-plugin/
├── README.md                       本文件
├── LICENSE
└── skills/khquant/
    ├── SKILL.md                    技能入口（意图路由 + 执行原则）
    └── references/
        ├── setup.md                首次配置
        ├── data-management.md      数据管理
        ├── strategy-development.md 策略开发
        ├── backtesting.md          回测执行
        ├── results-analysis.md     结果分析
        ├── troubleshooting.md      故障排查
        ├── command-reference.md    命令速查
        └── pools-and-codes.md      股票池规范
```

## 卸载

删除技能目录即可：

```bash
# macOS / Linux
rm -rf ~/.claude/skills/khquant

# Windows
rmdir /S /Q "%USERPROFILE%\.claude\skills\khquant"
```

## 版本

v1.0.0 — 适配 KhQuant CLI v3.x
