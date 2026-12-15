<template>
  <div
    class="onboarding"
    :class="{
      'onboarding-visitor': variant === 'visitor',
      'onboarding-error': variant === 'error',
      'onboarding-guide': variant === 'admin'
    }"
  >
    <div
      v-if="variant === 'admin'"
      class="onboarding-card onboarding-card-wide"
    >
      <div class="onboarding-badge badge-admin">
        <svg
          class="guide-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <rect x="5" y="8" width="14" height="11" rx="3" />
          <path d="M12 4v4M9 13h.01M15 13h.01" />
        </svg>
      </div>
      <h1 ref="guideTitle" class="onboarding-title" tabindex="-1">
        {{ t('lens.onboarding.title') }}
      </h1>
      <p class="onboarding-subtitle">{{ t('lens.onboarding.subtitle') }}</p>
      <ModelSetupNotice class="model-setup" />

      <div class="steps">
        <button class="step" type="button" @click="goSources">
          <span class="step-num">STEP 1</span>
          <div class="step-icon">
            <svg
              class="step-svg"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <ellipse cx="12" cy="6" rx="7" ry="3" />
              <path
                d="M5 6v6c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12v6c0 1.7 3.1 3 7 3s7-1.3 7-3v-6"
              />
            </svg>
          </div>
          <div class="step-title">{{ t('lens.onboarding.step1Title') }}</div>
          <div class="step-desc">{{ t('lens.onboarding.step1Desc') }}</div>
        </button>

        <button class="step" type="button" @click="goConsole">
          <span class="step-num">STEP 2</span>
          <div class="step-icon">
            <svg
              class="step-svg"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <rect x="5" y="8" width="14" height="11" rx="3" />
              <path d="M12 4v4M9 13h.01M15 13h.01" />
            </svg>
          </div>
          <div class="step-title">{{ t('lens.onboarding.step2Title') }}</div>
          <div class="step-desc">{{ t('lens.onboarding.step2Desc') }}</div>
        </button>

        <button class="step" type="button" @click="goChat">
          <span class="step-num">STEP 3</span>
          <div class="step-icon">
            <svg
              class="step-svg"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <path d="M4 5h16v11H9l-5 4z" />
            </svg>
          </div>
          <div class="step-title">{{ t('lens.onboarding.step3Title') }}</div>
          <div class="step-desc">{{ t('lens.onboarding.step3Desc') }}</div>
        </button>
      </div>

      <div class="onboarding-cta">
        <BaseButton variant="primary" size="lg" @click="goConsole">
          <svg
            class="shrink-0"
            width="14"
            height="14"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            aria-hidden="true"
          >
            <path d="M12 5v14M5 12h14" />
          </svg>
          {{ t('lens.onboarding.enterConsole') }}
        </BaseButton>
      </div>
    </div>

    <div
      v-else-if="variant === 'visitor'"
      class="onboarding-card visitor-empty"
    >
      <div class="onboarding-badge badge-visitor">
        <svg
          width="22"
          height="22"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <rect x="5" y="8" width="14" height="11" rx="3" />
          <path d="M12 4v4M9 13h.01M15 13h.01" />
        </svg>
      </div>
      <h1 class="onboarding-title">{{ t('lens.onboarding.visitorTitle') }}</h1>
      <p class="onboarding-subtitle">
        {{ t('lens.onboarding.homeVisitorSubtitle') }}
      </p>
      <ModelSetupNotice class="model-setup" />
      <div v-if="refreshable" class="empty-actions">
        <button
          ref="refreshButton"
          type="button"
          class="assistant-refresh visitor-refresh"
          :aria-disabled="refreshing"
          @click="!refreshing && $emit('refresh')"
        >
          {{ t('lens.onboarding.refresh') }}
        </button>
        <span class="sr-only" role="status">
          {{ refreshing ? t('common.loading') : '' }}
        </span>
      </div>
    </div>

    <div v-else class="onboarding-card error-empty">
      <div class="onboarding-badge badge-error">
        <svg
          width="22"
          height="22"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M12 4 2.5 20h19zM12 10v4M12 17h.01" />
        </svg>
      </div>
      <h1 class="onboarding-title">{{ t('lens.onboarding.errorTitle') }}</h1>
      <p class="onboarding-subtitle" role="alert">
        {{ t('lens.onboarding.errorSubtitle') }}
      </p>
      <p v-if="errorStatus" class="error-code">HTTP {{ errorStatus }}</p>
      <div class="empty-actions">
        <button
          ref="refreshButton"
          type="button"
          class="assistant-refresh error-retry"
          :aria-disabled="refreshing"
          @click="!refreshing && $emit('refresh')"
        >
          <svg
            width="14"
            height="14"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <path
              d="M20 11a8 8 0 0 0-14-4L4 9M4 4v5h5M4 13a8 8 0 0 0 14 4l2-2M20 20v-5h-5"
            />
          </svg>
          {{ t('lens.onboarding.retry') }}
        </button>
        <span class="sr-only" role="status">
          {{ refreshing ? t('common.loading') : '' }}
        </span>
      </div>
    </div>
  </div>
</template>

<script setup>
import { nextTick, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'

import BaseButton from '@/components/ui/BaseButton.vue'
import ModelSetupNotice from '@/components/lens/ModelSetupNotice.vue'

const props = defineProps({
  variant: {
    type: String,
    default: 'visitor',
    validator: (value) => ['admin', 'visitor', 'error'].includes(value)
  },
  refreshable: Boolean,
  refreshing: Boolean,
  errorStatus: { type: Number, default: null }
})
defineEmits(['refresh'])

const router = useRouter()
const { t } = useI18n()
const refreshButton = ref(null)
const guideTitle = ref(null)

watch(
  () => props.variant,
  async () => {
    if (document.activeElement !== refreshButton.value) return
    await nextTick()
    if (document.activeElement === document.body) {
      const target = refreshButton.value || guideTitle.value
      target?.focus()
    }
  }
)

function goConsole() {
  router.push('/management/lens/assistants')
}

function goSources() {
  router.push('/management/lens/datasources')
}

function goChat() {
  router.push('/lens/chat')
}
</script>

<style scoped>
.onboarding {
  @apply flex min-h-full w-full justify-center px-6 py-12;
}

.onboarding-card {
  @apply flex w-full max-w-md flex-col items-center text-center;
  margin-top: auto;
  margin-bottom: auto;
  font-family:
    Inter,
    'SF Pro Text',
    -apple-system,
    BlinkMacSystemFont,
    'PingFang SC',
    'HarmonyOS Sans SC',
    'Microsoft YaHei UI',
    'Microsoft YaHei',
    'Noto Sans SC',
    system-ui,
    sans-serif;
}

.onboarding-guide {
  padding-block: 24px;
}

.onboarding-card-wide {
  max-width: 720px;
}

.model-setup {
  margin-top: 16px;
}

.onboarding-card-wide .badge-admin {
  width: 52px;
  height: 52px;
  margin-bottom: 14px;
  border-radius: 22px;
  background: #6384f4;
}

.guide-icon {
  width: 26px;
  height: 26px;
}

.onboarding-card-wide .onboarding-title {
  color: #17181c;
  font-size: 24px;
  font-weight: 600;
  line-height: 1.3;
}

.onboarding-card-wide .onboarding-subtitle {
  margin-top: 0;
  color: #6b6e77;
  font-size: 13px;
  line-height: 1.5;
  letter-spacing: 0.07px;
}

.onboarding-card-wide .steps {
  gap: 10px;
  margin-top: 18px;
}

.onboarding-card-wide .step {
  border-color: #e8e8ec;
  background: #fff;
}

.onboarding-card-wide .step-num {
  display: inline-flex;
  height: 22px;
  align-items: center;
  padding: 0 10px;
  color: #6384f4;
  background: #eff3ff;
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
}

.onboarding-card-wide .step-icon {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  color: #4a68d8;
  background: #eff3ff;
}

.step-svg {
  width: 17px;
  height: 17px;
}

.onboarding-card-wide .step-title {
  color: #17181c;
  font-weight: 700;
}

.onboarding-card-wide .step-desc {
  color: #6b6e77;
  font-size: 13px;
  line-height: 1.4;
}

@media (max-width: 820px) {
  .onboarding-card-wide .onboarding-subtitle {
    margin-top: 2px;
    font-size: 12.5px;
  }
  .onboarding-card-wide .step {
    padding: 12px;
    border-radius: 18px;
  }
  .onboarding-card-wide .step-num {
    height: 20px;
    padding-inline: 9px;
    font-size: 10.5px;
  }
  .onboarding-card-wide .step-icon {
    width: 30px;
    height: 30px;
  }
  .onboarding-card-wide .step-svg {
    width: 15px;
    height: 15px;
  }
  .onboarding-card-wide .step-desc {
    font-size: 12px;
  }
}

.onboarding-card-wide .onboarding-cta {
  margin-top: 18px;
}

.onboarding-card-wide .onboarding-cta :deep([data-ui-button]) {
  height: 46px;
  gap: 6px;
  padding: 0 22px;
  font-weight: 600;
  line-height: 1;
}

:global(:root[data-theme='dark'] .onboarding-card-wide .badge-admin) {
  color: #0f1530;
  background: #849df7;
}

:global(:root[data-theme='dark'] .onboarding-card-wide .onboarding-title),
:global(:root[data-theme='dark'] .onboarding-card-wide .step-title) {
  color: #ececef;
}

:global(:root[data-theme='dark'] .onboarding-card-wide .onboarding-subtitle),
:global(:root[data-theme='dark'] .onboarding-card-wide .step-desc) {
  color: #9c9fa9;
}

:global(:root[data-theme='dark'] .onboarding-card-wide .step) {
  border-color: #2e3036;
  background: #222328;
}

:global(:root[data-theme='dark'] .onboarding-card-wide .step-num) {
  color: #849df7;
  background: rgb(132 157 247 / 15%);
}

:global(:root[data-theme='dark'] .onboarding-card-wide .step-icon) {
  color: #aebdfb;
  background: rgb(132 157 247 / 15%);
}

:global(
  :root[data-theme='dark']
    .onboarding-card-wide
    .onboarding-cta
    [data-ui-button][data-variant='primary']
) {
  color: #0f1530;
  background: #849df7;
  box-shadow: none;
}

.onboarding-badge {
  @apply mb-3 flex h-12 w-12 items-center justify-center rounded-2xl;
}

.badge-admin {
  @apply text-white;
  background: #6583f5;
}

.badge-visitor {
  @apply border border-line bg-surface-sunken;
}

.badge-error {
  @apply bg-red-50 text-red-500;
}

.onboarding-title {
  @apply text-2xl font-bold text-ink-900;
}

.onboarding-subtitle {
  @apply mt-1 text-sm leading-5 text-ink-500;
}

.steps {
  @apply mt-4 grid w-full gap-3;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
}

.step {
  @apply flex flex-col items-start gap-2 rounded-xl border border-line bg-surface p-4 text-left;
}

button.step:hover {
  @apply border-primary-400;
}

button.step:focus-visible {
  @apply outline outline-2 outline-offset-2 outline-primary-500;
}

.step-icon {
  @apply flex h-9 w-9 items-center justify-center rounded-lg bg-primary-50 text-primary-600;
}

.step-num {
  @apply rounded-full bg-primary-50 px-2 py-1 font-mono text-xs text-primary-600;
}

.step-title {
  @apply text-sm font-semibold text-ink-900;
}

.step-desc {
  @apply text-xs leading-5 text-ink-500;
}

.onboarding-cta {
  @apply mt-5;
}

.onboarding-cta :deep([data-ui-button]) {
  @apply rounded-full;
}

.onboarding-cta :deep([data-ui-button][data-variant='primary']) {
  border-color: transparent;
  color: #0f1530;
  background: linear-gradient(180deg, #7c99f8 0%, #6384f4 100%);
  box-shadow: 0 1px 2px rgb(99 132 244 / 25%);
}

.onboarding-cta :deep([data-ui-button]:focus-visible) {
  outline: 2px solid #4a68d8;
  outline-offset: 2px;
}

.empty-actions {
  @apply mt-1 flex h-9 items-center justify-center;
}

.visitor-empty {
  max-width: 403px;
  gap: 11px;
  padding: 56px 20px;
}

.onboarding-visitor {
  padding-block: 24px;
}

.onboarding-error {
  padding-block: min(24px, 4dvh);
}

.visitor-empty .badge-visitor {
  width: 44px;
  height: 44px;
  margin: 0;
  border: 0;
  border-radius: 22px;
  color: #8d9099;
  background: #ececf0;
}

.visitor-empty .onboarding-title {
  color: #17181c;
  font-size: 18px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -0.015em;
}

.visitor-empty .onboarding-subtitle {
  max-width: 46ch;
  margin: 0;
  color: #6b6e77;
  font-size: 12.5px;
  line-height: 1.65;
  letter-spacing: 0.07px;
}

.assistant-refresh {
  @apply inline-flex min-h-9 min-w-11 items-center justify-center rounded-full border border-transparent;
  color: #0f1530;
  background: linear-gradient(#7c99f8, #6384f4);
  box-shadow: 0 1px 2px rgb(99 132 244 / 25%);
  padding-inline: 18px;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
}

.assistant-refresh:not([aria-disabled='true']):hover {
  filter: brightness(1.06);
}

.assistant-refresh:focus-visible {
  outline: 2px solid #4a68d8;
  outline-offset: 2px;
}

.assistant-refresh[aria-disabled='true'] {
  cursor: wait;
  opacity: 0.75;
}

@media (max-width: 480px), (pointer: coarse) {
  .assistant-refresh {
    min-height: 44px;
  }
}

:global(:root[data-theme='dark'] .visitor-empty .badge-visitor) {
  color: #7c7f89;
  background: #2c2e35;
}

:global(:root[data-theme='dark'] .assistant-refresh) {
  background: #849df7;
  box-shadow: none;
}

:global(:root[data-theme='dark'] .assistant-refresh:focus-visible) {
  outline-color: #aebdfb;
}

:global(:root[data-theme='dark'] .visitor-empty .onboarding-title) {
  color: #ececef;
}

:global(:root[data-theme='dark'] .visitor-empty .onboarding-subtitle) {
  color: #9c9fa9;
}

.error-empty {
  max-width: 520px;
  gap: 11px;
  padding: 56px 20px;
  border: 1px solid #e8e8ec;
  border-radius: 16px;
  background: #fff;
}

.error-empty .badge-error {
  width: 44px;
  height: 44px;
  margin: 0;
  border-radius: 22px;
  color: #d4503f;
  background: #fdeceb;
}

.error-empty .onboarding-title {
  color: #17181c;
  font-size: 15px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -0.015em;
}

.error-empty .onboarding-subtitle {
  max-width: 46ch;
  margin: 0;
  color: #6b6e77;
  font-size: 12.5px;
  line-height: 1.65;
  letter-spacing: 0.07px;
}

.error-code {
  @apply font-mono;
  color: #6b6e77;
  font-size: 11px;
  line-height: 1;
}

.error-retry {
  gap: 6px;
}

:global(:root[data-theme='dark'] .error-empty) {
  border-color: #2e3036;
  background: #222328;
}

:global(:root[data-theme='dark'] .error-empty .badge-error) {
  color: #f2806f;
  background: rgb(242 128 111 / 14%);
}

:global(:root[data-theme='dark'] .error-empty .onboarding-title) {
  color: #ececef;
}

:global(:root[data-theme='dark'] .error-empty .onboarding-subtitle) {
  color: #9c9fa9;
}

:global(:root[data-theme='dark'] .error-code) {
  color: #9c9fa9;
}

@media (max-width: 767px) {
  .error-retry {
    min-height: 44px;
  }
}

@media (max-width: 820px) {
  .error-empty {
    border-radius: 18px;
  }
  .error-empty,
  .onboarding-card-wide .step {
    box-shadow:
      0 1px 2px rgb(23 24 28 / 3%),
      0 4px 16px rgb(23 24 28 / 4%);
  }
  :global(:root[data-theme='dark'] .error-empty),
  :global(:root[data-theme='dark'] .onboarding-card-wide .step) {
    box-shadow:
      0 1px 2px rgb(0 0 0 / 30%),
      0 4px 16px rgb(0 0 0 / 18%);
  }
}
</style>
