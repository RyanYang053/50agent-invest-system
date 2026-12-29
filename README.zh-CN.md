<h1 align="center">Atlas</h1>

<p align="center">
  <b>这个股价，需要你相信什么？</b><br>
  50 个研究角色阅读公司的 SEC 财报，给出估值，并把每个数字追溯到来源。
</p>

<p align="center">
  <a href="README.md">English</a> · <b>简体中文</b> · <a href="docs/how-it-works.md">工作原理</a> · <a href="docs/extending.md">二次开发</a> · <a href="docs/agents.md">50 个角色</a>
</p>

<p align="center">
  <img src="docs/assets/sliders.gif" width="860" alt="特斯拉在示例价格 430 美元下，拖动利润率和增速滑块，查看股价成立所需的条件">
</p>
<p align="center"><sub>数据来自特斯拉真实财报，430 美元是示例价格。只看历史，模型给出 25 美元；拖动滑块，看看要相信什么才能支撑这个价格。</sub></p>

## 马上试用

不用注册，不用 API key，装好后不用联网。下面的命令会用内置的 SEC 财报数据生成一份英伟达完整报告：

```bash
uvx --from git+https://github.com/RyanYang053/50agent-invest-system atlas demo --open
```

没有 uv 也可以用 pip：

```bash
pip install git+https://github.com/RyanYang053/50agent-invest-system
atlas demo --open
```

研究其他美股公司，只需登记一次邮箱。这是 SEC 对所有下载程序的要求，免费，也不需要申请 key。

```bash
atlas setup
atlas research COST --price 940 --open
```

## 它能做什么

**把股价变成一个可以反驳的判断。** 多数工具只给目标价，Atlas 还会反过来算：英伟达 180 美元的价格，假设未来十年营收每年增长 11.0%；过去五年它每年增长 66.9%。你可以拖动滑块换成自己的假设。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/report-dark.png">
  <img src="docs/assets/report-light.png" alt="英伟达报告首屏">
</picture>

**给财务数字测谎。** 把聊天机器人、文章或帖子里的英文内容贴进来，Atlas 逐个数字与 10-K 对比，错的划掉并写上申报值。拿不准的只标"未核查"，不会冤枉正确的数字。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/check-dark.png">
  <img src="docs/assets/check-light.png" alt="一段关于苹果的文字，两个错误数字被划掉并更正">
</picture>

```bash
atlas check AAPL "Revenue was \$450B in fiscal 2025"
```

**50 个知道何时闭嘴的角色。** 每个角色都有固定方法：财务造假排查、护城河、资本配置、反向 DCF、五位投资人的检查清单、红队。一份普通报告里约 25 个能得出结论，3 个按设计拒绝执行，其余会说明自己缺什么数据。

**大模型写的备忘录，混不进假数字。** 加上 `--model`，最多 14 个角色会撰写备忘录，每条结论必须引用财报事实。随后由代码（不是另一个模型）划掉所有来源里找不到的数字，并展示被划掉的内容。

```bash
atlas research NVDA --price 180 --model deepseek       # 或 anthropic、openai、gemini、openrouter、groq
atlas research NVDA --price 180 --model ollama:qwen3   # 完全本地运行
```

## 接入 Claude、Cursor 等 AI 工具

Atlas 是一个 MCP server，AI 助手可以用它查数字，并在回答前核对自己的草稿。

Claude Code（含研究技能）：

```text
/plugin install atlas --marketplace RyanYang053/50agent-invest-system
```

其他工具在 MCP 设置里加入：

```json
{
  "mcpServers": {
    "atlas": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/RyanYang053/50agent-invest-system", "atlas", "mcp"],
      "env": { "SEC_USER_AGENT": "you@example.com" }
    }
  }
}
```

## 常用命令

| 命令 | 作用 |
| --- | --- |
| `atlas demo` | 用内置财报生成完整报告，离线可用 |
| `atlas research 代码` | 研究一家公司，可加 `--price`、`--quote`、`--open`、`--md`、`--json`、`--asof`、`--model` |
| `atlas check 代码 "文字"` | 核对文字里的财务数字 |
| `atlas compare AAPL=270 NVDA=180` | 多家公司对比 |
| `atlas web` | 在浏览器里使用，仅限本机访问 |
| `atlas agents A033` | 查看某个角色 |
| `atlas mcp` | 供 AI 助手调用 |
| `atlas lab` | 专业工具：宏观数据、模型训练、风险研究、模拟账户 |

## 局限

- 三种情景由历史数据机械推算，是讨论的起点，不是预测。没有证据表明它能跑赢市场。
- 只支持提交 10-K 的美股公司。银行、保险和地产公司不给估值；按 IFRS 申报的外国公司会被拒绝。
- 核查功能只读英文，覆盖年度和最近十二个月的数据，不含单季度和分部，也无法判断推理是否合理。
- 报告正文目前是英文，中文版在[路线图](docs/roadmap.md)上，欢迎贡献。

## 改成你自己的

核心部分是纯 Python 标准库，没有必装依赖。一个角色就是一个函数，报告样式集中在一个 CSS 文件里，也可以接入你自己的模型服务。见[二次开发](docs/extending.md)和[参与贡献](.github/CONTRIBUTING.md)。

如果 Atlas 帮你抓到过错误数字，点个 star 能让更多人看到它。

## 许可

[MIT](LICENSE)。部分内置参考文档保留各自的许可，见 [LICENSING.md](LICENSING.md)。财报数据来自 SEC EDGAR。

**本项目仅供研究和教育，不构成投资建议。** 你需要对自己的决定负责。
