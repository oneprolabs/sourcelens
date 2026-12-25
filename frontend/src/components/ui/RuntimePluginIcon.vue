<template>
  <component
    :is="icon"
    :size="size"
    :stroke-width="1.8"
    :aria-label="label"
    :title="label"
    role="img"
  />
</template>

<script setup>
import { computed } from 'vue'

import { resolveRuntimePluginIcon } from './runtimePluginIcon'

const props = defineProps({
  name: { type: String, default: 'blocks' },
  label: { type: String, default: '' },
  size: { type: [Number, String], default: 18 }
})

const icon = computed(() => resolveRuntimePluginIcon(props.name))
</script>
