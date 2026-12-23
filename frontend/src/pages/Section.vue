<script setup lang="ts">
defineProps<{ title: string }>()
</script>

<template>
  <section aria-label="Раздел приложения">
    <header class="page-header">
      <h1>{{ title }}</h1>
    </header>
    <div class="empty-state">Раздел пока недоступен.</div>
  </section>
</template>
