<template>
  <button
    ref="trigger"
    type="button"
    class="admin-inbox-trigger"
    aria-haspopup="dialog"
    aria-controls="admin-notification-inbox"
    :aria-expanded="open"
    :aria-label="
      unreadCount
        ? t('notificationManagement.inbox.triggerUnread', {
            count: unreadCount
          })
        : t('notificationManagement.inbox.title')
    "
    @click="show"
  >
    <AdminNavIcon name="bell" width="16" height="16" />
    <span v-if="unreadCount" class="inbox-unread-dot" aria-hidden="true" />
  </button>
  <dialog
    id="admin-notification-inbox"
    ref="panel"
    class="admin-inbox"
    aria-labelledby="admin-notification-title"
    @click.self="panel.close()"
    @close="restoreFocus"
  >
    <div class="inbox-layout">
      <header class="inbox-heading">
        <div class="inbox-heading-copy">
          <h2 id="admin-notification-title" ref="heading" tabindex="-1">
            {{ t('notificationManagement.inbox.title') }}
          </h2>
          <span v-if="items.length" class="inbox-unread-count" role="status">
            {{
              t('notificationManagement.inbox.unread', { count: unreadCount })
            }}
          </span>
        </div>
        <button
          v-if="items.length && !readOnly"
          type="button"
          class="inbox-action inbox-mark-read"
          :aria-disabled="pending || !unreadCount"
          @click="markRead"
        >
          {{ t('notificationManagement.inbox.markRead') }}
        </button>
        <button
          type="button"
          class="inbox-close"
          :aria-label="t('common.close')"
          @click="panel.close()"
        >
          <X :size="16" aria-hidden="true" />
        </button>
      </header>

      <p v-if="errorKey" class="inbox-status" role="alert">
        {{ t(`notificationManagement.inbox.${errorKey}`) }}
      </p>
      <button
        v-if="errorKey === 'loadFailed'"
        type="button"
        class="inbox-action inbox-retry"
        @click="retryLoad"
      >
        {{ t('notificationManagement.inbox.retry') }}
      </button>
      <p
        v-else-if="pending && !items.length"
        class="inbox-status"
        role="status"
      >
        {{ t('common.loading') }}
      </p>
      <div v-else-if="!items.length" class="inbox-empty">
        <AdminNavIcon name="bell" width="24" height="24" />
        <strong>{{ t('notificationManagement.inbox.empty') }}</strong>
        <p>{{ t('notificationManagement.inbox.emptyDescription') }}</p>
      </div>

      <ol
        v-if="items.length"
        class="inbox-list"
        tabindex="0"
        :aria-label="t('notificationManagement.inbox.title')"
      >
        <li
          v-for="item in items"
          :key="item.uuid"
          class="inbox-item"
          :class="{ 'inbox-item-unread': item.unread }"
        >
          <span
            class="inbox-item-icon"
            :class="{
              'inbox-item-info': item.event_type === 'message_published',
              'inbox-item-danger': item.event_type.endsWith('_failed')
            }"
          >
            <Info
              v-if="item.event_type === 'message_published'"
              :size="15"
              aria-hidden="true"
            />
            <CircleX
              v-else-if="item.event_type.endsWith('_failed')"
              :size="15"
              aria-hidden="true"
            />
            <TriangleAlert v-else :size="15" aria-hidden="true" />
          </span>
          <div class="inbox-item-content">
            <p class="inbox-item-title">
              <span v-if="item.unread" class="sr-only">
                {{ t('notificationManagement.inbox.unreadItem') }}
              </span>
              {{
                item.title ||
                alertEventTypeLabel(
                  item.event_type,
                  t,
                  'notificationManagement.inbox.title'
                )
              }}
            </p>
            <p v-if="item.summary || item.source" class="inbox-item-summary">
              {{ item.summary || item.source }}
            </p>
            <time
              :datetime="item.created_at"
              :title="formatZonedTimestamp(item.created_at, timezone)"
              >{{ formatRelativeTime(item.created_at, locale) }}</time
            >
          </div>
        </li>
      </ol>
      <footer v-if="items.length" class="inbox-footer">
        <router-link
          :to="recordsPath"
          class="inbox-action"
          @click="panel.close()"
        >
          {{ t('notificationManagement.inbox.viewAll') }}
        </router-link>
      </footer>
    </div>
  </dialog>
</template>

<script setup>
import { CircleX, Info, TriangleAlert, X } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { alertsAdminApi } from '@/admin/api/alertsAdmin'
import { alertEventTypeLabel } from '@/admin/pages/Alerts/alertOptions'
import { usePreferencesStore } from '@/store/preferences'
import { formatRelativeTime, formatZonedTimestamp } from '@/utils/timezone'
import AdminNavIcon from './AdminNavIcon.vue'

const props = defineProps({ platform: Boolean, readOnly: Boolean })
const { locale, t } = useI18n()
const preferences = usePreferencesStore()
const timezone = computed(() => preferences.currentTimezone)
const recordsPath = computed(() =>
  props.platform
    ? '/management/platform/notifications/events'
    : '/management/alerts/events'
)
const trigger = ref(null)
const panel = ref(null)
const heading = ref(null)
const open = ref(false)
const items = ref([])
const unreadCount = ref(0)
const pending = ref(false)
const errorKey = ref('')
let controller

async function request(readIds) {
  controller?.abort()
  const active = new AbortController()
  controller = active
  const config = {
    signal: active.signal,
    headers: props.platform ? { 'X-Notification-Scope': 'platform' } : {}
  }
  pending.value = true
  errorKey.value = ''
  try {
    const result = readIds
      ? await alertsAdminApi.readInbox(readIds, config)
      : await alertsAdminApi.getInbox(config)
    if (active.signal.aborted) return
    items.value = result.items
    unreadCount.value = result.unread_count
  } catch {
    if (active.signal.aborted) return
    errorKey.value = readIds ? 'markFailed' : 'loadFailed'
  } finally {
    if (!active.signal.aborted) pending.value = false
  }
}

function load() {
  if (!pending.value) void request()
}

function retryLoad() {
  heading.value.focus()
  load()
}

function positionPanel() {
  if (!open.value) return
  const header = trigger.value.closest('.layout-admin-header')
  panel.value.style.setProperty(
    '--inbox-top',
    `${header.getBoundingClientRect().bottom}px`
  )
}

function show() {
  open.value = true
  positionPanel()
  panel.value.showModal()
  heading.value.focus()
  load()
}

function restoreFocus() {
  open.value = false
  trigger.value?.focus()
}

function markRead() {
  if (props.readOnly || pending.value || !unreadCount.value) return
  void request(
    items.value.filter((item) => item.unread).map((item) => item.uuid)
  )
}

onMounted(() => {
  load()
  window.addEventListener('resize', positionPanel)
})
onBeforeUnmount(() => {
  controller?.abort()
  window.removeEventListener('resize', positionPanel)
})
</script>

<style scoped>
.admin-inbox-trigger,
.inbox-close {
  position: relative;
  display: grid;
  width: 30px;
  height: 30px;
  flex-shrink: 0;
  place-items: center;
  border-radius: 10px;
  color: var(--sl-text-muted);
}

.admin-inbox-trigger:hover,
.inbox-close:hover {
  background: var(--sl-bg-hover);
}

.inbox-unread-dot {
  position: absolute;
  top: calc(50% - 10px);
  left: calc(50% + 3px);
  width: 7px;
  height: 7px;
  border: 1px solid var(--sl-bg-surface);
  border-radius: 50%;
  background: #d4503f;
}

.admin-inbox {
  position: fixed;
  inset: calc(var(--inbox-top, 48px) + 2px) 12px auto auto;
  width: 360px;
  max-width: calc(100% - 24px);
  max-height: calc(100dvh - var(--inbox-top, 48px) - 12px);
  margin: 0;
  padding: 0;
  overflow: hidden;
  border: 1px solid var(--sl-border-strong);
  border-radius: 16px;
  background: var(--sl-bg-raised);
  color: var(--sl-text-primary);
  box-shadow:
    0 8px 24px rgb(23 24 28 / 12%),
    0 16px 42px rgb(23 24 28 / 8%);
}

.admin-inbox::backdrop {
  background: transparent;
}

.inbox-layout {
  display: flex;
  max-height: inherit;
  flex-direction: column;
}

.inbox-heading {
  display: flex;
  min-height: 55px;
  flex: none;
  align-items: center;
  gap: 6px;
  padding: 8px 14px;
  border-bottom: 1px solid var(--sl-border-default);
}

.inbox-heading-copy {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 2px 9px;
}

.inbox-heading h2 {
  font-size: 13.5px;
  font-weight: 700;
  line-height: 1;
}

.inbox-heading h2:focus {
  outline: none;
}

.inbox-unread-count {
  display: inline-flex;
  min-height: 22px;
  align-items: center;
  border-radius: 999px;
  background: var(--sl-brand-soft);
  padding: 0 10px;
  color: var(--sl-brand-strong);
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
}

.inbox-action {
  display: inline-flex;
  min-height: 30px;
  align-items: center;
  justify-content: center;
  border-radius: 999px;
  padding: 0 14px;
  color: var(--sl-brand-strong);
  font-size: 11.5px;
  font-weight: 600;
}

.inbox-action:hover {
  background: var(--sl-brand-soft);
}

.inbox-mark-read {
  min-width: 0;
  margin-inline-start: auto;
  line-height: 1.2;
}

.inbox-mark-read[aria-disabled='true'] {
  opacity: 0.6;
  cursor: default;
}

.inbox-close {
  margin-inline-start: auto;
}

.inbox-mark-read + .inbox-close {
  margin-inline-start: 0;
}

.inbox-list {
  min-height: 0;
  max-height: 360px;
  overflow-y: auto;
  overscroll-behavior: contain;
}

.inbox-list:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}

@supports selector(::-webkit-scrollbar) {
  .inbox-list,
  .inbox-layout {
    scrollbar-width: auto;
    scrollbar-color: auto;
  }

  .inbox-list::-webkit-scrollbar,
  .inbox-layout::-webkit-scrollbar {
    width: 8px;
  }

  .inbox-list::-webkit-scrollbar-thumb,
  .inbox-layout::-webkit-scrollbar-thumb {
    border-radius: 4px;
    background: var(--sl-border-strong);
  }
}

.inbox-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 11px 14px;
  border-bottom: 1px solid var(--sl-border-soft);
}

.inbox-item:last-child {
  border-bottom: 0;
}

.inbox-item-unread {
  background: var(--sl-brand-soft);
}

.inbox-item-icon {
  display: grid;
  width: 28px;
  height: 28px;
  flex: none;
  place-items: center;
  border-radius: 7px;
  background: var(--inbox-warning-bg, #fff4de);
  color: var(--inbox-warning-text, #9a6700);
}

.inbox-item-danger {
  background: var(--inbox-danger-bg, #fdeceb);
  color: var(--inbox-danger-text, #d4503f);
}

.inbox-item-info {
  background: var(--sl-brand-soft);
  color: var(--sl-brand-strong);
}

.inbox-item-content {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}

.inbox-item-title {
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.45;
}

.inbox-item-summary {
  margin-top: 2px;
  color: var(--sl-text-muted);
  font-size: 12px;
  line-height: 18px;
}

.inbox-item time {
  display: block;
  margin-top: 5px;
  color: var(--sl-text-muted);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 10px;
  line-height: 1;
}

.inbox-footer {
  padding: 9px;
  border-top: 1px solid var(--sl-border-default);
  text-align: center;
}

.inbox-status,
.inbox-empty {
  padding: 14px;
  color: var(--sl-text-muted);
  font-size: 13px;
  text-align: center;
}

.inbox-retry {
  align-self: center;
  margin-bottom: 14px;
  border: 1px solid var(--sl-border-strong);
  padding-inline: 13px;
}

.inbox-empty {
  display: grid;
  justify-items: center;
  gap: 6px;
  padding-block: 24px;
}

:global(:root[data-theme='dark'] .admin-inbox) {
  box-shadow:
    0 8px 24px rgb(0 0 0 / 44%),
    0 16px 42px rgb(0 0 0 / 28%);
  --inbox-warning-bg: rgb(239 176 76 / 14%);
  --inbox-warning-text: #efb04c;
  --inbox-danger-bg: rgb(242 128 111 / 14%);
  --inbox-danger-text: #f2806f;
}

:global(:root[data-theme='dark'] .admin-inbox-trigger .inbox-unread-dot) {
  background: #f2806f;
}

@media (max-width: 820px), (any-pointer: coarse) {
  .admin-inbox-trigger,
  .inbox-close {
    width: 44px;
    height: 44px;
  }

  .inbox-action {
    min-height: 44px;
  }

  .inbox-mark-read,
  .inbox-footer .inbox-action {
    position: relative;
    isolation: isolate;
  }

  .inbox-mark-read:hover,
  .inbox-footer .inbox-action:hover {
    background: transparent;
  }

  .inbox-mark-read:hover::before,
  .inbox-footer .inbox-action:hover::before {
    position: absolute;
    z-index: -1;
    inset: 7px 0;
    border-radius: inherit;
    background: var(--sl-brand-soft);
    content: '';
    pointer-events: none;
  }

  .inbox-heading {
    padding-block: 5px;
  }

  .inbox-footer {
    padding-block: 2px;
  }
}

@media (max-width: 820px) {
  .admin-inbox {
    inset: var(--inbox-top, 56px) 8px auto;
    width: auto;
    max-width: none;
  }

  .inbox-unread-count {
    min-height: 20px;
    padding-inline: 9px;
    font-size: 11px;
  }
}

@media (max-height: 280px) {
  .inbox-layout {
    overflow-y: auto;
    overscroll-behavior: contain;
  }

  .inbox-list {
    max-height: none;
    flex: none;
    overflow: visible;
  }
}

@media (forced-colors: active) {
  .inbox-list::-webkit-scrollbar-thumb,
  .inbox-layout::-webkit-scrollbar-thumb {
    background: ButtonText;
  }
}
</style>
