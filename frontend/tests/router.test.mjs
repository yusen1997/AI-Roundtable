import assert from "node:assert/strict";
import test from "node:test";
import { createMemoryHistory, createRouter } from "vue-router";
import { routeDefinitions } from "../src/router/routePaths.js";

const testRoutes = routeDefinitions.map((route) => ({
  path: route.path,
  name: route.name,
  component: { template: "<div />" },
  meta: { requiresAuth: Boolean(route.requiresAuth) },
}));

test("core routes are registered", () => {
  const paths = new Set(routeDefinitions.map((route) => route.path));

  assert.equal(paths.has("/"), true);
  assert.equal(paths.has("/discussion"), true);
  assert.equal(paths.has("/chatroom"), true);
  assert.equal(paths.has("/simulation"), true);
  assert.equal(paths.has("/simulation/werewolf"), true);
  assert.equal(paths.has("/simulation/werewolf/:simulationId"), true);
  assert.equal(paths.has("/account"), true);
  assert.equal(paths.has("/login"), true);
});

test("memory history supports browser-like back navigation", async () => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: testRoutes,
  });

  await router.push("/");
  await router.push("/simulation");
  await router.push("/simulation/werewolf");
  await router.push("/simulation/werewolf/abc123");
  assert.equal(router.currentRoute.value.fullPath, "/simulation/werewolf/abc123");

  router.back();
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(router.currentRoute.value.fullPath, "/simulation/werewolf");

  router.back();
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(router.currentRoute.value.fullPath, "/simulation");
});
