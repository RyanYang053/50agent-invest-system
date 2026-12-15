<p align="center"><img src="docs/assets/banner.svg" width="100%" alt="Atlas Investment OS"></p>

# Atlas Investment OS

[English](README.md) · [简体中文](README.zh-CN.md)

<p align="center">
  <a href="https://github.com/RyanYang053/50agent-invest-system/releases/latest"><img src="https://img.shields.io/github/v/release/RyanYang053/50agent-invest-system?sort=semver" alt="Latest release"></a>
  <a href="https://ryanyang053.github.io/50agent-invest-system/"><img src="https://img.shields.io/badge/live%20demo-open-0969da" alt="Live demo"></a>
</p>

**开源投资研究台：50 个专业 AI 角色。每个数字可复现，每条结论必须引用检索到的来源，系统无法下单。**

语言模型只负责撰写必须引用文档的研究备忘录；估值、风险和统计由可测试的确定性 Python 完成；所有通往真实下单的路径在设计上都被阻断。

[快速开始](#快速开始) · [项目演示](#项目演示) · [50 角色目录](docs/ROLE_CATALOG.md) · [路线图](ROADMAP.md) · [参与贡献](CONTRIBUTING.md)

> **在线演示：** [https://ryanyang053.github.io/50agent-invest-system/](https://ryanyang053.github.io/50agent-invest-system/)。由真实计算引擎在合成数据上生成的静态页面（`scripts/build_pages_site.py`），无需账户、API Key 或服务器。

## 项目演示

无需真实券商账户或模型 API Key。最快的方式是直接打开[在线演示页面](https://ryanyang053.github.io/50agent-invest-system/)。也可以打开 [GitHub Actions 演示工作流](https://github.com/RyanYang053/50agent-invest-system/actions/workflows/public-demo.yml)，选择成功的运行，下载 HTML 预览文件；也可按以下命令在本地生成。演示采用合成数据，并非实际收益或完整部署证明。

## 快速开始

```bash
git clone https://github.com/RyanYang053/50agent-invest-system.git
cd 50agent-invest-system
python -m venv .venv
```

macOS/Linux 使用 `source .venv/bin/activate` 激活环境，Windows PowerShell 使用 `.\.venv\Scripts\Activate.ps1`。

```bash
pip install -e .
atlas-demo
```

无需 API Key、券商账户或网络。`atlas-demo` 用虚构数据运行真实的估值、风险、回测、过拟合审计与模型备忘录引擎，并显示网络、模型与券商调用次数均为 0。

- `atlas-demo --html atlas-tour.html`：生成可分享的单文件 HTML 报告
- `atlas-demo --json`：输出完整的机器可读结果
- 安装测试依赖后运行 `python scripts/demo.py --output atlas-demo.html`，可生成包含 50 角色清单与集成检查的完整报告

## 使用真实数据与模型

复制 [`.env.example`](.env.example) 为 `.env`，只填写需要的密钥，然后运行 `set -a; . ./.env; set +a` 载入，并用 `atlas-core readiness` 检查配置（不会打印密钥值）。付费模型调用默认关闭，必须显式传入 `--paid-models` 并设置预算。

## 开发

```bash
pip install -e '.[market_calendar,test,quant,ml,dev]'
python -m pytest -q
ruff check .
```

## 技术文档与限制

[架构与运营](docs/Architecture%20and%20Operations.md) · [验证报告](docs/Current%20Verification%20Report.md)

50 个注册逻辑角色不等于 50 个同时运行的 LLM。研究、风险与估值结果不能证明投资回报；不支持实盘下单。

[常见问题](FAQ.md) · [更新日志](CHANGELOG.md) · [安全说明](SECURITY.md) · [许可证：MIT](LICENSE)。

## 相关项目

- [IBKR Agent Harness](https://github.com/RyanYang053/IBKR-Agent-harness)
- [IBKR Portfolio Analyzer](https://github.com/RyanYang053/ibkr-portfolio-analyzer)

这些仓库独立维护，并非已经完成端到端技术集成。仅供研究和教育用途，不构成金融建议。
