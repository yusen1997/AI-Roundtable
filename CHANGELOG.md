# Changelog

## v0.6.0 - 2026-08-29

Release title: Werewolf Conversation Stability & Guard Update

### Werewolf

- Upgraded the conversation-first Werewolf flow with channel-scoped auto responses, public speaking scheduling, per-turn request IDs, and safer provider-failure skipping.
- Added Guard / 守卫 as a village role with night protection, private-channel support, self-protect, dead-target validation, and no consecutive protection of the same player.
- Removed Wolf King / 狼王 from the product UI and active game logic while keeping old payload compatibility so legacy requests do not fail.
- Added God-hosted sheriff badge controls for granting, transferring, and destroying the badge.
- Applied sheriff voting weight server-side, including 1.5 vote weight for the living sheriff and normal one-voter-one-vote behavior.
- Improved Werewolf role/channel UI, current action controls, voting display, and event handling.

### UI / i18n

- Added vue-i18n language infrastructure and migrated user-facing UI text away from hardcoded bilingual labels.
- Fixed vue-i18n linked-format crashes caused by dynamic user, AI, or event messages containing special symbols.
- Added safer runtime diagnostics for frontend errors so white-screen issues can be traced from the browser.
- Stabilized Discussion, ChatRoom, Simulation, and Werewolf navigation after the i18n migration.

### Reliability

- Added idempotency handling around Werewolf conversation turns and voting sessions.
- Improved channel isolation for public, wolf, role, and private Werewolf conversations.
- Hardened dead-player action eligibility and timeout/provider failure behavior so a failed AI does not block the whole game flow.

### Tests

- Expanded backend Werewolf tests for Guard, sheriff badge controls, weighted voting, private-channel isolation, legacy Wolf King compatibility, channel auto response, and conversation V5 behavior.
- Expanded frontend tests for Werewolf UI, i18n-safe rendering, thinking-state cleanup, account memory, and route registration.

No production deployment is included in this release. Server deployment remains a separate step.

## v0.5.0 - 2026-08-18

Release title: AI Roundtable Custom Models & Conversation UX Update

### Custom Models

- Added user-owned OpenAI-compatible custom AI models in Account / My Models.
- Added encrypted custom-model API key storage, masked key display, edit/delete, and connection testing.
- Added `custom:<id>` model resolution through the existing ProviderFactory.
- Integrated custom models into Structured Discussion, ChatRoom, and Werewolf provider paths.
- Added ownership isolation so users can only access their own custom models.
- Added URL validation and SSRF protections for custom model base URLs.

### Discussion

- Updated new discussions to start with three empty participant seats plus one final moderator seat.
- Kept the moderator persona fixed to the final seat while allowing users to choose the moderator model.
- Added sticky/searchable model library behavior, A-Z model sorting, local model icons, and clearer participant selection state.
- Added Unlimited / 自由发挥 response style support.

### ChatRoom

- Improved per-user API key routing into ProviderFactory.
- Expanded multi-AI mention handling, including custom model mention aliases.
- Preserved SSE streaming behavior while improving provider scheduling and error resilience.

### Providers

- Added MiniMax metadata, capability handling, API key resolution, normal generation, and streaming support.
- Hardened ChatGPT compatibility for `max_completion_tokens` and fixed-temperature behavior.
- Kept Kimi fixed-temperature behavior and model-specific response limits.
- Updated provider compatibility paths for Gemini, Claude, GLM-5, Qwen, Doubao, DeepSeek, and MiniMax.

### Werewolf / Simulation

- Preserved the generic Simulation framework and Werewolf modules.
- Continued conversation-first Werewolf room improvements, including public/private chat, wolf chat, AI player flows, and human-ready seat support.
- Allowed Werewolf AI seats to resolve user custom models through the same ProviderFactory path.

### Security

- Confirmed `.env`, SQLite databases, generated Python caches, node modules, and production build output remain ignored.
- Added `ALLOW_PRIVATE_CUSTOM_MODEL_URLS=false` placeholder for safe custom model URL validation defaults.
- Added tests for encrypted custom model credentials and secret redaction.

### Tests

- Python compile check: `python -m compileall -q app tests` passed.
- Backend unittest suite: `python -m unittest discover -s tests` passed with 203 tests.
- Frontend tests: `npm test -- --run` passed with 19 tests.
- Frontend production build: `npm run build` passed.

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
