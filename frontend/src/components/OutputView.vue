<script setup lang="ts">
import { ref } from 'vue'
import Button from 'primevue/button'
defineProps<{ stdout: string; stderr: string }>()
const channel = ref<'stdout' | 'stderr'>('stdout')
</script>
<template>
  <section class="panel">
    <div class="page-heading"><h2>Последние строки лога</h2><div class="button-group">
      <Button label="stdout" size="small" :severity="channel === 'stdout' ? 'primary' : 'secondary'" @click="channel = 'stdout'" />
      <Button label="stderr" size="small" :severity="channel === 'stderr' ? 'primary' : 'secondary'" @click="channel = 'stderr'" />
    </div></div>
    <pre class="log-output">{{ (channel === 'stdout' ? stdout : stderr) || 'Ожидание вывода…' }}</pre>
  </section>
</template>
