<template>
  <div class="public-qa-list-page flex h-dvh flex-col">
    <PublicLensHeader
      :assistant-name="assistant?.name"
      :assistant-slug="assistant?.slug"
      :public-access="assistant?.list_is_public === true"
    />
    <div ref="listScroll" class="public-qa-list-scroll">
      <main
        class="public-qa-list-main mx-auto min-h-full w-full"
        :class="
          accessState && !loading
            ? 'public-qa-access-main flex flex-col justify-center p-6'
            : 'px-3 pb-7 pt-[14px] min-[821px]:px-8 min-[821px]:pb-8 min-[821px]:pt-4'
        "
      >
        <p class="sr-only" role="status">{{ listAnnouncement }}</p>
        <BaseLoading v-if="loading && !loaded" />

        <div v-else-if="accessState" ref="accessContainer">
          <PublicQaAccessState
            list-view
            :type="accessState"
            @login="goLogin"
            @home="goHome"
            @retry="retryLoad"
          />
        </div>

        <template v-else>
          <div class="mb-3">
            <h1
              ref="listHeading"
              tabindex="-1"
              class="public-qa-heading text-[17px] font-semibold leading-[1.3] min-[821px]:text-xl/[1.3]"
            >
              {{ t('lens.qa.publicListTitle') }}
            </h1>
            <p
              class="public-qa-caption mt-0.5 text-[12.5px] leading-normal tracking-[0.07px] min-[821px]:mt-0 min-[821px]:text-[13px]"
              :class="{ invisible: loading || searchError }"
            >
              {{ t('lens.qa.publicListSubtitle', { count: total }) }}
            </p>
          </div>
          <form
            v-if="loading || total || search.trim() || searchError"
            class="public-qa-search mb-3 rounded-[9px] border px-3 min-[821px]:px-4"
            @submit.prevent="load"
          >
            <label class="public-qa-search-field relative block">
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
                class="public-qa-search-icon pointer-events-none absolute left-[15px] top-1/2 z-10 -translate-y-1/2"
              >
                <circle cx="11" cy="11" r="7" />
                <path d="m20 20-3.5-3.5" />
              </svg>
              <input
                ref="searchInput"
                v-model="search"
                type="search"
                class="public-qa-search-input relative block w-full rounded-[8px] border border-transparent pl-[36px] pr-[14px] text-[12.5px] leading-none"
                :placeholder="t('lens.qa.publicSearchPlaceholder')"
                :aria-label="t('lens.qa.publicSearchPlaceholder')"
                @input="queueSearch"
              />
            </label>
          </form>

          <BaseLoading v-if="loading" />
          <div
            v-else-if="searchError"
            class="public-qa-empty flex flex-col items-center gap-[11px] rounded-[18px] border px-5 py-8 text-center min-[821px]:rounded-[16px]"
          >
            <p
              role="alert"
              class="public-qa-caption text-[12.5px] leading-[1.65] tracking-[0.07px]"
            >
              {{ t('lens.qa.loadFailedDescription') }}
            </p>
            <BaseButton
              class="public-qa-empty-action"
              variant="outline"
              size="md"
              @click="retrySearch"
            >
              {{ t('common.tryAgain') }}
            </BaseButton>
          </div>
          <div
            v-else-if="!items.length"
            ref="emptyState"
            class="public-qa-empty flex flex-col items-center gap-[11px] rounded-[18px] border px-5 py-14 text-center min-[821px]:rounded-[16px]"
          >
            <span
              class="public-qa-empty-icon grid h-11 w-11 place-items-center rounded-[22px]"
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
                <template v-if="search.trim()">
                  <circle cx="11" cy="11" r="7" />
                  <path d="m20 20-3.5-3.5" />
                </template>
                <path v-else d="M4 5h16v11H9l-5 4z" />
              </svg>
            </span>
            <h2
              class="public-qa-heading text-[15px] font-bold leading-[1.4] tracking-[-0.015em]"
            >
              {{
                t(search.trim() ? 'lens.qa.searchEmpty' : 'lens.qa.listEmpty')
              }}
            </h2>
            <p
              class="public-qa-caption max-w-[46ch] text-[12.5px] leading-[1.65] tracking-[0.07px]"
            >
              {{
                t(
                  search.trim()
                    ? 'lens.qa.searchEmptyHint'
                    : 'lens.qa.listEmptyHint'
                )
              }}
            </p>
            <BaseButton
              v-if="search.trim()"
              class="public-qa-empty-action mt-1"
              variant="outline"
              size="md"
              @click="clearSearch"
            >
              {{ t('lens.qa.clearSearch') }}
            </BaseButton>
            <router-link
              v-else
              :to="`/lens/assistants/${slug}/chat`"
              class="public-qa-empty-action public-qa-ask mt-1"
            >
              {{ t('lens.qa.backToChat') }}
            </router-link>
          </div>

          <ul
            v-else
            ref="cardsContainer"
            role="list"
            class="grid grid-cols-1 gap-3 min-[821px]:grid-cols-[repeat(auto-fill,minmax(320px,1fr))]"
          >
            <li v-for="item in items" :key="item.token" class="flex min-w-0">
              <SharedQaCard :item="item" class="w-full" data-qa-card />
            </li>
          </ul>

          <div
            v-if="
              !loading &&
              !searchError &&
              (nextOffset !== null || items.length > PAGE_SIZE)
            "
            ref="moreSection"
            class="public-qa-more mt-3 flex flex-wrap items-center justify-center gap-x-2.5 gap-y-2 rounded-[9px] border px-4 text-xs leading-none min-[821px]:justify-between min-[821px]:text-[13px]"
          >
            <p
              v-if="loadMoreError"
              role="alert"
              class="w-full text-center text-sm text-warning-700 min-[821px]:text-left"
            >
              {{ t('lens.qa.loadFailedDescription') }}
            </p>
            <p role="status">
              {{
                t('common.pagination.showing', {
                  from: 1,
                  to: items.length,
                  total
                })
              }}
            </p>
            <BaseButton
              v-if="nextOffset !== null"
              class="public-qa-more-button"
              variant="ghost"
              size="sm"
              :loading="loadingMore"
              @click="loadMore"
            >
              {{ t(loadMoreError ? 'common.tryAgain' : 'lens.qa.loadMore') }}
            </BaseButton>
          </div>
        </template>
      </main>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import PublicLensHeader from '@/components/lens/PublicLensHeader.vue'
import PublicQaAccessState from '@/components/lens/PublicQaAccessState.vue'
import SharedQaCard from '@/components/lens/SharedQaCard.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import { getPublicAssistantQa } from '@/api/lens'

const props = defineProps({ slug: { type: String, required: true } })

const { t } = useI18n()
const route = useRoute()
const router = useRouter()

const PAGE_SIZE = 20
const assistant = ref(null)
const items = ref([])
const total = ref(0)
const nextOffset = ref(0)
const loading = ref(true)
const loadingMore = ref(false)
const loadMoreError = ref(false)
const searchError = ref(false)
const accessState = ref(null)
const loaded = ref(false)
const search = ref('')
const listScroll = ref(null)
const accessContainer = ref(null)
const listHeading = ref(null)
const searchInput = ref(null)
const emptyState = ref(null)
const cardsContainer = ref(null)
const moreSection = ref(null)
let requestId = 0
let searchTimer

const listAnnouncement = computed(() => {
  if (loading.value) return t('common.loading')
  if (accessState.value || searchError.value) return ''
  if (!items.value.length) {
    return t(search.value.trim() ? 'lens.qa.searchEmpty' : 'lens.qa.listEmpty')
  }
  return t('lens.qa.publicListSubtitle', { count: total.value })
})

function accessStateFromError(error) {
  const code = error?.response?.data?.code
  if (error?.response?.status === 401 || code === 'AUTHENTICATION_REQUIRED') {
    return 'login-required'
  }
  if (error?.response?.status === 403 && code === 'ASSISTANT_ACCESS_DENIED') {
    return 'forbidden'
  }
  if (error?.response?.status === 404) return 'not-found'
  return 'load-error'
}

function clearResults() {
  assistant.value = null
  items.value = []
  total.value = 0
  nextOffset.value = null
}

function showAccessState(state) {
  accessState.value = state
  if (state === 'load-error') return
  clearResults()
  if (listScroll.value) listScroll.value.scrollTop = 0
}

function focusAccessHeading() {
  accessContainer.value?.querySelector('h1')?.focus({ preventScroll: true })
}

async function load() {
  window.clearTimeout(searchTimer)
  const currentRequest = ++requestId
  loading.value = true
  accessState.value = null
  loadMoreError.value = false
  loadingMore.value = false
  searchError.value = false
  let restoreAccessFocus = false

  try {
    const data = await getPublicAssistantQa(props.slug, {
      limit: PAGE_SIZE,
      offset: 0,
      search: search.value.trim()
    })
    if (currentRequest !== requestId) return
    assistant.value = data?.assistant || null
    items.value = data?.results || []
    total.value = data?.total || 0
    nextOffset.value = data?.next_offset ?? null
  } catch (error) {
    if (currentRequest !== requestId) return
    const state = accessStateFromError(error)
    if (state === 'load-error' && assistant.value) {
      searchError.value = true
    } else {
      restoreAccessFocus =
        searchInput.value !== null &&
        searchInput.value === document.activeElement
      showAccessState(state)
    }
  } finally {
    if (currentRequest === requestId) {
      loading.value = false
      loaded.value = true
    }
  }
  if (restoreAccessFocus) {
    await nextTick()
    if (
      currentRequest === requestId &&
      document.activeElement === document.body
    ) {
      focusAccessHeading()
    }
  }
}

async function retryLoad() {
  const restoreFocus = accessContainer.value?.contains(document.activeElement)
  const expectedRequest = requestId + 1
  await load()
  await nextTick()
  if (
    !restoreFocus ||
    requestId !== expectedRequest ||
    (document.activeElement && document.activeElement !== document.body)
  )
    return
  if (accessState.value === 'load-error') {
    accessContainer.value?.querySelector('button')?.focus()
  } else if (accessState.value) {
    focusAccessHeading()
  } else {
    listHeading.value?.focus()
  }
}

function queueSearch() {
  requestId++
  window.clearTimeout(searchTimer)
  loading.value = true
  loadingMore.value = false
  loadMoreError.value = false
  searchTimer = window.setTimeout(load, 220)
}

function retrySearch() {
  searchInput.value?.focus()
  return load()
}

async function clearSearch() {
  const restoreFocus = emptyState.value?.contains(document.activeElement)
  const expectedRequest = requestId + 1
  search.value = ''
  await load()
  await nextTick()
  if (
    !restoreFocus ||
    requestId !== expectedRequest ||
    (document.activeElement && document.activeElement !== document.body)
  )
    return
  if (accessState.value === 'load-error') {
    accessContainer.value?.querySelector('button')?.focus()
  } else if (accessState.value) {
    focusAccessHeading()
  } else {
    const focusTarget = searchInput.value || listHeading.value
    focusTarget?.focus()
  }
}

async function loadMore() {
  if (nextOffset.value === null || loadingMore.value || loading.value) {
    return
  }
  const currentRequest = requestId
  const previousCount = items.value.length
  const originalFocus = document.activeElement
  const restoreFocus = moreSection.value?.contains(originalFocus)
  loadingMore.value = true
  loadMoreError.value = false
  try {
    const data = await getPublicAssistantQa(props.slug, {
      limit: PAGE_SIZE,
      offset: nextOffset.value,
      search: search.value.trim()
    })
    if (currentRequest !== requestId) return
    if (data?.assistant) assistant.value = data.assistant
    items.value = items.value.concat(data?.results || [])
    nextOffset.value = data?.next_offset ?? null
  } catch (error) {
    if (currentRequest !== requestId) return
    const state = accessStateFromError(error)
    if (state === 'load-error') {
      loadMoreError.value = true
    } else {
      showAccessState(state)
    }
  } finally {
    if (currentRequest === requestId) loadingMore.value = false
  }
  await nextTick()
  if (
    !restoreFocus ||
    currentRequest !== requestId ||
    (document.activeElement &&
      document.activeElement !== document.body &&
      document.activeElement !== originalFocus)
  )
    return
  if (accessState.value) {
    focusAccessHeading()
  } else if (loadMoreError.value) {
    moreSection.value?.querySelector('button')?.focus()
  } else {
    const firstNew =
      cardsContainer.value?.querySelectorAll('[data-qa-card]')[previousCount]
    ;(
      firstNew ||
      moreSection.value?.querySelector('button') ||
      listHeading.value
    )?.focus()
  }
}

function goLogin() {
  router.push({ path: '/login', query: { next: route.fullPath } })
}

function goHome() {
  router.push('/')
}

onMounted(load)
onBeforeUnmount(() => {
  requestId++
  window.clearTimeout(searchTimer)
})
watch(
  () => props.slug,
  () => {
    search.value = ''
    loaded.value = false
    clearResults()
    if (listScroll.value) listScroll.value.scrollTop = 0
    load()
  }
)
</script>

<style>
.public-qa-list-page {
  --qa-list-max-width: 1100px;
  --qa-canvas: #f3f3f5;
  --qa-panel: #fff;
  --qa-line: #e8e8ec;
  --qa-line-strong: #dcdce1;
  --qa-text: #17181c;
  --qa-muted: #6b6e77;
  --qa-icon: #8d9099;
  --qa-chip: #ececf0;
  --qa-accent: #6384f4;
  --qa-focus: #4a68d8;
  --qa-card-shadow: 0 1px 2px rgb(23 24 28 / 3%), 0 4px 16px rgb(23 24 28 / 4%);
  background: var(--qa-canvas);
}
html[data-theme='dark'] .public-qa-list-page {
  --qa-canvas: #1b1c20;
  --qa-panel: #222328;
  --qa-line: #2e3036;
  --qa-line-strong: #3a3c44;
  --qa-text: #ececef;
  --qa-muted: #9c9fa9;
  --qa-icon: #7c7f89;
  --qa-chip: #2c2e35;
  --qa-accent: #849df7;
  --qa-focus: #aebdfb;
  --qa-card-shadow: 0 1px 2px rgb(0 0 0 / 30%), 0 4px 16px rgb(0 0 0 / 18%);
}
.public-qa-list-scroll {
  min-height: 0;
  flex: 1 1 0;
  overflow: auto;
  scroll-padding-block: 8px;
  overscroll-behavior-y: contain;
}
.public-qa-list-scroll::-webkit-scrollbar {
  width: 8px;
}
.public-qa-list-scroll::-webkit-scrollbar-thumb {
  border-radius: 4px;
  background: var(--qa-line-strong);
}
.public-qa-list-main {
  max-width: var(--qa-list-max-width);
  font-family:
    'Inter',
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
.public-qa-access-main {
  --qa-access-padding: 24px;
  padding-inline-start: var(--qa-access-padding);
}
@media (width < 1048px) {
  .public-qa-list-page:has(.public-qa-access-main) {
    container-type: inline-size;
  }
  .public-qa-access-main {
    /* Keep access messages centered if a classic scrollbar takes up space. */
    padding-inline-end: clamp(
      0px,
      calc(var(--qa-access-padding) + 100% - 100cqi),
      var(--qa-access-padding)
    );
  }
}
/* Three 320px cards, two 12px gaps, and 32px on each side. */
@media (min-width: 1048px) {
  .public-qa-list-page {
    container-type: inline-size;
  }
  .public-qa-list-main {
    --qa-list-padding: 32px;
    --qa-list-width: min(100cqi, var(--qa-list-max-width));
    --qa-list-start: calc((100cqi - var(--qa-list-width)) / 2);
    --qa-list-room: calc(100% - var(--qa-list-start));
    margin-inline-start: var(--qa-list-start);
    width: var(--qa-list-room);
    /* Keep the same content width when results need a scrollbar. */
    padding-inline-end: clamp(
      0px,
      calc(var(--qa-list-room) - var(--qa-list-width) + var(--qa-list-padding)),
      var(--qa-list-padding)
    );
  }
  .public-qa-access-main {
    --qa-list-padding: 24px;
  }
}
@media (max-height: 320px) {
  .public-qa-access-main {
    padding-block: 8px;
  }
  .public-qa-access-main .qa-access-state {
    padding-block: 4px;
  }
  .public-qa-access-main .qa-access-state > div {
    row-gap: 7px;
  }
}
@media (max-width: 400px) and (max-height: 320px) {
  .public-qa-access-main {
    --qa-access-padding: 12px;
  }
  .public-qa-access-main .qa-access-state {
    padding-inline: 12px;
  }
}
.public-qa-heading {
  color: var(--qa-text);
}
.public-qa-caption {
  color: var(--qa-muted);
}
.public-qa-empty,
.public-qa-search,
.public-qa-more {
  background: var(--qa-panel);
  border-color: var(--qa-line);
}
.public-qa-empty {
  box-shadow: var(--qa-card-shadow);
}
.public-qa-more {
  min-height: 50px;
  padding-block: 2px;
  color: var(--qa-muted);
}
.public-qa-more-button {
  height: 44px;
  min-width: 44px;
  padding-block: 0;
  color: var(--qa-text);
}
.public-qa-more-button:hover {
  background: var(--qa-chip);
  color: var(--qa-text);
}
.public-qa-more-button:focus-visible {
  outline: 2px solid var(--qa-focus);
  outline-offset: 2px;
}
.public-qa-empty-icon {
  background: var(--qa-chip);
  color: var(--qa-icon);
}
.public-qa-search-icon {
  color: var(--qa-text);
  opacity: 0.6;
}
.public-qa-search-input::placeholder {
  color: var(--qa-muted);
}
.public-qa-search {
  --qa-search-height: 36px;
  --qa-search-padding: 10px;
  --qa-search-inset: 4px;
  padding-block: calc(var(--qa-search-padding) - var(--qa-search-inset));
}
.public-qa-search-field::before {
  content: '';
  position: absolute;
  inset: var(--qa-search-inset) 0;
  border: 1px solid var(--qa-line-strong);
  border-radius: 8px;
  background: var(--qa-canvas);
  pointer-events: none;
}
.public-qa-search-input {
  height: calc(var(--qa-search-height) + 2 * var(--qa-search-inset));
  --sl-form-bg: transparent;
  --sl-form-text: var(--qa-text);
}
.public-qa-search-input:focus {
  outline: none;
  box-shadow: none;
}
.public-qa-search-field:focus-within::before {
  background: var(--qa-panel);
  border-color: var(--qa-accent);
  outline: 2px solid var(--qa-focus);
  outline-offset: 1px;
}
@media (min-width: 821px) {
  .public-qa-empty {
    box-shadow: none;
  }

  .public-qa-more {
    min-height: 54px;
    padding-block: 4px;
  }

  .public-qa-search {
    --qa-search-height: 34px;
    --qa-search-padding: 12px;
    --qa-search-inset: 5px;
  }
}
.public-qa-empty-action {
  display: inline-flex;
  min-height: 44px;
  align-items: center;
  justify-content: center;
  padding: 0 18px;
  border-radius: 999px;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
}
.public-qa-empty-action:focus-visible {
  outline: 2px solid var(--qa-focus);
  outline-offset: 2px;
}
.public-qa-ask {
  position: relative;
  min-height: 36px;
  border: 1px solid transparent;
  background: linear-gradient(180deg, #7c99f8 0%, #6384f4 100%);
  box-shadow: 0 1px 2px rgb(99 132 244 / 25%);
  color: white;
  text-decoration: none;
}
.public-qa-ask::after {
  position: absolute;
  inset: -5px -1px;
  content: '';
}
html[data-theme='dark'] .public-qa-ask {
  background: #849df7;
  box-shadow: none;
  color: #0f1530;
}
@media (min-width: 821px) and (hover: hover) and (pointer: fine) and (not (any-pointer: coarse)) {
  .public-qa-more {
    padding-block: 12px;
  }

  .public-qa-more-button {
    height: 28px;
  }

  .public-qa-search {
    --qa-search-inset: 0px;
  }

  .public-qa-empty-action {
    min-height: 36px;
    height: 36px;
  }

  .public-qa-ask::after {
    content: none;
  }
}
</style>
