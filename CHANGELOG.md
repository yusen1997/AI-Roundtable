# Changelog

## v0.4.0 - 2026-08-17

Release title: Werewolf Simulation & Multi-Model Compatibility Update

### Werewolf Simulation

- Added a generic simulation framework with simulation models, manager, registry, schemas, and extensible engine structure.
- Added Werewolf simulation modules covering role definitions, rules, phases, game state, resolver, event flow, memory, private information, and voting.
- Added God Hosted Mode support with phase control, event timeline, player seats, private chat, wolf group chat, and game-room UI foundations.
- Added AI player interaction foundations, including LLM-backed werewolf agents, turn controller, AI speech, AI voting, night actions, and human-seat fallback.
- Added random setup, sheriff-related structures, human + AI mixed-game support, public hall/lobby pages, player view, and Werewolf room components.

### ChatRoom

- Added Open Conversation routing and ChatRoom UI for multi-AI group chat.
- Added `@AI` and `@all` mention handling.
- Added SSE streaming for group-chat replies.
- Wired ChatRoom provider creation through the authenticated user path so user API keys can be preferred over server fallback keys.
- Improved provider error handling so user-facing errors are concise and technical details are expandable.

### AI Providers

- Added and hardened provider metadata for DeepSeek, Kimi, Doubao, Qwen, ChatGPT, Gemini, Claude, and GLM-5.
- Added OpenAI new-model compatibility using `max_completion_tokens`.
- Added ChatGPT and Kimi fixed-temperature capability handling.
- Updated Gemini default model metadata away from the deprecated `gemini-2.5-pro` default.
- Fixed Claude routing through the Anthropic provider and normalized Anthropic Messages API endpoint handling.
- Added provider capability tests for token parameters, temperature adaptation, model metadata, and provider routing.

### Structured Discussion

- Added response style controls, persona templates, advanced participant settings, moderator placement, round summaries, and rolling-summary context behavior.
- Added true streaming turn updates with thinking cards in the message flow.
- Added session history, continue discussion, Moderator summary retry, and friendly Provider Error UI.
- Preserved existing Roundtable API compatibility while expanding metadata and session integration.

### Frontend

- Added formal Vue Router setup and top-level routes for home, discussion, open chat, account, simulation, and Werewolf pages.
- Added mode selection, participant editing improvements, account navigation, password gate, and bilingual UI refinements.
- Added Werewolf lobby/game-room/timeline components and simulation seat-management UI.

### Security / Account

- Added user registration, login, JWT authentication, current-user endpoint, and account pages.
- Added user API key management with encrypted-at-rest storage and masked API key display.
- Ensured `.env`, SQLite database files, generated Python caches, node modules, and production build output are ignored.

### Tests

- Python compile check: `python -m compileall backend/app backend/tests` passed.
- Backend unittest suite: `python -m unittest discover -s tests -p "test*.py"` passed with 168 tests.
- Pytest: skipped because `pytest` is not installed in the current environment.
- Frontend tests: `npm test -- --run` passed with 7 tests.
- Frontend production build: `npm run build` passed.
