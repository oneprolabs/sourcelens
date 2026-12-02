<template>
  <main
    class="error-page"
    :class="{
      'error-page-failure': isServerError,
      'error-page-archived': code === 410,
      'error-page-forbidden': code === 403,
      'error-page-with-request-id': requestId
    }"
  >
    <div class="error-page-content">
      <div class="error-page-number" aria-hidden="true">{{ code }}</div>
      <div class="error-page-icon" aria-hidden="true">
        <svg
          width="22"
          height="22"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path v-if="isServerError" d="M12 4 2.5 20h19zM12 10v4M12 17h.01" />
          <template v-else-if="code === 410">
            <rect x="5" y="8" width="14" height="11" rx="3" />
            <path d="M12 4v4M9 13h.01M15 13h.01" />
          </template>
          <template v-else-if="code === 403">
            <rect x="5" y="11" width="14" height="9" rx="2" />
            <path d="M8 11V8a4 4 0 0 1 8 0v3" />
          </template>
          <template v-else>
            <circle cx="11" cy="11" r="7" />
            <path d="m20 20-3.5-3.5" />
          </template>
        </svg>
      </div>
      <h1 ref="heading" tabindex="-1">{{ title }}</h1>
      <p class="error-page-description">{{ description }}</p>
      <p v-if="requestId" class="error-page-request-id" aria-live="polite">
        {{ t('serviceError.requestId', { id: requestId }) }}
      </p>
      <div class="error-page-actions">
        <BaseButton variant="primary" @click="$emit('workspace')">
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
            <path d="M19 12H5M11 6l-6 6 6 6" />
          </svg>
          {{ t('notFound.returnHome') }}
        </BaseButton>
        <a
          v-if="showFeedback"
          class="error-page-feedback"
          data-ui-button
          data-variant="outline"
          :href="`mailto:opensource@oneprocloud.com?subject=SourceLens%20${code}`"
        >
          {{ t('notFound.reportProblem') }}
        </a>
        <slot />
      </div>
      <div v-if="$slots.recovery" class="error-page-recovery">
        <slot name="recovery" />
      </div>
    </div>
  </main>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import BaseButton from './BaseButton.vue'

const props = defineProps({
  code: { type: Number, required: true },
  title: { type: String, required: true },
  description: { type: String, required: true },
  requestId: { type: String, default: '' }
})
defineEmits(['workspace'])

const isServerError = computed(() => props.code >= 500 && props.code < 600)
const showFeedback = computed(() => [403, 404, 410].includes(props.code))
const { t } = useI18n()
const heading = ref(null)
onMounted(() => heading.value?.focus())
</script>

<style scoped>
.error-page {
  --error-page-canvas: #f3f3f5;
  --error-page-number: #dcdce1;
  --error-page-chip: #ececf0;
  --error-page-muted: #8d9099;
  --error-page-text: #17181c;
  --error-page-description: #6b6e77;
  --error-page-danger: #d4503f;
  --error-page-danger-soft: #fdeceb;
  --error-page-warning: #c27a0a;
  --error-page-warning-soft: #fff4de;
  display: flex;
  min-height: 100vh;
  min-height: 100dvh;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: var(--error-page-canvas);
  color: var(--error-page-text);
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
  -webkit-font-smoothing: antialiased;
}
:global([data-theme='dark'] .error-page) {
  --error-page-canvas: #1b1c20;
  --error-page-number: #3a3c44;
  --error-page-chip: #2c2e35;
  --error-page-muted: #7c7f89;
  --error-page-text: #ececef;
  --error-page-description: #9c9fa9;
  --error-page-danger: #f2806f;
  --error-page-danger-soft: rgb(242 128 111 / 14%);
  --error-page-warning: #efb04c;
  --error-page-warning-soft: rgb(239 176 76 / 14%);
}
.error-page-content {
  display: flex;
  width: min(100%, 500px);
  flex-direction: column;
  align-items: center;
  gap: 11px;
  padding: 56px 20px;
  text-align: center;
}
.error-page-number {
  color: var(--error-page-number);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 76px;
  font-weight: 800;
  line-height: 1;
  letter-spacing: -0.05em;
}
.error-page-icon {
  display: flex;
  width: 44px;
  height: 44px;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  color: var(--error-page-muted);
  background: var(--error-page-chip);
}
.error-page-failure .error-page-icon {
  color: var(--error-page-danger);
  background: var(--error-page-danger-soft);
}
.error-page-forbidden .error-page-icon {
  color: var(--error-page-warning);
  background: var(--error-page-warning-soft);
}
.error-page-content h1 {
  margin: 0;
  color: var(--error-page-text);
  font-size: 19px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -0.015em;
}
.error-page-content h1:focus {
  outline: none;
}
.error-page-description {
  margin: 0;
  max-width: 46ch;
  color: var(--error-page-description);
  font-size: 12.5px;
  line-height: 1.65;
  letter-spacing: 0.07px;
}
.error-page-archived .error-page-description {
  max-width: min(100%, 46ch);
  overflow-wrap: anywhere;
}
.error-page-request-id {
  max-width: 100%;
  margin: 0;
  overflow-wrap: anywhere;
  color: var(--error-page-description);
  font:
    400 11px/1 'JetBrains Mono',
    ui-monospace,
    monospace;
}
.error-page-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: center;
  margin-top: 4px;
}
.error-page-actions :deep([data-ui-button]) {
  min-height: 36px;
  padding: 0 18px;
  border-radius: 999px;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
}
.error-page-actions :deep([data-ui-button][data-variant='primary']) {
  gap: 6px;
  border-color: transparent;
  background: linear-gradient(#7c99f8, #6384f4);
  box-shadow: 0 1px 2px rgb(99 132 244 / 25%);
}
.error-page-actions :deep([data-ui-button][data-variant='outline']) {
  border-color: #dcdce1;
  background: #fff;
  color: #43454c;
}
.error-page-feedback {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1px solid;
  text-decoration: none;
}
.error-page-feedback:focus-visible {
  outline: 2px solid #6384f4;
  outline-offset: 2px;
}
.error-page-actions :deep(.error-page-feedback[data-variant='outline']:hover) {
  background: var(--error-page-chip);
}
.error-page-recovery :deep(button) {
  min-height: 36px;
  font-size: 12.5px;
}
:global(
  [data-theme='dark']
    .error-page-actions
    [data-ui-button][data-variant='primary']
) {
  background: #849df7;
  color: #0f1530;
  box-shadow: none;
}
:global(
  [data-theme='dark']
    .error-page-actions
    [data-ui-button][data-variant='outline']
) {
  border-color: #3a3c44;
  background: #222328;
  color: #c6c8cf;
}
@media (max-width: 820px) {
  .error-page-number {
    font-size: 56px;
  }
}
@media (max-width: 820px), (pointer: coarse) {
  .error-page-actions :deep([data-ui-button]),
  .error-page-recovery :deep(button) {
    min-height: 44px;
  }
}
@media (max-height: 420px) {
  .error-page {
    padding-block: 12px;
  }

  .error-page-content {
    padding-block: 0;
  }

  :is(
    .error-page-archived,
    .error-page-forbidden,
    .error-page-with-request-id
  ) {
    padding-inline: 16px;
  }

  :is(.error-page-archived, .error-page-forbidden, .error-page-with-request-id)
    .error-page-content {
    gap: 7px;
    padding-inline: 4px;
  }
}
</style>
