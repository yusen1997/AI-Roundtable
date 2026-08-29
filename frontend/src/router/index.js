import { createRouter, createWebHistory } from "vue-router";
import { getAuthToken } from "../utils/api.js";
import HomePage from "../views/HomePage.vue";
import DiscussionPage from "../views/DiscussionPage.vue";
import ChatRoomPage from "../views/ChatRoomPage.vue";
import SimulationHomePage from "../views/SimulationHomePage.vue";
import WerewolfLobbyPage from "../views/WerewolfLobbyPage.vue";
import WerewolfGamePage from "../views/WerewolfGamePage.vue";
import AccountView from "../views/AccountView.vue";
import LoginView from "../views/LoginView.vue";
import { routeDefinitions } from "./routePaths.js";
import { saveFrontendError } from "../utils/runtimeDebug.js";

const components = {
  home: HomePage,
  login: LoginView,
  discussion: DiscussionPage,
  chatroom: ChatRoomPage,
  simulation: SimulationHomePage,
  "werewolf-lobby": WerewolfLobbyPage,
  "werewolf-game": WerewolfGamePage,
  account: AccountView,
};

export const routes = routeDefinitions.map((route) => ({
  path: route.path,
  name: route.name,
  component: components[route.name],
  meta: { requiresAuth: Boolean(route.requiresAuth) },
}));

const router = createRouter({
  history: createWebHistory(),
  routes,
});

router.beforeEach((to) => {
  if (to.meta.requiresAuth && !getAuthToken()) {
    return { name: "login", query: { redirect: to.fullPath } };
  }
  if (to.name === "login" && getAuthToken()) {
    return { name: "home" };
  }
  return true;
});

router.onError((error, to) => {
  saveFrontendError(error, "", `router.onError:${to?.fullPath || ""}`);
  console.error("[Router error]", error, to);
});

export default router;
