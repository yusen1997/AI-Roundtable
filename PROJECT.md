# AI Roundtable

AI Roundtable is a Vue 3 and FastAPI application for running structured,
multi-agent discussions across OpenAI-compatible model providers.

## Architecture

- `frontend/`: Vue 3 + Vite user interface.
- `backend/`: FastAPI API, roundtable orchestrator, and provider adapters.
- Discussions run sequentially by round and participant order.
- Streaming endpoints currently emit one NDJSON event per completed turn.
- Sessions and messages are persisted in SQLite.
- The frontend starts with a mode selector and routes Structured Discussion to
  the roundtable flow and Open Conversation to the AI group-chat flow.
- Structured discussion UI is split into `ModeSelector`, `DiscussionSettings`,
  `ParticipantEditor`, and `DiscussionResult` components.

## Interaction Modes / 互动模式

- Structured Discussion / 结构化讨论: meeting, debate, and brainstorm flows.
- Open Conversation / 自由交流: persistent SQLite-backed AI group chat where every
  participant responds sequentially.
- Simulation / 模拟模式: reserved for future role-playing experiences.

Future Open Conversation persistence is represented by the isolated
`ChatSession` and `open_conversation.ChatMessage` models, keeping it separate
from roundtable turns.

## Open Conversation MVP / 自由交流MVP

`POST /api/chatroom/create` creates an `open_chat` Session from participant
configurations. `POST /api/chatroom/{session_id}/message` stores the user message
and asks every participant to respond sequentially. Before each provider call,
the orchestrator reloads the complete Session Memory, so later participants see
responses generated earlier in the same group-chat turn.

The frontend `ChatRoom` creates a room on entry, displays SessionHistory, sends
messages, and appends AI responses in provider order.

Open Conversation now supports Registry-driven `@DeepSeek`, `@Kimi`, and
`@all` mentions. Recognized mentions are removed from provider-facing content,
stored on the user `SessionMessage`, and used only by `ChatRoomOrchestrator` to
select responders. Messages without mentions still call every participant.
The compatible NDJSON `/api/chatroom/{session_id}/message/stream` endpoint emits
a thinking status before each completed AI message; the original JSON endpoint
remains available.

`SessionMessage` also has backward-compatible optional `mentions` and
`message_type` fields. Structured messages are classified as `discussion`,
while Open Conversation and continuation messages are classified as `chat`.

自由交流会在进入页面时创建 `open_chat` Session。没有@mention时，所有AI参与者依次
回复，后面的AI可以看到同一轮中前面AI的新回复；使用@mention时仅指定参与者回复。

## Common Session Layer / 通用会话层

All future interaction modes share the `Session` and `SessionMessage` models.
Session modes are `structured`, `open_chat`, and `simulation`. The repository
interface supports session creation, lookup, message storage, and retrieval;
its implementation now uses SQLite. `GET /api/session/{id}` returns a session
with its messages after process restarts.

未来的结构化讨论、自由交流和模拟模式共享 `Session` 与 `SessionMessage` 模型。
当前使用内存仓库，并提供 `GET /api/session/{id}` 只读查询端点。结构化讨论前端会从
后端现有的 `discussion_id` 接收 `currentSessionId`，Roundtable API 契约保持不变。

Structured Discussion now persists into the common session repository automatically.
Its existing `discussion_id` is also the `session_id`, preserving the Roundtable
response contract. The topic is stored as the round-0 user message, and every
completed AI turn is stored with its speaker and round number for both `/run`
and `/stream`.

结构化讨论现在会自动写入通用会话内存。现有 `discussion_id` 同时作为 `session_id`，
因此圆桌接口响应格式不变。用户主题保存为第0轮消息，所有已完成AI发言都会保存
speaker、content和round number。

The structured discussion result can load `GET /api/session/{discussion_id}`
on demand and display the session title, mode, participants, and ordered message
history. Continue Discussion opens the session chat window.

结构化讨论结果页可以按需查询并显示会话主题、模式、参与者和按顺序排列的全部消息。
“继续讨论”按钮会打开Session聊天窗口。

## Continue Discussion MVP / 继续讨论MVP

`POST /api/session/{session_id}/continue` appends a new user message, reconstructs
the complete provider context from Session Memory, calls the session's first AI
participant, and stores the returned assistant message. Continuation messages
use `round_number=null` so they remain distinct from structured rounds.

The frontend `ChatWindow` loads existing history, sends continuation messages,
and appends both the user message and returned AI response. Mention routing and
multi-provider selection are intentionally deferred.

继续接口会加载完整会话历史，使用Session中的首位AI参与者回复，并保存用户及AI两条
新消息。继续消息的 `round_number` 为 `null`。当前版本暂不支持@mention或模型选择。

## AI Agent Persona System / AI Agent Persona 系统

A participant combines a fixed model identity with configurable generation
behavior. The model display name is always the speaker identity: `deepseek`
speaks as `DeepSeek`, and `kimi` speaks as `Kimi`. Users cannot override names.

参与者由固定的模型身份和可配置的生成行为组成。模型显示名称始终作为发言者身份：
`deepseek` 显示为 `DeepSeek`，`kimi` 显示为 `Kimi`，用户不能修改名称。

Each participant supports:

- `model`: provider/model identifier, such as `deepseek` or `kimi`.
- `temperature`: sampling temperature from 0.0 to 1.5; default 0.7.
- `system_prompt`: custom goals and behavioral instructions.

Example:

```json
{
  "model": "deepseek",
  "system_prompt": "Identify reliability risks and propose mitigations.\n识别可靠性风险并提出缓解措施。",
  "temperature": 0.5
}
```

`system_prompt` and `temperature` have defaults, so `{ "model": "deepseek" }`
remains valid. Legacy `name`, `role`, and `personality` fields are ignored.

## Output Length / 输出长度

Structured Discussion supports `short`, `normal`, and `detailed` response presets,
mapped to 500, 1500, and 2500 output tokens. Requests without `response_length`
default to `normal`. The provider adds a system-level response budget instruction
without replacing the participant Persona or discussion-style prompt.

结构化讨论支持简短、标准和详细三档回答长度，分别对应500、1500和2500个输出token。
未提供 `response_length` 的旧请求默认使用标准档。Provider会额外加入系统级动态预算
提示，且不会替换参与者Persona或讨论模式提示。

The repeated multi-agent behavior block was reduced to concise essential rules
while retaining language consistency and internal-reasoning leak protection.
多AI行为提示已精简为必要规则，同时保留语言一致性和内部推理泄漏防护。

Providers automatically retry once when a completion contains no content. A
completion ending with `finish_reason="length"` remains successful and receives
an explicit truncation marker instead of being marked failed.

## Bilingual Interface / 双语界面

User-facing frontend labels, status text, validation errors, backend API
descriptions, errors, and default prompts use English followed by Chinese.

前端标签、状态、校验错误，以及后端API描述、错误信息和默认提示词，均采用英文在前、
中文在后的双语格式。

## Model Capability Adapter / 模型能力适配器

Provider request parameters pass through the extensible `MODEL_CAPABILITIES`
registry before every API call. Matching is case-insensitive and substring-based,
so model variants such as `kimi-k2`, `moonshot-v1-8k`, and `deepseek-chat` inherit
their family rules. Kimi/Moonshot temperatures are fixed at 1.0, while DeepSeek
retains the requested value. Normal and retry requests reuse the same adapted
parameter set.

`backend/app/providers/capabilities.py` is the single capability source of
truth. `GET /api/models` merges this metadata into each model entry. The
frontend consumes that response and contains no model-family capability list.
Variable models receive an editable slider using API-provided bounds; fixed
models show a disabled control, the requested temperature, and the actual
temperature.

模型请求参数会先经过可扩展能力注册表。Kimi和Moonshot系列会自动将Temperature调整为
1.0，DeepSeek保留用户设置。普通请求和空回复重试共用同一组适配参数，无需修改任何
Orchestrator或Session逻辑。

## Open Conversation Reliability / 自由交流可靠性

Open Conversation reuses the provider's identity-aware `_build_messages`
formatting. For the active provider, its own earlier replies are sent as
`assistant`; replies from other agents are sent as attributed `user` messages
(`DeepSeek said:\n\n...`). This keeps ChatRoom and Structured Discussion context
semantics aligned. Reasoning-only provider payloads also fall back to
`reasoning_content` before the empty-response retry is triggered.

Session History labels messages without a round as `Chat message / 自由交流`
instead of displaying an empty round. Participant badges show both requested
and effective temperatures; Kimi/Moonshot therefore display the user setting
alongside the actual fixed value of 1.0.

## API

## SQLite Persistence / SQLite 持久化

`app/database/database.py` initializes `sessions` and `messages` with
`CREATE TABLE IF NOT EXISTS`. The compatibility module remains named
`session_memory.py`, but its public functions now use short-lived SQLite
connections. The default file is `backend/data/roundtable.db`; deployments can
override it with `AI_ROUNDTABLE_DB_PATH`.

This release uses an additive bootstrap migration strategy for a new database.
There was no durable in-memory data to migrate. Future schema changes should
introduce numbered migrations before altering existing columns. Database files
are excluded from source control.

## Persona and Model Registry / Persona与模型注册表

`PersonaConfig` provides reusable name, model, role, personality, system prompt,
and description fields. `ParticipantConfig.persona` is optional; legacy clients
receive the `AI Participant` and `General AI assistant` defaults. The provider
factory is the single integration point, so Structured Discussion, Open
Conversation, and Continue Discussion share identical persona prompt behavior.

Model metadata, enablement, capabilities, default persona, adapter type, and
environment-variable connection settings live in the backend Registry. Adding
another OpenAI-compatible model requires a Registry entry and API-key/base-URL
configuration; ChatRoom, Roundtable, Persona, and frontend components do not
need model-specific changes.

Doubao is registered as model ID `doubao`, displayed as `Doubao`, and exposed
with provider metadata `volcano`. It reuses the internal OpenAI-compatible
adapter at Volcengine Ark's `/api/v3` endpoint. Its variable temperature range
is 0.0–1.0 with a default of 0.7. Credentials and endpoint/model overrides use
`DOUBAO_API_KEY`, `DOUBAO_BASE_URL`, and `DOUBAO_MODEL`.

Qwen is registered as model ID `qwen`, displayed as `Qwen`, and exposed with
provider metadata `aliyun`. It reuses the OpenAI-compatible adapter through the
configured Alibaba MaaS compatible endpoint. Its variable temperature range is
0.0–2.0 with a default of 0.7. Configuration uses `QWEN_API_KEY`,
`QWEN_BASE_URL`, and `QWEN_MODEL`.

## Response Safety / 回复安全

The shared OpenAI-compatible provider instructs every participant to follow the
language of the latest user message and to output only its final discussion
contribution. Visible responses are read only from `message.content`; provider
`reasoning_content` is never exposed. Obvious planning phrases trigger one
rewrite request, and a response that still contains planning text is rejected.

## Structured Moderator and Rolling Context / 主持人与滚动上下文

Structured participants accept `persona_type=participant|moderator`. At most one
Moderator is allowed, and the frontend keeps that seat last. The selected model
uses its normal Provider and Persona plus a concise summary-only instruction.
Each round runs ordinary participants first and the Moderator last.

All raw turns remain persisted in SQLite. Moderator turns use
`message_type=summary`, and the latest summary is also stored on the Session.
When a Moderator exists, model context is rebuilt from the original topic, the
previous summary, and bounded current-round messages instead of replaying every
historical turn. The default character budget is 24,000 (roughly 6,000 tokens).
Open Conversation always treats its models as ordinary participants and is not
affected by Structured Moderator settings.

- `GET /health`: service health.
- `GET /api/models`: available model providers and suggested personas.
- `POST /api/roundtable/run`: run a discussion and return all turns.
- `POST /api/roundtable/stream`: stream status and completed-turn NDJSON events.
- `GET /api/discussions/{discussion_id}`: retrieve an in-memory discussion.

## Local Development

Backend dependencies include FastAPI, Pydantic, python-dotenv, Uvicorn, and the
OpenAI Python SDK. Configure provider credentials in `backend/.env`, then run the
FastAPI application from `backend/`.

Run the frontend from `frontend/` with:

```text
npm install
npm run dev
```

The current frontend expects the API at `http://127.0.0.1:8000`.
