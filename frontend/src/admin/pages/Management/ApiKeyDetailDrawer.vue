<template>
  <BaseDrawer
    :show="true"
    :title="detail?.name || selected.name"
    :subtitle="
      (detail || selected).key_display ||
      `${(detail || selected).key_prefix}••••`
    "
    :width="platform ? '5xl' : 'lg'"
    :panel-class="
      platform
        ? 'platform-summary-drawer platform-api-key-drawer'
        : 'tenant-api-key-drawer'
    "
    @close="emit('close')"
  >
    <template #tabs>
      <div
        class="tenant-api-key-detail-tabs"
        :class="{ 'platform-key-detail-tabs': platform }"
        role="tablist"
        :aria-label="t(`${prefix}.details`)"
      >
        <button
          v-for="value in ['basic', 'calls']"
          :key="value"
          type="button"
          role="tab"
          :aria-selected="tab === value"
          :id="`key-tab-${value}`"
          :aria-controls="`key-panel-${value}`"
          :tabindex="tab === value ? 0 : -1"
          @click="tab = value"
          @keydown.right.prevent="
            selectTab(value === 'basic' ? 'calls' : 'basic')
          "
          @keydown.left.prevent="
            selectTab(value === 'basic' ? 'calls' : 'basic')
          "
        >
          {{ t(`${prefix}.${value}`) }}
          <small
            v-if="value === 'calls' && Array.isArray(detail?.recent_calls)"
          >
            {{ detail.recent_calls.length }}
          </small>
        </button>
      </div>
    </template>
    <BaseLoading v-if="loading" />
    <div v-else-if="error" class="space-y-3" role="alert">
      <p class="text-sm text-danger-700">{{ error }}</p>
      <BaseButton variant="outline" @click="load">{{
        t(`${prefix}.reload`)
      }}</BaseButton>
    </div>
    <div
      v-else-if="detail"
      :id="`key-panel-${tab}`"
      role="tabpanel"
      :aria-labelledby="`key-tab-${tab}`"
      class="space-y-5"
      :class="{
        'platform-key-detail-panel': platform,
        'platform-key-basic-panel': platform && tab === 'basic'
      }"
      tabindex="0"
    >
      <template v-if="tab === 'basic'">
        <ApiKeyRiskSummary
          :summary="{
            expiring_soon: detail.expiring_soon ? 1 : 0,
            unused: detail.unused ? 1 : 0
          }"
        />
        <div v-if="detail.description">
          <h3 class="mb-2 text-sm font-medium text-ink-800">
            {{ t('management.apiKeyPurpose') }}
          </h3>
          <p class="whitespace-pre-wrap break-words text-sm text-ink-600">
            {{ detail.description }}
          </p>
        </div>
        <dl class="tenant-api-key-metadata">
          <div v-for="item in metadata" :key="item.label">
            <dt>{{ item.label }}</dt>
            <dd :title="item.title">
              <span
                v-if="item.status"
                class="tenant-api-key-status-dot"
                :class="{
                  'admin-status-active': item.status === 'active',
                  'admin-status-disabled': ![
                    'active',
                    'expired',
                    'revoked'
                  ].includes(item.status),
                  'admin-status-invited': item.status === 'expired',
                  'admin-status-locked': item.status === 'revoked'
                }"
                aria-hidden="true"
              />{{ item.value }}
            </dd>
          </div>
        </dl>
        <div>
          <h3 class="tenant-api-key-scope-title">
            {{ t('management.apiKeyScope') }}
          </h3>
          <p v-if="detail.scope === 'all'" class="text-sm text-ink-600">
            {{ t('management.apiKeyAllAssistantsHint') }}
          </p>
          <ul v-else class="flex flex-wrap gap-2">
            <li
              v-for="assistant in detail.assistants"
              :key="assistant.uuid"
              class="tenant-api-key-assistant-chip"
            >
              {{ assistant.name }}
            </li>
          </ul>
        </div>
      </template>
      <template v-else>
        <p
          v-if="!detail.recent_calls?.length"
          class="py-6 text-sm text-ink-500"
        >
          {{ t(`${prefix}.noCalls`) }}
        </p>
        <ul v-else class="tenant-api-key-calls">
          <li
            v-for="call in detail.recent_calls"
            :key="call.id"
            class="tenant-api-key-call"
          >
            <div class="tenant-api-key-call-main">
              <strong>{{
                call.assistant_name || t(`${prefix}.unavailableAssistant`)
              }}</strong>
              <p>
                <span :class="{ 'platform-key-repeated-route': commonRoute }"
                  >{{ call.method }} {{ call.route }} · </span
                >{{ call.status_code }} ·
                <span :title="dateTimeLabel(call.created_at)">{{
                  relativeDateLabel(call.created_at)
                }}</span>
                · {{ t(`${prefix}.version`, { version: call.key_version }) }}
              </p>
            </div>
            <span class="tenant-api-key-call-status">
              <span
                class="tenant-api-key-call-dot"
                :class="
                  call.status_code >= 400 || call.run_status === 'failed'
                    ? 'admin-status-locked'
                    : call.run_status === 'done'
                      ? 'admin-status-active'
                      : 'admin-status-disabled'
                "
                aria-hidden="true"
              />
              {{ callStatus(call) }}
            </span>
            <span class="tenant-api-key-call-duration">
              {{ t(`${prefix}.latency`, { ms: call.duration_ms }) }}
              <span
                v-if="
                  call.execution_duration_ms !== null &&
                  call.execution_duration_ms !== undefined
                "
              >
                {{
                  t(`${prefix}.executionDuration`, {
                    seconds: (call.execution_duration_ms / 1000).toFixed(1)
                  })
                }}
              </span>
            </span>
          </li>
        </ul>
        <p class="text-xs leading-5 text-ink-500">
          <code v-if="commonRoute" class="platform-key-common-route">{{
            commonRoute
          }}</code>
          {{ t(`${prefix}.callsHint`) }}
          <RouterLink
            v-if="historyRoute"
            :to="historyRoute"
            class="font-medium text-brand-700 hover:underline"
          >
            {{ t(`${prefix}.fullHistory`) }}
          </RouterLink>
        </p>
      </template>
    </div>
    <template #footer>
      <slot name="footer" :detail="detail">
        <div class="tenant-api-key-detail-actions">
          <BaseButton
            v-if="detail && !error && detail.status !== 'revoked'"
            variant="outline"
            :disabled="busy || loading"
            @click="emit('action', 'rotate', detail)"
            >{{ t('management.apiKeyRotate') }}</BaseButton
          >
          <BaseButton
            v-if="
              detail &&
              !error &&
              !['revoked', 'expired'].includes(detail.status)
            "
            variant="outline"
            :disabled="busy || loading"
            @click="emit('action', 'toggle', detail)"
            >{{
              t(
                `management.${detail.raw_status === 'disabled' ? 'enable' : 'disable'}`
              )
            }}</BaseButton
          >
          <BaseButton
            v-if="detail && !error && detail.status !== 'revoked'"
            class="tenant-api-key-detail-revoke"
            variant="danger"
            :disabled="busy || loading"
            @click="emit('action', 'revoke', detail)"
            >{{ t('management.apiKeyRevoke') }}</BaseButton
          >
          <BaseButton
            v-if="!detail || error || detail.status === 'revoked'"
            variant="outline"
            @click="emit('close')"
            >{{ t('common.close') }}</BaseButton
          >
        </div>
      </slot>
    </template>
  </BaseDrawer>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { getPlatformApiKey } from '@/api/platform'
import { getTenantApiKey } from '@/api/tenant'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import {
  apiKeyExpiryLabel,
  apiKeyLastUsedLabel,
  dateTimeLabel
} from '@/admin/utils/apiKeyTime.js'
import {
  apiKeyStatusLabel,
  publicApiKeyStatus
} from '@/admin/utils/apiKeyStatus'
import ApiKeyRiskSummary from './ApiKeyRiskSummary.vue'

const props = defineProps({
  selected: { type: Object, required: true },
  busy: { type: Boolean, default: false },
  platform: { type: Boolean, default: false },
  revision: { type: Number, default: 0 }
})
const emit = defineEmits(['close', 'action'])
const { t } = useI18n()
const prefix = 'management.apiKeyInsights'
const detail = ref(null)
const tab = ref('basic')
const loading = ref(false)
const error = ref('')
let version = 0
const historyRoute = computed(() =>
  props.platform
    ? null
    : {
        name: 'LensRunObservation',
        query: { api_key: props.selected.uuid }
      }
)
const commonRoute = computed(() => {
  const calls = detail.value?.recent_calls
  if (!props.platform || !calls?.[0]?.route) return ''
  const { method, route } = calls[0]
  return calls.every((call) => call.method === method && call.route === route)
    ? `${method} ${route}`
    : ''
})

async function selectTab(value) {
  tab.value = value
  await nextTick()
  document.getElementById(`key-tab-${value}`)?.focus()
}

function relativeDateLabel(value) {
  return value ? apiKeyLastUsedLabel(value, t) : '—'
}

function callStatus(call) {
  if (call.status_code >= 400) return t(`${prefix}.rejected`)
  if (!call.run_status) return t(`${prefix}.accepted`)
  return [
    'queued',
    'running',
    'streaming',
    'awaiting_user_input',
    'done',
    'failed',
    'cancelled'
  ].includes(call.run_status)
    ? t(`${prefix}.run_${call.run_status}`)
    : t('common.status.unknown')
}

const metadata = computed(() => {
  if (!detail.value) return []
  const key = detail.value
  return [
    {
      label: t('management.memberStatus'),
      status: publicApiKeyStatus(key.status),
      value: apiKeyStatusLabel(key.status, t)
    },
    {
      label: t('management.apiKeyIdentifier'),
      value: key.key_display || (key.key_prefix ? `${key.key_prefix}••••` : '—')
    },
    ...(props.platform
      ? [{ label: t('management.memberTenant'), value: key.tenant.name }]
      : []),
    { label: t('management.apiKeyCreator'), value: key.created_by || '—' },
    {
      label: t(`${prefix}.createdAt`),
      value: relativeDateLabel(key.created_at),
      title: dateTimeLabel(key.created_at)
    },
    {
      label: t('management.apiKeyExpiry'),
      value: apiKeyExpiryLabel(key, t),
      title: dateTimeLabel(key.expires_at)
    },
    {
      label: t('management.apiKeyScope'),
      value:
        key.scope === 'all'
          ? t('management.apiKeyAllAssistants')
          : t('management.apiKeySelectedAssistants', {
              count:
                key.assistant_count ??
                key.assistant_uuids?.length ??
                key.assistants?.length ??
                0
            })
    },
    {
      label: t('management.apiKeyLastUsed'),
      value: key.last_used_at
        ? relativeDateLabel(key.last_used_at)
        : t(`${prefix}.neverUsed`),
      title: dateTimeLabel(key.last_used_at)
    },
    { label: t(`${prefix}.calls7d`), value: key.calls_7d ?? '—' }
  ]
})

async function load() {
  const request = ++version
  const uuid = props.selected.uuid
  loading.value = true
  error.value = ''
  detail.value = null
  try {
    const data = await (props.platform ? getPlatformApiKey : getTenantApiKey)(
      uuid
    )
    if (request === version) detail.value = data
  } catch {
    if (request === version) error.value = t('management.apiKeyLoadFailed')
  } finally {
    if (request === version) loading.value = false
  }
}

watch(
  () => [props.selected.uuid, props.revision],
  () => {
    load()
  },
  { immediate: true }
)
onBeforeUnmount(() => {
  version++
})
</script>

<style scoped>
.tenant-api-key-detail-tabs {
  display: flex;
  gap: 18px;
  padding: 0 18px;
  overflow-x: auto;
  border-bottom: 1px solid var(--sl-border-default);
}

.tenant-api-key-detail-tabs button {
  display: flex;
  height: 38px;
  flex: none;
  align-items: center;
  gap: 6px;
  margin-bottom: -1px;
  border-bottom: 2px solid transparent;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}

.tenant-api-key-detail-tabs button[aria-selected='true'] {
  border-bottom-color: var(--sl-accent);
  color: var(--sl-brand-strong);
  font-weight: 600;
}

.tenant-api-key-detail-tabs small {
  padding: 2px 5px;
  border-radius: 8px;
  background: var(--sl-bg-hover);
  color: var(--sl-text-muted);
  font-size: 10px;
  font-weight: 500;
}

.platform-key-detail-tabs button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}

.platform-key-detail-tabs small {
  color: var(--sl-text-subtle);
  font-family: var(--sl-font-mono, monospace);
  line-height: 1;
}

.platform-key-basic-panel {
  padding-top: 14px;
}

.platform-key-detail-panel .tenant-api-key-metadata dt {
  font-weight: 500;
}

.platform-key-detail-panel .tenant-api-key-metadata + div {
  margin-top: 30px;
}

.platform-key-detail-panel .tenant-api-key-scope-title {
  font-family: var(--sl-font-mono, monospace);
  letter-spacing: 0.09em;
  text-transform: uppercase;
}

.tenant-api-key-calls {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.tenant-api-key-call {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px solid var(--sl-border-soft);
  font-size: 12.5px;
  line-height: 1.4;
}

.tenant-api-key-call-main {
  flex: 1;
  min-width: 0;
}

.tenant-api-key-call-main strong {
  display: block;
  color: var(--sl-text-primary);
  font-size: 13px;
  font-weight: 600;
}

.tenant-api-key-call-main p {
  color: var(--sl-text-subtle);
  font-family: monospace;
  font-size: 10.5px;
  overflow-wrap: anywhere;
}

.tenant-api-key-call-status {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--sl-text-secondary);
  white-space: nowrap;
}

.tenant-api-key-call-dot {
  width: 7px;
  height: 7px;
  flex: none;
  border-radius: 50%;
}

.tenant-api-key-call-duration {
  color: var(--sl-text-muted);
  font-size: 11.5px;
  text-align: right;
}

.tenant-api-key-call-duration span {
  display: block;
}

.platform-key-detail-panel .tenant-api-key-call:last-child {
  border-bottom: 0;
}

.platform-key-detail-panel .tenant-api-key-call-main strong {
  font-size: 14px;
  line-height: 1.3;
  overflow-wrap: anywhere;
}

.platform-key-detail-panel .tenant-api-key-call-main p {
  font-family: var(--sl-font-mono, monospace);
  font-size: 12px;
  line-height: 17.5px;
}

.platform-key-detail-panel .tenant-api-key-calls + p {
  margin-top: 16px;
}

.platform-key-common-route {
  display: none;
}

.tenant-api-key-metadata {
  display: grid;
  grid-template-columns: 110px minmax(0, 1fr);
  gap: 9px 12px;
  align-items: baseline;
}

.tenant-api-key-metadata > div {
  display: contents;
}

.tenant-api-key-metadata dt {
  color: var(--sl-text-muted);
  font-size: 12px;
  line-height: 1.5;
}

.tenant-api-key-metadata dd {
  min-width: 0;
  margin: 0;
  color: var(--sl-text-primary);
  font-size: 12.5px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.tenant-api-key-status-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  margin-right: 6px;
  border-radius: 50%;
}

.tenant-api-key-scope-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  color: var(--sl-text-subtle);
  font-size: 10px;
  font-weight: 600;
  line-height: 1;
}

.tenant-api-key-scope-title::after {
  content: '';
  flex: 1;
  height: 1px;
  background: var(--sl-border-default);
}

.tenant-api-key-assistant-chip {
  padding: 4px 8px;
  border-radius: 4px;
  background: var(--sl-bg-hover);
  color: var(--sl-text-secondary);
  font-size: 12px;
}

.tenant-api-key-detail-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.tenant-api-key-detail-revoke {
  margin-left: auto;
}

@media (max-width: 820px) {
  .tenant-api-key-call {
    flex-wrap: wrap;
  }

  .tenant-api-key-call-main {
    flex-basis: 100%;
  }

  .tenant-api-key-call-duration {
    margin-left: auto;
  }

  .platform-key-detail-panel .tenant-api-key-call {
    flex-wrap: nowrap;
  }

  .platform-key-detail-panel .tenant-api-key-call-main {
    flex-basis: 0;
  }

  .platform-key-detail-panel .tenant-api-key-call-main strong {
    font-size: 13px;
  }

  .platform-key-detail-panel .tenant-api-key-call-status {
    max-width: 30%;
    white-space: normal;
  }

  .platform-key-repeated-route {
    display: none;
  }

  .platform-key-common-route {
    display: block;
    margin-bottom: 6px;
    overflow-wrap: anywhere;
  }

  .tenant-api-key-metadata {
    grid-template-columns: 88px minmax(0, 1fr);
  }

  .tenant-api-key-detail-actions > button {
    flex: 1;
  }

  .tenant-api-key-detail-revoke {
    margin-left: 0;
  }
}
</style>
