<template>
  <main class="not-found-page">
    <div class="not-found-content">
      <div class="not-found-number" aria-hidden="true">404</div>
      <div class="not-found-icon" aria-hidden="true">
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
          <circle cx="11" cy="11" r="7" />
          <path d="m20 20-3.5-3.5" />
        </svg>
      </div>
      <h1 ref="heading" tabindex="-1">{{ t('notFound.pageTitle') }}</h1>
      <p class="not-found-description">{{ t('notFound.pageDescription') }}</p>
      <div class="not-found-actions">
        <BaseButton variant="primary" @click="goHome">
          <ArrowLeft :size="14" aria-hidden="true" />
          {{ t('notFound.returnHome') }}
        </BaseButton>
        <BaseButton variant="outline" @click="goBack">
          {{ t('notFound.goBack') }}
        </BaseButton>
      </div>
    </div>
  </main>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { ArrowLeft } from '@lucide/vue'
import BaseButton from '@/components/ui/BaseButton.vue'

const router = useRouter()
const { t } = useI18n()
const heading = ref(null)

onMounted(() => heading.value?.focus())

const goHome = () => {
  router.push('/dashboard')
}

const goBack = () => {
  const previous = router.options.history.state.back
  if (typeof previous === 'string') {
    const { name } = router.resolve(previous)
    if (name && name !== 'CatchAll' && name !== 'NotFound') {
      router.back()
      return
    }
  }
  router.replace('/dashboard')
}
</script>

<style scoped>
.not-found-page {
  --not-found-canvas: #f3f3f5;
  --not-found-number: #dcdce1;
  --not-found-chip: #ececf0;
  --not-found-muted: #8d9099;
  --not-found-text: #17181c;
  --not-found-description: #6b6e77;
  display: flex;
  min-height: 100vh;
  min-height: 100dvh;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: var(--not-found-canvas);
  color: var(--not-found-text);
}
:global([data-theme='dark'] .not-found-page) {
  --not-found-canvas: #1b1c20;
  --not-found-number: #3a3c44;
  --not-found-chip: #2c2e35;
  --not-found-muted: #7c7f89;
  --not-found-text: #ececef;
  --not-found-description: #9c9fa9;
}
.not-found-content {
  display: flex;
  width: min(100%, 500px);
  flex-direction: column;
  align-items: center;
  gap: 11px;
  padding: 56px 20px;
  text-align: center;
}
.not-found-number {
  color: var(--not-found-number);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 76px;
  font-weight: 800;
  line-height: 1;
  letter-spacing: -0.05em;
}
.not-found-icon {
  display: flex;
  width: 44px;
  height: 44px;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  color: var(--not-found-muted);
  background: var(--not-found-chip);
}
.not-found-content h1 {
  margin: 0;
  color: var(--not-found-text);
  font-size: 19px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -0.015em;
}
.not-found-content h1:focus {
  outline: none;
}
.not-found-description {
  margin: 0;
  max-width: 46ch;
  color: var(--not-found-description);
  font-size: 12.5px;
  line-height: 1.65;
}
.not-found-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: center;
  margin-top: 4px;
}
.not-found-actions :deep([data-ui-button]) {
  min-height: 36px;
  padding: 0 18px;
  border-radius: 999px;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
}
.not-found-actions :deep([data-ui-button][data-variant='primary']) {
  gap: 6px;
  border-color: transparent;
  background: linear-gradient(#7c99f8, #6384f4);
  box-shadow: 0 1px 2px rgb(99 132 244 / 25%);
}
.not-found-actions :deep([data-ui-button][data-variant='outline']) {
  border-color: #dcdce1;
  background: #fff;
  color: #43454c;
}
:global(
  [data-theme='dark']
    .not-found-actions
    [data-ui-button][data-variant='primary']
) {
  background: #849df7;
  color: #0f1530;
  box-shadow: none;
}
:global(
  [data-theme='dark']
    .not-found-actions
    [data-ui-button][data-variant='outline']
) {
  border-color: #3a3c44;
  background: #222328;
  color: #c6c8cf;
}
@media (max-width: 820px) {
  .not-found-number {
    font-size: 56px;
  }
}
@media (max-width: 820px), (pointer: coarse) {
  .not-found-actions :deep([data-ui-button]) {
    min-height: 44px;
  }
}
@media (max-height: 420px) {
  .not-found-page {
    padding-block: 12px;
  }

  .not-found-content {
    padding-block: 0;
  }
}
</style>
