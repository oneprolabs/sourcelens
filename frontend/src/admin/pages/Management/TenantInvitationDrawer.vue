<template>
  <BaseDrawer
    :show="show"
    :title="t('invitations.title')"
    :subtitle="setupInvite ? t('invitations.setup.subtitle') : ''"
    :panel-class="
      setupInvite
        ? 'tenant-invitation-drawer setup-invitation-drawer setup-form-drawer'
        : 'tenant-invitation-drawer member-invitation-drawer'
    "
    @close="close"
  >
    <template v-if="!setupInvite" #title>
      <span class="member-invitation-title">
        <Mail :size="14" aria-hidden="true" />{{ t('invitations.title') }}
      </span>
    </template>
    <form
      id="tenant-invitation-form"
      ref="formElement"
      @submit.prevent="submit"
    >
      <div
        :class="
          setupInvite ? 'setup-invitation-content' : 'member-invitation-fields'
        "
      >
        <header v-if="setupInvite" class="invite-setup-lead">
          <h3>{{ t('invitations.setup.lead') }}</h3>
          <p>{{ t('invitations.hint') }}</p>
        </header>
        <fieldset
          v-if="!review && !result"
          :disabled="saving"
          :class="
            setupInvite ? 'setup-invite-fields' : 'member-invitation-fields'
          "
        >
          <template v-if="setupInvite">
            <div class="setup-invite-field">
              <label for="setup-invite-email">
                {{ t('invitations.email') }}
                <span aria-hidden="true" class="text-danger-700">*</span>
              </label>
              <input
                id="setup-invite-email"
                ref="setupEmail"
                v-model="form.email"
                type="email"
                autocomplete="off"
                required
                maxlength="254"
                class="form-input"
                placeholder="name@example.com"
                aria-describedby="setup-invite-email-hint"
              />
              <p id="setup-invite-email-hint">
                {{ t('invitations.setup.emailHint') }}
              </p>
            </div>
            <div class="setup-invite-field">
              <span id="setup-invite-role-label">{{
                t('management.roles')
              }}</span>
              <div
                class="setup-drawer-choices"
                role="radiogroup"
                aria-labelledby="setup-invite-role-label"
                aria-describedby="setup-invite-role-hint"
              >
                <label>
                  <input
                    v-model="form.role"
                    type="radio"
                    name="setup-invite-role"
                    value="member"
                    class="sr-only"
                  />
                  <span>{{ t('management.memberRole') }}</span>
                </label>
                <label>
                  <input
                    v-model="form.role"
                    type="radio"
                    name="setup-invite-role"
                    value="tenant_admin"
                    class="sr-only"
                  />
                  <span>{{ t('management.tenantAdminRole') }}</span>
                </label>
              </div>
              <p id="setup-invite-role-hint">
                {{ t('invitations.setup.roleHint') }}
              </p>
            </div>
            <div class="setup-invite-field setup-invite-group">
              <span id="setup-invite-group-label">{{
                t('management.memberGroups')
              }}</span>
              <p v-if="groupsLoading" role="status">
                {{ t('common.loading') }}
              </p>
              <p v-else-if="groupsError" role="status">
                {{ t('invitations.groupsFailed') }}
                <button
                  type="button"
                  class="text-brand-700 underline"
                  @click="loadGroups"
                >
                  {{ t('common.tryAgain') }}
                </button>
              </p>
              <div
                v-else
                class="setup-drawer-choices"
                role="radiogroup"
                aria-labelledby="setup-invite-group-label"
                aria-describedby="setup-invite-group-hint"
              >
                <label v-for="group in groups" :key="group.id">
                  <input
                    v-model="setupGroup"
                    type="radio"
                    name="setup-invite-group"
                    :value="group.id"
                    class="sr-only"
                  />
                  <span>{{ group.name }}</span>
                </label>
                <label>
                  <input
                    v-model="setupGroup"
                    type="radio"
                    name="setup-invite-group"
                    value=""
                    class="sr-only"
                  />
                  <span>{{ t('invitations.setup.noGroup') }}</span>
                </label>
              </div>
              <p id="setup-invite-group-hint">
                {{ t('invitations.setup.groupHint') }}
              </p>
            </div>
          </template>
          <template v-else>
            <label
              v-if="!csvSource"
              class="block text-sm font-medium text-ink-700"
            >
              {{
                t(reinvite ? 'invitations.email' : 'invitations.bulk.emails')
              }}
              <textarea
                ref="memberEmails"
                v-model="form.email"
                :readonly="!!reinvite"
                @input="importError = ''"
                required
                maxlength="30000"
                rows="5"
                class="form-input mt-1 member-invitation-emails"
                :placeholder="t('invitations.bulk.placeholder')"
              />
            </label>
            <p
              v-else
              ref="importedFile"
              tabindex="-1"
              class="flex flex-wrap items-center gap-2 text-sm text-ink-700"
            >
              {{ t('invitations.bulk.imported', { name: csvName }) }}
              <BaseButton variant="ghost" @click="clearCsv">{{
                t('invitations.bulk.clearImport')
              }}</BaseButton>
            </p>
            <div v-if="!reinvite" class="member-invitation-csv">
              <button
                type="button"
                class="member-invitation-link text-brand-700 underline"
                :disabled="groupsLoading || groupsError || saving || importing"
                @click="csvInput?.click()"
              >
                {{ t('invitations.bulk.importCsv') }}
              </button>
              <input
                ref="csvInput"
                type="file"
                accept=".csv,text/csv"
                hidden
                @change="importCsv"
              />
              <button
                type="button"
                class="member-invitation-link text-brand-700 underline"
                @click="downloadTemplate"
              >
                {{ t('invitations.bulk.template') }}
              </button>
              <span class="text-xs text-ink-500">
                {{ t('invitations.bulk.csvHint') }}
              </span>
            </div>
            <div
              v-if="displayItems.length && !reinvite"
              class="member-invitation-summary"
              role="status"
            >
              <strong>{{
                t('invitations.bulk.parsed', { count: displayItems.length })
              }}</strong>
              <span
                v-for="category in validationCategories"
                :key="category.status"
                :class="`invite-count-${category.status}`"
              >
                {{
                  t(`invitations.bulk.categories.${category.status}`, {
                    count: category.items.length
                  })
                }}
              </span>
            </div>
            <div class="tenant-invitation-defaults">
              <BaseSelect
                v-model="form.role"
                :label="t('management.roles')"
                class="member-invitation-role"
              >
                <option value="member">{{ t('management.memberRole') }}</option>
                <option value="tenant_admin">
                  {{ t('management.tenantAdminRole') }}
                </option>
              </BaseSelect>
              <fieldset>
                <legend class="text-sm font-medium text-ink-700">
                  {{ t('management.memberGroups') }}
                </legend>
                <p
                  v-if="groupsLoading"
                  class="text-xs text-ink-500"
                  role="status"
                >
                  {{ t('common.loading') }}
                </p>
                <p v-else-if="groupsError" class="text-sm text-danger-700">
                  {{ t('invitations.groupsFailed') }}
                  <button
                    type="button"
                    class="member-invitation-link text-brand-700 underline"
                    @click="loadGroups"
                  >
                    {{ t('common.tryAgain') }}
                  </button>
                </p>
                <div v-else-if="groups.length" class="member-invitation-groups">
                  <label
                    v-for="group in groups"
                    :key="group.id"
                    class="text-sm text-ink-700"
                  >
                    <input
                      v-model="form.group_ids"
                      type="checkbox"
                      :value="group.id"
                      class="rounded border-line"
                    />
                    <span>{{ group.name }}</span>
                  </label>
                </div>
                <p v-else class="text-xs text-ink-500">
                  {{ t('management.noGroups') }}
                </p>
              </fieldset>
            </div>
          </template>
        </fieldset>
        <p v-if="!setupInvite && !result" class="text-xs text-ink-500">
          {{
            t(reinvite ? 'invitations.bulk.reinviteHint' : 'invitations.hint')
          }}
        </p>
        <p
          v-if="parsingError || importError"
          role="alert"
          class="text-sm text-danger-700"
        >
          {{ importError || parsingError }}
        </p>
        <p v-if="checking" class="text-sm text-ink-500" role="status">
          {{ t('invitations.bulk.checking') }}
        </p>
        <component
          v-if="!reinvite && !result && displayItems.length"
          :is="setupInvite || review ? 'div' : 'details'"
          class="space-y-3"
        >
          <summary
            v-if="!setupInvite && !review"
            class="member-invitation-link text-sm text-brand-700"
          >
            {{ t('invitations.bulk.validationDetails') }}
          </summary>
          <h3
            v-if="review"
            ref="reviewHeading"
            tabindex="-1"
            class="text-sm font-medium text-ink-700"
          >
            {{ t('invitations.bulk.confirm', { count: validCount }) }}
          </h3>
          <div v-for="{ status, items } in validationCategories" :key="status">
            <h3 class="text-sm font-medium text-ink-700">
              {{
                t(`invitations.bulk.categories.${status}`, {
                  count: items.length
                })
              }}
            </h3>
            <ul
              class="mt-1 max-h-40 space-y-1 overflow-auto text-sm text-ink-500"
            >
              <li v-for="item in items" :key="item.index" class="break-words">
                {{ item.email || t('invitations.bulk.emptyRow') }}
                <span v-if="item.reason">
                  · {{ reasonLabel(item.reason) }}</span
                >
                <span v-else> · {{ configurationLabel(item.index) }}</span>
              </li>
            </ul>
          </div>
        </component>
        <div v-if="result" class="space-y-3" role="status">
          <h3
            ref="resultHeading"
            tabindex="-1"
            class="text-sm font-medium text-ink-900"
          >
            {{ t('invitations.bulk.result', result) }}
          </h3>
          <ul class="max-h-96 space-y-2 overflow-auto text-sm">
            <li
              v-for="item in result.items"
              :key="item.index"
              class="break-words"
            >
              <span class="text-ink-700">{{ item.email }}</span> ·
              <span
                :class="
                  item.status === 'failed' ? 'text-danger-700' : 'text-ink-500'
                "
                >{{
                  item.reason
                    ? reasonLabel(item.reason)
                    : t('invitations.bulk.sent')
                }}</span
              >
            </li>
          </ul>
          <p class="text-sm text-ink-500">
            {{ t('invitations.bulk.recovery') }}
          </p>
        </div>
        <p v-if="error" role="alert" class="text-sm text-danger-700">
          {{ error }}
        </p>
      </div>
    </form>
    <template #footer>
      <div class="invite-drawer-actions flex flex-wrap justify-end gap-3">
        <BaseButton variant="outline" :disabled="saving" @click="close">{{
          t(result ? 'common.close' : 'common.cancel')
        }}</BaseButton>
        <BaseButton
          v-if="review && !result"
          variant="outline"
          :disabled="saving"
          @click="editDraft"
          >{{ t('invitations.bulk.edit') }}</BaseButton
        >
        <BaseButton
          v-if="!result"
          class="invite-drawer-submit"
          type="submit"
          form="tenant-invitation-form"
          :loading="saving"
          :disabled="!canSubmit"
        >
          {{
            reinvite
              ? t('invitations.bulk.reinvite')
              : review
                ? t('invitations.bulk.sendCount', { count: validCount })
                : t('invitations.bulk.review')
          }}
        </BaseButton>
      </div>
    </template>
  </BaseDrawer>
</template>

<script setup>
import { Mail } from '@lucide/vue'
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  getTenantGroups,
  previewTenantInvitations,
  bulkInviteTenantMembers,
  inviteTenantMember
} from '@/api/tenant'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import {
  classifyInvitationRows,
  invitationCsvTemplate,
  parseInvitationCsv,
  parseInvitationText
} from '@/utils/invitations'

const props = defineProps({
  show: Boolean,
  setupInvite: Boolean,
  reinvite: { type: Object, default: null }
})
const emit = defineEmits(['close', 'saved'])
const { t } = useI18n()
const form = reactive({ email: '', role: 'member', group_ids: [] })
const formElement = ref(null)
const setupEmail = ref(null)
const memberEmails = ref(null)
const importedFile = ref(null)
const csvInput = ref(null)
const reviewHeading = ref(null)
const resultHeading = ref(null)
const groups = ref([])
const groupsLoading = ref(false)
const groupsError = ref(false)
const saving = ref(false)
const checking = ref(false)
const error = ref('')
const conflict = ref(false)
const review = ref(null)
const result = ref(null)
const validation = ref(null)
const csvSource = ref('')
const csvName = ref('')
const importError = ref('')
const importing = ref(false)
const setupGroup = computed({
  get: () => form.group_ids[0] ?? '',
  set: (id) => {
    form.group_ids = id === '' ? [] : [Number(id)]
  }
})
let groupRequest = 0
let generation = 0
let drawerRequest = 0
let fileRequest = 0
let validationTimer = null

const parsed = computed(() => {
  try {
    const entries = csvSource.value
      ? parseInvitationCsv(csvSource.value, groups.value, form)
      : parseInvitationText(form.email, form)
    return {
      entries,
      error: entries.length > 100 ? t('invitations.bulk.tooMany') : ''
    }
  } catch (failure) {
    return { entries: [], error: t(`invitations.bulk.${failure.message}`) }
  }
})
const parsingError = computed(() => parsed.value.error)
const displayItems = computed(
  () =>
    review.value?.items ||
    validation.value?.items ||
    classifyInvitationRows(parsed.value.entries)
)
const validCount = computed(
  () => displayItems.value.filter((item) => item.status === 'valid').length
)
const validationCategories = computed(() =>
  ['valid', 'invalid', 'existing', 'duplicate']
    .map((status) => ({
      status,
      items: displayItems.value.filter((item) => item.status === status)
    }))
    .filter(({ items }) => items.length)
)
const canSubmit = computed(
  () =>
    !saving.value &&
    !conflict.value &&
    (!props.reinvite || (!groupsLoading.value && !groupsError.value)) &&
    !importing.value &&
    !parsingError.value &&
    !importError.value &&
    (props.reinvite
      ? parsed.value.entries.length === 1
      : review.value
        ? validCount.value > 0
        : parsed.value.entries.length > 0 && validCount.value > 0)
)

function invalidateValidation() {
  generation++
  clearTimeout(validationTimer)
  validation.value = null
  checking.value = false
}

async function loadGroups() {
  const request = ++groupRequest
  groupsLoading.value = true
  groupsError.value = false
  try {
    const data = await getTenantGroups()
    if (request === groupRequest && props.show)
      groups.value = data.results || []
  } catch {
    if (request === groupRequest && props.show) groupsError.value = true
  } finally {
    if (request === groupRequest) groupsLoading.value = false
  }
}

async function validateDraft() {
  if (
    !props.show ||
    review.value ||
    result.value ||
    parsingError.value ||
    !parsed.value.entries.length ||
    props.reinvite
  )
    return null
  const current = ++generation
  const entries = JSON.parse(JSON.stringify(parsed.value.entries))
  checking.value = true
  try {
    const data = await previewTenantInvitations({ entries })
    if (current !== generation || !props.show) return null
    validation.value = { ...data, entries }
    return validation.value
  } catch (failure) {
    if (current === generation)
      error.value = t(
        failure?.response?.status === 403
          ? 'invitations.bulk.authorityChanged'
          : 'invitations.bulk.validationFailed'
      )
    return null
  } finally {
    if (current === generation) checking.value = false
  }
}

async function submit() {
  if (!canSubmit.value || result.value || !formElement.value?.reportValidity())
    return
  const session = drawerRequest
  saving.value = true
  error.value = ''
  clearTimeout(validationTimer)
  try {
    if (props.reinvite) {
      const member = props.reinvite
      await inviteTenantMember({
        email: member.email,
        role: form.role,
        group_ids: [...form.group_ids],
        target_id: member.id,
        version: member.version
      })
      if (session !== drawerRequest || !props.show) return
      result.value = {
        sent: 1,
        skipped: 0,
        failed: 0,
        items: [{ index: 0, email: member.email, status: 'sent', reason: '' }]
      }
      emit('saved', { keepOpen: true })
      return
    }
    if (!review.value) {
      const data = await validateDraft()
      if (data?.counts.valid) review.value = data
      return
    }
    const current = generation
    const data = await bulkInviteTenantMembers({
      entries: review.value.entries,
      confirmation: review.value.confirmation
    })
    if (current !== generation || session !== drawerRequest || !props.show)
      return
    result.value = data
    emit('saved', { keepOpen: true })
  } catch (failure) {
    if (session !== drawerRequest || !props.show) return
    const data = failure?.response?.data?.data || failure?.response?.data || {}
    if (
      props.reinvite &&
      data.detail === 'INVITATION_DELIVERY_FAILED' &&
      data.member_id
    ) {
      result.value = {
        sent: 0,
        skipped: 0,
        failed: 1,
        items: [
          {
            index: 0,
            email: props.reinvite.email,
            status: 'failed',
            reason: 'delivery_failed'
          }
        ]
      }
      emit('saved', { keepOpen: true })
      return
    }
    conflict.value = [403, 409].includes(failure?.response?.status)
    error.value = t(
      failure?.response?.status === 409
        ? 'invitations.bulk.reviewExpired'
        : failure?.response?.status === 403
          ? 'invitations.bulk.authorityChanged'
          : 'invitations.failed'
    )
  } finally {
    if (session === drawerRequest) saving.value = false
  }
}

function editDraft() {
  conflict.value = false
  review.value = null
  error.value = ''
  invalidateValidation()
  validateDraft()
}

function close() {
  if (saving.value) return
  invalidateValidation()
  fileRequest++
  emit('close', conflict.value)
}

function clearCsv() {
  csvSource.value = ''
  csvName.value = ''
  importError.value = ''
  fileRequest++
  importing.value = false
}

async function importCsv(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file || saving.value || importing.value) return
  const current = ++fileRequest
  importing.value = true
  importError.value = ''
  try {
    if (file.size > 128 * 1024) throw new Error('fileTooLarge')
    const text = await file.text()
    if (current !== fileRequest || !props.show) return
    parseInvitationCsv(text, groups.value, form)
    csvSource.value = text
    csvName.value = file.name
  } catch (failure) {
    if (current === fileRequest && props.show) {
      const known = ['invalidCsv', 'emptyCsv', 'tooMany', 'fileTooLarge']
      importError.value = t(
        `invitations.bulk.${known.includes(failure.message) ? failure.message : 'importFailed'}`
      )
    }
  } finally {
    if (current === fileRequest) importing.value = false
  }
}

function downloadTemplate() {
  const url = URL.createObjectURL(
    new Blob([invitationCsvTemplate()], { type: 'text/csv;charset=utf-8' })
  )
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = 'member-invitations.csv'
  anchor.click()
  URL.revokeObjectURL(url)
}

function reasonLabel(reason) {
  const known = [
    'review_changed',
    'invalid_email',
    'invalid_role',
    'invalid_groups',
    'duplicate',
    'email_unavailable',
    'rate_limited',
    'delivery_failed',
    'authority_changed'
  ]
  return t(
    known.includes(reason)
      ? `invitations.bulk.reasons.${reason}`
      : 'invitations.failed'
  )
}

function configurationLabel(index) {
  const entry = (review.value?.entries || parsed.value.entries)[index]
  if (!entry) return ''
  const role = t(
    entry.role === 'tenant_admin'
      ? 'management.tenantAdminRole'
      : 'management.memberRole'
  )
  const names = entry.group_ids
    .map((id) => groups.value.find((group) => group.id === id)?.name)
    .filter(Boolean)
  return names.length ? `${role} · ${names.join(' / ')}` : role
}

watch(
  [review, result],
  ([nextReview, nextResult], [previousReview]) => {
    if (!props.show) return
    if (nextResult) resultHeading.value?.focus()
    else if (nextReview) reviewHeading.value?.focus()
    else if (previousReview)
      (setupEmail.value || memberEmails.value || importedFile.value)?.focus()
  },
  { flush: 'post' }
)

watch(
  () => [JSON.stringify(parsed.value.entries), props.show],
  () => {
    if (review.value || result.value) return
    invalidateValidation()
    error.value = ''
    if (
      props.show &&
      !props.reinvite &&
      parsed.value.entries.length &&
      !parsingError.value
    )
      validationTimer = setTimeout(validateDraft, 400)
  }
)

watch(
  () => [props.show, props.reinvite],
  ([show]) => {
    drawerRequest++
    saving.value = false
    invalidateValidation()
    fileRequest++
    importing.value = false
    if (!show) {
      groupRequest++
      return
    }
    Object.assign(form, {
      email: props.reinvite?.email || '',
      role: props.reinvite?.role || 'member',
      group_ids: props.reinvite?.groups?.map((group) => group.id) || []
    })
    review.value = null
    result.value = null
    error.value = ''
    conflict.value = false
    importError.value = ''
    csvSource.value = ''
    csvName.value = ''
    groups.value = []
    loadGroups()
  },
  { immediate: true }
)

onBeforeUnmount(() => {
  drawerRequest++
  invalidateValidation()
  groupRequest++
  fileRequest++
})
</script>

<style scoped>
:global(:root:has(.layout-admin) .tenant-invitation-drawer[data-drawer-panel]) {
  max-width: 620px;
  border-radius: 0;
}

:global(:root[data-theme='dark'] .tenant-invitation-drawer) {
  --sl-form-bg: var(--sl-bg-surface);
}

:global(
  :root[data-theme='dark'] .tenant-invitation-drawer button[role='combobox']
) {
  border-color: var(--sl-border-strong);
}

:global(.member-invitation-drawer[data-drawer-panel]) {
  border-inline-start: 1px solid var(--sl-border-default);
}
:global(.member-invitation-drawer [data-drawer-header]) {
  padding: 16px 20px;
}
:global(.member-invitation-drawer [data-drawer-header] h2) {
  font-size: 15px;
  font-weight: 700;
}
:global(.member-invitation-drawer [data-drawer-header] button) {
  display: grid;
  width: 30px;
  height: 30px;
  place-items: center;
  padding: 0;
}
:global(.member-invitation-drawer [data-drawer-header] button svg) {
  width: 16px;
  height: 16px;
}
:global(.member-invitation-drawer [data-drawer-body]) {
  padding: 18px 20px 20px;
}
:global(.member-invitation-drawer [data-drawer-footer]) {
  padding: 14px 20px;
  background: var(--sl-bg-surface);
}

.member-invitation-title {
  display: flex;
  align-items: center;
  gap: 6px;
}
.member-invitation-fields {
  display: grid;
  min-width: 0;
  gap: 14px;
  overflow-wrap: anywhere;
}
.member-invitation-emails {
  display: block;
  min-height: 110px;
  height: 110px;
  border-radius: 8px;
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 12.5px;
}
.member-invitation-csv {
  margin-top: -6px;
  font-size: 12.5px;
  line-height: 1.65;
}
.member-invitation-csv button {
  margin-inline-end: 8px;
}
.member-invitation-link {
  cursor: pointer;
}
.member-invitation-link:disabled {
  cursor: default;
  opacity: 0.65;
}
.member-invitation-link:focus-within {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}
.member-invitation-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  padding: 12px 14px;
  border-radius: 6px;
  background: var(--sl-bg-hover);
  color: var(--sl-text-secondary);
  font-size: 12.5px;
  line-height: 1.65;
}
.invite-count-valid {
  @apply text-success-700;
}
.invite-count-invalid {
  @apply text-danger-700;
}
.invite-count-existing {
  @apply text-warning-700;
}
.tenant-invitation-defaults {
  display: grid;
  align-items: start;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.tenant-invitation-defaults > fieldset {
  min-width: 0;
}
.member-invitation-role :deep(button[role='combobox']) {
  height: 34px;
  border-radius: 8px;
  box-shadow: none;
}
.member-invitation-groups {
  display: grid;
  max-height: 160px;
  overflow: auto;
  margin-top: 4px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 8px;
  padding: 0 10px;
}
.member-invitation-groups label {
  display: flex;
  min-height: 32px;
  align-items: center;
  gap: 8px;
}
.member-invitation-groups input {
  width: 16px;
  height: 16px;
  flex: none;
}
.member-invitation-drawer .invite-drawer-actions {
  gap: 8px;
}
.member-invitation-drawer .invite-drawer-actions :deep([data-ui-button]) {
  min-height: 34px;
  height: 34px;
  border-radius: 8px;
  padding-inline: 14px;
  font-size: 13px;
}

@media (max-width: 820px) {
  :global(
    :root:has(.layout-admin) .member-invitation-drawer[data-drawer-panel]
  ) {
    max-width: 100%;
    border-inline-start: 0;
  }
  :global(.member-invitation-drawer [data-drawer-footer]) {
    padding-block: 4px;
  }
  .tenant-invitation-defaults {
    grid-template-columns: minmax(0, 1fr);
  }
  .member-invitation-drawer .invite-drawer-actions {
    reading-flow: flex-visual;
  }
  .member-invitation-role :deep(button[role='combobox']) {
    height: 42px;
  }
  .member-invitation-drawer .invite-drawer-actions :deep([data-ui-button]) {
    min-height: 44px;
    height: auto;
    flex: 1 1 0;
  }
  .member-invitation-drawer
    .invite-drawer-actions
    :deep(.invite-drawer-submit) {
    order: -1;
    flex-basis: 100%;
  }
}

@media (max-width: 820px) and (any-pointer: coarse) {
  :global(.member-invitation-drawer [data-drawer-header]) {
    padding-block: 9px;
  }
  :global(.member-invitation-drawer [data-drawer-header] button) {
    width: 44px;
    height: 44px;
  }
  .member-invitation-groups label,
  .member-invitation-csv .member-invitation-link,
  .member-invitation-role :deep(button) {
    min-height: 44px;
  }
  .member-invitation-csv .member-invitation-link {
    display: inline-flex;
    align-items: center;
  }
}
</style>
