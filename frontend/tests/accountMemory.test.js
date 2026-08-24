import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const accountPage = readFileSync(
  join(root, "src", "components", "AccountPage.vue"),
  "utf8",
);

test("account page exposes manual agent memory management", () => {
  assert.match(accountPage, /Memory Management \/ 记忆管理/);
  assert.match(accountPage, /Save Memory \/ 保存记忆/);
  assert.match(accountPage, /apiRequest\("\/api\/memory"/);
  assert.match(accountPage, /apiRequest\(`\/api\/memory\/\$\{memory\.id\}`/);
});

test("memory form supports global and agent-scoped memory types", () => {
  assert.match(accountPage, /All Agents \/ 全部 AI/);
  assert.match(accountPage, /Preference \/ 偏好/);
  assert.match(accountPage, /Instruction \/ 指令/);
  assert.match(accountPage, /Fact \/ 事实/);
});
