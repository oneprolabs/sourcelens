<template>
  <Teleport to="body">
    <Transition
      enter-active-class="transition duration-200 ease-out"
      enter-from-class="opacity-0"
      enter-to-class="opacity-100"
      leave-active-class="transition duration-150 ease-in"
      leave-from-class="opacity-100"
      leave-to-class="opacity-0"
    >
      <div
        v-if="show"
        ref="dialogRef"
        class="fixed inset-0 z-[70] overflow-y-auto"
        :class="{
          'modal-confirmation': confirmation,
          'modal-fit-viewport': viewportBounds
        }"
        :style="viewportBounds"
        :role="confirmation ? 'alertdialog' : 'dialog'"
        aria-modal="true"
        :aria-label="title"
        :aria-describedby="descriptionId"
        :tabindex="confirmation ? -1 : undefined"
        @click="handleBackdropClick"
        @focusin="revealFocusedControl"
      >
        <div
          class="modal-position flex min-h-full items-center justify-center p-4"
        >
          <div
            class="modal-scrim fixed inset-0 bg-ink-950/50 transition-opacity"
            aria-hidden="true"
          />

          <Transition
            enter-active-class="transition duration-200 ease-out"
            enter-from-class="opacity-0 translate-y-4 sm:translate-y-0 sm:scale-95"
            enter-to-class="opacity-100 translate-y-0 sm:scale-100"
            leave-active-class="transition duration-150 ease-in"
            leave-from-class="opacity-100 translate-y-0 sm:scale-100"
            leave-to-class="opacity-0 translate-y-4 sm:translate-y-0 sm:scale-95"
          >
            <div
              v-if="show"
              ref="panelRef"
              tabindex="-1"
              data-modal-panel
              class="relative transform overflow-hidden rounded-lg bg-surface text-left shadow-xl transition-all w-full max-h-[90vh] sm:max-h-[90vh] flex flex-col my-4 sm:my-8"
              :class="maxWidthClass"
              @click.stop
            >
              <!-- Header -->
              <div
                v-if="!confirmation"
                class="flex-shrink-0 flex items-start justify-between gap-3 bg-surface px-4 pt-5 pb-3 sm:px-6 sm:pt-6 sm:pb-4 border-b border-line"
              >
                <h3
                  v-if="title"
                  class="text-base font-semibold leading-6 text-theme text-left flex-1 min-w-0"
                >
                  {{ title }}
                </h3>
                <button
                  type="button"
                  class="modal-close-btn inline-flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-md text-theme-subtle transition-colors hover:bg-surface-hover hover:text-theme-secondary focus:outline-none focus:ring-2 focus:ring-primary-500 focus:ring-offset-1"
                  :aria-label="t('common.close')"
                  :title="t('common.close')"
                  @click="$emit('close')"
                >
                  <svg
                    class="h-5 w-5"
                    fill="none"
                    stroke="currentColor"
                    viewBox="0 0 24 24"
                    aria-hidden="true"
                  >
                    <path
                      stroke-linecap="round"
                      stroke-linejoin="round"
                      stroke-width="2"
                      d="M6 18L18 6M6 6l12 12"
                    />
                  </svg>
                </button>
              </div>

              <!-- Scrollable Content -->
              <div
                class="modal-scroll-content flex-1 overflow-y-auto -webkit-overflow-scrolling-touch min-h-0"
              >
                <div class="modal-body bg-surface px-4 py-4 sm:px-6 sm:py-4">
                  <template v-if="confirmation">
                    <span
                      v-if="icon"
                      class="modal-confirmation-icon"
                      :data-icon-type="iconType || 'error'"
                      aria-hidden="true"
                    >
                      <component :is="icon" :size="18" />
                    </span>
                    <h3 class="modal-confirmation-title">{{ title }}</h3>
                    <slot />
                  </template>
                  <div v-else-if="icon" class="sm:flex sm:items-start">
                    <div
                      class="mx-auto flex h-12 w-12 flex-shrink-0 items-center justify-center rounded-full sm:mx-0 sm:h-10 sm:w-10"
                      :class="iconClasses"
                    >
                      <component :is="icon" class="h-6 w-6" />
                    </div>

                    <div class="mt-3 text-left sm:ml-4 sm:mt-0 w-full">
                      <slot />
                    </div>
                  </div>
                  <div v-else class="text-left w-full">
                    <slot />
                  </div>
                </div>
              </div>

              <!-- Footer (fixed at bottom) -->
              <div
                v-if="$slots.footer"
                class="modal-footer bg-surface-sunken px-4 py-3 sm:flex sm:flex-row-reverse sm:px-6 flex-shrink-0 border-t border-line"
              >
                <slot name="footer" />
              </div>
            </div>
          </Transition>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import {
  acquireBodyScrollLock,
  isTopDialog,
  registerDialog,
  unregisterDialog,
  releaseBodyScrollLock
} from './dialogScrollLock'

const { t } = useI18n()

const props = defineProps({
  show: {
    type: Boolean,
    default: false
  },
  title: {
    type: String,
    default: ''
  },
  confirmation: Boolean,
  initialFocusSelector: String,
  fitVisualViewport: Boolean,
  descriptionId: {
    type: String,
    default: undefined
  },
  icon: {
    type: [String, Object],
    default: null
  },
  iconType: {
    type: String,
    validator: (value) =>
      ['info', 'success', 'warning', 'error'].includes(value)
  },
  closeOnBackdrop: {
    type: Boolean,
    default: true
  },
  maxWidth: {
    type: String,
    default: '2xl',
    validator: (value) =>
      ['sm', 'md', 'lg', 'xl', '2xl', '3xl', '4xl'].includes(value)
  }
})

const emit = defineEmits(['close'])
const dialogRef = ref(null)
const panelRef = ref(null)
const viewportBounds = ref(null)

const focusableSelector = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[tabindex]:not([tabindex="-1"])'
].join(',')

let previousFocus = null
let dialogActive = false
let visualViewport = null
const dialogToken = Symbol('base-modal')

const iconClasses = computed(() => {
  const typeClasses = {
    info: 'bg-blue-100 text-blue-600',
    success: 'bg-green-100 text-green-600',
    warning: 'bg-yellow-100 text-yellow-600',
    error: 'bg-red-100 text-red-600'
  }

  return typeClasses[props.iconType || 'info']
})

const MAX_WIDTH_CLASSES = {
  sm: 'max-w-sm',
  md: 'max-w-md',
  lg: 'max-w-lg',
  xl: 'max-w-xl',
  '2xl': 'max-w-2xl',
  '3xl': 'max-w-3xl',
  '4xl': 'max-w-4xl'
}

const maxWidthClass = computed(() => MAX_WIDTH_CLASSES[props.maxWidth])

const handleBackdropClick = () => {
  if (props.closeOnBackdrop) {
    emit('close')
  }
}

function getFocusableElements() {
  if (!dialogRef.value) return []
  return [...dialogRef.value.querySelectorAll(focusableSelector)].filter(
    (element) => element.getClientRects().length > 0
  )
}

function handleKeydown(event) {
  if (!props.show || !isTopDialog(dialogToken)) return
  if (event.key === 'Escape') {
    event.preventDefault()
    emit('close')
    return
  }
  if (event.key !== 'Tab') return

  const focusable = getFocusableElements()
  if (focusable.length === 0) {
    event.preventDefault()
    dialogRef.value?.focus()
    return
  }
  const first = focusable[0]
  const last = focusable[focusable.length - 1]
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}

function revealFocusedControl() {
  const panel = panelRef.value
  const control = document.activeElement
  if (!viewportBounds.value || !panel || !panel.contains(control)) return

  const visible = panel.getBoundingClientRect()
  const focused = control.getBoundingClientRect()
  if (focused.top < visible.top + 4) {
    panel.scrollTop += focused.top - visible.top - 4
  } else if (focused.bottom > visible.bottom - 4) {
    panel.scrollTop += focused.bottom - visible.bottom + 4
  }
}

function syncVisualViewport() {
  const { offsetLeft, offsetTop, width, height } = visualViewport
  const constrained =
    offsetLeft > 1 ||
    offsetTop > 1 ||
    width < document.documentElement.clientWidth - 1 ||
    height < document.documentElement.clientHeight - 1

  viewportBounds.value = constrained
    ? {
        left: `${offsetLeft}px`,
        top: `${offsetTop}px`,
        width: `${width}px`,
        height: `${height}px`
      }
    : null
  if (constrained) nextTick(revealFocusedControl)
}

function activateDialog() {
  if (dialogActive) return
  dialogActive = true
  previousFocus = document.activeElement
  acquireBodyScrollLock()
  registerDialog(dialogToken)
  window.addEventListener('keydown', handleKeydown)
  if (props.fitVisualViewport && window.visualViewport) {
    visualViewport = window.visualViewport
    visualViewport.addEventListener('resize', syncVisualViewport)
    visualViewport.addEventListener('scroll', syncVisualViewport)
    syncVisualViewport()
  }
  nextTick(() => {
    if (!dialogActive || !isTopDialog(dialogToken)) return
    const elements = getFocusableElements()
    const focusSelector =
      props.initialFocusSelector ||
      (props.confirmation ? '.modal-footer [data-variant="outline"]' : null)
    const first = focusSelector
      ? elements.find((element) => element.matches(focusSelector))
      : null
    ;(first || elements[0] || dialogRef.value)?.focus()
  })
}

function deactivateDialog() {
  if (!dialogActive) return
  dialogActive = false
  window.removeEventListener('keydown', handleKeydown)
  if (visualViewport) {
    visualViewport.removeEventListener('resize', syncVisualViewport)
    visualViewport.removeEventListener('scroll', syncVisualViewport)
    visualViewport = null
    viewportBounds.value = null
  }
  unregisterDialog(dialogToken)
  releaseBodyScrollLock()
  const focusTarget = previousFocus
  previousFocus = null
  nextTick(() => {
    if (focusTarget?.isConnected) focusTarget.focus()
  })
}

watch(
  () => props.show,
  (show) => {
    if (typeof window === 'undefined') return
    if (show) {
      activateDialog()
    } else {
      deactivateDialog()
    }
  },
  { immediate: true }
)

onBeforeUnmount(() => {
  if (typeof window !== 'undefined') deactivateDialog()
})
</script>

<style scoped>
.modal-fit-viewport {
  inset: auto;
  overflow: hidden;
}
.modal-fit-viewport .modal-position {
  min-height: 0;
  height: 100%;
  padding-block: 0;
}
.modal-fit-viewport [data-modal-panel] {
  max-height: 100%;
  margin: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  scroll-padding-block: 4px;
  transition-property: opacity, transform;
}
.modal-fit-viewport .modal-scroll-content {
  flex: none;
  overflow: visible;
}
.modal-confirmation {
  --confirmation-warning: #c27a0a;
  --confirmation-warning-bg: #fff4de;
  --confirmation-danger-button: #ca4838;
  --confirmation-danger-label: #fff;
  --confirmation-surface: #fff;
  --confirmation-title: #17181c;
  --confirmation-text: #43454c;
  --confirmation-edge: #dcdce1;
  --confirmation-divider: #e8e8ec;
  --confirmation-scrim: rgb(23 24 28 / 38%);
  --confirmation-shadow:
    0 6px 20px rgb(23 24 28 / 10%), 0 18px 48px rgb(23 24 28 / 8%);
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
  letter-spacing: 0.07px;
}
:global(:root[data-theme='dark'] .modal-confirmation) {
  --confirmation-warning: #efb04c;
  --confirmation-warning-bg: rgb(239 176 76 / 14%);
  --confirmation-danger-button: #f2806f;
  --confirmation-danger-label: #222328;
  --confirmation-surface: #222328;
  --confirmation-title: #ececef;
  --confirmation-text: #c6c8cf;
  --confirmation-edge: #3a3c44;
  --confirmation-divider: #2e3036;
  --confirmation-scrim: rgb(0 0 0 / 55%);
  --confirmation-shadow:
    0 8px 24px rgb(0 0 0 / 50%), 0 20px 48px rgb(0 0 0 / 40%);
}
.modal-confirmation .modal-scrim {
  background: var(--confirmation-scrim);
}
.modal-confirmation [data-modal-panel] {
  max-width: 480px;
  margin: 0;
  border: 1px solid var(--confirmation-edge);
  border-radius: 14px;
  background: var(--confirmation-surface);
  box-shadow: var(--confirmation-shadow);
}
.modal-confirmation .modal-body {
  padding: 22px 24px 18px;
  background: transparent;
}
.modal-confirmation-icon {
  display: grid;
  width: 34px;
  height: 34px;
  place-items: center;
  margin-bottom: 14px;
  border-radius: 9px;
  background: #fdeceb;
  color: #d4503f;
}
:global(:root[data-theme='dark'] .modal-confirmation-icon) {
  background: rgb(242 128 111 / 0.14);
  color: #f2806f;
}
.modal-confirmation-icon[data-icon-type='success'],
.modal-confirmation-icon[data-icon-type='info'] {
  background: var(--sl-brand-soft);
  color: var(--sl-brand-strong);
}
.modal-confirmation-icon[data-icon-type='warning'] {
  background: var(--confirmation-warning-bg);
  color: var(--confirmation-warning);
}
.modal-confirmation-title {
  margin: 0 0 7px;
  color: var(--confirmation-title);
  font-size: 16px;
  font-weight: 700;
  line-height: 1.35;
  letter-spacing: -0.018em;
  overflow-wrap: anywhere;
}
.modal-confirmation .modal-body :deep(.confirmation-description) {
  color: var(--confirmation-text);
  font-size: 13px;
  line-height: 1.7;
  overflow-wrap: anywhere;
}
.modal-confirmation .modal-footer {
  display: flex;
  flex-direction: row;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
  padding: 12px 24px;
  border-color: var(--confirmation-divider);
  background: transparent;
}
.modal-confirmation .modal-footer :deep([data-ui-button]) {
  height: auto;
  min-height: 34px;
  padding: 7px 14px;
  border-radius: 8px;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.4;
  overflow-wrap: anywhere;
}
.modal-confirmation .modal-footer :deep([data-ui-button]:focus-visible) {
  outline: 2px solid var(--sl-brand-strong);
  outline-offset: 2px;
}
.modal-confirmation .modal-footer :deep([data-variant='outline']) {
  border-color: var(--confirmation-edge);
  background: var(--confirmation-surface);
  color: var(--confirmation-text);
}
.modal-confirmation .modal-footer :deep([data-variant='outline']:hover) {
  background: var(--sl-bg-hover);
}
.modal-confirmation .modal-footer :deep([data-variant='danger']) {
  border-color: transparent;
  background: var(--confirmation-danger-button);
  color: var(--confirmation-danger-label);
}
.modal-confirmation .modal-footer :deep([data-variant='danger']:enabled:hover) {
  background: color-mix(in srgb, var(--confirmation-danger-button) 92%, black);
}
@media (max-width: 820px) {
  .modal-confirmation .modal-position {
    align-items: flex-end;
    padding: 0;
  }
  .modal-confirmation [data-modal-panel] {
    max-width: none;
  }
  .modal-confirmation .modal-body {
    padding: 18px 16px 14px;
  }
  .modal-confirmation .modal-footer {
    flex-direction: column-reverse;
    gap: 4px;
    padding: 4px 16px max(6px, env(safe-area-inset-bottom));
  }
  .modal-confirmation .modal-footer:has(> [data-confirm-cancel]) {
    flex-direction: column;
  }
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .modal-confirmation .modal-footer :deep([data-ui-button]) {
    min-height: 44px;
  }
}
@media (min-width: 821px) and ((any-pointer: coarse) or (hover: none)) {
  .modal-confirmation .modal-footer {
    padding-block: 7px;
  }
}
@media (max-width: 767px), (hover: none), (pointer: coarse) {
  .modal-close-btn {
    width: 44px;
    height: 44px;
    min-width: 44px;
    min-height: 44px;
  }
}
</style>
