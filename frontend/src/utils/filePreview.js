// Helpers for deciding whether a delivered file can be previewed in the
// browser and, if so, how it should be rendered.

import { fetchAuthenticatedFile } from '@/utils/authenticatedFile'

export const PREVIEW_MAX_BYTES = 5 * 1024 * 1024

const IMAGE_EXTS = ['png', 'jpg', 'jpeg', 'gif', 'webp', 'svg']
const PPTX_EXTS = ['pptx']
const DOCX_EXTS = ['docx']
const XLSX_EXTS = ['xlsx']
const MARKDOWN_EXTS = ['md', 'markdown']
const TEXT_EXTS = [
  'txt',
  'csv',
  'json',
  'log',
  'yaml',
  'yml',
  'xml',
  'toml',
  'ini',
  'css',
  'sql',
  'js',
  'ts',
  'jsx',
  'tsx',
  'py',
  'java',
  'go',
  'rs',
  'c',
  'cpp',
  'h',
  'sh',
  'vue'
]

/**
 * Return the lowercase filename extension without the dot, or ''.
 */
export function extensionOf(filename) {
  const name = (filename || '').toLowerCase()
  const dot = name.lastIndexOf('.')
  return dot > -1 ? name.slice(dot + 1) : ''
}

/**
 * Fetch a delivered file's bytes through the authenticated API as a Blob.
 */
export function fetchDeliverableBlob(file) {
  return fetchAuthenticatedFile(file?.url || '')
}

/**
 * Resolve how a file should be previewed.
 *
 * Returns a supported preview kind or an empty string when the file has no
 * in-browser preview. Decides by content_type first, then filename extension.
 */
export function previewKind(file) {
  const type = (file?.content_type || '').toLowerCase()
  const ext = extensionOf(file?.filename)
  if (type.startsWith('image/') || IMAGE_EXTS.includes(ext)) {
    return 'image'
  }
  if (type === 'application/pdf' || ext === 'pdf') {
    return 'pdf'
  }
  if (
    type ===
      'application/vnd.openxmlformats-officedocument.presentationml.presentation' ||
    PPTX_EXTS.includes(ext)
  ) {
    return 'pptx'
  }
  if (
    type ===
      'application/vnd.openxmlformats-officedocument.wordprocessingml.document' ||
    DOCX_EXTS.includes(ext)
  ) {
    return 'docx'
  }
  if (
    type ===
      'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' ||
    XLSX_EXTS.includes(ext)
  ) {
    return 'xlsx'
  }
  if (type === 'text/html' || ext === 'html' || ext === 'htm') {
    return 'html'
  }
  if (type === 'text/markdown' || MARKDOWN_EXTS.includes(ext)) {
    return 'markdown'
  }
  if (
    type.startsWith('text/') ||
    type === 'application/json' ||
    TEXT_EXTS.includes(ext)
  ) {
    return 'text'
  }
  return ''
}

/**
 * Whether the file should offer an in-browser preview action. Files above
 * the size cap keep download-only to avoid stalling the browser.
 */
export function isPreviewable(file) {
  if (!file || !file.url) {
    return false
  }
  if (file.byte_size && file.byte_size > PREVIEW_MAX_BYTES) {
    return false
  }
  return Boolean(previewKind(file))
}
