import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const source = readFileSync(new URL("../src/components/WerewolfGameRoom.vue", import.meta.url), "utf8");
const viewSource = readFileSync(new URL("../src/views/WerewolfGamePage.vue", import.meta.url), "utf8");

test("werewolf room uses a seat-based private chat channel instead of hunter private channel", () => {
  assert.match(source, /t\("werewolf\.privateChat"\)/);
  assert.match(source, /selectedPrivateSeat/);
  assert.doesNotMatch(source, /id:\s*"hunter"/);
  assert.doesNotMatch(source, /Hunter \/ 猎人", hint: "Private/);
});

test("werewolf room exposes vote panel and context inspector controls", () => {
  assert.match(source, /t\("werewolf\.startAiVote"\)/);
  assert.match(source, /t\("werewolf\.contextInspectorSeat"\)/);
  assert.match(viewSource, /conversation-v5\/context-inspector/);
  assert.match(viewSource, /conversation-v5\/private-chat\/seat/);
});

test("werewolf private channels show members and auto response thinking state", () => {
  assert.match(source, /channelMembers/);
  assert.match(source, /t\("werewolf\.channelMembers"\)/);
  assert.match(source, /local_auto_status === "thinking"/);
  assert.match(viewSource, /autoReplySeatsForChat/);
  assert.match(viewSource, /local_auto_status: "thinking"/);
});

test("werewolf room exposes auto speaking controls and channel-scoped thinking", () => {
  assert.match(source, /t\("werewolf\.autoSpeaking"\)/);
  assert.match(source, /queue-start/);
  assert.match(source, /activeThinkingSeatNumbersForChannel/);
  assert.match(source, /technicalGenerationFailures/);
  assert.match(viewSource, /activePrivateChatId/);
});

test("werewolf manual generate remains available as debug override", () => {
  assert.match(source, /t\("werewolf\.manualGenerateReply"\)/);
  assert.match(source, /t\("werewolf\.manualGenerateHint"\)/);
  assert.match(source, /requestAiReply/);
});

test("werewolf room exposes guard channel, guard protect, and sheriff badge tools", () => {
  assert.match(source, /id:\s*"guard"/);
  assert.match(source, /record-guard-protect/);
  assert.match(source, /sheriffBadgeShort/);
  assert.match(source, /grant-sheriff-badge/);
  assert.match(source, /destroy-sheriff-badge/);
  assert.match(viewSource, /conversation-v5\/record\/guard-protect/);
  assert.match(viewSource, /conversation-v5\/sheriff\/badge/);
});

test("werewolf setup no longer exposes wolf king UI", () => {
  const lobbySource = readFileSync(new URL("../src/views/WerewolfLobbyPage.vue", import.meta.url), "utf8");
  const consoleSource = readFileSync(new URL("../src/components/WerewolfConsole.vue", import.meta.url), "utf8");
  assert.doesNotMatch(lobbySource, /hasWolfKing/);
  assert.doesNotMatch(consoleSource, /hasWolfKing/);
  assert.match(lobbySource, /hasGuard/);
  assert.match(consoleSource, /hasGuard/);
});
