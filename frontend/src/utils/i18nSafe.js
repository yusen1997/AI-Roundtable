import { i18n } from "../i18n.js";

export function safeText(text) {
  return text ?? "";
}

export function safeTranslate(key, params) {
  try {
    return i18n.global.t(key, params);
  } catch (error) {
    console.error("i18n error:", key, error);
    return key;
  }
}
