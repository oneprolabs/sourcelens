<template>
  <div
    class="qa-access-state px-5 py-14 text-center"
    :class="{ 'qa-access-panel': type === 'forbidden' }"
  >
    <div
      class="flex max-w-md flex-col items-center gap-[11px]"
      :role="type === 'load-error' ? 'alert' : undefined"
    >
      <div
        class="qa-access-icon flex h-11 w-11 items-center justify-center rounded-full"
        :class="{
          'qa-access-warning':
            type === 'login-required' || type === 'forbidden',
          'qa-access-danger': type === 'load-error'
        }"
      >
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
          <template v-if="type === 'login-required' || type === 'forbidden'">
            <rect x="5" y="11" width="14" height="9" rx="2" />
            <path d="M8 11V8a4 4 0 0 1 8 0v3" />
          </template>
          <path
            v-else-if="type === 'load-error'"
            d="M12 4 2.5 20h19zM12 10v4M12 17h.01"
          />
          <template v-else-if="type === 'assistant-unavailable'">
            <rect x="5" y="8" width="14" height="11" rx="3" />
            <path d="M12 4v4M9 13h.01M15 13h.01" />
          </template>
          <template v-else>
            <circle cx="12" cy="12" r="9" />
            <path d="m5.700 5.700 12.600 12.600" />
          </template>
        </svg>
      </div>
      <h1
        tabindex="-1"
        class="qa-access-title text-[15px] font-bold leading-[1.4]"
      >
        {{ t(copy.title) }}
      </h1>
      <p
        class="qa-access-description max-w-[46ch] text-[12.5px] leading-[1.65]"
      >
        {{ t(copy.description) }}
      </p>
      <BaseButton
        v-if="type === 'login-required' || type === 'load-error'"
        class="qa-access-action qa-access-primary mt-1"
        variant="primary"
        @click="$emit(type === 'login-required' ? 'login' : 'retry')"
      >
        {{
          t(
            type === 'login-required'
              ? 'lens.qa.loginToContinue'
              : 'common.tryAgain'
          )
        }}
      </BaseButton>
      <BaseButton
        v-else
        class="qa-access-action mt-1"
        :class="
          type === 'forbidden' ? 'qa-access-primary' : 'qa-access-secondary'
        "
        :variant="type === 'forbidden' ? 'primary' : 'secondary'"
        @click="$emit(canBrowse ? 'browse' : 'home')"
      >
        {{ t(canBrowse ? 'lens.qa.browsePublicQa' : 'lens.qa.returnHome') }}
      </BaseButton>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import BaseButton from '@/components/ui/BaseButton.vue'

const props = defineProps({
  listView: { type: Boolean, default: false },
  canBrowse: { type: Boolean, default: false },
  type: {
    type: String,
    default: 'not-found',
    validator: (value) =>
      [
        'not-found',
        'login-required',
        'forbidden',
        'load-error',
        'unpublished',
        'assistant-unavailable'
      ].includes(value)
  }
})

defineEmits(['login', 'home', 'retry', 'browse'])

const { t } = useI18n()
const copy = computed(() => {
  if (props.type === 'login-required') {
    return {
      title: props.listView
        ? 'lens.qa.listLoginRequiredTitle'
        : 'lens.qa.loginRequiredTitle',
      description: props.listView
        ? 'lens.qa.listLoginRequiredDescription'
        : 'lens.qa.loginRequiredDescription'
    }
  }
  if (props.type === 'forbidden') {
    return {
      title: 'lens.qa.accessDeniedTitle',
      description: 'lens.qa.accessDeniedDescription'
    }
  }
  if (props.type === 'load-error') {
    return {
      title: 'lens.qa.loadFailedTitle',
      description: props.listView
        ? 'lens.qa.loadFailedDescription'
        : 'lens.qa.detailLoadFailedDescription'
    }
  }
  if (props.type === 'unpublished') {
    return {
      title: 'lens.qa.unpublishedTitle',
      description: 'lens.qa.unpublishedDescription'
    }
  }
  if (props.type === 'assistant-unavailable') {
    return {
      title: 'lens.qa.assistantUnavailableTitle',
      description: 'lens.qa.assistantUnavailableDescription'
    }
  }
  return {
    title: props.listView ? 'lens.qa.listNotFound' : 'lens.qa.notFound',
    description: props.listView
      ? 'lens.qa.listNotFoundDescription'
      : 'lens.qa.notFoundDescription'
  }
})
</script>

<style>
.qa-access-page {
  background: #f3f3f5;
}
.qa-access-state {
  width: fit-content;
  max-width: 100%;
  margin-inline: auto;
  --qa-access-title: #17181c;
  --qa-access-description: #6b6e77;
  --qa-access-focus: #4a68d8;
  --qa-access-panel: #fff;
  --qa-access-line: #e8e8ec;
  --qa-access-line-strong: #dcdce1;
  --qa-access-control: #43454c;
  --qa-access-chip: #ececf0;
  --qa-access-muted: #8d9099;
  --qa-access-panel-shadow:
    0 1px 2px rgb(23 24 28 / 3%), 0 4px 16px rgb(23 24 28 / 4%);
  --qa-access-primary-shadow: 0 1px 2px rgb(99 132 244 / 25%);
}
.qa-access-panel {
  border: 1px solid var(--qa-access-line);
  border-radius: 18px;
  background: var(--qa-access-panel);
  box-shadow: var(--qa-access-panel-shadow);
}
.qa-access-title {
  color: var(--qa-access-title);
  letter-spacing: -0.015em;
}
.qa-access-description {
  color: var(--qa-access-description);
  letter-spacing: 0.07px;
  overflow-wrap: anywhere;
}
.qa-access-action {
  position: relative;
  min-height: 36px;
  height: 36px;
  border-radius: 999px;
  padding: 0 18px;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
}
@media (max-width: 820px),
  (hover: none),
  (pointer: coarse),
  (any-pointer: coarse) {
  .qa-access-action::after {
    position: absolute;
    inset: -5px -1px;
    content: '';
  }
}
.qa-access-action:focus-visible {
  outline: 2px solid var(--qa-access-focus);
  outline-offset: 2px;
}
.qa-access-primary {
  border-color: transparent;
  background: linear-gradient(180deg, #7c99f8 0%, #6384f4 100%);
  color: white;
  box-shadow: var(--qa-access-primary-shadow);
}
.qa-access-secondary {
  border-color: var(--qa-access-line-strong);
  background: var(--qa-access-panel);
  color: var(--qa-access-control);
}
.qa-access-icon {
  background: var(--qa-access-chip);
  color: var(--qa-access-muted);
}
.qa-access-warning {
  background: #fff4de;
  color: #c27a0a;
}
.qa-access-danger {
  background: #fdeceb;
  color: #d4503f;
}
html[data-theme='dark'] .qa-access-page {
  background: #1b1c20;
}
html[data-theme='dark'] .qa-access-state {
  --qa-access-title: #ececef;
  --qa-access-description: #9c9fa9;
  --qa-access-focus: #aebdfb;
  --qa-access-panel: #222328;
  --qa-access-line: #2e3036;
  --qa-access-line-strong: #3a3c44;
  --qa-access-control: #c6c8cf;
  --qa-access-chip: #2c2e35;
  --qa-access-muted: #7c7f89;
  --qa-access-panel-shadow:
    0 1px 2px rgb(0 0 0 / 30%), 0 4px 16px rgb(0 0 0 / 18%);
  --qa-access-primary-shadow: none;
}
html[data-theme='dark'] .qa-access-warning {
  background: rgba(239, 176, 76, 0.14);
  color: #efb04c;
}
html[data-theme='dark'] .qa-access-danger {
  background: rgba(242, 128, 111, 0.14);
  color: #f2806f;
}
html[data-theme='dark'] .qa-access-primary {
  background: #849df7;
  color: #0f1530;
}
@media (min-width: 821px) {
  .qa-access-panel {
    border-radius: 16px;
    box-shadow: none;
  }
}
</style>
