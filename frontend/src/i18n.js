import { createI18n } from "vue-i18n";
import enUS from "./locales/en-US.js";
import zhCN from "./locales/zh-CN.js";

export const LANGUAGE_STORAGE_KEY = "ai_roundtable_language";
export const SUPPORTED_LOCALES = ["zh-CN", "en-US"];

export function detectInitialLocale() {
  const saved = window.localStorage.getItem(LANGUAGE_STORAGE_KEY);
  if (SUPPORTED_LOCALES.includes(saved)) return saved;
  return navigator.language?.toLowerCase().startsWith("zh") ? "zh-CN" : "en-US";
}

export const i18n = createI18n({
  legacy: false,
  globalInjection: true,
  locale: detectInitialLocale(),
  fallbackLocale: "en-US",
  missingWarn: false,
  fallbackWarn: false,
  messages: {
    "en-US": enUS,
    "zh-CN": zhCN,
  },
});

export function setLocale(locale) {
  if (!SUPPORTED_LOCALES.includes(locale)) return;
  i18n.global.locale.value = locale;
  window.localStorage.setItem(LANGUAGE_STORAGE_KEY, locale);
  document.documentElement.lang = locale;
}
