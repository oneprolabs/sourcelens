<script setup>
import { Download } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { isPreviewable } from '@/utils/filePreview'

defineProps({
  files: { type: Array, default: () => [] },
  label: { type: String, required: true }
})

const emit = defineEmits(['preview', 'download'])
const { t } = useI18n()

function formatBytes(size) {
  if (!size) return ''
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / (1024 * 1024)).toFixed(1)} MB`
}

function open(file) {
  emit(isPreviewable(file) ? 'preview' : 'download', file)
}
</script>

<template>
  <div
    class="qa-file-list flex flex-col gap-1.5"
    role="list"
    :aria-label="label"
  >
    <div
      v-for="file in files"
      :key="file.uuid"
      class="qa-file-row flex gap-2 rounded-md px-3"
      role="listitem"
    >
      <button
        type="button"
        class="qa-file-open flex min-h-11 min-w-0 flex-1 items-center gap-2.5 rounded-md py-[9px] text-left text-[12.5px]/[1.3] font-medium min-[821px]:min-h-0"
        :aria-label="
          t(
            isPreviewable(file)
              ? 'lens.qa.previewFile'
              : 'lens.qa.downloadFile',
            {
              name: file.filename
            }
          )
        "
        :aria-description="formatBytes(file.byte_size) || undefined"
        @click="open(file)"
      >
        <span class="flex size-3.5 shrink-0 items-center justify-center">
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
            <path d="M6 3h8l5 5v13H6zM14 3v5h5" />
          </svg>
        </span>
        <span class="min-w-0 flex-1 [overflow-wrap:anywhere]">
          {{ file.filename }}
        </span>
        <span
          v-if="file.byte_size"
          class="qa-file-size shrink-0 text-[10.5px]/none font-normal"
        >
          {{ formatBytes(file.byte_size) }}
        </span>
        <Download
          v-if="!isPreviewable(file)"
          :size="16"
          class="shrink-0"
          aria-hidden="true"
        />
      </button>

      <button
        v-if="isPreviewable(file)"
        type="button"
        class="qa-file-download inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center self-center rounded-md p-2 transition-colors hover:bg-surface hover:text-primary-600 min-[821px]:min-h-8 min-[821px]:min-w-8"
        :aria-label="t('lens.qa.downloadFile', { name: file.filename })"
        @click="emit('download', file)"
      >
        <Download :size="16" aria-hidden="true" />
      </button>
    </div>
  </div>
</template>

<style>
.qa-file-row {
  background: var(--qa-detail-chip);
  color: var(--qa-detail-ink);
}

.qa-file-size,
.qa-file-download:not(:hover) {
  color: #676a73;
}

html[data-theme='dark'] :is(.qa-file-size, .qa-file-download:not(:hover)) {
  color: var(--qa-detail-muted);
}

.qa-file-size {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
}

.qa-file-row button:focus-visible {
  outline: 2px solid var(--qa-detail-accent);
  outline-offset: -2px;
}

@media (width < 821px), (any-pointer: coarse) {
  .qa-file-list {
    gap: 0;
  }

  .qa-file-row {
    position: relative;
    isolation: isolate;
    background: transparent;
  }

  /* Draw the 34.25px prototype chip inside the 44px hit area. */
  .qa-file-row::before {
    position: absolute;
    z-index: -1;
    inset: 4.875px 0;
    border-radius: inherit;
    background: var(--qa-detail-chip);
    content: '';
    pointer-events: none;
  }

  .qa-file-open,
  .qa-file-download {
    min-height: 44px;
  }

  .qa-file-download {
    min-width: 44px;
  }
}
</style>
