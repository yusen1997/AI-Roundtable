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
  assert.match(accountPage, /t\("account\.memoryManagement"\)/);
  assert.match(accountPage, /t\("account\.saveMemory"\)/);
  assert.match(accountPage, /apiRequest\("\/api\/memory"/);
  assert.match(accountPage, /apiRequest\(`\/api\/memory\/\$\{memory\.id\}`/);
});

test("memory form supports global and agent-scoped memory types", () => {
  assert.match(accountPage, /t\("account\.allAgents"\)/);
  assert.match(accountPage, /t\("account\.preference"\)/);
  assert.match(accountPage, /t\("account\.instruction"\)/);
  assert.match(accountPage, /t\("account\.fact"\)/);
});
