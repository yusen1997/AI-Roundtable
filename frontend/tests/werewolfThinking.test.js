import assert from "node:assert/strict";
import test from "node:test";
import { activeThinkingSeatNumbers } from "../src/utils/werewolfThinking.js";

test("player speech clears thinking state", () => {
  const active = activeThinkingSeatNumbers([
    { event_type: "AI_THINKING", timestamp: "2026-08-19T10:00:00Z", payload: { seat_number: 1 } },
    { event_type: "PLAYER_SPEECH", timestamp: "2026-08-19T10:00:01Z", payload: { seat_number: 1 } },
  ]);

  assert.deepEqual(active, []);
});

test("provider failure clears thinking state", () => {
  const active = activeThinkingSeatNumbers([
    { event_type: "AI_THINKING", timestamp: "2026-08-19T10:00:00Z", payload: { seat_number: 1 } },
    { event_type: "AI_GENERATION_FAILED", timestamp: "2026-08-19T10:00:01Z", payload: { seat_number: 1 } },
    { event_type: "AI_THINKING", timestamp: "2026-08-19T10:00:02Z", payload: { seat_number: 2 } },
  ]);

  assert.deepEqual(active, [2]);
});

test("local finally cleanup removes request thinking seat", () => {
  assert.deepEqual(activeThinkingSeatNumbers([], [1]), [1]);
  assert.deepEqual(activeThinkingSeatNumbers([], []), []);
});

test("http error and empty response events are terminal thinking events", () => {
  for (const errorType of ["PROVIDER_REQUEST_FAILED", "EMPTY_RESPONSE", "GENERATION_TIMEOUT"]) {
    const active = activeThinkingSeatNumbers([
      { event_type: "AI_THINKING", timestamp: "2026-08-19T10:00:00Z", payload: { seat_number: 3 } },
      {
        event_type: "AI_GENERATION_FAILED",
        timestamp: "2026-08-19T10:00:01Z",
        payload: { seat_number: 3, error_type: errorType },
      },
    ]);
    assert.deepEqual(active, []);
  }
});
