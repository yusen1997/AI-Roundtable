# AI-Roundtable

Multi-agent AI interaction platform.  
多 Agent AI 互动平台。

AI-Roundtable started as a structured AI roundtable discussion tool and has now evolved into a broader multi-agent platform. It supports structured discussions, open AI group chat, user-owned API keys, custom model endpoints, agent memory, and an experimental Werewolf simulation mode.

AI-Roundtable 最初是一个 AI 圆桌讨论工具，现在已经扩展为多 Agent 平台。当前支持结构化讨论、自由 AI 群聊、用户 API Key、自定义模型、Agent 记忆，以及实验性的狼人杀模拟模式。

---

## Current Features / 当前核心功能

### Structured Discussion / 结构化讨论

Run multi-round discussions with multiple AI agents.  
让多个 AI Agent 按轮次围绕主题发言。

Supported discussion styles:

- Meeting / 会议
- Debate / 辩论
- Brainstorm / 头脑风暴

The final seat is treated as the Moderator persona for round summaries.  
最后一个席位作为 Moderator / 主持人，用于每轮总结。

### Open Conversation / 自由聊天

Chat with multiple AI agents in a group-chat style session.  
像群聊一样与多个 AI Agent 持续交流。

Features include:

- Session-based conversation history / 基于 Session 的历史记录
- `@mention` routing / `@mention` 指定 AI 回复
- Streaming response events / 流式响应事件

### Werewolf Simulation / 狼人杀模拟

Experimental AI Werewolf simulation mode.  
实验性的 AI 狼人杀模拟模式。

Current capabilities include:

- Seat system / 席位系统
- God-hosted game flow / 上帝主持流程
- Conversation-first gameplay direction / 对话优先玩法方向
- Player memory and information isolation / 玩家记忆与信息隔离
- AI thinking / failure UI handling / AI 思考与失败状态处理

### User Account / 用户系统

Users can register, log in, and access account-specific settings.  
用户可以注册、登录，并管理账号级配置。

Authentication uses JWT.  
认证使用 JWT。

### User API Key Management / 用户 API Key 管理

Logged-in users can save their own provider API keys.  
登录用户可以保存自己的 AI Provider API Key。

Provider credential priority:

1. User API Key / 用户自己的 API Key
2. Server `.env` fallback key / 服务器 `.env` 默认 Key

API keys are encrypted before storage.  
API Key 会加密后保存。

### Custom AI Models / 自定义 AI 模型

Users can add personal OpenAI-compatible endpoints.  
用户可以添加个人 OpenAI-compatible 自定义模型。

Custom models can be used in:

- Structured Discussion / 结构化讨论
- Open Conversation / 自由聊天
- Werewolf Simulation / 狼人杀模拟

### Agent Memory / Agent 记忆

Users can manually create memories for all agents or a specific agent.  
用户可以手动为全部 Agent 或指定 Agent 添加记忆。

Memory is injected before provider calls through the shared provider factory.  
记忆会通过统一 ProviderFactory 在调用模型前注入上下文。

### Multi-provider AI Model Support / 多模型支持

The backend uses a provider registry and capability adapter to support multiple model families with different parameter rules.  
后端通过 Provider Registry 与 Capability Adapter 管理不同模型的参数兼容性。

---

## Supported AI Providers / 支持的 AI Provider

Built-in providers:

- DeepSeek
- Kimi / Moonshot
- Doubao
- Qwen
- ChatGPT / OpenAI
- Gemini
- Claude
- GLM-5
- MiniMax
- Custom OpenAI-compatible models / 自定义 OpenAI-compatible 模型

Provider configuration and defaults are defined in the backend provider registry and `.env.example`.  
Provider 配置和默认值位于后端 provider registry 与 `.env.example`。

---

## Project Structure / 项目结构

```text
AI-Roundtable
├── backend
│   ├── app
│   │   ├── api
│   │   ├── auth
│   │   ├── core
│   │   ├── database
│   │   ├── memory
│   │   ├── models
│   │   ├── orchestrator
│   │   ├── personas
│   │   ├── providers
│   │   ├── services
│   │   └── simulation
│   ├── tests
│   ├── main.py
│   └── requirements.txt
│
└── frontend
    ├── src
    │   ├── assets
    │   ├── components
    │   ├── utils
    │   └── views
    ├── tests
    ├── package.json
    └── vite.config.js
```

---

## Local Development / 本地开发

### Backend / 后端

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload
```

Default backend URL:

```text
http://127.0.0.1:8000
```

API docs:

```text
http://127.0.0.1:8000/docs
```

### Frontend / 前端

```bash
cd frontend
npm install
npm run dev
```

Default frontend URL:

```text
http://127.0.0.1:5173
```

---

## Environment Variables / 环境变量

Create `backend/.env` based on:

```text
backend/.env.example
```

请参考以下文件创建 `backend/.env`：

```text
backend/.env.example
```

Do not put real API keys in `README.md`.  
不要在 `README.md` 中填写真实 API Key。

Important production variables:

- `JWT_SECRET_KEY`
- `API_KEY_ENCRYPTION_SECRET`
- Provider keys such as `DEEPSEEK_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`
- Provider model/base URL overrides when needed

重要生产环境变量：

- `JWT_SECRET_KEY`
- `API_KEY_ENCRYPTION_SECRET`
- 各 Provider API Key，例如 `DEEPSEEK_API_KEY`、`OPENAI_API_KEY`、`ANTHROPIC_API_KEY`
- 如有需要，可覆盖 Provider 的 model/base URL

---

## Testing / 测试

### Backend / 后端

```bash
cd backend
python -m unittest discover -s tests
```

### Frontend / 前端

```bash
cd frontend
npm test
npm run build
```

---

## Deployment Notes / 部署说明

For production deployment:

- Configure `backend/.env`
- Set a strong `JWT_SECRET_KEY`
- Set a stable `API_KEY_ENCRYPTION_SECRET`
- Build `frontend/dist`
- Serve frontend static files with Nginx or another web server
- Reverse proxy `/api` to the FastAPI backend
- Keep database files outside source control

生产部署需要：

- 配置 `backend/.env`
- 设置强随机 `JWT_SECRET_KEY`
- 设置稳定的 `API_KEY_ENCRYPTION_SECRET`
- 构建 `frontend/dist`
- 使用 Nginx 或其他 Web Server 托管前端静态文件
- 将 `/api` 反向代理到 FastAPI 后端
- 数据库文件不要提交到代码仓库

---

## Security / 安全说明

- API keys are encrypted before storage.  
  API Key 会加密保存。

- `.env` and `.env.*` files must not be committed.  
  `.env` 和 `.env.*` 不应提交。

- User API keys take priority over server fallback keys.  
  用户 API Key 优先于服务器 fallback key。

- Do not commit database files.  
  不要提交数据库文件。

- Do not log or expose full API keys.  
  不要在日志或页面中暴露完整 API Key。

---

## License / 许可证

MIT License
