<template>
  <header
    class="public-lens-header flex h-[52px] shrink-0 items-center justify-between gap-2.5 border-b px-3 min-[821px]:px-5"
  >
    <div class="flex min-w-0 flex-1 items-center gap-2.5">
      <router-link
        v-if="showQaLink && assistantSlug"
        :to="`/lens/assistants/${assistantSlug}/qa`"
        class="public-lens-control public-lens-back w-11 rounded-md"
        :aria-label="t('lens.qa.publicListLink')"
      >
        <svg
          width="16"
          height="16"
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
      </router-link>
      <router-link
        v-else
        to="/"
        class="public-lens-control public-brand w-11 rounded-md"
      >
        <BrandLogo variant="mark" />
      </router-link>
      <span
        v-if="assistantName"
        :title="assistantName"
        class="public-lens-name min-w-0 text-sm font-bold"
      >
        {{ assistantName }}
      </span>
      <span v-if="publicAccess" class="public-lens-badge shrink-0">
        {{ t('lens.qa.detailPublicAccess') }}
      </span>
    </div>
    <div
      class="flex shrink-0 items-center"
      :class="{ 'public-lens-visitor-actions': combineVisitorActions }"
    >
      <router-link
        v-if="!isAuthenticated"
        :to="loginTarget"
        class="public-lens-control public-lens-login rounded-full"
        :class="{ 'public-lens-pill': combineVisitorActions }"
      >
        <span
          :class="{
            'public-lens-login-label public-lens-pill public-lens-primary':
              !combineVisitorActions
          }"
        >
          {{ t('auth.signIn') }}
        </span>
      </router-link>
      <router-link
        v-if="assistantSlug && (!showQaLink || isAuthenticated)"
        :to="`/lens/assistants/${assistantSlug}/chat`"
        :class="{ 'public-lens-pill': combineVisitorActions }"
        :title="t('lens.qa.headerAsk')"
        class="public-lens-control public-lens-action rounded-full"
      >
        <span
          v-if="combineVisitorActions"
          class="public-lens-separator"
          aria-hidden="true"
          >/</span
        >
        <span
          :class="{
            'public-lens-action-label public-lens-pill public-lens-primary':
              isAuthenticated
          }"
        >
          <MessageSquare
            v-if="compactAskIcon"
            :size="16"
            class="min-[360px]:hidden"
            aria-hidden="true"
          />
          <span :class="{ 'sr-only min-[360px]:not-sr-only': compactAskIcon }">
            {{ t('lens.qa.headerAsk') }}
          </span>
        </span>
      </router-link>
    </div>
  </header>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { MessageSquare } from '@lucide/vue'

import BrandLogo from '@/components/layout/BrandLogo.vue'
import { useUserStore } from '@/store/user'

const props = defineProps({
  assistantName: { type: String, default: '' },
  assistantSlug: { type: String, default: '' },
  showQaLink: { type: Boolean, default: false },
  publicAccess: { type: Boolean, default: false }
})

const { t, locale } = useI18n()
const route = useRoute()
const userStore = useUserStore()
const isAuthenticated = computed(() => userStore.isAuthenticated)
const combineVisitorActions = computed(
  () =>
    Boolean(props.assistantSlug) && !props.showQaLink && !isAuthenticated.value
)
const compactAskIcon = computed(
  () => !combineVisitorActions.value || !['zh-CN', 'en'].includes(locale.value)
)
const loginTarget = computed(() => ({
  path: '/login',
  query: { next: route.fullPath }
}))
</script>

<style>
.public-lens-header {
  --public-header-bg: #fff;
  --public-header-line: #e8e8ec;
  --public-header-ink: #17181c;
  --public-header-muted: #6b6e77;
  --public-header-hover: #f1f1f4;
  --public-header-focus: #4a68d8;
  --public-header-primary: linear-gradient(180deg, #7c99f8 0%, #6384f4 100%);
  --public-header-on-primary: #fff;
  --public-header-shadow: 0 1px 2px rgb(99 132 244 / 25%);
  --public-header-badge-bg: #e6f7ef;
  --public-header-badge-ink: #14764f;
  background: var(--public-header-bg);
  border-color: var(--public-header-line);
  color: var(--public-header-ink);
}

html[data-theme='dark'] .public-lens-header {
  --public-header-bg: #222328;
  --public-header-line: #2e3036;
  --public-header-ink: #ececef;
  --public-header-muted: #9c9fa9;
  --public-header-hover: #26272c;
  --public-header-focus: #aebdfb;
  --public-header-primary: #849df7;
  --public-header-on-primary: #0f1530;
  --public-header-shadow: none;
  --public-header-badge-bg: rgb(73 211 154 / 14%);
  --public-header-badge-ink: #49d39a;
}

.public-lens-control {
  display: inline-flex;
  flex: none;
  height: 44px;
  min-width: 44px;
  align-items: center;
  justify-content: center;
  color: var(--public-header-muted);
  text-decoration: none;
}

.public-lens-control:focus-visible {
  outline: 2px solid var(--public-header-focus);
  outline-offset: -2px;
}

.public-lens-control:hover {
  background: var(--public-header-hover);
  color: var(--public-header-ink);
}

.public-brand {
  margin-inline: -12px;
}

.public-brand img {
  width: 20px;
  height: 20px;
}

.public-lens-pill {
  padding-inline: 13px;
  border: 1px solid transparent;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1;
  white-space: nowrap;
}

.public-lens-primary,
.public-lens-primary:hover {
  background: var(--public-header-primary);
  color: var(--public-header-on-primary);
  box-shadow: var(--public-header-shadow);
}

.public-lens-primary:hover {
  filter: brightness(1.08);
}

.public-lens-back {
  margin-inline: -7px;
}

.public-lens-name {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  letter-spacing: 0.07px;
  overflow-wrap: anywhere;
}

.public-lens-badge {
  display: inline-flex;
  height: 20px;
  align-items: center;
  padding-inline: 9px;
  border-radius: 999px;
  background: var(--public-header-badge-bg);
  color: var(--public-header-badge-ink);
  font-size: 11px;
  font-weight: 500;
  letter-spacing: 0.07px;
  line-height: 1;
  white-space: nowrap;
}

.public-lens-visitor-actions {
  position: relative;
}

.public-lens-visitor-actions::before {
  position: absolute;
  inset: 50% 0 auto;
  height: 30px;
  transform: translateY(-50%);
  border-radius: 999px;
  background: var(--public-header-primary);
  box-shadow: var(--public-header-shadow);
  pointer-events: none;
  content: '';
}

.public-lens-visitor-actions .public-lens-control {
  position: relative;
  background: transparent;
  color: var(--public-header-on-primary);
}

.public-lens-visitor-actions .public-lens-control:hover {
  text-decoration: underline;
}

.public-lens-visitor-actions .public-lens-login {
  padding-inline-end: 4px;
}

.public-lens-visitor-actions .public-lens-action {
  padding-inline-start: 4px;
}

.public-lens-separator {
  position: absolute;
  inset-inline-start: 0;
  transform: translateX(-50%);
  pointer-events: none;
}

.public-lens-login-label,
.public-lens-action-label {
  display: inline-flex;
  height: 30px;
  min-width: 44px;
  align-items: center;
  justify-content: center;
}

.public-lens-login:hover,
.public-lens-action:hover {
  background: transparent;
}

.public-lens-login:hover .public-lens-login-label,
.public-lens-action:hover .public-lens-action-label {
  filter: brightness(1.08);
}

@media (width < 360px) {
  .public-lens-action,
  .public-lens-action-label {
    padding-inline: 0;
  }
}

@media (min-width: 821px) {
  .public-lens-badge {
    height: 22px;
    padding-inline: 10px;
    font-size: 12px;
  }
}

@media (min-width: 821px) and (hover: hover) and (pointer: fine) and (not (any-pointer: coarse)) {
  .public-lens-control {
    height: 30px;
    min-width: 0;
  }

  .public-lens-back {
    width: 30px;
  }

  .public-lens-back,
  .public-brand {
    margin-inline: 0;
  }

  .public-brand {
    width: 20px;
  }
}

@media (forced-colors: active) {
  .public-lens-visitor-actions::before {
    border: 1px solid ButtonText;
  }
}
</style>
