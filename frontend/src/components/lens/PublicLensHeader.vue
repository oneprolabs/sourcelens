<template>
  <header
    class="public-lens-header flex h-[52px] shrink-0 items-center justify-between gap-2.5 border-b px-3 min-[821px]:px-5"
    :class="{ 'public-lens-detail': showQaLink }"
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
        :class="{ truncate: !showQaLink }"
      >
        {{ assistantName }}
      </span>
      <slot name="badge" />
    </div>
    <div class="flex shrink-0 items-center gap-2">
      <router-link
        v-if="assistantSlug && (!showQaLink || isAuthenticated)"
        :to="`/lens/assistants/${assistantSlug}/chat`"
        :class="{ 'public-lens-primary': isAuthenticated }"
        :title="t('lens.qa.headerAsk')"
        class="public-lens-control public-lens-pill public-lens-action"
      >
        <MessageSquare
          :size="16"
          class="min-[360px]:hidden"
          aria-hidden="true"
        />
        <span class="sr-only min-[360px]:not-sr-only">
          {{ t('lens.qa.headerAsk') }}
        </span>
      </router-link>
      <router-link
        v-if="!isAuthenticated"
        :to="loginTarget"
        class="public-lens-control public-lens-login rounded-full"
        :class="{ 'public-lens-pill public-lens-primary': !showQaLink }"
      >
        <span
          :class="{
            'public-lens-login-label public-lens-pill public-lens-primary':
              showQaLink
          }"
        >
          {{ t('auth.signIn') }}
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

defineProps({
  assistantName: { type: String, default: '' },
  assistantSlug: { type: String, default: '' },
  showQaLink: { type: Boolean, default: false }
})

const { t } = useI18n()
const route = useRoute()
const userStore = useUserStore()
const isAuthenticated = computed(() => userStore.isAuthenticated)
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
  justify-content: flex-start;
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

.public-lens-detail .public-lens-back {
  margin-inline: -7px;
}

.public-lens-detail .public-lens-name {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  letter-spacing: 0.07px;
  overflow-wrap: anywhere;
}

.public-lens-login-label {
  display: inline-flex;
  height: 30px;
  min-width: 44px;
  align-items: center;
  justify-content: center;
}

.public-lens-detail .public-lens-login:hover {
  background: transparent;
}

.public-lens-login:hover .public-lens-login-label {
  filter: brightness(1.08);
}

@media (width < 360px) {
  .public-lens-action {
    padding-inline: 0;
  }
}

@media (min-width: 821px) and (hover: hover) and (pointer: fine) {
  .public-lens-control {
    height: 30px;
    min-width: 0;
  }

  .public-lens-back {
    width: 30px;
  }

  .public-lens-detail .public-lens-back {
    margin-inline: 0;
  }

  .public-brand {
    width: 20px;
  }
}
</style>
