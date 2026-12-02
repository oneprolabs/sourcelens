<template>
  <time v-if="value" :datetime="value">
    {{ formatUsageTimestamp(value, locale, timeZone) }}
    <span v-if="offsetLabel" class="usage-time-offset">{{ offsetLabel }}</span>
  </time>
  <span v-else>–</span>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  formatUsageOffset,
  formatUsageTimestamp
} from '@/admin/utils/llmUsageDates'

const props = defineProps({
  value: { type: String, default: null },
  timeZone: { type: String, required: true },
  showOffset: { type: Boolean, default: false }
})
const { locale } = useI18n()
const offsetLabel = computed(() =>
  props.showOffset
    ? formatUsageOffset(props.value, locale.value, props.timeZone)
    : ''
)
</script>

<style scoped>
.usage-time-offset {
  display: inline-block;
  color: var(--sl-text-muted);
  font-size: 0.92em;
  white-space: nowrap;
}
</style>
