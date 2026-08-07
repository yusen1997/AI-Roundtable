import assert from "node:assert/strict";
import test from "node:test";

import {
  assignModerator,
  insertBeforeModerator,
} from "../src/utils/participantOrder.js";

test("moderator is unique and moves to the final seat", () => {
  const participants = [
    { modelId: "deepseek", personaType: "moderator" },
    { modelId: "kimi", personaType: "participant" },
    { modelId: "qwen", personaType: "participant" },
  ];
  assignModerator(participants, 1);

  assert.deepEqual(participants.map((item) => item.modelId), ["deepseek", "qwen", "kimi"]);
  assert.equal(participants.filter((item) => item.personaType === "moderator").length, 1);
  assert.equal(participants.at(-1).modelId, "kimi");
});

test("a new participant is inserted before the moderator", () => {
  const participants = [
    { modelId: "deepseek", personaType: "participant" },
    { modelId: "qwen", personaType: "moderator" },
  ];
  insertBeforeModerator(participants, { modelId: "", personaType: "participant" });

  assert.deepEqual(participants.map((item) => item.modelId), ["deepseek", "", "qwen"]);
});
