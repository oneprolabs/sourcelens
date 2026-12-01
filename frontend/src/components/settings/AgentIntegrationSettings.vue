<template>
  <div class="space-y-3.5">
    <div class="agent-integration-banner">
      <Info :size="16" aria-hidden="true" />
      <p>{{ t('settings.modal.agentIntegrationDesc') }}</p>
    </div>

    <div class="space-y-3.5">
      <div class="space-y-1">
        <label
          for="agent-integration-description"
          class="block text-[13px] font-semibold text-theme"
        >
          {{ t('settings.modal.agentIntegrationDescription') }}
        </label>
        <input
          id="agent-integration-description"
          v-model="description"
          type="text"
          maxlength="200"
          :placeholder="
            t('settings.modal.agentIntegrationDescriptionPlaceholder')
          "
          class="agent-integration-input w-full rounded-[10px] border border-line bg-surface px-2.5 text-[13px] text-theme placeholder:text-theme-muted focus:outline-none focus:ring-2 focus:ring-primary-500/20"
        />
      </div>
      <div
        class="flex flex-col gap-2 min-[480px]:flex-row min-[480px]:items-center min-[480px]:justify-between min-[480px]:gap-3"
      >
        <div class="min-w-0">
          <label
            for="agent-integration-validity"
            class="block text-[13px] font-semibold text-theme"
          >
            {{ t('settings.modal.agentIntegrationValidity') }}
          </label>
          <p
            id="agent-integration-validity-help"
            class="mt-1 text-xs leading-5 text-theme-muted"
          >
            {{ t('settings.modal.agentIntegrationValidityDesc') }}
          </p>
        </div>
        <BaseSelect
          id="agent-integration-validity"
          v-model="lifetimeMonths"
          class="w-full shrink-0 min-[480px]:w-40"
          :full-width="false"
          :menu-min-width="160"
          :aria-label="t('settings.modal.agentIntegrationValidity')"
          aria-describedby="agent-integration-validity-help"
        >
          <option
            v-for="option in validityOptions"
            :key="option.value"
            :value="option.value"
          >
            {{ option.label }}
          </option>
        </BaseSelect>
      </div>

      <div class="space-y-2">
        <div class="min-w-0">
          <h3 class="text-[13px] font-semibold text-theme">
            {{ t('settings.modal.agentIntegrationPromptTitle') }}
          </h3>
          <p class="mt-1 text-xs leading-5 text-theme-muted">
            {{ t('settings.modal.agentIntegrationPromptDesc') }}
          </p>
        </div>
        <button
          type="button"
          :aria-disabled="generating"
          class="agent-integration-generate rounded-[10px] border border-line px-3 text-xs font-medium text-theme-secondary transition-colors hover:bg-surface-hover hover:text-theme aria-disabled:cursor-wait aria-disabled:opacity-60"
          @click="generatePrompt"
        >
          {{ actionLabel }}
        </button>
      </div>

      <div v-if="prompt" class="space-y-2">
        <div
          class="flex flex-wrap items-center justify-between gap-2 text-xs text-theme-muted"
        >
          <span>{{ validityText }}</span>
          <button
            type="button"
            class="agent-integration-copy rounded-[10px] border border-line px-3 font-medium text-theme-secondary transition-colors hover:bg-surface-hover hover:text-theme"
            @click="copyPrompt"
          >
            {{
              copied
                ? t('settings.modal.agentIntegrationCopied')
                : t('settings.modal.agentIntegrationCopy')
            }}
          </button>
        </div>
        <pre
          class="agent-integration-code max-h-56 overflow-auto whitespace-pre-wrap break-words rounded-[10px] border px-[13px] py-[11px] font-mono text-xs leading-[1.7] text-theme-secondary"
          tabindex="0"
          :aria-label="t('settings.modal.agentIntegrationPromptTitle')"
          >{{ prompt }}</pre
        >
      </div>
    </div>

    <AgentTokenList ref="tokenList" @revoked="handleRevoked" />
  </div>
</template>

<script setup>
import { Info } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { generateAgentToken } from '@/api/auth'
import AgentTokenList from '@/components/settings/AgentTokenList.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import { useToast } from '@/composables/useToast'
import { extractResponseData } from '@/utils/api'
import { copyToClipboard } from '@/utils/clipboard'
import { publicBaseUrl } from '@/utils/lens'

const { t, locale } = useI18n()
const { showError } = useToast()

const issuedToken = ref(null)
const generating = ref(false)
const copied = ref(false)
const lifetimeMonths = ref(1)
const description = ref('')
const tokenList = ref(null)

const validityOptions = computed(() => [
  ...[1, 3, 6].map((months) => ({
    value: months,
    label: t('settings.modal.agentIntegrationValidityMonths', { months })
  })),
  { value: 0, label: t('settings.modal.agentIntegrationNeverExpires') }
])

const actionLabel = computed(() => {
  if (generating.value) return t('settings.modal.agentIntegrationGenerating')
  if (prompt.value) return t('settings.modal.agentIntegrationRegenerate')
  return t('settings.modal.agentIntegrationGenerate')
})

const validityText = computed(() =>
  issuedToken.value?.expires_at == null
    ? t('settings.modal.agentIntegrationNeverExpires')
    : t('settings.modal.agentIntegrationExpires', {
        date: new Date(issuedToken.value.expires_at * 1000).toLocaleDateString(
          locale.value
        )
      })
)

const prompt = computed(() =>
  issuedToken.value
    ? t('settings.modal.agentIntegrationPrompt', {
        url: publicBaseUrl(),
        token: issuedToken.value.access,
        validity: validityText.value
      })
    : ''
)

async function generatePrompt() {
  if (generating.value) return
  generating.value = true
  try {
    issuedToken.value = extractResponseData(
      await generateAgentToken(lifetimeMonths.value, description.value.trim())
    )
    copied.value = false
    await tokenList.value?.refresh()
  } catch {
    showError(() => t('settings.modal.agentIntegrationFailed'))
  } finally {
    generating.value = false
  }
}

function handleRevoked(id) {
  if (issuedToken.value?.id === id) {
    issuedToken.value = null
    copied.value = false
  }
}

async function copyPrompt() {
  if (await copyToClipboard(prompt.value)) {
    copied.value = true
    window.setTimeout(() => {
      copied.value = false
    }, 2400)
    return
  }
  showError(() => t('settings.modal.agentIntegrationCopyFailed'))
}
</script>

<style scoped>
.agent-integration-banner {
  --agent-integration-info: #3b78d8;
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid
    color-mix(in srgb, var(--agent-integration-info) 22%, transparent);
  border-radius: 8px;
  background: #e8f0fd;
  color: var(--agent-integration-info);
  font-size: 12.5px;
  line-height: 1.55;
}

.agent-integration-banner svg {
  flex: none;
  margin-top: 2px;
}

.agent-integration-banner p {
  color: var(--agent-integration-info-text, #2d68c4);
}

.agent-integration-input,
.agent-integration-generate,
.agent-integration-copy {
  min-height: 34px;
}

.agent-integration-code {
  border-color: #e8e8ec;
  background: #ebebee;
}

:global(:root[data-theme='dark'] .agent-integration-banner) {
  --agent-integration-info: #7fb0f5;
  --agent-integration-info-text: var(--agent-integration-info);
  background: color-mix(in srgb, var(--agent-integration-info) 14%, #222329);
}

:global(:root[data-theme='dark'] .agent-integration-code) {
  border-color: #2e3036;
  background: #151619;
}

@media (max-width: 820px), (pointer: coarse) {
  .agent-integration-input,
  .agent-integration-generate,
  .agent-integration-copy {
    min-height: 44px;
  }
}
</style>
