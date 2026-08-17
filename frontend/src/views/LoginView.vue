<script setup>
import { useRoute, useRouter } from "vue-router";
import LoginPage from "../components/LoginPage.vue";

const emit = defineEmits(["authenticated"]);
const route = useRoute();
const router = useRouter();

async function handleAuthenticated(token) {
  emit("authenticated", token);
  const redirect = route.query.redirect || "/";
  router.push(String(redirect));
}
</script>

<template>
  <LoginPage @authenticated="handleAuthenticated" />
</template>
