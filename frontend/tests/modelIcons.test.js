import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const assetsDir = join(root, "src", "assets", "models");

test("official model icon assets are available locally", () => {
  for (const file of [
    "deepseek.ico",
    "kimi.ico",
    "doubao.svg",
    "qwen.svg",
    "chatgpt.svg",
    "gemini.svg",
    "claude.ico",
    "glm.ico",
    "minimax.ico",
  ]) {
    assert.equal(existsSync(join(assetsDir, file)), true, file);
  }
});

test("model icon source documentation and fallback are present", () => {
  const sources = readFileSync(join(assetsDir, "SOURCES.md"), "utf8");
  assert.match(sources, /MiniMax/);
  assert.match(sources, /Source type/);
  assert.match(sources, /THIRD_PARTY_BRAND_ICON/);
  assert.doesNotMatch(sources, /Simple local fallback icon/);

  const component = readFileSync(
    join(root, "src", "components", "ModelIcon.vue"),
    "utf8",
  );
  assert.match(component, /@error="failed = true"/);
  assert.match(component, /class="fallback"/);
});
