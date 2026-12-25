# Research · 研究工作台

输入一个研究问题，查看智能体如何检索资料、撰写和审阅报告，最后导出 Markdown 或 HTML。

**[打开完整工作台 · 无需密钥](https://research-agent-weld-chi.vercel.app/)**　·　[查看示例报告](https://research-agent-weld-chi.vercel.app/?demo=1)　·　[GitHub 源码](https://github.com/huajielong/research-agent-lab)

打开工作台，输入问题，点击「开始研究」即可生成真实报告。无需注册或填写密钥。研究期间请保持页面打开，完成后可复制全文或下载 Markdown 和 HTML。只想看看效果，可以打开使用虚构数据的只读示例。

研究记录保存在云端，通过当前浏览器的 Cookie 访问。换浏览器、清除 Cookie 或连续 30 天未打开工作台后，将无法找回原来的访客记录。请及时下载报告，勿提交敏感信息。

[![19 秒工作台演示：选题、跟踪研究进度、打开历史报告、回看工具调用和导出报告](docs/demo/research-workspace-preview.gif)](docs/demo/research-workspace-highlights.mp4?raw=true)

[观看 19 秒精剪版（MP4，1600 × 1000）](docs/demo/research-workspace-highlights.mp4?raw=true) · [原始录屏（1 分 08 秒，95.7 MiB）](docs/demo/research-workspace.mp4?raw=true)

## Vercel 云端运行

Vercel 从 `main.py` 启动 FastAPI。自行部署时请设置 `APP_API_KEY`，并连接一个**私有** Vercel Blob 存储。默认只开放密钥工作台和 `/?demo=1` 只读示例。部署不会迁移本地数据库。

要开放完整工作台，请在 Vercel 生产环境设置 `PUBLIC_WORKSPACE=1` 并重新部署。访客使用各自的浏览器会话，模型和搜索用量计入部署者的账户。原工作台仍可通过 `/?private=1` 输入密钥访问。移除该变量并重新部署即可关闭访客入口。

云端按步骤执行研究，每步结束后保存进度。请保持研究页面打开。离开后，重新打开对应记录即可继续。若某一步超过 300 秒，该次执行会中断。为避免重复调用，系统不会自动重跑超时的步骤。

默认通过项目的 OIDC 身份使用 Vercel AI Gateway。也可用 `OPENAI_MODEL`、`OPENAI_API_KEY` 和 `OPENAI_BASE_URL` 指定兼容模型服务。请留意[模型用量和免费额度](https://vercel.com/docs/ai-gateway/pricing)。云端未设置 `TAVILY_API_KEY` 时使用 Crossref 文献检索，另可查询 arXiv 摘要和 Wikipedia。需要通用网页搜索时再配置 Tavily。

## 本地启动

Python 3.10+，建议使用虚拟环境：

```powershell
python -m pip install -r requirements.txt
python -m uvicorn main:app --host 127.0.0.1 --port 8765
```

打开 http://127.0.0.1:8765 。接口文档为 `/docs`。

在 `.env` 配置：

```dotenv
APP_API_KEY=replace-with-a-long-random-workspace-secret
OPENAI_API_KEY=your-key
# 使用兼容服务时按需配置
OPENAI_BASE_URL=https://your-provider.example/v1
OPENAI_MODEL=your-model-name
TAVILY_API_KEY=your-tavily-key
# 可选；不填时使用当前项目目录的 tasks.db
# DATABASE_URL=postgresql://user:password@localhost:5432/appdb
```

默认必须设置 `APP_API_KEY`，否则应用拒绝启动。打开页面后输入访问密钥；浏览器只在当前标签页会话保存它，并在私有 API 请求中通过 `X-API-Key` 请求头发送。查询、生成和单条/批量删除记录都要求鉴权。仅限本机临时演示，可显式设置 `ALLOW_ANONYMOUS=1`；已有访问密钥时该开关不能绕过鉴权。部署到远程时使用 HTTPS。

本地模式使用单个共享工作台。持有同一密钥的使用者可以查看和管理本地工作台的全部研究记录。`/`、静态资源和 `/api` 健康检查公开。生成接口有限流、排队总量和模型并发上限，参数见 `.env.example`。

模型需要支持工具调用。页面顶部显示配置的模型名称。

## 使用

- 输入主题和研究要求，或选择一个建议方向；点击“开始研究”，也可按 Ctrl/Cmd+Enter。
- 后端先规划，再逐步调用研究、写作、编辑智能体；点击时间线查看实际步骤输出。
- “复制全文”和“下载 .md”提供 Markdown，历史报告也可导出。“下载 .html”可保存带样式的网页。
- 侧栏和“研究记录”展示最近 50 条任务，可以搜索、重新打开或根据原问题再次研究。
- “研究记录”右键单条记录可打开删除菜单；勾选复选框后可批量删除，支持全选和取消选择。确认后永久删除对应报告及执行记录，并同步更新侧栏；运行中的研究不可选择或删除。更改搜索词会清空选择，避免误删隐藏记录。
- URL 中的 `?task=...` 可在刷新后恢复任务。进度和报告写入数据库；服务重启会将无法继续的运行中任务标记为中断，保留已有输出。
- 手机布局提供可开合的侧栏及横向步骤列表。

## 代码结构

| 文件 | 职责 |
| --- | --- |
| `main.py` | FastAPI、数据库、后台工作线程、任务持久化 |
| `src/planning_agent.py` | 研究规划和智能体分派 |
| `src/agents.py` | 研究、写作、编辑智能体 |
| `src/research_tools.py` | Tavily、arXiv、Wikipedia、论文文本提取 |
| `templates/index.html` | 工作台页面结构 |
| `static/workspace.css` | 响应式 Codex 风格界面 |
| `static/workspace.js` | 同源 API、轮询、任务切换、报告导出 |
| `static/vendor/` | 本地 marked 与 DOMPurify，保留库内许可证标记 |
| `docs/design/` | ImageGen 设计稿和桌面、手机验证截图 |

前端不依赖在线 CDN。模型输出和历史 HTML 经 DOMPurify 清理后再渲染，纯文本字段使用文本节点或 HTML 转义。

服务端先渲染 Markdown，再用 Bleach 清理新输出及旧记录中的报告/步骤 HTML，保留引用、表格和代码示例；浏览器渲染和 HTML 导出统一经过 DOMPurify。PDF 下载只允许明确列出的 arXiv 主机，每次跳转检查域名和公网解析地址；直连时检查对端地址，响应流限制为 50 MiB。通过代理时由可信代理负责目标网络访问控制。

## 接口

- `GET /config`：模型展示名称。
- `GET /tasks`：最近 50 条任务的摘要。
- `DELETE /tasks/{task_id}`：删除已结束的任务；运行中返回 409，不存在返回 404。
- `POST /tasks/delete`：接收 `{"task_ids":["任务编号"]}`，一次最多 50 条，全部通过检查后在同一事务内删除。
- `POST /generate_report`：接收 `{"prompt":"研究问题"}`，立即返回 `task_id`；规划和研究在后台执行。
- `GET /task_progress/{task_id}`：内存中的当前步骤，或数据库中保存的步骤。
- `GET /task_status/{task_id}`：状态、原问题、报告、执行记录和异常信息。
- `GET /api`：健康检查。

## 验证

安装测试依赖 `python -m pip install httpx`，然后：

```powershell
python -m unittest discover -s tests -v
node --check static/workspace.js
node --test tests/test_frontend_security.cjs
python -m py_compile main.py
```

后端测试使用临时 SQLite 数据库及模拟模型，覆盖鉴权、限流、空输入、历史记录、进度恢复、规划失败、删除和旧/新报告清理。PDF 测试模拟网络请求；Docker 入口测试使用 Bash 和命令桩，不启动真实数据库。`tests/preview_server.py` 可启动独立 UI 测试服务（8766），访问密钥为 `preview-only-key`，不调用真实模型。输入 `TEST_ERROR` 触发规划失败，`TEST_XSS` 验证步骤标题转义。

本次浏览器验证：真实旧任务读取和报告阅读、模拟提交到报告完成、刷新恢复、Markdown/HTML 下载、脚本标签过滤、1440px 桌面及 390px 手机布局、手机侧栏开合。未新建调用付费模型的真实研究。

## Docker

```powershell
docker build -t research-workspace .
docker run --rm -p 8000:8000 --env-file .env research-workspace
```

镜像沿用课程方案，在同一容器运行 PostgreSQL 和 API。启动前必须在 `.env` 设置非空 `POSTGRES_PASSWORD`，没有默认密码；角色及数据库标识符和密码交给 psql 安全引用，DSN 做 URL 编码且不会写入日志。数据库需要持久化时应配置卷或外部 PostgreSQL。`RESET_DB_ON_STARTUP=1` 会清空任务表，日常使用无需设置。

本地和 Docker 模式使用单进程后台线程，不支持跨进程任务调度、任务取消或服务重启后继续模型调用。

已结束任务的内存进度缓存最多保留 `MAX_PROGRESS_ENTRIES` 条（默认 200），成功和失败均按结束顺序淘汰；运行/排队任务另受 `MAX_ACTIVE_TASKS` 限制，不会因缓存淘汰而中断。数据库历史不会被删除，淘汰后查询自动回退到数据库。

限流只使用 ASGI 提供的客户端地址，应用不再读取 `X-Forwarded-For`，旧 `TRUST_PROXY_HEADERS` 开关不再生效。部署反向代理时由 Uvicorn 校验实际连接来源，例如 `uvicorn main:app --proxy-headers --forwarded-allow-ips=10.0.0.5`，将示例地址替换为实际可信代理；不要配置通配符 `*`。Docker 环境可给 Uvicorn 设置 `FORWARDED_ALLOW_IPS`，没有代理时使用默认设置即可。

Docker 构建上下文排除根目录及子目录的 `.env`、`.env.*` 和 `*.bak`，只保留根目录的 `.env.example` 配置模板。

模型及搜索服务失败时，页面和 API 仅返回固定提示，不返回上游异常详情；旧记录中的异常详情也会在读取时隐藏。服务端日志只记录任务编号及异常类型。Wikipedia 工具使用 HTTPS 和描述性 User-Agent。
