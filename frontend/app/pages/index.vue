<script setup>
/**
 * Racine : la page de connexion, qui renvoie un utilisateur déjà connecté vers
 * son espace.
 */
definePageMeta({
  layout: false
})

const route = useRoute()
await navigateTo({ path: '/login', query: route.query }, { replace: true })
</script>

<template>
  <div />
</template>
