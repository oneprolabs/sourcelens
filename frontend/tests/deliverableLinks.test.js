import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'

import { resolveDeliverableLink } from '../src/utils/deliverableLinks.js'

const source = (path) =>
  readFile(new URL(`../src/${path}`, import.meta.url), 'utf8')

const FILES = [
  {
    uuid: 'report-uuid',
    filename: 'report.html',
    url: '/api/v1/files/report-uuid/'
  },
  {
    uuid: 'data-uuid',
    filename: 'data.csv',
    url: '/api/v1/files/data-uuid/'
  }
]

test('resolves virtual deliverable links to a unique published file', () => {
  for (const href of [
    '/deliverables/report.html',
    './deliverables/report.html',
    'deliverables/report.html'
  ]) {
    assert.equal(resolveDeliverableLink(href, FILES), FILES[0])
  }
})

test('decodes percent-encoded filenames before matching', () => {
  const files = [
    {
      uuid: 'spaced-uuid',
      filename: 'quarterly report.html',
      url: '/api/v1/files/spaced-uuid/'
    }
  ]

  assert.equal(
    resolveDeliverableLink('/deliverables/quarterly%20report.html', files),
    files[0]
  )
})

test('leaves ordinary links untouched', () => {
  assert.equal(resolveDeliverableLink('https://example.com/docs', FILES), undefined)
  assert.equal(resolveDeliverableLink('/reports/calendar', FILES), undefined)
  assert.equal(
    resolveDeliverableLink('https://example.com/deliverables/report.html', FILES),
    undefined
  )
})

test('unpublished deliverable links stay readable text', () => {
  assert.equal(resolveDeliverableLink('/deliverables/missing.html', FILES), null)
  assert.equal(resolveDeliverableLink('/deliverables/', FILES), null)
})

test('ambiguous or malformed deliverable links do not resolve', () => {
  const duplicate = [
    ...FILES,
    {
      uuid: 'other-report-uuid',
      filename: 'report.html',
      url: '/api/v1/files/other-report-uuid/'
    }
  ]
  assert.equal(resolveDeliverableLink('/deliverables/report.html', duplicate), null)
  assert.equal(
    resolveDeliverableLink('/deliverables/nested/report.html', FILES),
    null
  )
  assert.equal(
    resolveDeliverableLink('/deliverables/report.html?download=1', FILES),
    null
  )
  assert.equal(
    resolveDeliverableLink('/deliverables/report.html#top', FILES),
    null
  )
  assert.equal(resolveDeliverableLink('/deliverables/%E0%A4%A', FILES), null)
})

test('files without a usable url or uuid are not actionable', () => {
  assert.equal(
    resolveDeliverableLink('/deliverables/report.html', [
      { uuid: 'no-url', filename: 'report.html', url: '' }
    ]),
    null
  )
  assert.equal(
    resolveDeliverableLink('/deliverables/report.html', [
      { uuid: '', filename: 'report.html', url: '/api/v1/files/x/' }
    ]),
    null
  )
})

test('renderer turns matched deliverable links into buttons', async () => {
  const renderer = await source('components/ui/MarkdownRenderer.vue')
  const sanitizer = await source('utils/sanitize.js')

  assert.match(renderer, /resolveDeliverableLink\(href, props\.deliverables\)/)
  assert.match(renderer, /if \(file === null\) return inner/)
  assert.match(
    renderer,
    /'<button type="button" class="markdown-deliverable" '[\s\S]*?data-markdown-deliverable="\$\{escapeHtml\(file\.uuid\)\}"/
  )
  assert.match(renderer, /emit\('deliverable-click', file\)/)
  assert.match(renderer, /defineEmits\(\['reference-click', 'deliverable-click'\]\)/)
  assert.match(sanitizer, /'data-markdown-deliverable'/)
})

test('chat passes reply files and previews or downloads matched links', async () => {
  const chat = await source('pages/lens/Chat.vue')

  assert.match(
    chat,
    /:deliverables="message\.output_files \|\| NO_MESSAGE_FILES"/
  )
  assert.match(chat, /@deliverable-click="openInlineDeliverable"/)
  assert.match(
    chat,
    /function openInlineDeliverable\(file\) \{[\s\S]*?if \(isPreviewable\(file\)\) \{[\s\S]*?openPreview\(file\)[\s\S]*?\} else \{[\s\S]*?void downloadOutputFile\(file\)/
  )
})
