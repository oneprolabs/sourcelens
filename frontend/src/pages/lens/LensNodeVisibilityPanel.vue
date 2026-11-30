<template>
  <section class="space-y-3" data-testid="lensnode-visibility-panel">
    <div class="flex items-start justify-between gap-3">
      <div class="min-w-0">
        <h3 class="text-sm font-semibold text-ink-900">
          {{ t('lensAdmin.detail.visibilityTitle') }}
        </h3>
        <p class="mt-1 text-xs text-ink-500">
          {{ description }}
        </p>
      </div>
      <span
        v-if="!loading && !error"
        class="visibility-count text-xs tabular-nums text-ink-500"
      >
        {{ t('lensAdmin.detail.visibilityCount', { count: total }) }}
      </span>
    </div>
    <div v-if="canEdit" class="visibility-policy-editor">
      <div class="visibility-modes">
        <button
          type="button"
          :class="{ 'is-active': policyMode === 'whitelist' }"
          :aria-pressed="policyMode === 'whitelist'"
          :disabled="policyLoading || saving"
          @click="beginEdit('whitelist')"
        >
          {{ t('lensAdmin.detail.visibilityWhitelist') }}
        </button>
        <button
          type="button"
          :class="{ 'is-active': policyMode === 'blacklist' }"
          :aria-pressed="policyMode === 'blacklist'"
          :disabled="policyLoading || saving"
          @click="beginEdit('blacklist')"
        >
          {{ t('lensAdmin.detail.visibilityBlacklist') }}
        </button>
      </div>
      <div class="visibility-policy-footer">
        <p class="visibility-policy-hint">
          {{
            t(
              !policyMode
                ? 'lensAdmin.detail.visibilityPolicyChooseMode'
                : policyMode === 'whitelist'
                  ? 'lensAdmin.detail.visibilityWhitelistDescription'
                  : 'lensAdmin.detail.visibilityBlacklistDescription'
            )
          }}
        </p>
        <div v-if="editing" class="ml-auto flex gap-2">
          <BaseButton
            size="sm"
            variant="outline"
            :disabled="saving"
            @click="cancelEdit"
          >
            {{ t('common.cancel') }}
          </BaseButton>
          <BaseButton
            size="sm"
            variant="primary"
            :loading="saving"
            @click="savePolicy"
          >
            {{ t('common.save') }}
          </BaseButton>
        </div>
      </div>
      <p v-if="policyError" class="mt-2 text-sm text-danger-700" role="alert">
        {{ policyError }}
      </p>
    </div>

    <div v-if="loading" class="space-y-2" aria-busy="true">
      <div
        v-for="item in 3"
        :key="item"
        class="h-10 animate-pulse rounded-lg bg-surface-sunken"
      />
    </div>
    <div
      v-else-if="error"
      class="rounded-lg border border-danger-200 bg-danger-50 px-3 py-3 text-sm text-danger-700"
    >
      <p>{{ t('lensAdmin.detail.visibilityLoadFailed') }}</p>
      <BaseButton class="mt-2" variant="outline" size="sm" @click="load">
        {{ t('common.retry') }}
      </BaseButton>
    </div>
    <p v-else-if="kind === 'pending'" class="detail-empty">
      {{ t('lensAdmin.detail.visibilityPending') }}
    </p>
    <p v-else-if="!rows.length" class="detail-empty">
      {{ t('lensAdmin.detail.visibilityEmpty') }}
    </p>
    <template v-else>
      <ul class="detail-list">
        <li
          v-for="tenant in rows"
          :key="tenant.uuid"
          class="visibility-row"
          :class="{ 'is-editable': editing }"
          :role="editing ? 'button' : undefined"
          :tabindex="editing ? 0 : undefined"
          :aria-pressed="editing ? isTenantSelected(tenant) : undefined"
          :aria-disabled="editing && saving ? true : undefined"
          @click="editing && toggleTenant(tenant.uuid)"
          @keydown.enter.prevent="editing && toggleTenant(tenant.uuid)"
          @keydown.space.prevent="editing && toggleTenant(tenant.uuid)"
        >
          <span
            v-if="editing"
            class="visibility-check"
            :class="{ 'is-checked': isTenantSelected(tenant) }"
            aria-hidden="true"
          >
            <svg v-if="isTenantSelected(tenant)" viewBox="0 0 24 24">
              <path d="m5 12 5 5L20 7" />
            </svg>
          </span>
          <div class="visibility-tenant">
            <p class="visibility-name" :title="tenant.name">
              {{ tenant.name }}
            </p>
            <p class="visibility-status">{{ statusLabel(tenant.status) }}</p>
          </div>
          <span
            class="visibility-badge"
            :class="isTenantVisible(tenant) ? 'is-granted' : 'is-denied'"
          >
            {{
              isTenantVisible(tenant)
                ? t('lensAdmin.detail.visibilityGranted')
                : t('lensAdmin.detail.visibilityDenied')
            }}
          </span>
        </li>
      </ul>
      <div
        v-if="totalPages > 1"
        class="flex items-center justify-between gap-3 text-xs text-ink-500"
      >
        <span>{{
          t('common.pagination.page', { current: page, total: totalPages })
        }}</span>
        <div class="flex gap-1">
          <BaseButton
            variant="ghost"
            size="sm"
            :disabled="page <= 1 || policyLoading || saving"
            @click="changePage(page - 1)"
          >
            {{ t('common.pagination.previous') }}
          </BaseButton>
          <BaseButton
            variant="ghost"
            size="sm"
            :disabled="page >= totalPages || policyLoading || saving"
            @click="changePage(page + 1)"
          >
            {{ t('common.pagination.next') }}
          </BaseButton>
        </div>
      </div>
    </template>
    <div v-if="noVisibleTenants" class="visibility-warning" role="status">
      <svg aria-hidden="true" viewBox="0 0 24 24">
        <path d="M12 4 2.5 20h19zM12 10v4M12 17h.01" />
      </svg>
      <div>{{ t('lensAdmin.detail.visibilityNoneWarning') }}</div>
    </div>
    <div v-if="removedTenants.length" class="visibility-warning" role="status">
      <svg aria-hidden="true" viewBox="0 0 24 24">
        <path d="M12 4 2.5 20h19zM12 10v4M12 17h.01" />
      </svg>
      <div>
        <strong>{{
          t('lensAdmin.detail.visibilityRemovedCount', {
            count: removedTenants.length
          })
        }}</strong>
        <span>
          {{
            removedTenants
              .slice(0, 3)
              .map((tenant) => tenant.name)
              .join(', ')
          }}{{
            removedTenants.length > 3
              ? t('lensAdmin.detail.visibilityRemovedMore')
              : ''
          }}
        </span>
        <p>{{ t('lensAdmin.detail.visibilityRemovedHint') }}</p>
      </div>
    </div>
    <section
      v-if="!loading && !error && kind === 'shared'"
      class="concurrency-section"
      data-testid="lensnode-tenant-concurrency"
    >
      <h3 class="concurrency-title">
        {{ t('lensAdmin.detail.tenantConcurrencyTitle') }}
      </h3>
      <div class="concurrency-row">
        <div class="concurrency-copy">
          <strong>{{ t('lensAdmin.detail.tenantConcurrencyLabel') }}</strong>
          <small>{{ t('lensAdmin.detail.tenantConcurrencyHint') }}</small>
        </div>
        <span class="concurrency-value">
          <template v-if="hasConcurrencyLimit">
            {{
              t('lensAdmin.tenantConcurrency.atMost', {
                count: concurrencyLimit
              })
            }}
          </template>
          <template v-else-if="isUnlimitedConcurrency">
            {{ t('lensAdmin.tenantConcurrency.unlimited') }}
          </template>
          <template v-else>
            {{ t('lensAdmin.detail.notReported') }}
          </template>
        </span>
      </div>
    </section>
  </section>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import {
  getLensNodePolicy,
  getLensNodeVisibility,
  saveLensNodePolicy
} from '@/api/lens'
import BaseButton from '@/components/ui/BaseButton.vue'

const props = defineProps({
  node: { type: Object, required: true },
  refreshVersion: { type: Number, default: 0 }
})
const emit = defineEmits(['save-started'])

const { t } = useI18n()
const loading = ref(false)
const error = ref(false)
const kind = ref('shared')
const rows = ref([])
const total = ref(0)
const page = ref(1)
const canEdit = computed(
  () =>
    !loading.value &&
    !error.value &&
    kind.value === 'shared' &&
    props.node.enrollment_status === 'approved'
)
const editing = ref(false)
const policyLoading = ref(false)
const saving = ref(false)
const policyMode = ref(null)
const savedPolicyMode = ref(null)
const policyVersion = ref(0)
const policyError = ref('')
const selectedIds = ref([])
const allTenantIds = ref([])
const initiallyGrantedTenants = ref([])
let requestVersion = 0
let saveVersion = 0
let refreshPending = false

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / 20)))
const removedTenants = computed(() =>
  editing.value
    ? initiallyGrantedTenants.value.filter((tenant) => !isTenantVisible(tenant))
    : []
)
const noVisibleTenants = computed(() => {
  if (!editing.value || !allTenantIds.value.length) return false
  const selected = new Set(selectedIds.value)
  return !allTenantIds.value.some((uuid) =>
    policyMode.value === 'blacklist' ? !selected.has(uuid) : selected.has(uuid)
  )
})
const concurrencyLimit = computed(() => props.node.tenant_concurrency_limit)
const hasConcurrencyLimit = computed(
  () => Number.isInteger(concurrencyLimit.value) && concurrencyLimit.value >= 1
)
const isUnlimitedConcurrency = computed(() => concurrencyLimit.value === null)
const description = computed(() =>
  kind.value === 'private'
    ? t('lensAdmin.detail.visibilityPrivateDescription')
    : t('lensAdmin.detail.visibilityDescription')
)

function statusLabel(status) {
  return ['active', 'pending', 'suspended'].includes(status)
    ? t(`lensAdmin.detail.tenantStatuses.${status}`)
    : t('common.status.unknown')
}

async function load() {
  const version = ++requestVersion
  loading.value = true
  error.value = false
  try {
    const payload = await getLensNodeVisibility(props.node.uuid, page.value)
    if (version !== requestVersion) return
    kind.value = payload?.kind || 'shared'
    rows.value = payload?.results || []
    total.value = Number(payload?.count || 0)
    if (!editing.value) {
      policyMode.value = ['whitelist', 'blacklist'].includes(
        payload?.policy_mode
      )
        ? payload.policy_mode
        : null
      savedPolicyMode.value = policyMode.value
    }
  } catch (err) {
    if (version === requestVersion) {
      if (page.value > 1 && err?.response?.status === 404) {
        page.value = 1
        return await load()
      }
      error.value = true
      rows.value = []
      total.value = 0
    }
  } finally {
    if (version === requestVersion) loading.value = false
  }
}

async function beginEdit(mode) {
  if (!canEdit.value) return
  if (editing.value) {
    policyMode.value = mode
    return
  }
  const version = ++requestVersion
  const nodeUuid = props.node.uuid
  policyError.value = ''
  policyLoading.value = true
  try {
    const policy = await getLensNodePolicy(nodeUuid)
    const all = []
    const granted = []
    const grantedTenants = []
    const totalPages = Math.max(1, Math.ceil(Number(total.value || 0) / 100))
    for (let next = 1; next <= totalPages; next += 1) {
      const payload = await getLensNodeVisibility(nodeUuid, next, 100)
      for (const tenant of payload?.results || []) {
        all.push(tenant.uuid)
        if (tenant.granted) {
          granted.push(tenant.uuid)
          grantedTenants.push(tenant)
        }
      }
    }
    if (version !== requestVersion || props.node.uuid !== nodeUuid) return
    policyMode.value = mode
    policyVersion.value = Number(policy?.version || 0)
    allTenantIds.value = all
    initiallyGrantedTenants.value = grantedTenants
    selectedIds.value =
      mode === 'blacklist'
        ? all.filter((uuid) => !granted.includes(uuid))
        : granted
    editing.value = true
  } catch {
    if (version === requestVersion)
      policyError.value = t('lensAdmin.detail.visibilityPolicyLoadFailed')
  } finally {
    if (version === requestVersion) {
      policyLoading.value = false
      if (refreshPending && !editing.value) {
        refreshPending = false
        load()
      }
    }
  }
}

function cancelEdit() {
  editing.value = false
  policyMode.value = savedPolicyMode.value
  allTenantIds.value = []
  initiallyGrantedTenants.value = []
  policyError.value = ''
  if (refreshPending) {
    refreshPending = false
    load()
  }
}

function isTenantVisible(tenant) {
  if (!editing.value) return tenant.granted
  return policyMode.value === 'blacklist'
    ? !selectedIds.value.includes(tenant.uuid)
    : selectedIds.value.includes(tenant.uuid)
}

function isTenantSelected(tenant) {
  return selectedIds.value.includes(tenant.uuid)
}

function toggleTenant(uuid) {
  if (!editing.value || saving.value) return
  selectedIds.value = selectedIds.value.includes(uuid)
    ? selectedIds.value.filter((item) => item !== uuid)
    : [...selectedIds.value, uuid]
}

async function savePolicy() {
  if (!editing.value || saving.value || policyLoading.value) return
  const nodeUuid = props.node.uuid
  const version = requestVersion
  const save = ++saveVersion
  policyError.value = ''
  saving.value = true
  try {
    const tenantIds = selectedIds.value
    const pendingSave = saveLensNodePolicy(nodeUuid, {
      mode: policyMode.value,
      tenant_ids: tenantIds,
      tenant_snapshot: allTenantIds.value,
      version: policyVersion.value
    })
    emit('save-started', pendingSave)
    const saved = await pendingSave
    if (version !== requestVersion || props.node.uuid !== nodeUuid) return
    policyVersion.value = Number(saved?.version || policyVersion.value)
    editing.value = false
    allTenantIds.value = []
    refreshPending = false
    await load()
  } catch (error) {
    if (version === requestVersion) {
      policyError.value = t(
        error?.response?.status === 409
          ? 'lensAdmin.detail.visibilityPolicyConflict'
          : 'lensAdmin.detail.visibilityPolicySaveFailed'
      )
    }
  } finally {
    if (save === saveVersion) saving.value = false
  }
}

function changePage(nextPage) {
  if (
    nextPage < 1 ||
    nextPage > totalPages.value ||
    nextPage === page.value ||
    policyLoading.value ||
    saving.value
  )
    return
  page.value = nextPage
  load()
}

watch(
  () => props.node.uuid,
  () => {
    saveVersion += 1
    refreshPending = false
    page.value = 1
    editing.value = false
    policyLoading.value = false
    saving.value = false
    policyError.value = ''
    load()
  }
)
watch(
  () => props.refreshVersion,
  () => {
    if (editing.value || policyLoading.value) {
      refreshPending = true
    } else if (!saving.value) {
      load()
    }
  }
)
onMounted(load)
onUnmounted(() => {
  requestVersion += 1
  saveVersion += 1
})
</script>

<style scoped>
.detail-list {
  overflow: hidden;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
}
.visibility-count {
  max-width: 40%;
  flex: none;
  text-align: right;
}
.visibility-warning {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  border: 1px solid rgb(194 122 10 / 22%);
  border-radius: 8px;
  background: #fff4de;
  padding: 10px 14px;
  color: #c27a0a;
  font-size: 12.5px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.visibility-warning svg {
  width: 16px;
  height: 16px;
  flex: 0 0 16px;
  fill: none;
  stroke: currentColor;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-width: 1.8;
}
.visibility-warning > div {
  min-width: 0;
}
.visibility-warning strong {
  margin-right: 4px;
}
:global(:root[data-theme='dark'] .visibility-warning) {
  border-color: rgb(239 176 76 / 22%);
  background: rgb(239 176 76 / 14%);
  color: #efb04c;
}
.visibility-modes {
  display: flex;
  gap: 2px;
  width: 100%;
  padding: 3px;
  border-radius: 8px;
  background: rgb(var(--sl-bg-selected-rgb));
}
.visibility-policy-footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  margin-top: 10px;
}
.visibility-policy-hint {
  color: var(--sl-text-muted);
  font-size: 11.5px;
  line-height: 1.5;
}
.concurrency-section {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.concurrency-title {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--sl-text-subtle);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.09em;
  line-height: 1;
  text-transform: uppercase;
}
.concurrency-title::after {
  height: 1px;
  flex: 1;
  background: var(--sl-border-default);
  content: '';
}
.concurrency-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 13px 0;
}
.concurrency-copy {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 2px;
}
.concurrency-copy strong {
  color: var(--sl-text-primary);
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
}
.concurrency-copy small {
  color: var(--sl-text-muted);
  font-size: 11.5px;
  line-height: 1.4;
}
.concurrency-value {
  flex-shrink: 0;
  color: var(--sl-text-secondary);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 12px;
  font-weight: 600;
}
.visibility-modes button {
  min-width: 0;
  min-height: 30px;
  padding: 3px 14px;
  border: 0;
  border-radius: 6px;
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.2;
  overflow-wrap: anywhere;
  white-space: normal;
}
.visibility-modes button.is-active {
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
  box-shadow: 0 1px 2px rgb(23 24 28 / 12%);
}
.visibility-modes button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}
.visibility-modes button:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}
@media (max-width: 820px), (pointer: coarse) {
  .visibility-modes button {
    min-height: 44px;
  }
}
.visibility-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 14px;
}
.visibility-row + .visibility-row {
  border-top: 1px solid var(--sl-border-soft);
}
.visibility-row.is-editable {
  cursor: pointer;
}
.visibility-row.is-editable:hover {
  background: var(--sl-bg-hover);
}
.visibility-row.is-editable[aria-pressed='true'] {
  background: var(--sl-brand-soft);
}
.visibility-row:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}
.visibility-check {
  display: inline-flex;
  width: 18px;
  height: 18px;
  flex: 0 0 18px;
  align-items: center;
  justify-content: center;
  border: 1.5px solid var(--sl-border-strong);
  border-radius: 4px;
  background: var(--sl-bg-surface);
}
.visibility-check.is-checked {
  border-color: var(--sl-accent);
  background: var(--sl-accent);
  color: var(--sl-on-accent, white);
}
.visibility-check svg {
  width: 11px;
  height: 11px;
  fill: none;
  stroke: currentColor;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-width: 1.8;
}
.visibility-tenant {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  gap: 2px;
}
.visibility-name {
  color: var(--sl-text-primary);
  font-size: 13.5px;
  font-weight: 600;
  line-height: 1.3;
  overflow-wrap: anywhere;
}
.visibility-status {
  color: var(--sl-text-muted);
  font-size: 12px;
  line-height: 1.4;
}
.visibility-badge {
  display: inline-flex;
  height: 20px;
  flex-shrink: 0;
  align-items: center;
  padding: 0 9px;
  border-radius: 6px;
  font-size: 11px;
  font-weight: 500;
  line-height: 1;
}
.visibility-badge.is-granted {
  background: #e6f7ef;
  color: #1fa56f;
}
.visibility-badge.is-denied {
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-muted);
}
:global(:root[data-theme='dark'] .visibility-badge.is-granted) {
  background: rgb(73 211 154 / 14%);
  color: #49d39a;
}
@media (min-width: 821px) {
  .visibility-check {
    border-radius: 5px;
  }
  .visibility-badge {
    height: 22px;
    padding: 0 10px;
    font-size: 12px;
  }
}
.detail-empty {
  @apply rounded-lg border border-line bg-surface-sunken px-3 py-4 text-sm text-ink-500;
}
</style>
