<script setup>
import { useRouter } from "vue-router";
import AccountPage from "../components/AccountPage.vue";

defineProps({
  user: { type: Object, default: null },
  models: { type: Array, default: () => [] },
});
defineEmits(["logout", "models-updated"]);

const router = useRouter();
</script>

<template>
  <AccountPage
    v-if="user"
    :user="user"
    :models="models"
    @back="router.push('/')"
    @logout="$emit('logout')"
    @models-updated="$emit('models-updated')"
  />
</template>
