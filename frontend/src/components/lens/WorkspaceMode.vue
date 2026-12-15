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
      <MessageSquare :size="16" aria-hidden="true" />
      <span>{{ t('reportCalendar.sessions') }}</span>
    </component>
    <component
      :is="reports ? 'span' : 'RouterLink'"
      :to="reports ? undefined : reportTarget"
      :aria-current="reports ? 'page' : undefined"
      :title="t('reportCalendar.reports')"
    >
      <FileText :size="16" aria-hidden="true" />
      <span>{{ t('reportCalendar.reports') }}</span>
    </component>
  </nav>
</template>

<script setup>
import { FileText, MessageSquare } from '@lucide/vue'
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
  @apply flex gap-0.5 rounded-lg p-0.5;
  background: var(--chat-sidebar-shortcut-surface, var(--sl-bg-selected));
}
.workspace-mode > * {
  @apply flex min-h-8 flex-1 items-center justify-center gap-1.5 whitespace-nowrap rounded-md px-2 text-sm font-medium text-theme-secondary;
}
.workspace-mode > [aria-current='page'] {
  @apply bg-surface font-semibold text-theme shadow-sm;
}
.workspace-mode > a:hover {
  @apply text-theme;
}
.workspace-mode > a:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}
@media (max-width: 820px) {
  .workspace-mode > * {
    @apply min-h-11;
  }
}
.workspace-mode.compact {
  flex-direction: column;
  min-width: 0;
}
.workspace-mode.compact > * {
  width: 100%;
  padding-inline: 0;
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
