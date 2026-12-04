<template>
  <span class="catalog-tile" :style="tone" aria-hidden="true"
    ><slot>{{ initial }}</slot></span
  >
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  name: { type: String, default: '' },
  gradient: Boolean
})
const displayName = computed(() => {
  const name = props.name.trim()
  return name.replace(/^(?:【[^】]+】|\[[^\]]+\])\s*/u, '') || name
})
const initial = computed(() => Array.from(displayName.value)[0]?.toUpperCase())
const tones = [
  ['#e8efff', '#4a68d8'],
  ['#e6f7ef', '#1fa56f'],
  ['#fff4de', '#c27a0a'],
  ['#fdeceb', '#d4503f'],
  ['#f1eafd', '#6a55c8'],
  ['#e3f4f7', '#1c8e9e']
]
const tone = computed(() => {
  const index =
    ((displayName.value.codePointAt(0) || 0) + displayName.value.length) %
    tones.length
  const [base, color] = tones[index]
  return {
    background: props.gradient
      ? `linear-gradient(135deg, ${base}, #fff)`
      : base,
    color
  }
})
</script>
