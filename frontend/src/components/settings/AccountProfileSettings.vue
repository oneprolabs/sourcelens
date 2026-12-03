<template>
  <div class="account-profile-summary flex min-w-0 items-center gap-3.5">
    <div
      aria-hidden="true"
      class="account-profile-avatar flex size-10 shrink-0 items-center justify-center rounded-full text-sm font-semibold"
    >
      {{ displayName.trim().charAt(0).toUpperCase() || 'U' }}
    </div>
    <div class="min-w-0">
      <p
        class="truncate text-[15px] font-bold leading-5 text-theme"
        :title="displayName"
      >
        {{ displayName }}
      </p>
      <p
        v-if="accountSubtitle"
        class="truncate text-[13px] text-theme-muted"
        :title="accountSubtitle"
      >
        {{ accountSubtitle }}
      </p>
    </div>
  </div>

  <form
    class="account-profile-form space-y-3.5"
    :aria-busy="saving"
    @submit.prevent="save"
  >
    <fieldset
      :disabled="saving"
      class="account-fields grid min-w-0 gap-3.5 min-[821px]:grid-cols-2"
    >
      <div class="account-field">
        <label for="settings-display-name">{{
          t('settings.modal.displayName')
        }}</label>
        <input
          id="settings-display-name"
          v-model.trim="draft.nickname"
          class="account-input"
          type="text"
          autocomplete="nickname"
          maxlength="30"
          :placeholder="defaultName"
        />
      </div>
      <div class="account-field">
        <label for="settings-account-email">{{
          t('settings.modal.email')
        }}</label>
        <input
          id="settings-account-email"
          class="account-input"
          type="text"
          readonly
          aria-describedby="settings-account-email-description"
          :value="account?.email || t('settings.modal.noEmail')"
          :title="account?.email"
        />
        <p
          id="settings-account-email-description"
          class="text-[11.5px] leading-normal text-theme-subtle"
        >
          {{ t('settings.modal.readOnlyEmail') }}
        </p>
      </div>
      <div class="account-field">
        <label for="settings-account-language">{{
          t('settings.modal.language')
        }}</label>
        <BaseSelect
          id="settings-account-language"
          v-model="draft.language"
          :disabled="saving"
        >
          <option
            v-for="language in languages"
            :key="language.value"
            :value="language.value"
          >
            {{ language.label }}
          </option>
        </BaseSelect>
      </div>
      <div class="account-field">
        <label for="settings-account-timezone">{{
          t('settings.modal.timezone')
        }}</label>
        <BaseSelect
          id="settings-account-timezone"
          v-model="draft.timezone"
          :disabled="saving"
        >
          <option v-for="zone in timezones" :key="zone" :value="zone">
            {{
              zone === 'Asia/Shanghai'
                ? t('settings.modal.timezoneShanghai')
                : zone
            }}
          </option>
        </BaseSelect>
      </div>
    </fieldset>

    <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
      <BaseButton
        type="submit"
        class="account-profile-save"
        :aria-disabled="saving || !hasChanges"
      >
        {{ t(saving ? 'common.saving' : 'common.save') }}
      </BaseButton>
      <p v-if="result === 'error'" class="text-xs text-danger-700" role="alert">
        {{ t('settings.modal.profileSaveFailed') }}
      </p>
      <p
        v-else-if="result === 'saved'"
        class="text-xs text-theme-muted"
        role="status"
      >
        {{ t('settings.modal.profileSaved') }}
      </p>
    </div>
  </form>
  <AccountClosureSettings
    v-if="
      account?.tenant_role &&
      account?.email &&
      !account?.is_staff &&
      !account?.is_superuser &&
      account?.platform_role !== 'super_admin'
    "
    :email="account.email"
  />
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import AccountClosureSettings from '@/components/settings/AccountClosureSettings.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import { usePreferencesStore } from '@/store/preferences'
import { useUserStore } from '@/store/user'
import { getUiLanguageOptions } from '@/utils/languages'

const { locale, t } = useI18n()
const userStore = useUserStore()
const preferences = usePreferencesStore()
const account = computed(() => userStore.userInfo)
const defaultName = computed(() =>
  account.value?.first_name
    ? [account.value.first_name, account.value.last_name]
        .filter(Boolean)
        .join(' ')
        .trim()
    : account.value?.username || ''
)
const displayName = computed(
  () => account.value?.display_name || defaultName.value
)
const accountSubtitle = computed(() => {
  const username = account.value?.username
  return username && username !== displayName.value
    ? `@${username}`
    : account.value?.email
})
const languages = getUiLanguageOptions()
const saved = computed(() => ({
  nickname: account.value?.profile?.nickname || '',
  language: locale.value,
  timezone:
    account.value?.profile?.timezone || preferences.currentTimezone || 'UTC'
}))
const draft = reactive({ ...saved.value })
const availableTimezones = Intl.supportedValuesOf?.('timeZone') || []
const timezones = computed(() => [
  ...new Set([
    'Asia/Shanghai',
    'UTC',
    saved.value.timezone,
    ...availableTimezones
  ])
])
const patch = computed(() =>
  Object.fromEntries(
    Object.entries(draft)
      .filter(([key, value]) => value !== saved.value[key])
      .map(([key, value]) => [`profile_${key}`, value])
  )
)
const hasChanges = computed(() => Object.keys(patch.value).length > 0)
const saving = ref(false)
const result = ref('')

watch(saved, (next, previous) => {
  for (const key of Object.keys(draft)) {
    if (draft[key] === previous[key]) draft[key] = next[key]
  }
})

watch(hasChanges, (changed) => {
  if (changed && result.value === 'saved') result.value = ''
})

async function save() {
  if (saving.value || !hasChanges.value) return
  const updates = patch.value
  saving.value = true
  result.value = ''
  try {
    const updatedAccount = await userStore.updateProfile(updates)
    if (updates.profile_timezone)
      preferences.setTimezone(updatedAccount.profile.timezone)
    if (updates.profile_language)
      await preferences.setLanguage(updatedAccount.profile.language)
    Object.assign(draft, saved.value)
    result.value = 'saved'
  } catch {
    result.value = 'error'
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.account-profile-avatar {
  background: var(--settings-accent);
  color: var(--sl-on-accent);
}

.account-field {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 6px;
}

.account-field label {
  color: var(--sl-text-secondary);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
}

.account-input {
  width: 100%;
  min-width: 0;
  height: 34px;
  padding-inline: 10px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 10px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
  font-size: 13px;
}

.account-field :deep(.sl-dropdown-trigger) {
  font-size: 13px;
}

.account-input::placeholder {
  color: var(--sl-text-secondary);
}

.account-input:focus-visible {
  outline: 2px solid var(--settings-accent);
  outline-offset: 1px;
}

.account-input[readonly] {
  overflow: hidden;
  border-style: dashed;
  background: var(--sl-bg-canvas);
  color: var(--sl-text-muted);
  text-overflow: ellipsis;
}

.account-profile-save[aria-disabled='true'] {
  opacity: 0.6;
}

@media (max-width: 820px) {
  .account-input {
    height: 42px;
    font-size: 15px;
  }

  .account-field :deep(.sl-dropdown-trigger) {
    font-size: 15px;
  }
}

@media (max-width: 820px), (pointer: coarse) {
  .account-profile-save {
    min-height: 44px;
  }
}
</style>
