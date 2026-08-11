import assert from "node:assert/strict";
import test from "node:test";
import { validateRegistration } from "../src/utils/authValidation.js";

test("matching registration passwords pass validation", () => {
  assert.equal(validateRegistration("test", "123456", "123456"), "");
});

test("mismatched registration passwords are blocked", () => {
  assert.match(validateRegistration("test", "123456", "12345"), /does not match/);
});

test("empty username and short password are blocked", () => {
  assert.match(validateRegistration("", "123456", "123456"), /required/);
  assert.match(validateRegistration("test", "12345", "12345"), /at least 6/);
});
