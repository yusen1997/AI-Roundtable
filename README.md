# 🤖 AI-Roundtable

## Multi-Agent AI Discussion Platform

一个支持多 AI 模型参与讨论的智能圆桌系统。

AI-Roundtable allows multiple AI models to participate in structured discussions. Users can select different AI models, assign personas, and let them analyze topics from different perspectives.

项目目标：

- 让多个 AI 像真实圆桌会议一样交流
- 结合不同模型的优势
- 提供分析、辩论、头脑风暴等多种讨论方式

---

# ✨ Features

## Multi-Model AI Discussion

支持多个 AI Provider：

- DeepSeek
- Kimi (Moonshot AI)
- Doubao (Volcengine)
- Qwen (Alibaba Cloud)

采用统一 Provider 架构，可扩展更多模型。

## AI Persona System

每个 AI 可以拥有不同角色：

- Analyst（分析师）
- Debater（辩论者）
- Creative Thinker（创意者）
- Teacher（教学者）
- Moderator（主持人）

不同 Persona 会影响：

- 思考方式
- 分析角度
- 回答风格
- 讨论行为

## Discussion Modes

支持多种讨论模式：

### Meeting Mode

合作型讨论：

多个 AI 分析问题，共同寻找最佳方案。

### Debate Mode

辩论模式：

AI 之间提出观点、反驳和补充。

### Brainstorm Mode

头脑风暴：

探索更多可能性和创新方案。

---

# 🏗️ System Architecture

```
                 User
                  |
                  |
             Vue Frontend
                  |
                  |
                Nginx
                  |
                  |
            FastAPI Backend
                  |
      ---------------------------
      |          |          |
  DeepSeek     Kimi     Doubao
                  |
                Qwen
```

---

# 🚀 Discussion Flow

```
User Topic

      ↓

AI Participant 1

      ↓

AI Participant 2

      ↓

AI Participant 3

      ↓

Moderator Summary
```

每个 AI 根据之前参与者的观点继续讨论，而不是独立回答。

---

# 🛠️ Tech Stack

## Frontend

- Vue 3
- Vite
- JavaScript
- CSS

## Backend

- Python
- FastAPI
- Pydantic
- OpenAI-compatible API interface

## Deployment

- Ubuntu Server
- Nginx
- Systemd

---

# 📂 Project Structure

```
AI-Roundtable
│
├── backend
│   │
│   ├── app
│   │   ├── providers
│   │   ├── orchestrator
│   │   ├── services
│   │   └── api
│   │
│   ├── main.py
│   └── requirements.txt
│
│
└── frontend
    │
    ├── src
    │   ├── components
    │   └── App.vue
    │
    ├── package.json
    └── vite.config.js
```

---

# 💻 Local Development

## Backend

Create virtual environment:

```bash
python -m venv .venv
```

Activate environment:

Linux:

```bash
source .venv/bin/activate
```

Windows:

```powershell
.venv\Scripts\activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Create `.env` file:

```env
DEEPSEEK_API_KEY=your_key
MOONSHOT_API_KEY=your_key
DOUBAO_API_KEY=your_key
QWEN_API_KEY=your_key
```

Run backend:

```bash
python -m fastapi dev main.py
```

API:

```
http://127.0.0.1:8000
```

Swagger:

```
http://127.0.0.1:8000/docs
```

---

## Frontend

Install dependencies:

```bash
npm install
```

Development:

```bash
npm run dev
```

Production build:

```bash
npm run build
```

---

# 🔒 Security Notice

API keys are stored using environment variables.

Never commit:

```
.env
.venv
node_modules
dist
```

Do not expose API keys in public repositories.

---

# 🗺️ Roadmap

## Completed

- [x] Multi-model AI discussion
- [x] Multiple AI providers
- [x] Persona system
- [x] Meeting / Debate / Brainstorm modes
- [x] Sequential AI discussion flow
- [x] FastAPI backend
- [x] Vue frontend
- [x] Public server deployment

## Future Plans

- [ ] Token-level streaming responses
- [ ] Better long-term memory system
- [ ] Database-based conversation storage
- [ ] User accounts
- [ ] More AI providers
- [ ] Advanced moderator system
- [ ] Parallel AI generation optimization

---

# 🤝 Contribution

Suggestions and improvements are welcome.

Feel free to open an issue or submit a pull request.

---

# 📜 License

MIT License
