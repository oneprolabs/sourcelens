import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { createI18n } from 'vue-i18n'

const source = await readFile(
  new URL('../src/admin/pages/lens/EvaluationDataset.vue', import.meta.url),
  'utf8'
)

test('case list hints render the separator in each supported language', async () => {
  for (const locale of ['zh-CN', 'en', 'es']) {
    const messages = JSON.parse(
      await readFile(
        new URL(`../src/locales/${locale}.json`, import.meta.url),
        'utf8'
      )
    )
    const i18n = createI18n({
      legacy: false,
      locale,
      messages: { [locale]: messages }
    })
    assert.match(i18n.global.t('evaluation.cases.listHint'), /\|/)
  }
})

function deferred() {
  let resolve
  const promise = new Promise((done) => {
    resolve = done
  })
  return { promise, resolve }
}

test('case search resets pagination and ignores an older response', async () => {
  const old = deferred()
  const calls = []
  let timer
  const ref = (value) => ({ value })
  const context = vm.createContext({
    rowRequest: 0,
    searchTimer: null,
    rows: ref([]),
    total: ref(0),
    page: ref(3),
    pageSize: ref(20),
    loading: ref(false),
    rowLoadError: ref(false),
    activeTab: ref('cases'),
    caseSearch: ref(''),
    datasetUuid: ref('dataset'),
    listEvaluationCases: (_dataset, params) => {
      calls.push(params)
      return calls.length === 1
        ? old.promise
        : Promise.resolve({ results: [{ input: 'new' }], count: 1 })
    },
    showError: () => assert.fail('unexpected error'),
    errorMessage: String,
    clearTimeout: () => {},
    setTimeout: (callback) => {
      timer = callback
      return 1
    }
  })
  for (const name of ['loadRows', 'queueCaseSearch']) {
    const start = source.indexOf(`function ${name}(`)
    assert.notEqual(start, -1)
    const end = source.indexOf('\n}', start) + 2
    const body = source.slice(start, end)
    vm.runInContext(
      source.slice(start - 6, start) === 'async ' ? `async ${body}` : body,
      context
    )
  }

  const previous = context.loadRows()
  context.caseSearch.value = '  match  '
  context.queueCaseSearch()
  timer()
  await new Promise((resolve) => setImmediate(resolve))
  old.resolve({ results: [{ input: 'old' }], count: 20 })
  await previous

  assert.equal(calls[1].search, 'match')
  assert.equal(calls[1].page, 1)
  assert.equal(context.rows.value[0].input, 'new')
  assert.equal(context.total.value, 1)
  assert.equal(context.loading.value, false)
})
