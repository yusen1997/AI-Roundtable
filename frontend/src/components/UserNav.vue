<script setup>
defineProps({ user: { type: Object, required: true } });
defineEmits(["account"]);
</script>

<template>
  <nav class="user-nav"><button type="button" @click="$emit('account')"><span>{{ user.username.charAt(0).toUpperCase() }}</span>{{ user.username }}</button></nav>
</template>

<style scoped>
.user-nav { position: fixed; z-index: 20; top: 16px; right: 18px; }.user-nav button { display: flex; gap: 8px; align-items: center; padding: 7px 11px; border: 1px solid #cbd5e4; border-radius: 999px; background: rgb(255 255 255 / 94%); color: #344054; font: inherit; font-size: 13px; font-weight: 700; cursor: pointer; box-shadow: 0 5px 16px rgb(25 45 75 / 8%); }.user-nav span { display: grid; width: 25px; height: 25px; place-items: center; border-radius: 50%; background: #e8efff; color: #1d4ed8; }
</style>
