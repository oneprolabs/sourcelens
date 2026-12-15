<template>
  <nav
    class="workspace-mode"
    :class="{ compact }"
    :aria-label="t('reportCalendar.workspaceView')"
  >
    <component
      :is="reports ? 'RouterLink' : 'span'"
      :to="reports ? chatTarget : undefined"
      :aria-current="reports ? undefined : 'page'"
      :title="t('reportCalendar.sessions')"
    >
      <MessagesSquare :size="16" aria-hidden="true" />
      <span>{{ t('reportCalendar.sessions') }}</span>
    </component>
    <component
      :is="reports ? 'span' : 'RouterLink'"
      :to="reports ? undefined : reportTarget"
      :aria-current="reports ? 'page' : undefined"
      :title="t('reportCalendar.reports')"
    >
      <CalendarDays :size="16" aria-hidden="true" />
      <span>{{ t('reportCalendar.reports') }}</span>
    </component>
  </nav>
</template>

<script setup>
import { CalendarDays, MessagesSquare } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

defineProps({
  reports: { type: Boolean, default: false },
  compact: { type: Boolean, default: false }
})
const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const reportTarget = computed(() => ({
  name: 'LensReports',
  query: { chat: route.fullPath }
}))
const chatTarget = computed(() => {
  const chat = route.query.chat
  if (typeof chat === 'string' && chat.startsWith('/lens/')) {
    const target = router.resolve(chat)
    if (['LensSmartChat', 'LensAssistantChat'].includes(target.name))
      return target.fullPath
  }
  return { name: 'Dashboard' }
})
</script>

<style scoped>
.workspace-mode {
  display: flex;
  gap: 4px;
  padding: 3px;
  border: 1px solid var(--color-line, #dbdce0);
  border-radius: 8px;
  margin: 6px 0 10px;
}
.workspace-mode > * {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border-radius: 5px;
  padding: 5px;
  font-size: 0.8rem;
  flex: 1;
}
.workspace-mode > [aria-current='page'] {
  @apply bg-surface-sunken font-semibold text-theme;
}
.workspace-mode.compact {
  flex-direction: column;
}
.workspace-mode.compact span span,
.workspace-mode.compact a span {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
}
</style>
