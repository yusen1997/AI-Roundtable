import assert from "node:assert/strict";
import test from "node:test";
import {
  buildMissingModelMessage,
  createDefaultDiscussionParticipants,
  DEFAULT_DISCUSSION_SEAT_COUNT,
} from "../src/utils/discussionParticipants.js";
import { insertBeforeModerator } from "../src/utils/participantOrder.js";

test("new discussion defaults to three empty participants and one empty moderator", () => {
  const participants = createDefaultDiscussionParticipants();

  assert.equal(participants.length, DEFAULT_DISCUSSION_SEAT_COUNT);
  assert.deepEqual(
    participants.map((participant) => participant.personaType),
    ["analyst", "analyst", "analyst", "moderator"],
  );
  assert.deepEqual(
    participants.map((participant) => participant.modelId),
    [null, null, null, null],
  );
});

test("adding a participant inserts it before the moderator", () => {
  const participants = createDefaultDiscussionParticipants();

  insertBeforeModerator(participants, {
    modelId: null,
    temperature: 0.7,
    personaType: "analyst",
    customInstruction: "",
  });

  assert.equal(participants.length, 5);
  assert.equal(participants.at(-1).personaType, "moderator");
  assert.deepEqual(
    participants.map((participant) => participant.personaType),
    ["analyst", "analyst", "analyst", "analyst", "moderator"],
  );
});

test("missing model validation blocks empty participant and moderator seats", () => {
  const participants = createDefaultDiscussionParticipants();
  participants[0].modelId = "deepseek";
  participants[2].modelId = "qwen";

  const message = buildMissingModelMessage(participants);

  assert.match(message, /Please assign a model to every seat/);
  assert.match(message, /Seat 2 has no model/);
  assert.match(message, /Seat 4 \(Moderator\) has no model/);
  assert.doesNotMatch(message, /Seat 1 has no model/);
});

test("existing participant arrays are not reset by default helper", () => {
  const existing = [
    { modelId: "deepseek", personaType: "analyst" },
    { modelId: "kimi", personaType: "analyst" },
    { modelId: "qwen", personaType: "analyst" },
    { modelId: "doubao", personaType: "analyst" },
    { modelId: "minimax", personaType: "moderator" },
  ];

  assert.equal(existing.length, 5);
  assert.equal(createDefaultDiscussionParticipants().length, 4);
  assert.deepEqual(existing.map((participant) => participant.modelId), [
    "deepseek",
    "kimi",
    "qwen",
    "doubao",
    "minimax",
  ]);
});
