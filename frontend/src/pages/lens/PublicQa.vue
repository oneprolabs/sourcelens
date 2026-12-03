<template>
  <div
    class="qa-screen-view flex h-dvh flex-col bg-surface-sunken"
    :class="{
      'qa-access-page': accessState && !loading,
      'qa-detail-page': qa && !loading
    }"
  >
    <PublicLensHeader
      :assistant-name="qa?.assistant_name"
      :assistant-slug="qa?.assistant_slug"
      :show-qa-link="true"
      :public-access="qa?.access_policy === 'public'"
    />
    <div ref="detailScroll" class="public-qa-detail-scroll">
      <main
        class="mx-auto min-h-full w-full max-w-[820px]"
        :class="
          accessState && !loading
            ? 'public-qa-detail-gate flex flex-col justify-center p-6'
            : 'public-qa-detail-main px-3 pt-3.5 pb-[calc(1.75rem+env(safe-area-inset-bottom))] min-[821px]:px-8 min-[821px]:pt-4 min-[821px]:pb-8'
        "
      >
        <BaseLoading v-if="loading" />

        <div v-else-if="accessState" ref="accessContainer">
          <PublicQaAccessState
            :type="accessState"
            :can-browse="Boolean(alternateListSlug)"
            @login="goLogin"
            @home="goHome"
            @retry="retryLoad"
            @browse="browseOtherQa"
          />
        </div>

        <article v-else-if="qa" class="flex flex-col gap-3">
          <div>
            <h1
              ref="qaHeading"
              tabindex="-1"
              class="qa-detail-title text-[17px]/[1.3] font-semibold min-[821px]:text-[20px]/[1.3]"
            >
              {{ qa.title || qa.question }}
            </h1>
            <div
              class="qa-detail-meta mt-0.5 flex flex-wrap items-center gap-2 text-[12.5px]/[1.5] min-[821px]:mt-0 min-[821px]:text-[13px]/[1.5]"
            >
              <span
                class="qa-detail-facts inline-flex min-h-[22px] flex-wrap items-center gap-x-2 gap-y-1"
              >
                <time
                  v-if="qa.published_at"
                  :datetime="qa.published_at"
                  :title="formatDate(qa.published_at, 'yyyy-MM-dd HH:mm')"
                >
                  {{ formatRelativeTime(qa.published_at, locale) }}
                </time>
                <span class="inline-flex items-center gap-2">
                  <span v-if="qa.published_at" aria-hidden="true">·</span>
                  {{ t('lens.qa.viewCount', { count: qa.view_count }) }}
                </span>
              </span>
              <span
                v-if="qa.access_policy === 'public'"
                class="qa-detail-badge qa-detail-badge-positive"
              >
                {{ t('lens.qa.detailPublicAccess') }}
              </span>
              <span
                v-else-if="qa.access_policy === 'login'"
                class="qa-detail-badge"
              >
                {{ t('lens.qa.detailLoginAccess') }}
              </span>
              <span
                v-if="qa.is_listed === true"
                class="qa-detail-badge qa-detail-badge-positive"
              >
                {{ t('lens.qa.detailListed') }}
              </span>
            </div>
            <p v-if="languageMismatch" class="qa-detail-meta mt-1 text-xs">
              {{
                t('lens.qa.contentLanguageNotice', {
                  language: contentLanguageLabel
                })
              }}
            </p>
            <p
              v-else-if="!contentLanguageKey"
              class="qa-detail-meta mt-1 text-xs"
            >
              {{ t('lens.qa.originalLanguageNotice') }}
            </p>
          </div>

          <section
            class="flex flex-col items-end gap-3"
            :aria-labelledby="`shared-question-${token}`"
          >
            <h2 :id="`shared-question-${token}`" class="sr-only">
              {{ t('lens.qa.question') }}
            </h2>
            <SharedQaFileList
              v-if="qa.input_attachments?.length"
              class="w-full max-w-[92%] min-[821px]:max-w-[80%]"
              :files="qa.input_attachments"
              :label="t('lens.qa.inputAttachments')"
              @preview="openPreview"
              @download="downloadFile"
            />
            <p
              class="qa-question-bubble max-w-[92%] whitespace-pre-wrap rounded-[20px] rounded-br-[6px] border border-transparent px-3 py-[9px] text-sm/[1.8] min-[821px]:max-w-[80%] min-[821px]:px-3.5 min-[821px]:py-2.5 min-[821px]:text-[13.5px]/[1.8]"
            >
              {{ qa.question }}
            </p>
          </section>

          <section
            class="flex gap-[11px]"
            :aria-labelledby="`shared-answer-${token}`"
          >
            <span
              class="qa-detail-avatar flex h-6 w-6 shrink-0 items-center justify-center rounded-[7px] min-[821px]:h-7 min-[821px]:w-7"
              aria-hidden="true"
            >
              <svg
                width="15"
                height="15"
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
            </span>
            <div class="min-w-0 flex-1">
              <h2 :id="`shared-answer-${token}`" class="sr-only">
                {{ t('lens.qa.answer') }}
              </h2>
              <div
                :lang="answerLang"
                class="qa-detail-answer border border-transparent px-1 py-0.5 text-[15px]/[1.9]"
              >
                <MarkdownRenderer :content="qa.answer || ''" />
              </div>
            </div>
          </section>

          <section v-if="qa.output_files?.length" class="flex flex-col gap-2.5">
            <h2
              class="qa-detail-meta qa-file-heading flex items-center gap-2 text-[10px] font-semibold uppercase leading-none tracking-[0.09em] after:h-px after:flex-1"
            >
              {{ t('lens.qa.outputFiles') }}
            </h2>
            <SharedQaFileList
              :files="qa.output_files"
              :label="t('lens.qa.outputFiles')"
              @preview="openPreview"
              @download="downloadFile"
            />
          </section>

          <div
            class="qa-detail-actions flex flex-wrap justify-end gap-1 border-t pt-2"
          >
            <button type="button" class="qa-detail-action" @click="exportPdf">
              <Download :size="14" :stroke-width="2" aria-hidden="true" />
              {{ t('lens.qa.exportPdf') }}
            </button>
            <button type="button" class="qa-detail-action" @click="copyLink">
              <Copy :size="14" :stroke-width="2" aria-hidden="true" />
              {{ t('lens.share.copyLink') }}
            </button>
          </div>

          <div
            v-if="qa.assistant_slug"
            class="qa-detail-cta sticky bottom-3 flex flex-wrap items-center gap-3 rounded-[18px] border p-3 text-sm/[1.4] min-[821px]:rounded-[16px] min-[821px]:p-4"
          >
            <div
              class="min-w-[min(200px,100%)] flex-1 tracking-[0.07px] [overflow-wrap:anywhere]"
            >
              <b class="qa-detail-title font-bold leading-[normal]">
                {{ t('lens.qa.ctaTitle') }}
              </b>
              <div
                class="qa-detail-meta text-xs/[1.4] min-[821px]:text-[13px]/[1.4]"
              >
                {{ t('lens.qa.ctaDescription') }}
              </div>
            </div>
            <router-link
              :to="`/lens/assistants/${qa.assistant_slug}/chat`"
              :aria-description="qa.assistant_name"
              :title="qa.assistant_name"
              class="qa-continue inline-flex min-h-9 min-w-11 max-w-full items-center justify-center rounded-full border border-transparent px-[18px] py-1.5 text-center text-[12.5px]/none font-semibold no-underline"
            >
              {{ t('lens.qa.ctaAction') }}
            </router-link>
          </div>
        </article>
      </main>
    </div>
    <FilePreviewModal
      :file="previewFile"
      drawer
      @close="closePreview"
      @download="downloadFile"
    />
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { Copy, Download } from '@lucide/vue'

import PublicLensHeader from '@/components/lens/PublicLensHeader.vue'
import PublicQaAccessState from '@/components/lens/PublicQaAccessState.vue'
import FilePreviewModal from '@/components/lens/FilePreviewModal.vue'
import SharedQaFileList from '@/components/lens/SharedQaFileList.vue'
import MarkdownRenderer from '@/components/ui/MarkdownRenderer.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import { getPublicQa, getPublicQaPdf } from '@/api/lens'
import { copyToClipboard } from '@/utils/clipboard'
import { toAnswerLocale, toDocumentLang } from '@/utils/documentLang'
import { formatDate } from '@/utils/formatting'
import { formatRelativeTime } from '@/utils/timezone'
import { qaShareUrl } from '@/utils/lens'
import { fetchDeliverableBlob } from '@/utils/filePreview'
import { downloadQaPdf } from '@/utils/qaPdf'
import { useSessionActivity } from '@/composables/useSessionActivity'
import { useToast } from '@/composables/useToast'
import { useUserStore } from '@/store/user'

const props = defineProps({ token: { type: String, required: true } })

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()
const { showSuccess, showError } = useToast()
const userStore = useUserStore()
const sessionActivity = useSessionActivity()

const qa = ref(null)
const loading = ref(true)
const accessState = ref(null)
const alternateListSlug = ref('')
const previewFile = ref(null)
const detailScroll = ref(null)
const accessContainer = ref(null)
const qaHeading = ref(null)
const isAuthenticated = computed(() => userStore.isAuthenticated)
let requestId = 0
const previousTitle = document.title
let pageTitle = null
const contentLanguageKey = computed(() =>
  toAnswerLocale(qa.value?.content_language)
)
const answerLang = computed(() =>
  contentLanguageKey.value
    ? toDocumentLang(contentLanguageKey.value)
    : undefined
)
const contentLanguageLabel = computed(() =>
  t(`settings.preferences.languages.${contentLanguageKey.value}`)
)
const languageMismatch = computed(
  () =>
    Boolean(contentLanguageKey.value) &&
    contentLanguageKey.value !== locale.value
)

function accessStateFromError(error) {
  const code = error?.response?.data?.code
  if (
    error?.response?.status === 401 ||
    (error?.response?.status === 403 && code === 'AUTHENTICATION_REQUIRED')
  ) {
    return 'login-required'
  }
  if (error?.response?.status === 403 && code === 'ASSISTANT_ACCESS_DENIED') {
    return 'forbidden'
  }
  if (error?.response?.status === 404) {
    if (code === 'SHARED_QA_UNPUBLISHED') return 'unpublished'
    if (code === 'SHARED_QA_ASSISTANT_UNAVAILABLE')
      return 'assistant-unavailable'
    return 'not-found'
  }
  return 'load-error'
}

const accessTitleKeys = {
  'login-required': 'lens.qa.loginRequiredTitle',
  forbidden: 'lens.qa.accessDeniedTitle',
  'load-error': 'lens.qa.loadFailedTitle',
  unpublished: 'lens.qa.unpublishedTitle',
  'assistant-unavailable': 'lens.qa.assistantUnavailableTitle',
  'not-found': 'lens.qa.notFound'
}

function syncAccessTitle() {
  if (!accessState.value) return
  pageTitle = t(accessTitleKeys[accessState.value])
  document.title = pageTitle
}

function setAccessStateAfterError(error) {
  accessState.value = accessStateFromError(error)
  const payload = error?.response?.data
  const slug = payload?.data?.assistant_slug ?? payload?.assistant_slug
  if (
    accessState.value === 'unpublished' &&
    typeof slug === 'string' &&
    /^[\w-]+$/.test(slug)
  ) {
    alternateListSlug.value = slug
  }
  syncAccessTitle()
}

async function load() {
  const currentRequest = ++requestId
  loading.value = true
  accessState.value = null
  alternateListSlug.value = ''
  qa.value = null
  previewFile.value = null

  try {
    const data = await getPublicQa(props.token)
    if (currentRequest !== requestId) return
    qa.value = data
    const title = qa.value?.title || qa.value?.question
    if (title) {
      pageTitle = title
      document.title = pageTitle
    }
  } catch (error) {
    if (currentRequest !== requestId) return
    setAccessStateAfterError(error)
  } finally {
    if (currentRequest === requestId) loading.value = false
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
    accessContainer.value?.querySelector('h1')?.focus()
  } else {
    qaHeading.value?.focus()
  }
}

async function copyLink() {
  if (await copyToClipboard(qaShareUrl(props.token))) {
    showSuccess(t('lens.qa.copied'))
  } else {
    showError(t('lens.qa.copyFailed'))
  }
}

async function exportPdf() {
  try {
    const response = await getPublicQaPdf(props.token)
    downloadQaPdf(response, {
      summary: qa.value?.title,
      question: qa.value?.question
    })
    sessionActivity.notify({
      duration: 5000,
      message: t('lens.qa.pdfGenerated', {
        title: qa.value?.title || t('lens.qa.genericAgent')
      }),
      to: route.fullPath,
      type: 'success'
    })
  } catch {
    sessionActivity.notify({
      duration: 8000,
      message: t('lens.qa.pdfGenerationFailed'),
      to: route.fullPath,
      type: 'error'
    })
  }
}

function openPreview(file) {
  previewFile.value = file
}

function closePreview() {
  previewFile.value = null
}

async function downloadFile(file) {
  if (!file?.url) return
  try {
    const blob = await fetchDeliverableBlob(file)
    const objectUrl = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = objectUrl
    link.download = file.filename || 'download'
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(objectUrl)
  } catch {
    showError(t('lens.chat.downloadFailed'))
  }
}

function goLogin() {
  router.push({ path: '/login', query: { next: route.fullPath } })
}

function goHome() {
  router.push('/')
}

function browseOtherQa() {
  if (alternateListSlug.value) {
    router.push({
      name: 'PublicQaList',
      params: { slug: alternateListSlug.value }
    })
  }
}

onMounted(load)
watch(locale, syncAccessTitle)
watch(
  () => props.token,
  () => {
    if (detailScroll.value) detailScroll.value.scrollTop = 0
    load()
  }
)
watch(isAuthenticated, (authenticated) => {
  if (authenticated && accessState.value === 'login-required') {
    load()
  }
})
onBeforeUnmount(() => {
  requestId++
  if (pageTitle !== null && document.title === pageTitle) {
    document.title = previousTitle
  }
})
</script>

<style>
.public-qa-detail-scroll {
  --qa-scroll-thumb: #dcdce1;
  min-height: 0;
  flex: 1 1 0;
  overflow: auto;
  scroll-padding-block: 8px;
  overscroll-behavior-y: contain;
}

@media (min-width: 860px) {
  .public-qa-detail-scroll {
    scrollbar-gutter: stable both-edges;
  }
}

@media (width < 360px) {
  .qa-detail-page .public-qa-detail-scroll {
    scrollbar-gutter: stable;
  }
}

@media (360px <= width < 860px) {
  .qa-detail-page {
    container-type: inline-size;
  }

  .qa-detail-page .public-qa-detail-main {
    --qa-detail-padding: 12px;
    --qa-detail-width: min(100cqi, 820px);
    --qa-detail-start: calc((100cqi - var(--qa-detail-width)) / 2);
    --qa-detail-room: calc(100% - var(--qa-detail-start));
    width: var(--qa-detail-room);
    margin-inline-start: var(--qa-detail-start);
    /* Take the scrollbar from the end padding so the content stays put. */
    padding-inline-end: clamp(
      0px,
      calc(
        var(--qa-detail-room) - var(--qa-detail-width) +
          var(--qa-detail-padding)
      ),
      var(--qa-detail-padding)
    );
  }
}

@media (821px <= width < 860px) {
  .qa-detail-page .public-qa-detail-main {
    --qa-detail-padding: 32px;
  }
}

.public-qa-detail-gate {
  --qa-detail-gate-padding: 24px;
  padding-inline: var(--qa-detail-gate-padding);
}

@media (width < 821px) {
  .qa-screen-view.qa-access-page {
    container-type: inline-size;
  }

  .public-qa-detail-gate {
    /* Keep the message centered when a classic scrollbar takes up space. */
    padding-inline-end: clamp(
      0px,
      calc(var(--qa-detail-gate-padding) + 100% - 100cqi),
      var(--qa-detail-gate-padding)
    );
  }
}

@media (821px <= width < 860px) {
  .qa-access-page .public-qa-detail-scroll {
    scrollbar-gutter: stable both-edges;
  }
}

@media (max-height: 360px) {
  .public-qa-detail-gate {
    --qa-detail-gate-padding: 12px;
    padding-block: 8px;
  }

  .public-qa-detail-gate .qa-access-state {
    padding-block: 4px;
    padding-inline: 8px;
  }

  .public-qa-detail-gate .qa-access-state > div {
    row-gap: 7px;
  }
}

@media (max-width: 400px) and (max-height: 320px) {
  .public-qa-detail-gate {
    --qa-detail-gate-padding: 8px;
  }
}

html[data-theme='dark'] .public-qa-detail-scroll {
  --qa-scroll-thumb: #3a3c44;
}

.public-qa-detail-scroll::-webkit-scrollbar {
  width: 8px;
  height: 8px;
}

.public-qa-detail-scroll::-webkit-scrollbar-thumb {
  border-radius: 4px;
  background: var(--qa-scroll-thumb);
}

.qa-detail-page {
  --qa-detail-ink: #17181c;
  --qa-detail-copy: #43454c;
  --qa-detail-muted: #6b6e77;
  --qa-detail-accent: #6384f4;
  --qa-detail-on-accent: #fff;
  --qa-detail-focus: #4a68d8;
  --qa-detail-bubble: #eff3ff;
  --qa-detail-surface: #fff;
  --qa-detail-line: #e8e8ec;
  --qa-detail-chip: #ececf0;
  --qa-detail-positive-bg: #e6f7ef;
  --qa-detail-positive-text: #14764f;
  --qa-detail-shadow:
    0 6px 20px rgb(23 24 28 / 10%), 0 18px 48px rgb(23 24 28 / 8%);
  background: #f3f3f5;
}

html[data-theme='dark'] .qa-detail-page {
  --qa-detail-ink: #ececef;
  --qa-detail-copy: #c6c8cf;
  --qa-detail-muted: #9c9fa9;
  --qa-detail-accent: #849df7;
  --qa-detail-on-accent: #0f1530;
  --qa-detail-focus: #aebdfb;
  --qa-detail-bubble: rgb(132 157 247 / 15%);
  --qa-detail-surface: #222328;
  --qa-detail-line: #2e3036;
  --qa-detail-chip: #2c2e35;
  --qa-detail-positive-bg: rgb(73 211 154 / 14%);
  --qa-detail-positive-text: #49d39a;
  --qa-detail-shadow: 0 8px 24px rgb(0 0 0 / 50%), 0 20px 48px rgb(0 0 0 / 40%);
  background: #1b1c20;
}

.qa-detail-title,
.qa-question-bubble {
  color: var(--qa-detail-ink);
  overflow-wrap: anywhere;
}

.qa-detail-meta {
  color: var(--qa-detail-muted);
}

.qa-detail-badge {
  display: inline-flex;
  height: 20px;
  align-items: center;
  padding-inline: 9px;
  border-radius: 999px;
  background: var(--qa-detail-chip);
  font-size: 11px;
  font-weight: 500;
  letter-spacing: 0.07px;
  line-height: 1;
  white-space: nowrap;
}

.qa-detail-badge-positive {
  background: var(--qa-detail-positive-bg);
  color: var(--qa-detail-positive-text);
}

@media (width < 388px) {
  .qa-detail-meta:has(> .qa-detail-badge) > .qa-detail-facts {
    flex-basis: 100%;
  }
}

@media (min-width: 821px) {
  .qa-detail-badge {
    height: 22px;
    padding-inline: 10px;
    font-size: 12px;
  }
}

.qa-file-heading {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
}

.qa-file-heading::after {
  background: var(--qa-detail-line);
}

.qa-question-bubble {
  background: var(--qa-detail-bubble);
}

.qa-detail-title,
.qa-detail-badge,
.qa-question-bubble,
.qa-detail-answer,
.qa-detail-cta {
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

.qa-question-bubble,
.qa-detail-answer {
  letter-spacing: 0.07px;
}

.qa-detail-avatar {
  background: var(--qa-detail-accent);
  color: var(--qa-detail-on-accent);
}

.qa-detail-answer .markdown-content {
  color: var(--qa-detail-copy);
  overflow-wrap: anywhere;
}

.qa-detail-answer .markdown-content > :is(p, ul, ol) {
  margin-bottom: 8px;
  line-height: inherit;
}

.qa-detail-answer .markdown-content > :is(ul, ol) {
  margin-inline-start: 0;
  padding-inline-start: 20px;
}

.qa-detail-answer .markdown-content > :is(ul, ol) > li {
  color: inherit;
}

.qa-detail-answer
  .markdown-content
  > :is(ul, ol)
  > li:not([hidden])
  ~ li:not([hidden]) {
  margin-block: 0;
}

.qa-detail-answer .markdown-content :is(strong, b) {
  color: var(--qa-detail-ink);
}

.qa-detail-answer .markdown-content > p > code,
.qa-detail-answer .markdown-content > :is(ul, ol) > li > code {
  padding: 1px 5px;
  border-radius: 3px;
  background: var(--qa-detail-chip);
  color: inherit;
  font:
    400 12px 'JetBrains Mono',
    ui-monospace,
    monospace;
}

.qa-detail-answer .markdown-content > :last-child {
  margin-bottom: 0;
}

.qa-detail-cta {
  background: var(--qa-detail-surface);
  border-color: var(--qa-detail-line);
  box-shadow: var(--qa-detail-shadow);
}

.qa-detail-page
  article:has(> :not(.qa-detail-cta) :focus-visible)
  > .qa-detail-cta {
  position: static;
}

.qa-detail-actions {
  border-color: var(--qa-detail-line);
}

.qa-detail-action {
  display: inline-flex;
  min-width: 44px;
  min-height: 44px;
  align-items: center;
  justify-content: center;
  gap: 4px;
  border-radius: 8px;
  padding: 4px 10px;
  color: var(--qa-detail-muted);
  font-size: 12px;
}

.qa-detail-action:hover {
  background: var(--qa-detail-chip);
  color: var(--qa-detail-ink);
}

.qa-detail-action:focus-visible {
  outline: 2px solid var(--qa-detail-focus);
  outline-offset: 1px;
}

@media (min-width: 821px) and (hover: hover) and (pointer: fine) {
  .qa-detail-action {
    min-height: 30px;
    padding-inline: 8px;
  }
}

.qa-continue {
  position: relative;
  background: linear-gradient(180deg, #7c99f8 0%, #6384f4 100%);
  box-shadow: 0 1px 2px rgb(99 132 244 / 25%);
  color: #0f1530;
  overflow-wrap: anywhere;
}

.qa-continue:focus-visible {
  outline: 2px solid var(--qa-detail-accent);
  outline-offset: 2px;
}

@media (hover: hover) {
  .qa-continue:hover {
    filter: brightness(1.08);
  }
}

@media (prefers-reduced-motion: no-preference) {
  .qa-continue {
    transition: filter 0.14s;
  }
}

@media (width < 821px), (hover: none), (any-pointer: coarse) {
  .qa-continue::after {
    position: absolute;
    inset: -5px 0;
    content: '';
  }
}

html[data-theme='dark'] .qa-continue {
  background: var(--qa-detail-accent);
  box-shadow: none;
}
</style>
