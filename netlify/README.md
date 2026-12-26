# Netlify 独立部署

前端复用项目的 Jinja2 模板。Node.js 函数每次执行一个研究步骤，Netlify Blobs 保存任务和报告。访客凭当前浏览器的 Cookie 访问记录，清除 Cookie 后将无法恢复访问。Cookie 失效不会自动清除存储中的数据。

## 更新站点

需要 Python 3 和 Jinja2、Node.js 22、已登录的 Netlify CLI。在仓库根目录执行以下命令，将最后一行的 `YOUR_SITE` 换成自己的站点名。

```sh
npm ci --prefix netlify
npm test --prefix netlify
python -X utf8 netlify/build.py .tmp/netlify-release
cd .tmp/netlify-release
npm ci
netlify deploy --prod --no-build --dir public --functions functions --site YOUR_SITE
```

在 Netlify 站点环境变量中配置 `OPENAI_API_KEY`、`OPENAI_MODEL` 和 `TAVILY_API_KEY`。兼容模型服务另设 `OPENAI_BASE_URL`。变量变更后重新部署。仅发布生成的 `public/` 和函数，勿在公开目录放置 `.env`。

公开站点的研究请求会使用站点配置的模型与检索额度。请保持页面打开，或从「研究记录」恢复未完成的任务。
