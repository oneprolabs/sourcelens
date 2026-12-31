<script setup>
import { nextTick, onUnmounted, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Download, Maximize2, Minimize2, X } from '@lucide/vue'

import MarkdownRenderer from '@/components/ui/MarkdownRenderer.vue'
import {
  acquireBodyScrollLock,
  isTopDialog,
  registerDialog,
  releaseBodyScrollLock,
  unregisterDialog
} from '@/components/ui/dialogScrollLock'
import { fetchDeliverableBlob, previewKind } from '@/utils/filePreview'
import { escapeHtml } from '@/utils/sanitize'

const props = defineProps({
  // The delivered file to preview, or null when the modal is closed.
  file: { type: Object, default: null },
  drawer: { type: Boolean, default: false },
  allowHtmlLinks: { type: Boolean, default: false },
  allowHtmlSource: { type: Boolean, default: true },
  showHtmlPreviewNote: { type: Boolean, default: true }
})

const emit = defineEmits(['close', 'download'])

const { t } = useI18n()

const kind = ref('')
const objectUrl = ref('')
const textContent = ref('')
const showSource = ref(false)
const htmlPreviewDocument = ref('')
const docxHost = ref(null)
const workbook = ref(null)
const sheetNames = ref([])
const selectedSheet = ref('')
const sheetId = useId()
const pptxHost = ref(null)
const pptxScale = ref(1)
const slidePosition = ref(0)
const slideCount = ref(0)
const previewPanel = ref(null)
const closeButton = ref(null)
const isFullscreen = ref(false)
const loading = ref(false)
const failed = ref(false)
let currentUrl = ''
let loadSeq = 0
let pptxPreviewer = null
let pptxBuffer = null
let previousFocus = null
let dialogActive = false
const dialogToken = Symbol('file-preview')
const pptxViewport = { width: 900, height: 620 }

function getPptxPreviewSize() {
  if (props.drawer || !isFullscreen.value || !previewPanel.value) {
    return pptxViewport
  }

  const header = previewPanel.value.querySelector('.preview-header')
  return {
    width: previewPanel.value.clientWidth,
    height: Math.max(
      previewPanel.value.clientHeight - (header?.offsetHeight || 0),
      1
    )
  }
}

function waitForPptxLayout() {
  return new Promise((resolve) => {
    requestAnimationFrame(() => requestAnimationFrame(resolve))
  })
}

async function renderPptx(buffer, seq) {
  await nextTick()
  await waitForPptxLayout()
  if (seq !== loadSeq || !pptxHost.value) {
    return
  }
  const { init: initPptxPreview } = await import('pptx-preview')
  if (seq !== loadSeq || !pptxHost.value) return
  pptxPreviewer?.destroy()
  pptxHost.value.innerHTML = ''
  const previewer = initPptxPreview(pptxHost.value, {
    ...getPptxPreviewSize(),
    mode: 'slide'
  })
  pptxPreviewer = previewer
  await previewer.preview(buffer)
  if (seq === loadSeq && pptxPreviewer === previewer) {
    slideCount.value = previewer.slideCount
    slidePosition.value = previewer.currentIndex + 1
  }
}

function renderSheet(name) {
  if (!workbook.value || !name) return ''
  const XLSX = workbook.value.XLSX
  const rows = XLSX.utils.sheet_to_json(workbook.value.sheetMap[name], {
    header: 1,
    defval: '',
    raw: false
  })
  return `<table class="preview-spreadsheet-table"><tbody>${rows
    .map(
      (row) =>
        `<tr>${row
          .map((cell) => `<td>${escapeHtml(String(cell))}</td>`)
          .join('')}</tr>`
    )
    .join('')}</tbody></table>`
}

function updateSheet(name) {
  selectedSheet.value = name
}

function onSheetKeydown(event) {
  const names = sheetNames.value
  if (!names.length) return
  const index = names.indexOf(selectedSheet.value)
  const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key]
  const next = step
    ? (index + names.length + step) % names.length
    : event.key === 'Home'
      ? 0
      : event.key === 'End'
        ? names.length - 1
        : null
  if (next === null) return
  event.preventDefault()
  const tab = event.currentTarget.querySelectorAll('[role="tab"]')[next]
  updateSheet(names[next])
  nextTick(() => tab?.focus())
}

function cleanup() {
  if (currentUrl) {
    URL.revokeObjectURL(currentUrl)
    currentUrl = ''
  }
  objectUrl.value = ''
  textContent.value = ''
  showSource.value = false
  htmlPreviewDocument.value = ''
  pptxBuffer = null
  slideCount.value = 0
  slidePosition.value = 0
  workbook.value = null
  sheetNames.value = []
  selectedSheet.value = ''
  if (pptxPreviewer) {
    pptxPreviewer.destroy()
    pptxPreviewer = null
  }
  if (pptxHost.value) {
    pptxHost.value.innerHTML = ''
  }
  if (docxHost.value) {
    docxHost.value.innerHTML = ''
  }
}

async function load(file) {
  // Bump the sequence so any in-flight load resolving later is discarded;
  // this prevents leaked object URLs and cross-file renders on rapid
  // preview switches.
  const seq = ++loadSeq
  cleanup()
  failed.value = false
  if (!file) {
    kind.value = ''
    return
  }
  kind.value = previewKind(file)
  if (!kind.value) {
    failed.value = true
    return
  }
  loading.value = true
  try {
    const blob = await fetchDeliverableBlob(file)
    if (seq !== loadSeq) {
      return
    }
    if (kind.value === 'pptx') {
      pptxBuffer = await blob.arrayBuffer()
      await renderPptx(pptxBuffer, seq)
    } else if (kind.value === 'docx') {
      const { renderAsync } = await import('docx-preview')
      await nextTick()
      if (seq !== loadSeq || !docxHost.value) {
        return
      }
      await renderAsync(blob, docxHost.value, docxHost.value, {
        breakPages: true,
        ignoreHeight: false,
        ignoreWidth: false,
        inWrapper: true,
        renderComments: false,
        renderEndnotes: true,
        renderFooters: true,
        renderFootnotes: true,
        renderHeaders: true
      })
    } else if (kind.value === 'xlsx') {
      const XLSX = await import('xlsx')
      const parsed = XLSX.read(await blob.arrayBuffer(), {
        type: 'array',
        cellText: true,
        cellDates: true
      })
      if (seq !== loadSeq) return
      const names = parsed.SheetNames || []
      workbook.value = {
        XLSX,
        sheetMap: parsed.Sheets
      }
      sheetNames.value = names
      selectedSheet.value = names[0] || ''
    } else if (['text', 'markdown', 'html'].includes(kind.value)) {
      const text = await blob.text()
      if (seq !== loadSeq) {
        return
      }
      textContent.value = text
      if (kind.value === 'html') {
        htmlPreviewDocument.value = buildHtmlPreviewDocument(text)
      }
    } else {
      const url = URL.createObjectURL(blob)
      if (seq !== loadSeq) {
        URL.revokeObjectURL(url)
        return
      }
      currentUrl = url
      objectUrl.value = url
    }
  } catch {
    if (seq === loadSeq) {
      failed.value = true
    }
  } finally {
    if (seq === loadSeq) {
      loading.value = false
    }
  }
}

function buildHtmlPreviewDocument(source) {
  const parser = new DOMParser()
  const document = parser.parseFromString(source, 'text/html')
  document
    .querySelectorAll('script, base, meta[http-equiv="refresh"]')
    .forEach((element) => element.remove())
  document.querySelectorAll('a, area').forEach((element) => {
    const href = element.getAttribute('href')?.trim() || ''
    element.removeAttribute('xlink:href')
    element.removeAttribute('download')
    element.removeAttribute('ping')
    element.removeAttribute('attributionsrc')
    if (props.allowHtmlLinks && href.startsWith('#')) {
      // Bare fragments in srcdoc resolve against the parent application's URL.
      element.setAttribute('href', `about:srcdoc${href}`)
      element.setAttribute('target', '_self')
    } else if (
      props.allowHtmlLinks &&
      /^https?:\/\//i.test(href) &&
      URL.canParse(href)
    ) {
      element.setAttribute('target', '_blank')
      element.setAttribute('rel', 'noopener noreferrer')
    } else {
      element.removeAttribute('href')
    }
  })
  const policy =
    "default-src 'none'; img-src data: blob:; style-src 'unsafe-inline' data:; " +
    "font-src data:; form-action 'none'; base-uri 'none'"
  const policyTag = `<meta http-equiv="Content-Security-Policy" content="${policy}">`
  document.head.insertAdjacentHTML('afterbegin', policyTag)
  return `<!doctype html>${document.documentElement.outerHTML}`
}

function close() {
  exitFullscreen()
  emit('close')
}

async function enterFullscreen() {
  isFullscreen.value = true
  if (previewPanel.value?.requestFullscreen) {
    try {
      await previewPanel.value.requestFullscreen()
    } catch {
      // Keep the CSS fallback when the browser denies fullscreen access.
    }
  }
  if (!props.drawer && kind.value === 'pptx' && pptxBuffer) {
    await renderPptx(pptxBuffer, loadSeq)
  }
}

async function exitFullscreen() {
  if (
    document.fullscreenElement &&
    document.fullscreenElement === previewPanel.value
  ) {
    await document.exitFullscreen().catch(() => {})
  }
  isFullscreen.value = false
  if (!props.drawer && kind.value === 'pptx' && pptxBuffer) {
    await renderPptx(pptxBuffer, loadSeq)
  }
}

function toggleFullscreen() {
  if (isFullscreen.value) {
    exitFullscreen()
  } else {
    enterFullscreen()
  }
}

function onFullscreenChange() {
  isFullscreen.value = Boolean(document.fullscreenElement)
  if (!props.drawer && kind.value === 'pptx' && pptxBuffer) {
    renderPptx(pptxBuffer, loadSeq)
  }
}

function onDownload() {
  if (props.file) {
    emit('download', props.file)
  }
}

function retryPreview() {
  if (!props.file || loading.value) return
  closeButton.value?.focus()
  load(props.file)
}

function turnPptxPage(direction) {
  if (!pptxPreviewer || !slideCount.value || kind.value !== 'pptx') {
    return
  }
  if (direction > 0 && pptxPreviewer.renderNextSlide) {
    pptxPreviewer.renderNextSlide()
  } else if (direction < 0 && pptxPreviewer.renderPreSlide) {
    pptxPreviewer.renderPreSlide()
  }
  slidePosition.value = pptxPreviewer.currentIndex + 1
}

function onKeydown(event) {
  if (!isTopDialog(dialogToken)) return
  if (event.key === 'Escape') {
    event.preventDefault()
    if (isFullscreen.value) {
      exitFullscreen()
      return
    }
    close()
    return
  }
  if (event.key === 'Tab') {
    const focusable = [
      ...(previewPanel.value?.querySelectorAll(
        'button:not([disabled]), a[href], iframe, input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]'
      ) || [])
    ].filter(
      (element) =>
        element.tabIndex !== -1 && element.getClientRects().length > 0
    )
    const first = focusable[0]
    const last = focusable[focusable.length - 1]
    if (!first) {
      event.preventDefault()
      previewPanel.value?.focus()
    } else if (!previewPanel.value.contains(document.activeElement)) {
      event.preventDefault()
      ;(event.shiftKey ? last : first).focus()
    } else if (event.shiftKey && document.activeElement === first) {
      event.preventDefault()
      last.focus()
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault()
      first.focus()
    }
    return
  }
  if (
    kind.value === 'pptx' &&
    !loading.value &&
    (['ArrowRight', 'ArrowLeft'].includes(event.key) ||
      (event.key === ' ' &&
        !event.target?.closest?.('button, a[href], input, select, textarea')))
  ) {
    event.preventDefault()
    event.stopPropagation()
    turnPptxPage(event.key === 'ArrowLeft' ? -1 : 1)
  }
}

function activateDialog() {
  if (dialogActive) return
  dialogActive = true
  previousFocus = document.activeElement
  acquireBodyScrollLock()
  registerDialog(dialogToken)
  document.addEventListener('keydown', onKeydown)
  document.addEventListener('fullscreenchange', onFullscreenChange)
  nextTick(() => {
    if (dialogActive) closeButton.value?.focus()
  })
}

function deactivateDialog() {
  if (!dialogActive) return
  dialogActive = false
  document.removeEventListener('keydown', onKeydown)
  document.removeEventListener('fullscreenchange', onFullscreenChange)
  unregisterDialog(dialogToken)
  releaseBodyScrollLock()
  const focusTarget = previousFocus
  previousFocus = null
  nextTick(() => {
    if (!dialogActive && focusTarget?.isConnected) focusTarget.focus()
  })
}

watch(pptxHost, (host, _, onCleanup) => {
  if (!props.drawer || !host) return
  const fit = () => {
    const scale = host.clientWidth / pptxViewport.width
    pptxScale.value = Math.min(scale || 1, isFullscreen.value ? 2 : 1)
  }
  fit()
  const observer = new ResizeObserver(fit)
  observer.observe(host)
  onCleanup(() => observer.disconnect())
})

watch(
  () => props.file,
  (file) => {
    load(file)
    if (file) {
      activateDialog()
    } else {
      exitFullscreen()
      deactivateDialog()
    }
  },
  { immediate: true }
)

onUnmounted(() => {
  loadSeq++
  cleanup()
  exitFullscreen()
  deactivateDialog()
})
</script>

<template>
  <Teleport to="body">
    <div
      v-if="file"
      class="preview-backdrop"
      :class="{ 'preview-backdrop--drawer': drawer }"
      @click="close"
    >
      <div
        ref="previewPanel"
        class="preview-panel"
        role="dialog"
        aria-modal="true"
        :aria-label="file.filename"
        tabindex="-1"
        :class="{
          'preview-panel--fullscreen': isFullscreen,
          'preview-panel--drawer': drawer
        }"
        @click.stop
      >
        <header class="preview-header">
          <span class="preview-title" :title="file.filename">
            {{ file.filename }}
          </span>
          <div class="preview-tools">
            <button
              v-if="kind === 'html' && allowHtmlSource"
              type="button"
              class="preview-tool"
              :title="
                showSource ? t('lens.chat.preview') : t('lens.chat.viewSource')
              "
              :aria-label="
                showSource ? t('lens.chat.preview') : t('lens.chat.viewSource')
              "
              @click="showSource = !showSource"
            >
              <span aria-hidden="true">&lt;/&gt;</span>
            </button>
            <button
              type="button"
              class="preview-tool"
              :title="
                t(
                  isFullscreen
                    ? 'lens.chat.exitFullscreen'
                    : 'lens.chat.enterFullscreen'
                )
              "
              :aria-label="
                t(
                  isFullscreen
                    ? 'lens.chat.exitFullscreen'
                    : 'lens.chat.enterFullscreen'
                )
              "
              @click="toggleFullscreen"
            >
              <Minimize2 v-if="isFullscreen" :size="18" />
              <Maximize2 v-else :size="18" />
            </button>
            <button
              v-if="!drawer"
              type="button"
              class="preview-tool"
              :title="t('lens.chat.download')"
              :aria-label="t('lens.chat.download')"
              @click="onDownload"
            >
              <Download :size="18" />
            </button>
            <button
              ref="closeButton"
              type="button"
              class="preview-tool"
              :aria-label="t('common.close')"
              @click="close"
            >
              <X :size="18" />
            </button>
          </div>
        </header>

        <slot name="navigation" />

        <div
          class="preview-body"
          :class="{ 'preview-body--html': kind === 'html' && !showSource }"
          :tabindex="
            (kind === 'docx' || (kind === 'html' && showSource)) &&
            !loading &&
            !failed
              ? 0
              : undefined
          "
          :role="kind === 'html' && showSource ? 'region' : undefined"
          :aria-label="
            kind === 'html' && showSource
              ? t('lens.chat.viewSource')
              : undefined
          "
        >
          <div
            v-if="showHtmlPreviewNote && kind === 'html' && !showSource"
            class="preview-security-note"
          >
            {{ t('lens.chat.htmlPreviewRestricted') }}
            {{ t('lens.chat.htmlPreviewKeyboardHint') }}
          </div>
          <div
            v-if="kind === 'pptx'"
            ref="pptxHost"
            class="preview-pptx"
            :class="{ 'preview-pptx--drawer': drawer }"
            :style="drawer ? { '--preview-slide-scale': pptxScale } : undefined"
          ></div>
          <div v-if="kind === 'docx'" ref="docxHost" class="preview-docx"></div>

          <div v-if="loading" class="preview-status" role="status">
            {{ t('lens.chat.previewLoading') }}
          </div>
          <div v-else-if="failed" class="preview-status">
            <p role="alert">{{ t('lens.chat.previewFailed') }}</p>
            <button
              v-if="drawer"
              type="button"
              class="preview-action preview-retry"
              @click="retryPreview"
            >
              {{ t('common.tryAgain') }}
            </button>
          </div>

          <img
            v-else-if="kind === 'image'"
            :src="objectUrl"
            :alt="file.filename"
            class="preview-image"
          />

          <div
            v-else-if="kind === 'pptx' && drawer && slideCount > 1"
            class="preview-slide-navigation"
          >
            <button
              type="button"
              class="preview-action"
              @click="turnPptxPage(-1)"
            >
              {{ t('common.previous') }}
            </button>
            <p role="status">
              {{
                t('common.pageInfo', {
                  current: slidePosition,
                  total: slideCount
                })
              }}
            </p>
            <button
              type="button"
              class="preview-action"
              @click="turnPptxPage(1)"
            >
              {{ t('common.next') }}
            </button>
          </div>

          <iframe
            v-else-if="kind === 'pdf'"
            :src="objectUrl"
            :title="file.filename"
            class="preview-frame"
          ></iframe>

          <pre
            v-else-if="kind === 'html' && showSource"
            class="preview-source"
            >{{ textContent }}</pre
          >

          <iframe
            v-else-if="kind === 'html'"
            :srcdoc="htmlPreviewDocument"
            :title="file.filename"
            class="preview-frame"
            tabindex="-1"
            :sandbox="
              allowHtmlLinks
                ? 'allow-popups allow-popups-to-escape-sandbox'
                : ''
            "
          ></iframe>

          <div v-else-if="kind === 'xlsx'" class="preview-xlsx">
            <div
              class="preview-sheet-tabs"
              role="tablist"
              :aria-label="file.filename"
              @keydown="onSheetKeydown"
            >
              <button
                v-for="(name, index) in sheetNames"
                :id="`${sheetId}-${index}`"
                :key="name"
                type="button"
                class="preview-sheet-tab"
                :class="{ 'preview-sheet-tab--active': name === selectedSheet }"
                role="tab"
                :aria-selected="name === selectedSheet"
                :aria-controls="`${sheetId}-content`"
                :tabindex="name === selectedSheet ? 0 : -1"
                @click="updateSheet(name)"
              >
                {{ name }}
              </button>
            </div>
            <div
              :id="`${sheetId}-content`"
              class="preview-sheet-content"
              role="tabpanel"
              :aria-labelledby="`${sheetId}-${sheetNames.indexOf(selectedSheet)}`"
              tabindex="0"
              v-html="renderSheet(selectedSheet)"
            ></div>
          </div>

          <MarkdownRenderer
            v-else-if="kind === 'markdown'"
            :content="textContent"
            class="preview-markdown"
          />

          <pre v-else-if="kind === 'text'" class="preview-text">{{
            textContent
          }}</pre>
        </div>
        <footer v-if="drawer" class="preview-footer">
          <button type="button" class="preview-action" @click="onDownload">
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
              <path d="M12 4v11M7 11l5 5 5-5M5 20h14" />
            </svg>
            {{ t('lens.chat.download') }}
          </button>
          <button
            type="button"
            class="preview-action preview-action--primary"
            @click="close"
          >
            {{ t('common.close') }}
          </button>
        </footer>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.preview-backdrop {
  position: fixed;
  inset: 0;
  z-index: 9999;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 4vh 4vw;
  background: rgba(0, 0, 0, 0.7);
}
.preview-panel {
  display: flex;
  flex-direction: column;
  width: 100%;
  max-width: 960px;
  height: 100%;
  max-height: 90vh;
  overflow: hidden;
  background: var(--sl-bg-surface);
  border-radius: 12px;
  box-shadow: 0 12px 48px rgba(0, 0, 0, 0.4);
}
.preview-panel--fullscreen,
.preview-panel:fullscreen {
  position: fixed;
  inset: 0;
  width: 100%;
  max-width: none;
  height: 100dvh;
  max-height: none;
  border-radius: 0;
}
.preview-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--sl-border-default);
}
.preview-title {
  min-width: 0;
  overflow: hidden;
  font-size: 14px;
  font-weight: 600;
  color: var(--sl-text-primary);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.preview-tools {
  display: flex;
  flex-shrink: 0;
  gap: 4px;
}
.preview-tool {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  color: var(--sl-text-muted);
  border-radius: 8px;
  transition: all 0.15s;
}
.preview-tool:hover {
  color: var(--sl-accent);
  background: var(--sl-bg-hover);
}
@media (max-width: 820px), (hover: none), (pointer: coarse) {
  .preview-tool {
    width: 44px;
    height: 44px;
  }
}
.preview-body {
  flex: 1;
  min-height: 0;
  overflow: auto;
  background: var(--sl-bg-canvas);
}
.preview-status {
  padding: 48px 16px;
  font-size: 14px;
  color: var(--sl-text-muted);
  text-align: center;
}
.preview-security-note {
  padding: 8px 16px;
  color: var(--sl-text-muted);
  background: var(--sl-bg-surface);
  border-bottom: 1px solid var(--sl-border-default);
  font-size: 12px;
}
.preview-image {
  display: block;
  max-width: 100%;
  margin: 0 auto;
}
.preview-frame {
  width: 100%;
  height: 100%;
  min-height: 70vh;
  background: var(--sl-bg-surface);
  border: 0;
}
.preview-pptx {
  min-height: 620px;
  overflow: auto;
  background: #202124;
}
.preview-pptx--drawer {
  min-height: 0;
  overflow: hidden;
  background: var(--preview-surface);
}
.preview-pptx--drawer :deep(.pptx-preview-wrapper) {
  zoom: var(--preview-slide-scale);
}
.preview-pptx--drawer :deep([class^='pptx-preview-wrapper-']) {
  display: none;
}
.preview-slide-navigation {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 8px;
  margin-top: 12px;
  color: var(--preview-muted);
  font-size: 12.5px;
}
.preview-markdown {
  padding: 20px 24px;
}
.preview-text {
  padding: 20px 24px;
  margin: 0;
  overflow-x: auto;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 13px;
  line-height: 1.6;
  color: var(--sl-text-primary);
  white-space: pre-wrap;
  word-break: break-word;
}
.preview-source {
  min-height: 100%;
  padding: 20px 24px;
  margin: 0;
  overflow: auto;
  color: var(--sl-text-primary);
  background: var(--sl-bg-canvas);
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 13px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}
.preview-backdrop--drawer {
  --preview-surface: #fff;
  --preview-ink: #17181c;
  --preview-muted: #6b6e77;
  --preview-line: #e8e8ec;
  --preview-line-strong: #dcdce1;
  --preview-secondary-ink: #43454c;
  --preview-code: #ebebee;
  --preview-hover: #f1f1f4;
  --preview-highlight: linear-gradient(180deg, #7c99f8, #6384f4);
  --preview-on-highlight: #fff;
  --preview-shadow:
    0 6px 20px rgb(23 24 28 / 10%), 0 18px 48px rgb(23 24 28 / 8%);
  align-items: stretch;
  justify-content: flex-end;
  padding: 0;
  background: rgb(23 24 28 / 38%);
}
html[data-theme='dark'] .preview-backdrop--drawer {
  --preview-surface: #222328;
  --preview-ink: #ececef;
  --preview-muted: #9c9fa9;
  --preview-line: #2e3036;
  --preview-line-strong: #3a3c44;
  --preview-secondary-ink: #c6c8cf;
  --preview-code: #151619;
  --preview-hover: #26272c;
  --preview-highlight: #849df7;
  --preview-on-highlight: #0f1530;
  --preview-shadow: 0 8px 24px rgb(0 0 0 / 50%), 0 20px 48px rgb(0 0 0 / 40%);
  background: rgb(0 0 0 / 55%);
}
.preview-panel--drawer {
  width: min(860px, 100%);
  max-width: none;
  max-height: none;
  border-left: 1px solid transparent;
  border-radius: 0;
  background: var(--preview-surface);
  box-shadow: var(--preview-shadow);
}
.preview-panel--drawer:is(.preview-panel--fullscreen, :fullscreen) {
  width: 100%;
  border-left: 0;
}
.preview-panel--drawer .preview-header {
  flex: none;
  min-height: 68px;
  gap: 10px;
  padding: 14px 18px;
  border-color: var(--preview-line);
}
.preview-panel--drawer .preview-title {
  color: var(--preview-ink);
  font-size: 16px;
  font-weight: 700;
  line-height: 1.3;
}
.preview-panel--drawer .preview-tool {
  color: var(--preview-muted);
  transition-property: background-color, color;
}
.preview-panel--drawer .preview-tool:hover,
.preview-action:not(.preview-action--primary):hover {
  background: var(--preview-hover);
  color: var(--preview-ink);
}
.preview-panel--drawer .preview-body {
  padding: 16px 18px;
  background: var(--preview-surface);
}
.preview-panel--drawer .preview-body:has(> .preview-frame) {
  display: flex;
  flex-direction: column;
}
.preview-panel--drawer .preview-frame {
  flex: 1;
  min-height: 200px;
}
/* The report gets the remaining space below its security notice. */
.preview-body.preview-body--html {
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.preview-body--html > .preview-security-note {
  flex: none;
}
.preview-body.preview-body--html > .preview-frame {
  flex: 1 1 0;
  height: auto;
  min-height: 0;
}
.preview-panel--drawer .preview-security-note {
  flex: none;
  margin-bottom: 12px;
}
.preview-panel--drawer :is(.preview-text, .preview-source) {
  min-height: 0;
  padding: 8px 12px;
  border: 1px solid var(--preview-line);
  border-radius: 10px;
  background: var(--preview-code);
  color: var(--preview-ink);
  font-size: 12px;
  line-height: 1.75;
}
.preview-panel--drawer .preview-status {
  color: var(--preview-muted);
}
.preview-footer {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 12px 18px;
  border-top: 1px solid var(--preview-line);
}
.preview-action {
  display: inline-flex;
  min-height: 34px;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 0 14px;
  border: 1px solid var(--preview-line-strong);
  border-radius: 8px;
  color: var(--preview-ink);
  font-size: 12.5px;
  font-weight: 600;
}
.preview-action--primary {
  border-color: transparent;
  background: var(--preview-highlight);
  color: var(--preview-on-highlight);
}
.preview-footer .preview-action {
  position: relative;
  font-family:
    Inter,
    'SF Pro Text',
    -apple-system,
    system-ui,
    'PingFang SC',
    'HarmonyOS Sans SC',
    'Microsoft YaHei UI',
    'Microsoft YaHei',
    'Noto Sans SC',
    sans-serif;
  line-height: 1;
}
.preview-footer .preview-action:not(.preview-action--primary, :hover) {
  color: var(--preview-secondary-ink);
}
html:not([data-theme='dark']) .preview-footer .preview-action--primary {
  box-shadow: 0 1px 2px rgb(99 132 244 / 25%);
}
.preview-retry {
  margin-top: 12px;
}
@media (max-width: 820px) {
  .preview-panel--drawer {
    width: 100%;
    border-left: 0;
  }
  .preview-panel--drawer .preview-header {
    min-height: 64px;
    padding: 9.5px 12px;
  }
  .preview-panel--drawer .preview-body {
    padding: 14px 12px;
  }
  .preview-footer {
    padding: 10px 12px;
  }
  .preview-footer .preview-action {
    flex: 1;
  }
}
@media (max-width: 820px), (hover: none), (pointer: coarse) {
  .preview-body .preview-action {
    min-height: 44px;
  }
}
@media (width < 821px), (hover: none), (any-pointer: coarse) {
  /* Extend into the footer padding so the actions still have a 44px target. */
  .preview-footer .preview-action::after {
    position: absolute;
    inset: -6px 0;
    content: '';
  }
}
.preview-docx {
  max-width: 860px;
  min-height: 100%;
  padding: 32px 40px;
  margin: 0 auto;
  color: var(--sl-text-primary);
  background: var(--sl-bg-surface);
}
.preview-panel--drawer .preview-docx {
  padding: 0;
}
.preview-panel--drawer .preview-docx :deep(.docx-wrapper) {
  padding: 0;
  background: transparent;
}
.preview-panel--drawer .preview-docx :deep(section.docx) {
  box-sizing: border-box;
  max-width: 100%;
}
@media (max-width: 820px) {
  .preview-panel--drawer .preview-docx :deep(section.docx) {
    padding-inline: clamp(12px, 4vw, 32px) !important;
  }
}
.preview-docx :deep(img) {
  max-width: 100%;
}
.preview-docx :deep(h1),
.preview-docx :deep(h2),
.preview-docx :deep(h3),
.preview-docx :deep(h4),
.preview-docx :deep(h5),
.preview-docx :deep(h6) {
  margin: 1.4em 0 0.6em;
  font-weight: 700;
  line-height: 1.25;
  color: var(--sl-text-primary);
}
.preview-docx :deep(h1) {
  margin-top: 0;
  font-size: 1.8rem;
}
.preview-docx :deep(h2) {
  font-size: 1.45rem;
}
.preview-docx :deep(h3) {
  font-size: 1.2rem;
}
.preview-docx :deep(p) {
  margin: 0 0 0.9em;
  line-height: 1.75;
}
.preview-docx :deep(ul),
.preview-docx :deep(ol) {
  padding-left: 1.6em;
  margin: 0 0 1em;
  line-height: 1.7;
}
.preview-docx :deep(li) {
  padding-left: 0.25em;
  margin: 0.2em 0;
}
.preview-docx :deep(blockquote) {
  padding: 0.7em 1em;
  margin: 1em 0;
  color: var(--sl-text-secondary);
  background: var(--sl-bg-canvas);
  border-left: 3px solid var(--sl-border-strong);
}
.preview-docx :deep(table) {
  width: 100%;
  margin: 1.2em 0;
  border-collapse: collapse;
  font-size: 0.92em;
}
.preview-docx :deep(th),
.preview-docx :deep(td) {
  padding: 0.55em 0.7em;
  text-align: left;
  vertical-align: top;
  border: 1px solid var(--sl-border-default);
}
.preview-docx :deep(th) {
  font-weight: 600;
  background: var(--sl-bg-canvas);
}
.preview-docx :deep(a) {
  color: var(--sl-accent);
  text-decoration: underline;
  text-underline-offset: 2px;
}
.preview-docx :deep(hr) {
  margin: 1.5em 0;
  border: 0;
  border-top: 1px solid var(--sl-border-default);
}
.preview-docx :deep(pre) {
  padding: 12px 14px;
  margin: 1em 0;
  overflow-x: auto;
  color: var(--sl-code-text);
  background: var(--sl-code-bg);
  border-radius: 6px;
}
.preview-docx :deep(code) {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}
.preview-xlsx {
  min-width: 0;
  min-height: 100%;
  padding: 12px;
}
.preview-sheet-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-bottom: 12px;
}
.preview-sheet-tab {
  padding: 7px 12px;
  color: var(--sl-text-muted);
  border-radius: 6px;
}
.preview-sheet-tab--active,
.preview-sheet-tab:hover {
  color: var(--sl-text-primary);
  background: var(--sl-bg-surface);
}
@media (max-width: 820px), (hover: none), (pointer: coarse) {
  .preview-sheet-tab {
    min-height: 44px;
  }
}
.preview-sheet-content {
  overflow: auto;
  background: var(--sl-bg-surface);
}
.preview-sheet-content :deep(table) {
  border-collapse: collapse;
}
.preview-sheet-content :deep(td) {
  min-width: 96px;
  max-width: 360px;
  padding: 7px 10px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  border: 1px solid var(--sl-border-default);
}
</style>
