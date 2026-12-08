<template>
  <section
    class="settings-group-card space-y-4 border border-line p-4"
    aria-labelledby="registration-policy-title"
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
        :disabled="disabled"
      >
        <option v-for="option in modes" :key="option" :value="option">
          {{ t(`platformRegistration.mode.${option}`) }}
        </option>
      </BaseSelect>
      <template v-if="mode === 'join_tenant'">
        <BaseSelect
          v-model="tenantUuid"
          :label="t('platformRegistration.tenant')"
          :disabled="disabled || tenantsLoading || tenantsError"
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
        <div class="space-y-1">
          <label
            class="flex min-h-11 items-center gap-2 text-sm font-medium text-theme"
          >
            <input
              v-model="allowAllDomains"
              :disabled="disabled"
              type="checkbox"
              aria-describedby="registration-all-domains-help"
              class="h-4 w-4 shrink-0 rounded border-line text-brand-600 focus:ring-brand-500"
            />
            {{ t('platformRegistration.allowAllDomains') }}
          </label>
          <p id="registration-all-domains-help" class="text-sm text-ink-500">
            {{ t('platformRegistration.allowAllDomainsHelp') }}
          </p>
        </div>
        <div v-if="!allowAllDomains" class="space-y-1.5">
          <label
            for="registration-domains"
            class="block text-sm font-medium text-theme"
          >
            {{ t('platformRegistration.domains') }}
          </label>
          <textarea
            id="registration-domains"
            v-model="domainsText"
            :disabled="disabled"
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
    <p
      v-if="hasChanges && !canSave && !tenantsLoading && !tenantsError"
      class="text-sm text-danger-700"
      role="status"
    >
      {{
        t(
          allowAllDomains
            ? 'platformRegistration.chooseTenant'
            : 'platformRegistration.incomplete'
        )
      }}
    </p>
  </section>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { getPlatformTenants } from '@/api/platform'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'

const props = defineProps({
  value: { type: Object, default: null },
  disabled: Boolean
})
const { t } = useI18n()
const modes = ['invite_only', 'create_tenant', 'join_tenant']
const mode = ref('invite_only')
const tenantUuid = ref('')
const domainsText = ref('')
const allowAllDomains = ref(false)
const tenants = ref([])
const tenantsLoading = ref(false)
const tenantsLoaded = ref(false)
const tenantsError = ref(false)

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
        ...(allowAllDomains.value
          ? {
              allow_all_domains: true,
              allowed_domains: props.value?.allowed_domains ?? []
            }
          : { allowed_domains: domains.value })
      }
    : { mode: mode.value }
)
const hasChanges = computed(() => {
  const previous = props.value
  return (
    payload.value.mode !== (previous?.mode || 'invite_only') ||
    (mode.value === 'join_tenant' &&
      (tenantUuid.value !== previous?.tenant_uuid ||
        allowAllDomains.value !== (previous?.allow_all_domains === true) ||
        (!allowAllDomains.value &&
          domains.value.join(',') !==
            (previous?.allowed_domains ?? []).join(','))))
  )
})
const canSave = computed(
  () =>
    hasChanges.value &&
    (mode.value !== 'join_tenant' ||
      (activeTenant.value &&
        (allowAllDomains.value ||
          (domains.value.length > 0 && domains.value.length <= 100))))
)

function reset() {
  const value = props.value
  mode.value = modes.includes(value?.mode) ? value.mode : 'invite_only'
  tenantUuid.value = value?.tenant_uuid ?? ''
  domainsText.value = (value?.allowed_domains ?? []).join('\n')
  allowAllDomains.value = value?.allow_all_domains === true
}

watch(() => props.value, reset, { immediate: true })

watch(
  mode,
  (value) => {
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

defineExpose({ hasChanges, canSave, payload, reset })
</script>
