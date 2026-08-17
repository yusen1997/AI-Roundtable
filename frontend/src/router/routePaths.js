export const routeDefinitions = [
  { path: "/", name: "home" },
  { path: "/login", name: "login" },
  { path: "/discussion", name: "discussion", requiresAuth: true },
  { path: "/chatroom", name: "chatroom", requiresAuth: true },
  { path: "/simulation", name: "simulation", requiresAuth: true },
  { path: "/simulation/werewolf", name: "werewolf-lobby", requiresAuth: true },
  { path: "/simulation/werewolf/:simulationId", name: "werewolf-game", requiresAuth: true },
  { path: "/account", name: "account", requiresAuth: true },
];
