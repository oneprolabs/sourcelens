<template>
  <AdminLayout ref="adminLayout">
    <div class="admin-list-page admin-tenant-page">
      <section class="admin-list-surface">
        <div class="admin-page-heading">
          <div class="admin-heading-copy">
            <h1>
              {{ t('management.tenantInfo') }}
            </h1>
            <p>
              {{ t('management.tenantInfoSubtitle') }}
            </p>
          </div>
        </div>

        <BaseLoading v-if="loading" />

        <div v-else-if="!tenant" class="admin-tenant-load-error" role="alert">
          <strong>{{ t('catalog.sectionUnavailableTitle') }}</strong>
          <p>{{ error }}</p>
          <BaseButton ref="retryButton" @click="retryTenant">
            {{ t('management.memberRetry') }}
          </BaseButton>
        </div>

        <div v-else class="min-w-0">
          <div v-if="error || nameError" class="tenant-save-error" role="alert">
            <TriangleAlert :size="16" aria-hidden="true" />
            <div>
              <strong>{{ t('management.tenantSaveFailed') }}</strong>
              <p>{{ error || nameError }}</p>
            </div>
          </div>

          <form class="admin-tenant-form" @submit.prevent="save">
            <section class="admin-settings-panel">
              <div class="admin-settings-panel-heading">
                <h2 class="text-sm font-semibold text-ink-900">
                  {{ t('management.tenantBasicInfo') }}
                </h2>
                <p class="mt-1 text-xs text-ink-500">
                  {{ t('management.tenantBasicInfoHint') }}
                </p>
              </div>
              <div class="admin-settings-rows">
                <div class="admin-setting-row">
                  <div>
                    <label
                      class="text-sm font-medium text-ink-800"
                      for="tenant-name"
                    >
                      {{ t('management.tenantName') }}
                      <span class="text-danger-600">*</span>
                    </label>
                    <p class="mt-1 text-xs leading-5 text-ink-500">
                      {{ t('management.tenantNameHint') }}
                    </p>
                  </div>
                  <div>
                    <input
                      id="tenant-name"
                      ref="nameInput"
                      v-model="form.name"
                      type="text"
                      maxlength="200"
                      class="form-input"
                      :aria-invalid="nameError ? 'true' : undefined"
                      :aria-describedby="
                        nameError ? 'tenant-name-error' : undefined
                      "
                      @input="nameError = ''"
                    />
                    <p
                      v-if="nameError"
                      id="tenant-name-error"
                      class="mt-1 text-xs text-danger-700"
                    >
                      {{ nameError }}
                    </p>
                  </div>
                </div>

                <div class="admin-setting-row">
                  <div>
                    <label
                      class="text-sm font-medium text-ink-800"
                      for="tenant-description"
                    >
                      {{ t('management.tenantDescription') }}
                    </label>
                    <p class="mt-1 text-xs leading-5 text-ink-500">
                      {{ t('management.tenantDescriptionHint') }}
                    </p>
                  </div>
                  <textarea
                    id="tenant-description"
                    v-model="form.description"
                    rows="1"
                    maxlength="500"
                    class="form-input"
                  />
                </div>
                <div class="admin-setting-row">
                  <div>
                    <p class="text-sm font-medium text-ink-800">
                      {{ t('management.tenantLogo') }}
                    </p>
                    <p class="mt-1 text-xs leading-5 text-ink-500">
                      {{ t('management.tenantLogoHint') }}
                    </p>
                  </div>
                  <div
                    class="admin-tenant-logo-control flex flex-wrap items-center gap-3"
                  >
                    <span
                      v-if="logoPreview"
                      class="flex h-12 w-12 items-center justify-center overflow-hidden rounded-lg border border-line bg-surface-sunken text-base font-semibold text-ink-500"
                    >
                      <img
                        :src="logoPreview"
                        :alt="tenant.name"
                        class="h-full w-full object-cover"
                      />
                    </span>
                    <input
                      ref="logoInput"
                      type="file"
                      accept="image/png,image/jpeg,image/webp,image/svg+xml"
                      class="hidden"
                      @change="onLogoChange"
                    />
                    <BaseButton
                      ref="logoButton"
                      type="button"
                      variant="ghost"
                      size="sm"
                      :loading="logoUploading"
                      :aria-describedby="
                        logoError ? 'tenant-logo-error' : undefined
                      "
                      @click="logoInput?.click()"
                    >
                      {{ t('management.uploadLogo') }}
                    </BaseButton>
                    <p
                      v-if="logoError"
                      id="tenant-logo-error"
                      class="tenant-logo-error"
                      role="alert"
                    >
                      {{ logoError }}
                    </p>
                  </div>
                </div>
              </div>
            </section>

            <section class="admin-settings-panel">
              <div class="admin-settings-panel-heading">
                <h2 class="text-sm font-semibold text-ink-900">
                  {{ t('management.tenantRegional') }}
                </h2>
                <p class="mt-1 text-xs text-ink-500">
                  {{ t('management.tenantRegionalHint') }}
                </p>
              </div>
              <div class="admin-settings-rows">
                <div class="admin-setting-row">
                  <div>
                    <label
                      class="text-sm font-medium text-ink-800"
                      for="tenant-language"
                    >
                      {{ t('management.defaultLanguage') }}
                    </label>
                    <p class="mt-1 text-xs leading-5 text-ink-500">
                      {{ t('management.defaultLanguageHint') }}
                    </p>
                  </div>
                  <BaseSelect
                    id="tenant-language"
                    v-model="form.default_language"
                    :menu-min-width="120"
                    class="form-input admin-tenant-language-select"
                  >
                    <option value="zh-CN">简体中文</option>
                    <option value="en-US">English</option>
                  </BaseSelect>
                </div>

                <div class="admin-setting-row">
                  <div>
                    <label
                      class="text-sm font-medium text-ink-800"
                      for="tenant-timezone"
                    >
                      {{ t('management.tenantTimezone') }}
                    </label>
                    <p class="mt-1 text-xs leading-5 text-ink-500">
                      {{ t('management.tenantTimezoneHint') }}
                    </p>
                  </div>
                  <BaseSelect
                    id="tenant-timezone"
                    v-model="form.timezone"
                    :menu-min-width="224"
                    class="form-input admin-tenant-timezone-select"
                  >
                    <option value="Asia/Shanghai">
                      Asia/Shanghai（UTC+8）
                    </option>
                    <option value="UTC">UTC</option>
                  </BaseSelect>
                </div>

                <div class="admin-setting-row">
                  <div>
                    <label
                      class="text-sm font-medium text-ink-800"
                      for="tenant-contact-email"
                    >
                      {{ t('management.contactEmail') }}
                    </label>
                    <p class="mt-1 text-xs leading-5 text-ink-500">
                      {{ t('management.contactEmailHint') }}
                    </p>
                  </div>
                  <input
                    id="tenant-contact-email"
                    v-model="form.contact_email"
                    type="email"
                    maxlength="254"
                    class="form-input"
                  />
                </div>
              </div>
            </section>

            <section class="admin-settings-panel">
              <div class="admin-settings-panel-heading">
                <h2 class="text-sm font-semibold text-ink-900">
                  {{ t('management.tenantStatusSection') }}
                </h2>
                <p class="mt-1 text-xs text-ink-500">
                  {{ t('management.tenantStatusHint') }}
                </p>
              </div>
              <div class="tenant-status-body">
                <dl class="tenant-status-grid">
                  <dt>{{ t('management.tenantSlug') }}</dt>
                  <dd class="tenant-status-slug">{{ tenant.slug || '—' }}</dd>
                  <dt>{{ t('management.tenantStatus') }}</dt>
                  <dd>
                    <span
                      class="tenant-status-value"
                      :data-status="tenantStatus"
                    >
                      {{ statusLabel }}
                    </span>
                  </dd>
                  <dt>{{ t('management.tenantCreatedAt') }}</dt>
                  <dd>{{ createdAtLabel }}</dd>
                  <dt>{{ t('management.tenantMembers') }}</dt>
                  <dd>{{ memberSummary }}</dd>
                </dl>
                <p class="tenant-status-note">
                  {{ t('management.tenantAdminOnlyHint') }}
                </p>
              </div>
            </section>

            <div class="admin-settings-save">
              <AdminFormActions class="tenant-save-actions">
                <template #primary
                  ><BaseButton
                    ref="saveButton"
                    type="submit"
                    variant="primary"
                    size="sm"
                    :loading="saving"
                    :disabled="!dirty || saving"
                  >
                    {{ t('common.save') }}
                  </BaseButton></template
                >
                <template #secondary
                  ><BaseButton
                    type="button"
                    variant="outline"
                    size="sm"
                    :disabled="!dirty || saving"
                    @click="reset"
                  >
                    {{ t('management.resetChanges') }}
                  </BaseButton></template
                >
              </AdminFormActions>
              <span class="tenant-save-status" role="status">
                <span v-if="dirty" class="tenant-save-dot" aria-hidden="true" />
                {{
                  dirty ? t('management.unsavedChanges') : t('management.saved')
                }}
              </span>
            </div>
          </form>
        </div>
      </section>
    </div>
  </AdminLayout>
</template>

<script setup>
import AdminFormActions from '@/components/ui/AdminFormActions.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref
} from 'vue'
import { TriangleAlert } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import AdminLayout from '@/admin/layout/AdminLayout.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import {
  getCurrentTenant,
  getTenantLogo,
  updateCurrentTenant,
  uploadTenantLogo
} from '@/api/tenant'
import { useToast } from '@/composables/useToast'
import { usePreferencesStore } from '@/store/preferences'
import { formatDate } from '@/utils/timezone'

const { t, locale } = useI18n()
const { showSuccess, showError } = useToast()
const preferences = usePreferencesStore()

const tenant = ref(null)
const loading = ref(true)
const saving = ref(false)
const logoUploading = ref(false)
const logoError = ref('')
const error = ref('')
const nameError = ref('')
const nameInput = ref(null)
const retryButton = ref(null)
const saveButton = ref(null)
const logoInput = ref(null)
const logoButton = ref(null)
const adminLayout = ref(null)
const logoPreview = ref('')
let logoRequest = 0
let disposed = false
const form = reactive({
  name: '',
  description: '',
  default_language: 'zh-CN',
  timezone: 'Asia/Shanghai',
  contact_email: ''
})

const dirty = computed(() => {
  if (!tenant.value) return false
  return (
    form.name !== (tenant.value.name || '') ||
    form.description !== (tenant.value.description || '') ||
    form.default_language !== (tenant.value.default_language || 'zh-CN') ||
    form.timezone !== (tenant.value.timezone || 'Asia/Shanghai') ||
    form.contact_email !== (tenant.value.contact_email || '')
  )
})

const statusKeys = new Map([
  ['active', 'management.tenantActive'],
  ['pending', 'management.tenantPending'],
  ['suspended', 'management.tenantSuspended']
])
const tenantStatus = computed(() =>
  statusKeys.has(tenant.value?.status) ? tenant.value.status : 'unknown'
)
const statusLabel = computed(() =>
  t(statusKeys.get(tenantStatus.value) || 'common.status.unknown')
)

const createdAtLabel = computed(() => {
  const value = tenant.value?.created_at
  if (typeof value !== 'string') return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  const pattern = locale.value === 'zh-CN' ? 'yyyy-MM-dd' : 'P'
  return formatDate(date, preferences.timezone, pattern, locale.value) || '—'
})

const memberSummary = computed(() => {
  if (!tenant.value) return '—'
  return t('management.tenantMembersValue', {
    members: tenant.value.member_count ?? 0,
    groups: tenant.value.group_count ?? 0
  })
})

function applyTenant(data) {
  tenant.value = data
  form.name = data?.name || ''
  form.description = data?.description || ''
  form.default_language = data?.default_language || 'zh-CN'
  form.timezone = data?.timezone || 'Asia/Shanghai'
  form.contact_email = data?.contact_email || ''
}

async function refreshLogo() {
  if (disposed) return
  const request = ++logoRequest
  if (!tenant.value?.logo_url) {
    if (logoPreview.value) URL.revokeObjectURL(logoPreview.value)
    logoPreview.value = ''
    return
  }
  try {
    const image = await getTenantLogo()
    if (request !== logoRequest) return
    const next = URL.createObjectURL(image)
    if (logoPreview.value) URL.revokeObjectURL(logoPreview.value)
    logoPreview.value = next
  } catch {
    if (request !== logoRequest) return
    if (logoPreview.value) URL.revokeObjectURL(logoPreview.value)
    logoPreview.value = ''
  }
}

async function fetchTenant() {
  loading.value = true
  error.value = ''
  try {
    applyTenant(await getCurrentTenant())
    await refreshLogo()
  } catch (err) {
    error.value = t('management.tenantLoadFailed')
  } finally {
    loading.value = false
  }
}

async function retryTenant() {
  await fetchTenant()
  await nextTick()
  if (!disposed)
    (tenant.value ? nameInput.value : retryButton.value?.$el)?.focus()
}

async function save() {
  if (saving.value || !dirty.value) return
  nameError.value = ''
  error.value = ''
  if (!form.name.trim()) {
    nameError.value = t('management.tenantNameRequired')
    await nextTick()
    nameInput.value?.focus()
    return
  }
  const button = saveButton.value?.$el
  const restoreSaveFocus = button && document.activeElement === button
  saving.value = true
  try {
    const data = await updateCurrentTenant({
      name: form.name.trim(),
      description: form.description,
      default_language: form.default_language,
      timezone: form.timezone,
      contact_email: form.contact_email
    })
    applyTenant(data)
    showSuccess(t('management.tenantSaved'))
  } catch (err) {
    const payload = err?.response?.data
    if (payload?.name) {
      nameError.value = t('management.tenantNameRequired')
    } else {
      error.value = t('management.tenantSaveFailed')
    }
    showError(t('management.tenantSaveFailed'))
  } finally {
    saving.value = false
    if (nameError.value || (error.value && restoreSaveFocus)) {
      await nextTick()
      if (nameError.value) nameInput.value?.focus()
      else if (document.activeElement === document.body) button.focus()
    }
  }
}

function reset() {
  applyTenant(tenant.value)
  nameError.value = ''
  error.value = ''
}

async function onLogoChange(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file || logoUploading.value) return
  const button = logoButton.value?.$el
  const restoreFocus = button && document.activeElement === button
  logoError.value = ''
  logoUploading.value = true
  try {
    const data = await uploadTenantLogo(file)
    if (disposed) return
    tenant.value = { ...tenant.value, logo_url: data.logo_url }
    await refreshLogo()
    adminLayout.value?.refreshTenantLogo()
    showSuccess(t('management.logoUploaded'))
  } catch (err) {
    if (disposed) return
    const response = err?.response?.data
    const code = (response?.data ?? response)?.logo
    if (code === 'LOGO_TOO_LARGE' || err?.response?.status === 413) {
      logoError.value = t('management.logoTooLarge')
    } else if (code === 'LOGO_UNSUPPORTED_TYPE') {
      logoError.value = t('management.logoUnsupported')
    } else {
      logoError.value = t('management.logoUploadFailed')
    }
  } finally {
    logoUploading.value = false
    if (restoreFocus && !disposed) {
      await nextTick()
      if (!disposed && document.activeElement === document.body) button.focus()
    }
  }
}

onMounted(fetchTenant)
onBeforeUnmount(() => {
  disposed = true
  logoRequest++
  if (logoPreview.value) URL.revokeObjectURL(logoPreview.value)
})
</script>

<style scoped>
.admin-page-heading h1 {
  letter-spacing: normal;
}

:global(.admin-main:has(.admin-tenant-page .admin-settings-save)) {
  /* Leave room for the sticky actions when the browser scrolls to a field. */
  scroll-padding-block-end: 82px;
}

.admin-settings-panel {
  border-radius: 16px;
}

.admin-settings-panel-heading {
  flex-wrap: wrap;
  align-items: center;
}

.admin-settings-panel-heading h2 {
  font-size: 13.5px;
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: -0.012em;
}

.admin-settings-panel-heading p {
  font-size: 11.5px;
  line-height: 1.4;
}

.admin-settings-rows {
  padding-bottom: 16px;
}

.admin-setting-row {
  gap: 14px;
  padding-block: 13px;
}

.admin-setting-row > div:first-child {
  min-width: 0;
}

.admin-setting-row > div:first-child > :is(label, p:first-child) {
  display: block;
  font-weight: 600;
  line-height: 1.4;
}

.admin-setting-row > div:first-child > p:not(:first-child) {
  display: inline;
  margin: 0;
  line-height: 1.5;
}

.admin-setting-row :is(input.form-input, textarea.form-input) {
  padding-inline: 10px;
}

.admin-setting-row textarea.form-input {
  line-height: 18px;
}

.admin-setting-row > .form-input:has(button) {
  height: auto;
}

.admin-setting-row .form-input[aria-invalid='true'] {
  border-color: var(--sl-danger, #cb4c43);
}

.admin-tenant-logo-control :deep([data-ui-button]) {
  position: relative;
  height: 30px;
  border-radius: 999px;
  padding: 0 13px;
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1;
  letter-spacing: normal;
}

@media (max-width: 820px), (any-pointer: coarse) {
  .admin-tenant-logo-control :deep([data-ui-button])::after {
    position: absolute;
    inset: -8px 0;
    content: '';
  }
}

#tenant-contact-email {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 12px;
}

.tenant-logo-error {
  flex-basis: 100%;
  color: var(--sl-danger, #cb4c43);
  font-size: 12px;
  line-height: 1.45;
  overflow-wrap: anywhere;
}

.admin-tenant-logo-control:has(.tenant-logo-error) {
  max-inline-size: min(260px, 100%);
  row-gap: 4px;
}

.tenant-status-body {
  padding: 30px 32px 32px;
}

.tenant-status-grid {
  display: grid;
  grid-template-columns: 110px minmax(0, 1fr);
  align-items: baseline;
  gap: 9px 12px;
  color: var(--sl-text-primary);
  font-size: 12.5px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.tenant-status-grid dt {
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
}

.tenant-status-slug {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-variant-numeric: tabular-nums;
  word-break: break-all;
}

.tenant-status-value {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--sl-text-secondary);
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
}

.tenant-status-value::before {
  width: 7px;
  height: 7px;
  flex: none;
  border-radius: 50%;
  background: var(--sl-text-muted);
  content: '';
}

.tenant-status-value[data-status='active']::before {
  background: #1fa56f;
}

:global(:root[data-theme='dark'])
  .tenant-status-value[data-status='active']::before {
  background: #49d39a;
}

.tenant-status-value[data-status='pending']::before {
  background: var(--sl-warning, #d68b16);
}

.tenant-status-value[data-status='suspended']::before {
  background: var(--sl-danger, #cb4c43);
}

.tenant-status-note {
  margin-top: 14px;
  color: var(--sl-text-subtle);
  font-size: 11.5px;
  line-height: 1.5;
}

.tenant-save-error {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  margin-bottom: 12px;
  padding: 12px 14px;
  border: 1px solid var(--sl-danger, #cb4c43);
  border-radius: 12px;
  background: var(--sl-bg-surface);
  color: var(--sl-danger, #cb4c43);
  font-size: 12.5px;
  overflow-wrap: anywhere;
}

.tenant-save-error svg {
  flex: none;
}

.admin-settings-save {
  border-radius: 16px;
  box-shadow:
    0 6px 20px rgb(23 24 28 / 10%),
    0 18px 48px rgb(23 24 28 / 8%);
}

.admin-settings-save .tenant-save-actions {
  width: auto;
}

.admin-settings-save > .tenant-save-status {
  flex: 1;
  color: var(--sl-text-muted);
  font-size: 11.5px;
  line-height: 1.4;
  overflow-wrap: anywhere;
}

.tenant-save-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #c27a0a;
}

.admin-settings-save :deep([data-ui-button]) {
  line-height: 1;
  letter-spacing: normal;
}

.admin-settings-save :deep([data-variant='outline']:not(:hover)) {
  border-color: var(--sl-border-strong);
}

:root[data-theme='dark'] .admin-settings-save {
  box-shadow:
    0 8px 24px rgb(0 0 0 / 50%),
    0 20px 48px rgb(0 0 0 / 40%);
}

:root[data-theme='dark'] .tenant-save-dot {
  background: #efb04c;
}

:root[data-theme='dark'] .admin-settings-save :deep([data-variant='primary']) {
  border-color: transparent;
  box-shadow: none;
}

@media (min-width: 821px) {
  .admin-page-heading {
    min-height: 0;
  }
}

@media (min-width: 821px) and (any-pointer: coarse) {
  .admin-settings-save {
    padding-block: 12px;
  }

  .admin-settings-save :deep(button) {
    height: 44px;
  }
}

@media (max-width: 820px) {
  .admin-heading-copy p {
    margin-top: 2px;
  }

  .admin-settings-panel {
    border-radius: 18px;
    box-shadow:
      0 1px 2px rgb(23 24 28 / 3%),
      0 4px 16px rgb(23 24 28 / 4%);
  }

  :global(:root[data-theme='dark']) .admin-settings-panel {
    box-shadow:
      0 1px 2px rgb(0 0 0 / 30%),
      0 4px 16px rgb(0 0 0 / 18%);
  }

  .admin-settings-panel-heading {
    padding-inline: 12px;
    column-gap: 10px;
  }

  .admin-setting-row {
    gap: 14px;
  }

  .admin-setting-row > div:first-child {
    width: 100%;
  }

  .admin-setting-row:has(> .form-input button) {
    padding-block-end: 11px;
  }

  .admin-settings-rows {
    padding-inline: 12px;
    padding-bottom: 12px;
  }

  .admin-setting-row :is(input.form-input, textarea.form-input) {
    min-height: 42px;
  }

  .admin-setting-row textarea.form-input {
    padding-block: 9px;
    line-height: 21px;
  }

  .admin-setting-row :is(input.form-input, textarea.form-input),
  .admin-setting-row :deep(button[role='combobox']) {
    font-size: 15px;
  }

  .tenant-status-body {
    padding-inline: 24px;
    padding-bottom: 24px;
  }

  .tenant-status-grid {
    grid-template-columns: clamp(64px, calc(100% - 172px), 88px) minmax(0, 1fr);
  }

  .admin-settings-save {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    padding-block: 8px;
    border-radius: 18px;
  }

  .admin-settings-save :deep(button) {
    height: auto;
    min-width: 44px;
    white-space: normal;
  }
}
</style>
