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
import { Blocks, BrainCircuit, Cpu, SquareTerminal } from '@lucide/vue'
import { computed } from 'vue'

const props = defineProps({
  name: { type: String, default: 'blocks' },
  label: { type: String, default: '' },
  size: { type: [Number, String], default: 18 }
})

const icons = {
  blocks: Blocks,
  'brain-circuit': BrainCircuit,
  cpu: Cpu,
  'terminal-square': SquareTerminal
}
const icon = computed(() => icons[props.name] || Blocks)
</script>
