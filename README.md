# MoviePilot Assistant

一个独立的 MoviePilot 风格智能助手学习项目。它以原创提示词和模块化 Agent 循环实现助手页面、会话存储、SSE 工具状态，并可连接兼容的 MoviePilot MCP 服务。

## 当前功能

- Vue 3 + TypeScript 响应式聊天工作区
- SQLite 会话存储、OpenAI 兼容模型流式输出
- MCP Streamable HTTP 初始化、工具发现和调用
- MCP 工具默认关闭，只有明确列入服务端只读白名单的工具才提供给模型
- SSE 消息增量、工具进度、错误和结束状态
- 完整的 [Agent 实现与学习指南](docs/agent-architecture-learning-guide.md)

## 启动

需要 Python 3.11+ 和 Node.js 20+。

后端：进入 backend 目录，运行 python -m venv .venv、.venv\Scripts\Activate.ps1、pip install -r requirements.txt、Copy-Item .env.example .env。编辑 backend/.env，设置 OPENAI_API_KEY、OPENAI_BASE_URL、OPENAI_MODEL、MOVIEPILOT_MCP_URL 和 MOVIEPILOT_MCP_TOKEN；只把已核实为只读的工具名写入 MOVIEPILOT_MCP_ALLOWED_READ_ONLY_TOOLS，多个名称用逗号分隔。留空时不会向模型提供 MCP 工具。然后运行 uvicorn app.app:app --reload。

前端：另开终端，进入 frontend 目录，运行 npm install 和 npm run dev；打开 Vite 输出的本地地址。开发服务器把 /api 请求转发到 127.0.0.1:8000。

配置项见 backend/.env.example。数据库默认保存到 backend/data/assistant.sqlite3，MAX_TOOL_ROUNDS 默认 6，最高 12。

不要把 .env、数据库、密钥或真实会话导入 Git。此原型目前没有用户认证，不要把后端端口暴露到公网或多人网络。

## Agent 是怎样工作的

1. 后端读取 backend/app/agent/prompts/system.md 作为基础行为指令。
2. Agent 将会话历史和本轮输入发送给 OpenAI 兼容模型。
3. 经配置加入只读白名单的 MCP 工具以结构化 JSON Schema 交给模型。
4. 模型需要工具时，后端通过 MCP tools/call 执行，再把结果加入消息历史继续请求模型。
5. 后端把正文、工具进度、错误和完成状态编码成 SSE 事件，前端 reducer 更新消息时间线。

提示词只引导模型；真正的访问控制应在工具执行端完成。第一版只开放显式列入白名单的 MCP 工具。

## 源码研究

实现思路参考官方 [MoviePilot](https://github.com/jxxghp/MoviePilot) 和 [MoviePilot-Frontend](https://github.com/jxxghp/MoviePilot-Frontend) v3。本文档概括源码设计，不复制官方实现或完整提示词。源码许可不同：MoviePilot 后端采用 GPLv3，MoviePilot 前端采用 MIT；本项目使用独立实现，后续如直接复用代码需遵守其原许可。
