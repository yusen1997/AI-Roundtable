<script setup>
import { ref } from "vue";
import { useI18n } from "vue-i18n";
import { apiRequest, setAuthToken } from "../utils/api.js";
import { validateRegistration } from "../utils/authValidation.js";

const emit = defineEmits(["authenticated"]);
const { t } = useI18n();
const mode = ref("login");
const username = ref("");
const password = ref("");
const confirmPassword = ref("");
const isSubmitting = ref(false);
const errorMessage = ref("");

function switchMode(nextMode) {
  mode.value = nextMode;
  password.value = "";
  confirmPassword.value = "";
  errorMessage.value = "";
}

async function signIn() {
  if (!username.value.trim()) {
    errorMessage.value = t("auth.usernameRequired");
    return;
  }
  if (!password.value) {
    errorMessage.value = t("auth.passwordRequired");
    return;
  }

  const data = await apiRequest("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: username.value.trim(), password: password.value }),
  });
  setAuthToken(data.access_token);
  emit("authenticated", data.access_token);
}

async function submitLogin() {
  isSubmitting.value = true;
  errorMessage.value = "";
  try {
    await signIn();
  } catch (error) {
    errorMessage.value = error instanceof Error
      ? error.message
      : t("auth.loginFailed");
  } finally {
    isSubmitting.value = false;
  }
}

async function handleRegister() {
  console.log("register clicked");
  const enteredUsername = username.value.trim();
  const enteredPassword = password.value;
  const enteredConfirmPassword = confirmPassword.value;
  const validationError = validateRegistration(
    enteredUsername,
    enteredPassword,
    enteredConfirmPassword,
    {
      usernameRequired: t("auth.usernameRequired"),
      passwordTooShort: t("auth.passwordTooShort"),
      passwordMismatch: t("auth.passwordMismatch"),
    },
  );
  if (validationError) {
    errorMessage.value = validationError;
    return;
  }

  isSubmitting.value = true;
  errorMessage.value = "";
  try {
    console.log("sending register request", {
      username: enteredUsername,
    });
    await apiRequest("/api/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: enteredUsername, password: enteredPassword }),
    });
    await signIn();
  } catch (error) {
    errorMessage.value = error instanceof Error
      ? error.message
      : t("auth.registrationFailed");
  } finally {
    isSubmitting.value = false;
  }
}

function handleFormSubmit() {
  return mode.value === "login" ? submitLogin() : handleRegister();
}
</script>

<template>
  <main class="login-page">
    <form class="login-card" @submit.prevent="handleFormSubmit">
      <header>
        <span>{{ t("auth.aiRoundtable") }}</span>
        <h1>{{ mode === "login" ? t("auth.welcomeBack") : t("auth.createAccount") }}</h1>
        <p>{{ mode === "login" ? t("auth.signInToContinue") : t("auth.joinBeta") }}</p>
      </header>

      <label>
        {{ t("auth.username") }}
        <input
          v-model="username"
          autocomplete="username"
          maxlength="50"
          :placeholder="t('auth.usernamePlaceholder')"
        />
      </label>

      <label>
        {{ t("auth.password") }}
        <input
          v-model="password"
          type="password"
          :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
          maxlength="72"
          :placeholder="t('auth.passwordPlaceholder')"
        />
      </label>

      <label v-if="mode === 'register'">
        {{ t("auth.confirmPassword") }}
        <input
          v-model="confirmPassword"
          type="password"
          autocomplete="new-password"
          maxlength="72"
          :placeholder="t('auth.confirmPasswordPlaceholder')"
        />
      </label>

      <p v-if="errorMessage" class="error" role="alert">{{ errorMessage }}</p>

      <button v-if="mode === 'login'" type="submit" :disabled="isSubmitting">
        {{ t("auth.login") }}
      </button>
      <button
        v-else
        type="button"
        :disabled="isSubmitting"
        @click="handleRegister"
      >
        {{ t("auth.register") }}
      </button>

      <button
        v-if="mode === 'login'"
        type="button"
        class="mode-link"
        :disabled="isSubmitting"
        @click="switchMode('register')"
      >
        {{ t("auth.createAccountLink") }}
      </button>
      <button
        v-else
        type="button"
        class="mode-link"
        :disabled="isSubmitting"
        @click="switchMode('login')"
      >
        {{ t("auth.backToLogin") }}
      </button>
    </form>
  </main>
</template>

<style scoped>
* { box-sizing: border-box; }
.login-page { min-height: 100vh; display: grid; place-items: center; padding: 24px; background: radial-gradient(circle at 15% 0%, #e7efff, transparent 38%), #f4f6fa; color: #172033; font-family: Inter, "Segoe UI", "Microsoft YaHei", sans-serif; }
.login-card { width: min(100%, 440px); display: grid; gap: 17px; padding: 34px; border: 1px solid #dce3ed; border-radius: 18px; background: #fff; box-shadow: 0 16px 46px rgb(29 48 78 / 8%); }
header span { color: #2563eb; font-size: 11px; font-weight: 800; letter-spacing: .16em; }
h1 { margin: 9px 0; font-size: 31px; line-height: 1.1; }
h1 small { color: #526174; font-size: .68em; }
header p { margin: 0; color: #667085; line-height: 1.55; }
label { display: grid; gap: 8px; color: #344054; font-size: 13px; font-weight: 700; }
input { width: 100%; padding: 12px; border: 1px solid #bbc4d0; border-radius: 9px; color: #172033; font: inherit; }
input:focus { border-color: #2563eb; outline: 3px solid rgb(37 99 235 / 12%); }
button { padding: 11px; border: 1px solid #2563eb; border-radius: 9px; background: #2563eb; color: #fff; font: inherit; font-weight: 750; cursor: pointer; }
.mode-link { padding: 2px; border: 0; background: transparent; color: #1d4ed8; font-size: 13px; line-height: 1.5; }
button:disabled { opacity: .55; cursor: not-allowed; }
.error { margin: 0; padding: 9px 11px; border-radius: 8px; background: #fef2f2; color: #b42318; font-size: 13px; white-space: pre-line; }
</style>
