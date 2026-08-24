import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const source = readFileSync(new URL("../src/components/WerewolfGameRoom.vue", import.meta.url), "utf8");
const viewSource = readFileSync(new URL("../src/views/WerewolfGamePage.vue", import.meta.url), "utf8");

test("werewolf room uses a seat-based private chat channel instead of hunter private channel", () => {
  assert.match(source, /Private Chat \/ 私聊/);
  assert.match(source, /selectedPrivateSeat/);
  assert.doesNotMatch(source, /id:\s*"hunter"/);
  assert.doesNotMatch(source, /Hunter \/ 猎人", hint: "Private/);
});

test("werewolf room exposes vote panel and context inspector controls", () => {
  assert.match(source, /Start AI Vote \/ 开始AI投票/);
  assert.match(source, /Context Inspector Seat \/ 上下文检查座位/);
  assert.match(viewSource, /conversation-v5\/context-inspector/);
  assert.match(viewSource, /conversation-v5\/private-chat\/seat/);
});
