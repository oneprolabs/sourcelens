<template>
  <BaseDrawer
    :show="!!action"
    :title="title"
    panel-class="member-bulk-drawer"
    @close="close"
  >
    <template #title>
      <span class="member-bulk-title">
        <component
          :is="actionIcons[action]"
          v-if="action"
          :size="14"
          aria-hidden="true"
        />
        {{ title }}
      </span>
    </template>
    <div class="member-bulk-content">
      <template v-if="!result">
        <template v-if="action === 'role'">
          <fieldset :disabled="saving || conflict" class="member-bulk-roles">
            <legend class="sr-only">{{ t('management.roles') }}</legend>
            <label v-for="option in ['member', 'tenant_admin']" :key="option">
              <input
                v-model="role"
                name="member-bulk-role"
                type="radio"
                :value="option"
                :aria-labelledby="`bulk-role-${option}`"
                :aria-describedby="`bulk-role-${option}-details`"
              />
              <span>
                <strong :id="`bulk-role-${option}`">{{
                  t(
                    option === 'member'
                      ? 'management.memberRole'
                      : 'management.tenantAdminRole'
                  )
                }}</strong>
                <span :id="`bulk-role-${option}-details`">{{
                  t(`management.memberBulk.roleDetails.${option}`)
                }}</span>
              </span>
            </label>
          </fieldset>
          <p
            v-if="role === 'tenant_admin'"
            class="member-bulk-notice member-bulk-warning"
          >
            <Shield :size="14" aria-hidden="true" />
            <span>{{ t('management.memberBulk.promotionWarning') }}</span>
          </p>
          <p
            v-else-if="
              snapshot.some((target) => target.role === 'tenant_admin')
            "
            class="member-bulk-notice"
          >
            <Info :size="14" aria-hidden="true" />
            <span>{{ t('management.memberBulk.lastAdminHint') }}</span>
          </p>
        </template>
        <fieldset
          v-if="action === 'groups'"
          :disabled="saving || conflict"
          class="member-bulk-groups"
        >
          <legend class="mb-2 text-sm font-medium text-ink-700">
            {{ t('management.memberGroups') }}
          </legend>
          <p v-if="!groups.length" class="text-sm text-ink-500">
            {{ t('management.memberBulk.noGroups') }}
          </p>
          <label
            v-for="group in groups"
            :key="group.id"
            class="flex items-center gap-2 text-sm text-ink-700"
          >
            <input
              v-model="groupIds"
              type="checkbox"
              :value="group.id"
              class="rounded border-line text-brand-600"
            />
            <span>{{ group.name }}</span>
          </label>
        </fieldset>
        <template v-if="action === 'disable'">
          <p class="member-bulk-impact">
            {{ t('management.memberBulk.disableImpact') }}
          </p>
          <BaseLoading v-if="previewLoading" />
          <p
            v-if="keySummary?.total"
            class="member-bulk-notice member-bulk-warning"
          >
            <KeyRound :size="14" aria-hidden="true" />
            <span>
              <strong>{{
                t('management.memberBulk.keySummary', keySummary)
              }}</strong>
              {{ t('management.memberBulk.keysStayActive') }}
            </span>
          </p>
          <p v-else-if="keySummary" class="text-sm text-ink-600">
            {{ t('management.memberBulk.noAffectedKeys') }}
          </p>
          <BaseButton
            v-if="!keySummary && !previewLoading && !conflict"
            variant="outline"
            @click="loadPreview()"
          >
            {{ t('management.memberBulk.retryPreview') }}
          </BaseButton>
        </template>
        <details class="member-bulk-selection">
          <summary>{{ t('management.memberBulk.selectedMembers') }}</summary>
          <ul class="max-h-32 overflow-auto text-sm text-ink-700">
            <li v-for="target in snapshot" :key="target.id">
              {{ target.label || target.id }}
            </li>
          </ul>
        </details>
        <p v-if="action !== 'role'" class="text-xs text-ink-500">
          {{ t('management.memberBulk.skipHint') }}
        </p>
      </template>
      <p
        v-if="error"
        ref="errorMessage"
        role="alert"
        tabindex="-1"
        class="text-sm text-danger-700"
      >
        {{ error }}
      </p>
      <div v-if="result" class="space-y-3" role="status">
        <h3
          ref="resultHeading"
          tabindex="-1"
          class="text-sm font-medium text-ink-900"
        >
          {{ t('management.memberBulk.result', result) }}
        </h3>
        <p v-if="result.disabled_keys" class="text-sm text-ink-700">
          {{
            t('management.memberBulk.disabledKeys', {
              count: result.disabled_keys
            })
          }}
        </p>
        <ul class="max-h-64 space-y-2 overflow-auto text-sm">
          <li
            v-for="item in result.items"
            :key="item.id"
            class="flex flex-wrap justify-between gap-2"
          >
            <span class="text-ink-700">{{ targetLabel(item.id) }}</span>
            <span
              :class="
                item.status === 'failed' ? 'text-danger-700' : 'text-ink-500'
              "
              >{{ itemReason(item) }}</span
            >
          </li>
        </ul>
      </div>
    </div>
    <template #footer>
      <div class="member-bulk-footer flex flex-wrap justify-end gap-2">
        <BaseButton variant="outline" :disabled="saving" @click="close">{{
          t(result ? 'common.close' : 'common.cancel')
        }}</BaseButton>
        <template v-if="!result">
          <template v-if="action === 'disable' && keySummary?.total">
            <BaseButton
              variant="ghost"
              class="member-bulk-member-only"
              :disabled="!canSubmit"
              :loading="saving"
              @click="submit(false)"
            >
              {{ t('management.disableMemberOnly') }}
            </BaseButton>
            <BaseButton
              class="member-bulk-primary"
              :disabled="!canSubmit"
              :loading="saving"
              @click="submit(true)"
            >
              {{ t('management.disableMemberWithKeys') }}
            </BaseButton>
          </template>
          <BaseButton
            v-else
            class="member-bulk-primary"
            :disabled="!canSubmit"
            :loading="saving"
            @click="submit()"
            >{{
              action === 'role'
                ? t('management.memberBulk.applyRole', {
                    count: snapshot.length
                  })
                : t(
                    action === 'disable'
                      ? 'management.memberBulk.confirmDisable'
                      : 'common.confirm'
                  )
            }}</BaseButton
          >
        </template>
      </div>
    </template>
  </BaseDrawer>
</template>

<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { Ban, Info, KeyRound, Layers, Mail, Play, Shield } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import { bulkUpdateTenantMembers } from '@/api/tenant'

const props = defineProps({
  action: { type: String, default: '' },
  targets: { type: Array, default: () => [] },
  groups: { type: Array, default: () => [] }
})
const emit = defineEmits(['close', 'applied'])
const { t } = useI18n()
const snapshot = ref([])
const role = ref('member')
const groupIds = ref([])
const saving = ref(false)
const previewLoading = ref(false)
const keySummary = ref(null)
const affectedCount = ref(null)
const error = ref('')
const errorMessage = ref(null)
const conflict = ref(false)
const result = ref(null)
const resultHeading = ref(null)
const actionIcons = {
  role: Shield,
  groups: Layers,
  enable: Play,
  disable: Ban,
  resend: Mail
}
let generation = 0

const title = computed(() => {
  if (props.action === 'disable' && affectedCount.value > 0)
    return t('management.memberBulk.disableCount', {
      count: affectedCount.value
    })
  return t('management.memberBulk.title', {
    action: t(`management.memberBulk.actions.${props.action || 'role'}`),
    count: snapshot.value.length
  })
})

const canSubmit = computed(
  () =>
    !!props.action &&
    snapshot.value.length > 0 &&
    !saving.value &&
    !conflict.value &&
    !previewLoading.value &&
    (props.action !== 'groups' || groupIds.value.length > 0) &&
    (props.action !== 'disable' || keySummary.value !== null)
)

function payload() {
  return {
    action: props.action,
    members: snapshot.value.map(({ id, version }) => ({ id, version })),
    ...(props.action === 'role' ? { role: role.value } : {}),
    ...(props.action === 'groups' ? { group_ids: [...groupIds.value] } : {})
  }
}

function reportError(err) {
  const body = err?.response?.data
  const data = body?.data ?? body
  const first = (value) => (Array.isArray(value) ? value[0] : value)
  if ([404, 409].includes(err?.response?.status)) {
    conflict.value = true
    error.value = t('management.memberBulk.selectionChanged')
  } else if (first(data?.role) === 'LAST_TENANT_ADMIN_REQUIRED') {
    error.value = t('management.lastAdminRequired')
  } else if (first(data?.status) === 'CANNOT_DISABLE_SELF') {
    error.value = t('management.cannotDisableSelf')
  } else if (err?.response?.status === 403) {
    conflict.value = true
    error.value = t('management.memberBulk.authorityChanged')
  } else {
    error.value = t('management.memberSaveFailed')
  }
}

async function loadPreview() {
  if (saving.value || previewLoading.value || props.action !== 'disable') return
  const current = generation
  previewLoading.value = true
  error.value = ''
  try {
    const data = await bulkUpdateTenantMembers({ ...payload(), preview: true })
    if (current === generation) {
      keySummary.value = data.key_summary
      affectedCount.value = data.changed ?? null
    }
  } catch (err) {
    if (current === generation) reportError(err)
  } finally {
    if (current === generation) previewLoading.value = false
  }
}

async function submit(disableKeys = false) {
  if (!canSubmit.value || result.value) return
  const current = generation
  const data = {
    ...payload(),
    ...(props.action === 'disable' ? { disable_api_keys: disableKeys } : {})
  }
  saving.value = true
  error.value = ''
  try {
    const response = await bulkUpdateTenantMembers(data)
    if (current !== generation) return
    result.value = response
    emit('applied', {
      action: data.action,
      role: data.role,
      targets: snapshot.value,
      result: response
    })
  } catch (err) {
    if (current === generation) {
      reportError(err)
      await nextTick()
      if (current === generation) errorMessage.value?.focus()
    }
  } finally {
    if (current === generation) saving.value = false
  }
}

function targetLabel(id) {
  return snapshot.value.find((target) => target.id === id)?.label || String(id)
}

function itemReason(item) {
  const reasons = [
    'unchanged',
    'inactive_member',
    'invitation_required',
    'not_invited',
    'rate_limited',
    'delivery_failed',
    'selection_changed'
  ]
  return t(
    item.reason && reasons.includes(item.reason)
      ? `management.memberBulk.reasons.${item.reason}`
      : `management.memberBulk.statuses.${item.status}`
  )
}

function close() {
  if (!saving.value) emit('close', conflict.value)
}

watch(
  result,
  (value) => {
    if (value && props.action) resultHeading.value?.focus()
  },
  { flush: 'post' }
)

watch(
  () => [props.action, props.targets],
  () => {
    generation++
    snapshot.value = props.targets.map((target) => ({ ...target }))
    role.value = 'member'
    groupIds.value = []
    saving.value = false
    previewLoading.value = false
    keySummary.value = null
    affectedCount.value = null
    error.value = ''
    conflict.value = false
    result.value = null
    if (props.action === 'disable') loadPreview()
  },
  { immediate: true }
)
</script>

<style scoped>
:global(.member-bulk-drawer[data-drawer-panel]) {
  max-width: 620px;
  border-inline-start: 1px solid var(--sl-border-default);
}
:global(.member-bulk-drawer [data-drawer-header]) {
  padding: 16px 20px;
}
:global(.member-bulk-drawer [data-drawer-header] h2) {
  font-size: 15px;
  font-weight: 700;
  white-space: normal;
}
:global(.member-bulk-drawer [data-drawer-header] button) {
  display: grid;
  width: 30px;
  height: 30px;
  place-items: center;
  padding: 0;
}
:global(.member-bulk-drawer [data-drawer-header] button svg) {
  width: 16px;
  height: 16px;
}
:global(.member-bulk-drawer [data-drawer-body]) {
  padding: 20px;
}
:global(.member-bulk-drawer [data-drawer-footer]) {
  padding: 14px 20px;
  background: var(--sl-bg-surface);
}
.member-bulk-title,
.member-bulk-notice {
  display: flex;
  align-items: start;
  gap: 8px;
}
.member-bulk-title {
  align-items: center;
}
.member-bulk-title svg,
.member-bulk-notice svg {
  flex-shrink: 0;
}
.member-bulk-content {
  display: grid;
  gap: 14px;
  overflow-wrap: anywhere;
}
.member-bulk-roles {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  min-inline-size: 0;
}
.member-bulk-roles label {
  display: flex;
  min-height: 44px;
  align-items: start;
  gap: 11px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 18px;
  padding: 11px 13px;
  color: var(--sl-text-muted);
  font-size: 12px;
  line-height: 1.5;
  cursor: pointer;
}
.member-bulk-roles label:hover {
  background: var(--sl-bg-hover);
}
.member-bulk-roles label:has(input:checked) {
  border-color: var(--sl-accent);
  background: var(--sl-brand-soft);
}
.member-bulk-roles label:has(input:focus-visible) {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}
.member-bulk-roles strong {
  display: block;
  color: var(--sl-text-secondary);
  font-size: 13px;
  line-height: 1.3;
}
.member-bulk-roles input,
.member-bulk-groups input {
  width: 16px;
  height: 16px;
  flex: none;
}
.member-bulk-roles input {
  margin-top: 2px;
}
.member-bulk-groups {
  min-inline-size: 0;
}
.member-bulk-groups label {
  min-height: 44px;
}
.member-bulk-notice {
  align-items: baseline;
  gap: 10px;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
  padding: 10px 14px;
  background: var(--sl-brand-soft);
  color: var(--sl-text-secondary);
  font-size: 12.5px;
  line-height: 1.55;
}
.member-bulk-notice svg {
  align-self: start;
  margin-top: 3px;
}
.member-bulk-warning {
  @apply border-warning-100 bg-warning-50 text-warning-700;
}
.member-bulk-impact {
  margin-bottom: 14px;
  border-inline-start: 3px solid var(--sl-accent);
  border-radius: 8px;
  padding: 10px 12px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-primary);
  font-size: 13px;
  line-height: 1.55;
}
:global(:root[data-theme='dark'] .member-bulk-warning) {
  border-color: rgb(201 138 23 / 35%);
  background: rgb(201 138 23 / 12%);
  color: #f9c46b;
}
.member-bulk-selection summary {
  min-height: 28px;
  color: var(--sl-brand-strong);
  font-size: 13px;
  line-height: 28px;
  cursor: pointer;
}
.member-bulk-selection ul {
  margin-top: 4px;
}
.member-bulk-drawer .member-bulk-footer :deep([data-ui-button]) {
  min-height: 34px;
  height: auto;
  border-radius: 8px;
  padding: 5px 14px;
  white-space: normal;
}
.member-bulk-drawer .member-bulk-footer :deep(.member-bulk-member-only) {
  color: var(--sl-brand-strong);
}

@media (max-width: 820px) {
  :global(.member-bulk-drawer[data-drawer-panel]) {
    max-width: 100%;
    border-inline-start: 0;
  }
  :global(.member-bulk-drawer [data-drawer-footer]) {
    padding-block: 4px;
  }
  .member-bulk-roles {
    grid-template-columns: minmax(0, 1fr);
  }
  .member-bulk-footer {
    flex-direction: column-reverse;
    reading-flow: flex-visual;
  }
  .member-bulk-footer:has(> :nth-child(3)) {
    gap: 3px;
  }
  .member-bulk-drawer .member-bulk-footer :deep([data-ui-button]) {
    min-height: 44px;
    width: 100%;
  }
}
@media (max-width: 820px) and (any-pointer: coarse) {
  :global(.member-bulk-drawer [data-drawer-header]) {
    padding-block: 9px;
  }
  :global(.member-bulk-drawer [data-drawer-header] button) {
    width: 44px;
    height: 44px;
  }
  .member-bulk-selection summary {
    min-height: 44px;
    line-height: 44px;
  }
}
</style>
