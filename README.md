# Research · AI 研究工作台

**一个问题，一份有据可查的研究报告。**

在线体验无需注册或密钥。AI 自动检索、起草和审阅，过程可回看，报告可导出为 Markdown 或 HTML。

**[立即体验](https://huajielong-research-agent.netlify.app/)** · [19 秒演示][demo] · [本地安装](#本地安装)

[![19 秒演示：输入问题、回看检索过程、导出研究报告][preview]][demo]

[demo]: https://cdn.jsdelivr.net/gh/huajielong/research-agent@e33fe65d3498237bed6339625d6a49d55d439c3a/docs/demo/research-workspace-highlights.mp4
[preview]: https://cdn.jsdelivr.net/gh/huajielong/research-agent@e33fe65d3498237bed6339625d6a49d55d439c3a/docs/demo/research-workspace-preview.webp

## 从网页线索追到论文

先查产品文档，再对照论文的实验条件，判断结论是否适用于你的场景。

| 检索工具 | 能帮你核对什么 |
| --- | --- |
| **Tavily** | 查官网、技术文档和行业报道，核对功能与定价 |
| **arXiv** | 查预印本和摘要，了解研究方法与结论 |
| **Crossref** | 核对文献标题、出版信息和 DOI |
| **Wikipedia** | 按需查术语定义和背景，区分相近概念 |

把这个问题粘贴到工作台，点击「开始研究」。

```text
产品手册每周更新，客服问答该用 RAG 还是微调？
比较知识更新、来源核对和维护成本，
给出选型建议、例外情况和原始出处。
```

在线研究请保持页面打开。离开后可从「研究记录」继续。清除 Cookie 或连续 30 天未访问后，原记录将无法打开。请及时下载报告，勿提交敏感信息。

## 本地安装

Git · Python 3.10+ · 默认使用 SQLite

```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/huajielong/research-agent.git
cd research-agent
git sparse-checkout set src static templates tests docker
```

在项目根目录创建 [`.env`](.env.example)，填入自设的工作台密码、[OpenAI](https://platform.openai.com/api-keys) 或兼容服务的密钥，以及 [Tavily](https://app.tavily.com/) 密钥。

```dotenv
APP_API_KEY=
OPENAI_API_KEY=
OPENAI_MODEL=gpt-x.x.x
TAVILY_API_KEY=
```

把 `gpt-x.x.x` 换成支持工具调用的模型名。使用兼容服务时另填 `OPENAI_BASE_URL`。模型和检索可能收费，请勿提交 `.env`。

<details>
<summary>Windows · PowerShell</summary>

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -X utf8 -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -X utf8 -m uvicorn main:app --host 127.0.0.1 --port 8765
```

</details>

<details>
<summary>macOS · Linux</summary>

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8765
```

</details>

<details>
<summary>Docker · PostgreSQL</summary>

在 `.env` 中设置 `POSTGRES_PASSWORD`。临时容器删除后记录会丢失。

```bash
docker build -t research-workspace .
docker run --rm -p 127.0.0.1:8765:8000 --env-file .env research-workspace
```

</details>

启动后打开 [本地工作台](http://127.0.0.1:8765/)，输入自设的 `APP_API_KEY`。

[检索工具](src/research_tools.py) · [研究流程](src/planning_agent.py) · [智能体](src/agents.py) · [API](main.py)
