<script setup lang="ts">
import type { ResumeContent } from './types'
defineProps<{ content: ResumeContent }>()
</script>

<template>
  <div class="resume-paper">
    <section v-for="section in content.sections" :key="section.id">
      <h4>{{ section.title }}</h4>
      <p v-for="point in section.items" :key="point.id">{{ point.text }}</p>
    </section>
  </div>
</template>
