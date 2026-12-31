import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import vm from 'node:vm'

const modal = readFileSync(
  new URL('../src/components/lens/FilePreviewModal.vue', import.meta.url),
  'utf8'
)
const builder = modal.slice(
  modal.indexOf('function buildHtmlPreviewDocument('),
  modal.indexOf('function close()')
)

function previewLink(href, allowHtmlLinks = true) {
  const attrs = new Map(
    Object.entries({
      href,
      target: '_top',
      rel: 'opener',
      ping: 'https://tracking.example/',
      download: ''
    })
  )
  const link = {
    getAttribute: (name) => attrs.get(name),
    setAttribute: (name, value) => attrs.set(name, value),
    removeAttribute: (name) => attrs.delete(name)
  }
  class DOMParser {
    parseFromString() {
      return {
        querySelectorAll: (selector) =>
          selector.includes('area') ? [link] : [],
        head: { insertAdjacentHTML() {} },
        documentElement: { outerHTML: '' }
      }
    }
  }
  vm.runInNewContext(`${builder}; buildHtmlPreviewDocument('')`, {
    DOMParser,
    URL,
    props: { allowHtmlLinks }
  })
  return Object.fromEntries(attrs)
}

test('report preview opens web links separately without opener or tracking', () => {
  for (const href of [
    'https://example.org/42?a=1&b=2#notes',
    'http://example.org/'
  ]) {
    assert.deepEqual(previewLink(href), {
      href,
      target: '_blank',
      rel: 'noopener noreferrer'
    })
  }
})

test('report calendar opts in to popup permissions only for the preview', () => {
  const reports = readFileSync(
    new URL('../src/pages/lens/Reports.vue', import.meta.url),
    'utf8'
  )
  assert.match(reports, /<FilePreviewModal\s[^>]*allow-html-links/)
  const sandbox = modal.match(/:sandbox="([^"]+)"/)[1]
  assert.equal(vm.runInNewContext(sandbox, { allowHtmlLinks: false }), '')
  assert.equal(
    vm.runInNewContext(sandbox, { allowHtmlLinks: true }),
    'allow-popups allow-popups-to-escape-sandbox'
  )
})

test('preview rejects non-web links and does not enable shared HTML links', () => {
  for (const href of [
    'javascript:alert(1)',
    'data:text/html,abc',
    'blob:x',
    '//example.org',
    '/admin',
    'https://'
  ]) {
    assert.ok(!('href' in previewLink(href)), href)
  }
  assert.ok(!('href' in previewLink('https://example.org/', false)))
})

test('fragment links stay inside the preview', () => {
  const link = previewLink('#details')
  assert.equal(link.href, 'about:srcdoc#details')
  assert.equal(link.target, '_self')
})
