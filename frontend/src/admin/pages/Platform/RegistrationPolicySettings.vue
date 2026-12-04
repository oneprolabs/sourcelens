<template>
  <form
    class="settings-group-card space-y-4 border border-line p-4"
    aria-labelledby="registration-policy-title"
    @submit.prevent="save"
  >
    <div>
      <h3
        id="registration-policy-title"
        class="text-sm font-semibold text-ink-900"
      >
        {{ t('platformRegistration.title') }}
      </h3>
      <p class="mt-1 text-sm text-ink-500">
        {{ t('platformRegistration.description') }}
      </p>
    </div>
    <div class="max-w-lg space-y-4">
      <BaseSelect
        v-model="mode"
        :label="t('platformRegistration.strategy')"
        :help="t(`platformRegistration.explanation.${mode}`)"
        :disabled="saving"
      >
        <option v-for="option in modes" :key="option" :value="option">
          {{ t(`platformRegistration.mode.${option}`) }}
        </option>
      </BaseSelect>
      <template v-if="mode === 'join_tenant'">
        <BaseSelect
          v-model="tenantUuid"
          :label="t('platformRegistration.tenant')"
          :disabled="saving || tenantsLoading || tenantsError"
          :help="
            tenantMissing ? t('platformRegistration.tenantMissing') : undefined
          "
          required
        >
          <option value="">{{ t('platformRegistration.chooseTenant') }}</option>
          <option v-if="tenantMissing" :value="tenantUuid" disabled>
            {{ t('platformRegistration.tenantMissing') }}
          </option>
          <option
            v-for="tenant in tenants"
            :key="tenant.uuid"
            :value="tenant.uuid"
          >
            {{ tenant.name }} ({{ tenant.slug }})
          </option>
        </BaseSelect>
        <div v-if="tenantsError" class="flex items-center gap-3" role="alert">
          <span class="text-sm text-danger-700">{{
            t('platformRegistration.tenantsFailed')
          }}</span>
          <BaseButton size="sm" variant="outline" @click="loadTenants">{{
            t('common.tryAgain')
          }}</BaseButton>
        </div>
        <div class="space-y-1.5">
          <label
            for="registration-domains"
            class="block text-sm font-medium text-theme"
          >
            {{ t('platformRegistration.domains') }}
          </label>
          <textarea
            id="registration-domains"
            v-model="domainsText"
            :disabled="saving"
            aria-describedby="registration-domains-help"
            class="w-full rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink-900"
            placeholder="example.org"
            rows="3"
            required
          />
          <p id="registration-domains-help" class="text-sm text-ink-500">
            {{ t('platformRegistration.domainsHelp') }}
          </p>
        </div>
      </template>
    </div>
    <p v-if="saveError" class="text-sm text-danger-700" role="alert">
      {{ t(`platformRegistration.${saveError}`) }}
    </p>
    <BaseButton
      type="submit"
      size="sm"
      :disabled="!canSave || saving"
      :loading="saving"
    >
      {{ t('platformRegistration.save') }}
    </BaseButton>
  </form>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { updateGlobalSetting } from '@/api/lens'
import { getPlatformTenants } from '@/api/platform'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import { useToast } from '@/composables/useToast'

const props = defineProps({ value: { type: Object, default: null } })
const emit = defineEmits(['saved'])
const { t } = useI18n()
const { showSuccess } = useToast()
const modes = ['invite_only', 'create_tenant', 'join_tenant']
const mode = ref('invite_only')
const tenantUuid = ref('')
const domainsText = ref('')
const tenants = ref([])
const tenantsLoading = ref(false)
const tenantsLoaded = ref(false)
const tenantsError = ref(false)
const saving = ref(false)
const saveError = ref(null)

const domains = computed(() => [
  ...new Set(
    domainsText.value
      .toLowerCase()
      .split(/[,，\s]+/)
      .filter(Boolean)
  )
])
const activeTenant = computed(() =>
  tenants.value.some((tenant) => tenant.uuid === tenantUuid.value)
)
const tenantMissing = computed(
  () => tenantsLoaded.value && Boolean(tenantUuid.value) && !activeTenant.value
)
const payload = computed(() =>
  mode.value === 'join_tenant'
    ? {
        mode: mode.value,
        tenant_uuid: tenantUuid.value,
        allowed_domains: domains.value
      }
    : { mode: mode.value }
)
const hasChanges = computed(() => {
  const previous = props.value
  return (
    payload.value.mode !== (previous?.mode || 'invite_only') ||
    (mode.value === 'join_tenant' &&
      (tenantUuid.value !== previous?.tenant_uuid ||
        domains.value.join(',') !==
          (previous?.allowed_domains ?? []).join(',')))
  )
})
const canSave = computed(
  () =>
    hasChanges.value &&
    (mode.value !== 'join_tenant' ||
      (activeTenant.value &&
        domains.value.length > 0 &&
        domains.value.length <= 100))
)

watch(
  () => props.value,
  (value) => {
    mode.value = modes.includes(value?.mode) ? value.mode : 'invite_only'
    tenantUuid.value = value?.tenant_uuid ?? ''
    domainsText.value = (value?.allowed_domains ?? []).join('\n')
  },
  { immediate: true }
)

watch(
  mode,
  (value) => {
    saveError.value = null
    if (value === 'join_tenant' && !tenantsLoaded.value) void loadTenants()
  },
  { immediate: true }
)

async function loadTenants() {
  if (tenantsLoading.value) return
  tenantsLoading.value = true
  tenantsError.value = false
  try {
    const data = await getPlatformTenants({ status: 'active' })
    tenants.value = data?.results ?? []
    tenantsLoaded.value = true
  } catch {
    tenantsError.value = true
  } finally {
    tenantsLoading.value = false
  }
}

async function save() {
  if (!canSave.value || saving.value) return
  saving.value = true
  saveError.value = null
  try {
    const setting = await updateGlobalSetting('auth.registration_policy', {
      value: payload.value
    })
    emit('saved', setting)
    showSuccess(t('platformRegistration.saved'))
  } catch (error) {
    saveError.value = error?.response?.status === 400 ? 'invalid' : 'saveFailed'
  } finally {
    saving.value = false
  }
}
</script>
