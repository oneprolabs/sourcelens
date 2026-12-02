<template>
  <BaseDrawer
    :show="!!tenant"
    :title="tenant?.name || ''"
    :subtitle="
      tenant ? tenantStatusLabel(tenant.status, t) + ' · ' + tenant.slug : ''
    "
    width="2xl"
    panel-class="platform-summary-drawer tenant-summary-drawer"
    @close="emit('close')"
  >
    <BaseLoading v-if="summaryLoading" />
    <div v-else-if="summaryError" class="tenant-summary-error" role="alert">
      {{ t('management.platformTenantsLoadFailed') }}
      <button type="button" class="tenant-retry" @click="emit('retry')">
        {{ t('common.tryAgain') }}
      </button>
    </div>
    <div v-else-if="tenant" class="tenant-summary">
      <p class="tenant-delegation-hint">
        <LockKeyhole :size="16" aria-hidden="true" />
        {{ t('management.delegationHint') }}
      </p>
      <h3>{{ t('management.tenantSummary') }}</h3>
      <dl>
        <div>
          <dt>{{ t('management.groupMembers') }}</dt>
          <dd>{{ formatNumber(tenant.member_count) }}</dd>
        </div>
        <div>
          <dt>{{ t('management.platformAssistants') }}</dt>
          <dd>{{ formatNumber(tenant.assistant_count) }}</dd>
        </div>
        <div>
          <dt>{{ t('management.platformDatasources') }}</dt>
          <dd>{{ formatNumber(tenant.datasource_count) }}</dd>
        </div>
        <div>
          <dt>{{ t('management.platformRuns7d') }}</dt>
          <dd>{{ formatNumber(tenant.run_count_7d) }}</dd>
        </div>
        <div>
          <dt>{{ t('management.tenantVisibleNodes') }}</dt>
          <dd>
            {{
              nodesLoading || nodesError
                ? '—'
                : formatNumber(sharedNodes.length)
            }}
          </dd>
        </div>
        <div>
          <dt>{{ t('management.platformLastActive') }}</dt>
          <dd>
            {{
              tenant.last_active_at
                ? formatRelativeTime(tenant.last_active_at, locale)
                : '—'
            }}
          </dd>
        </div>
      </dl>
      <section class="tenant-shared-nodes">
        <h3>{{ t('management.tenantSharedNodes') }}</h3>
        <BaseLoading v-if="nodesLoading" />
        <p
          v-else-if="nodesError"
          class="tenant-shared-nodes-message"
          role="alert"
        >
          {{ t('management.tenantSharedNodesLoadFailed') }}
          <button type="button" class="tenant-retry" @click="fetchSharedNodes">
            {{ t('common.tryAgain') }}
          </button>
        </p>
        <p v-else-if="!sharedNodes.length" class="tenant-shared-nodes-message">
          {{ t('tenantSetup.nodeSelection.empty') }}
        </p>
        <ul v-else class="tenant-shared-nodes-list">
          <li v-for="node in sharedNodes" :key="node.uuid">
            <span class="tenant-node-icon">
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
              >
                <path d="M12 3 5 6v6c0 4.5 3 7.5 7 9 4-1.5 7-4.5 7-9V6z" />
              </svg>
            </span>
            <strong>{{ node.name }}</strong>
            <span
              class="tenant-node-status"
              :class="
                node.token_revoked
                  ? 'is-offline'
                  : `is-${publicNodeStatus(node.status)}`
              "
            >
              {{ nodeStatusLabel(node) }}
            </span>
          </li>
        </ul>
      </section>
      <section class="tenant-details">
        <h3>{{ t('management.tenantDetails') }}</h3>
        <dl>
          <div>
            <dt>{{ t('management.tenantAdministrators') }}</dt>
            <dd>{{ tenantAdminEmails(tenant) || '—' }}</dd>
          </div>
          <div>
            <dt>{{ t('management.tenantCreatedAt') }}</dt>
            <dd>{{ formatDate(tenant.created_at) }}</dd>
          </div>
        </dl>
      </section>
    </div>
    <template #footer>
      <div class="platform-summary-actions">
        <BaseButton
          size="sm"
          :loading="startingTenantId === tenant?.uuid"
          :disabled="
            !!startingTenantId ||
            !['active', 'pending'].includes(tenant?.status)
          "
          @click="emit('enter', tenant.uuid)"
          ><Shield :size="14" aria-hidden="true" />{{
            t('management.enterTenant')
          }}</BaseButton
        >
        <BaseButton variant="outline" size="sm" @click="emit('close')">{{
          t('common.close')
        }}</BaseButton>
      </div>
    </template>
  </BaseDrawer>
</template>

<script setup>
import { LockKeyhole, Shield } from '@lucide/vue'
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { tenantStatusLabel } from '@/admin/utils/tenantStatus'

import { listLensNodes } from '@/api/lens'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import { formatRelativeTime } from '@/utils/timezone'

const props = defineProps({
  tenant: { type: Object, default: null },
  startingTenantId: { type: String, default: null },
  summaryLoading: { type: Boolean, default: false },
  summaryError: { type: Boolean, default: false }
})
const emit = defineEmits(['close', 'enter', 'retry'])
const { t, locale } = useI18n()
const sharedNodes = ref([])
const nodesLoading = ref(false)
const nodesError = ref(false)
let nodeRequest = 0

async function fetchSharedNodes() {
  const request = ++nodeRequest
  nodesLoading.value = true
  nodesError.value = false
  try {
    const data = await listLensNodes({ tenant_uuid: props.tenant?.uuid })
    if (!Array.isArray(data)) throw new Error('Invalid node list')
    if (request === nodeRequest) sharedNodes.value = data
  } catch {
    if (request === nodeRequest) nodesError.value = true
  } finally {
    if (request === nodeRequest) nodesLoading.value = false
  }
}

watch(
  () => props.tenant?.uuid,
  (uuid) => {
    if (uuid) fetchSharedNodes()
    else nodeRequest++
  }
)

function tenantAdminEmails(tenant) {
  return (tenant.admin_emails || []).join(', ')
}

function publicNodeStatus(status) {
  return ['online', 'offline', 'unresponsive', 'draining'].includes(status)
    ? status
    : 'unknown'
}

function nodeStatusLabel(node) {
  if (node.token_revoked) return t('tenantSetup.nodeRevoked')
  const status = publicNodeStatus(node.status)
  return status !== 'unknown'
    ? t(`lensAdmin.pages.lensnodes.status.${status}`)
    : t('common.status.unknown')
}

function formatDate(value) {
  return value ? new Date(value).toLocaleDateString(locale.value) : '—'
}

function formatNumber(value) {
  return value == null ? '—' : new Intl.NumberFormat(locale.value).format(value)
}
</script>

<style scoped>
.tenant-retry {
  margin-left: 8px;
  color: var(--sl-brand-strong);
}
.tenant-summary-error {
  color: var(--sl-text-muted);
  font-size: 13px;
}
.tenant-delegation-hint {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin: 0 0 16px;
  padding: 10px 14px;
  border: 1px solid rgb(59 120 216 / 22%);
  border-radius: 8px;
  background: #e8f0fd;
  color: #3b78d8;
  font-size: 12.5px;
  line-height: 1.55;
}
.tenant-delegation-hint svg {
  flex: none;
  margin-top: 2px;
}
:global([data-theme='dark'] .tenant-delegation-hint) {
  border-color: rgb(127 176 245 / 22%);
  background: rgb(127 176 245 / 14%);
  color: #7fb0f5;
}
.tenant-summary h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--sl-text-subtle);
  font-family: var(--sl-font-mono, monospace);
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.09em;
  line-height: 1;
  text-transform: uppercase;
}
.tenant-summary h3::after {
  flex: 1;
  height: 1px;
  background: var(--sl-border-default);
  content: '';
}
.tenant-summary dl {
  margin: 24px 0 0;
}
.tenant-summary dl > div {
  display: grid;
  align-items: baseline;
  grid-template-columns: 110px minmax(0, 1fr);
  gap: 12px;
}
.tenant-summary dl > div + div {
  margin-top: 9px;
}
.tenant-summary dt {
  overflow-wrap: anywhere;
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.5;
}
.tenant-summary dd {
  margin: 0;
  overflow-wrap: anywhere;
  font-size: 12.5px;
  line-height: 1.5;
}
.tenant-shared-nodes {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 30px;
}
.tenant-details {
  margin-top: 16px;
}
.tenant-details dl {
  margin-top: 10px;
}
.tenant-shared-nodes-message {
  color: var(--sl-text-muted);
  font-size: 12px;
  line-height: 1.4;
}
.tenant-shared-nodes-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.tenant-shared-nodes-list li {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px solid var(--sl-border-soft);
  font-size: 12.5px;
  line-height: 1.4;
}
.tenant-shared-nodes-list li:last-child {
  border-bottom: 0;
}
.tenant-node-icon {
  display: grid;
  width: 34px;
  height: 34px;
  flex: none;
  place-items: center;
  border-radius: 10px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-muted);
}
.tenant-node-icon svg {
  width: 17px;
  height: 17px;
}
.tenant-shared-nodes-list strong {
  min-width: 0;
  flex: 1;
  overflow-wrap: anywhere;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.3;
}
.tenant-node-status {
  margin-left: auto;
  display: inline-flex;
  min-height: 22px;
  align-items: center;
  padding: 0 10px;
  border-radius: 6px;
  background: var(--sl-bg-hover);
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}
.tenant-node-status.is-online {
  background: #e6f7ef;
  color: #1fa56f;
}
.tenant-node-status.is-offline,
.tenant-node-status.is-unresponsive {
  background: rgba(212, 80, 63, 0.12);
  color: #b83c2d;
}
.tenant-node-status.is-draining {
  background: rgba(194, 122, 10, 0.12);
  color: #996008;
}
:global(:root[data-theme='dark'] .tenant-node-status.is-online) {
  background: rgb(73 211 154 / 14%);
  color: #49d39a;
}
:global(:root[data-theme='dark'] .tenant-node-status.is-offline),
:global(:root[data-theme='dark'] .tenant-node-status.is-unresponsive) {
  color: #f5a295;
}
:global(:root[data-theme='dark'] .tenant-node-status.is-draining) {
  color: #f4c776;
}

@media (max-width: 820px) {
  .tenant-summary dl > div {
    grid-template-columns: 88px minmax(0, 1fr);
  }
  .tenant-node-icon {
    width: 30px;
    height: 30px;
  }
  .tenant-node-icon svg {
    width: 15px;
    height: 15px;
  }
  .tenant-shared-nodes-list strong {
    font-size: 13px;
  }
  .tenant-node-status {
    min-height: 20px;
    padding-inline: 9px;
    font-size: 11px;
  }
}
</style>
