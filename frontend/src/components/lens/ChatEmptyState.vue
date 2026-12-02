<template>
  <div class="chat-empty">
    <div class="chat-empty-icon" aria-hidden="true">
      <svg
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="1.8"
        stroke-linecap="round"
        stroke-linejoin="round"
      >
        <rect x="5" y="8" width="14" height="11" rx="3" />
        <path d="M12 4v4M9 13h.01M15 13h.01" />
      </svg>
    </div>
    <h1>{{ t('lens.onboarding.visitorTitle') }}</h1>
    <p>
      {{
        t(
          canCreate
            ? 'lens.onboarding.chatAdminDescription'
            : 'lens.onboarding.visitorSubtitle'
        )
      }}
    </p>
    <div class="chat-empty-actions">
      <router-link
        v-if="canCreate"
        class="chat-empty-primary"
        to="/management/lens/assistants"
      >
        <svg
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
        {{ t('lens.onboarding.createAssistant') }}
      </router-link>
      <router-link class="chat-empty-guide" to="/">
        {{ t(canCreate ? 'lens.onboarding.viewGuide' : 'lens.qa.returnHome') }}
      </router-link>
    </div>
  </div>
</template>

<script setup>
import { useI18n } from 'vue-i18n'

defineProps({ canCreate: Boolean })
const { t } = useI18n()
</script>

<style scoped>
.chat-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 11px;
  padding: 56px 20px;
  text-align: center;
}

.chat-empty-icon {
  display: flex;
  width: 44px;
  height: 44px;
  align-items: center;
  justify-content: center;
  border-radius: 22px;
  color: #4a68d8;
  background: #eff3ff;
}

.chat-empty-icon svg {
  width: 22px;
  height: 22px;
}

.chat-empty h1 {
  color: #17181c;
  font-size: 15px;
  font-weight: 700;
  line-height: 21px;
  letter-spacing: -0.015em;
}

.chat-empty p {
  max-width: 46ch;
  color: #6b6e77;
  font-size: 12.5px;
  line-height: 20.625px;
  letter-spacing: 0.07px;
}

.chat-empty-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
  margin-top: 4px;
}

.chat-empty-actions a {
  display: inline-flex;
  height: 36px;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border: 1px solid transparent;
  border-radius: 999px;
  padding: 0 18px;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
}

.chat-empty-actions a:focus-visible {
  outline: 2px solid #6583f5;
  outline-offset: 2px;
}

.chat-empty-primary {
  color: #0f1530;
  background: linear-gradient(180deg, #7c99f8 0%, #6384f4 100%);
  box-shadow: 0 1px 2px rgb(99 132 244 / 25%);
}

.chat-empty-guide {
  border-color: #dcdce1 !important;
  color: #43454c;
  background: #fff;
}

:global(:root[data-theme='dark'] .chat-empty-icon) {
  color: #aebdfb;
  background: rgb(132 157 247 / 15%);
}

:global(:root[data-theme='dark'] .chat-empty h1) {
  color: #ececef;
}

:global(:root[data-theme='dark'] .chat-empty p) {
  color: #9c9fa9;
}

:global(:root[data-theme='dark'] .chat-empty-primary) {
  color: #0f1530;
  background: #849df7;
  box-shadow: none;
}

:global(:root[data-theme='dark'] .chat-empty-guide) {
  border-color: #3a3c44 !important;
  color: #c6c8cf;
  background: #222328;
}

@media (max-width: 820px), (pointer: coarse) {
  .chat-empty-actions a {
    min-height: 44px;
    margin-block: -4px;
  }
}
</style>
