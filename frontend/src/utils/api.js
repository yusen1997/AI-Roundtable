export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");
export const TOKEN_STORAGE_KEY = "token";
const LANGUAGE_STORAGE_KEY = "ai_roundtable_language";

function localMessage(key) {
  const locale = window.localStorage.getItem(LANGUAGE_STORAGE_KEY) || "";
  const messages = {
    connectionError: {
      "zh-CN": "无法连接服务器，请确认后端已启动且 API 地址正确。",
      "en-US": "Cannot connect to the server. Check that the backend is running and the API address is correct.",
    },
    requestFailed: {
      "zh-CN": "请求失败",
      "en-US": "Request failed",
    },
  };
  return messages[key]?.[locale === "zh-CN" ? "zh-CN" : "en-US"] || key;
}


export function getAuthToken() {
  return window.localStorage.getItem(TOKEN_STORAGE_KEY) || "";
}


export function setAuthToken(token) {
  window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
}


export function clearAuthToken() {
  window.localStorage.removeItem(TOKEN_STORAGE_KEY);
}


export function apiFetch(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const token = getAuthToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const url = /^https?:\/\//.test(path) ? path : `${API_BASE_URL}${path}`;
  return fetch(url, { ...options, headers });
}

async function readResponseBody(response) {
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) return response.json();
  const text = await response.text();
  return text ? { detail: text } : null;
}

export async function apiRequest(path, options = {}) {
  let response;
  try {
    response = await apiFetch(path, options);
  } catch {
    throw new Error(localMessage("connectionError"));
  }

  const data = await readResponseBody(response);
  if (!response.ok) {
    const detail = data?.detail;
    const message = Array.isArray(detail)
      ? detail.map((item) => item.msg || String(item)).join("; ")
      : detail || data?.message || `${localMessage("requestFailed")} (HTTP ${response.status}).`;
    const error = new Error(message);
    error.status = response.status;
    error.data = data;
    throw error;
  }
  return data;
}
