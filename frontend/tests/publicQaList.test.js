import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import * as vue from 'vue'

async function publicQaList(getPublicAssistantQa) {
  const source = await readFile(
    new URL('../src/pages/lens/PublicQaList.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[^]*? from ['"][^'"]+['"]\n/gm, '')
  let mounted
  let timer
  const context = vm.createContext({
    ...vue,
    defineProps: () => ({ slug: 'docs' }),
    useI18n: () => ({ t: (key) => key }),
    useRoute: () => ({ fullPath: '/docs/qa' }),
    useRouter: () => ({ push() {} }),
    getPublicAssistantQa,
    document: { activeElement: null, body: {} },
    onMounted: (callback) => {
      mounted = callback
    },
    onBeforeUnmount: () => {},
    window: {
      setTimeout: (callback) => {
        timer = callback
        return 1
      },
      clearTimeout: () => {
        timer = null
      }
    }
  })
  vm.runInContext(script, context)
  return {
    mount: () => mounted(),
    run: (code) => vm.runInContext(code, context),
    flushSearch: () => timer()
  }
}

function deferred() {
  let resolve
  let reject
  const promise = new Promise((accept, fail) => {
    resolve = accept
    reject = fail
  })
  return { promise, resolve, reject }
}

test('public search sends the current term for the first and following pages', async () => {
  const calls = []
  const page = await publicQaList(async (slug, params) => {
    calls.push({ slug, ...params })
    return {
      results: [{ token: String(params.offset) }],
      total: 2,
      next_offset: params.offset ? null : 20
    }
  })
  await page.mount()
  page.run("search.value = ' GitLab '; queueSearch()")
  await page.flushSearch()
  await page.run('loadMore()')
  assert.equal(calls[1].search, 'GitLab')
  assert.equal(calls[1].offset, 0)
  assert.equal(calls[2].search, 'GitLab')
  assert.equal(calls[2].offset, 20)
  assert.equal(page.run('items.value.length'), 2)
})

test('continuation refreshes the list policy for a viewer who still has access', async () => {
  const page = await publicQaList(async (slug, { offset }) => ({
    assistant: { slug, name: 'Docs', list_is_public: offset === 0 },
    results: [{ token: String(offset) }],
    total: 2,
    next_offset: offset ? null : 20
  }))

  await page.mount()
  assert.equal(page.run('assistant.value.list_is_public'), true)
  await page.run('loadMore()')
  assert.equal(page.run('assistant.value.list_is_public'), false)
  assert.equal(page.run('items.value.length'), 2)
})

test('clearing an empty search reloads the public list without a search term', async () => {
  const calls = []
  const page = await publicQaList(async (slug, params) => {
    calls.push(params.search)
    return { results: [], total: 0, next_offset: null }
  })
  await page.mount()
  page.run("search.value = 'missing'")
  await page.run('clearSearch()')
  assert.equal(page.run('search.value'), '')
  assert.deepEqual(calls, ['', ''])
})

test('clearing a search returns keyboard focus to search when questions return', async () => {
  const response = deferred()
  const page = await publicQaList(() => response.promise)
  page.run(`
    search.value = 'missing';
    document.activeElement = { clearAction: true };
    emptyState.value = { contains: (element) => element?.clearAction };
    searchInput.value = { focus: () => { document.result = 'search' } };
  `)
  const clearing = page.run('clearSearch()')
  page.run('document.activeElement = document.body')
  response.resolve({ results: [{ token: 'found' }], total: 1 })
  await clearing
  assert.equal(page.run('document.result'), 'search')
})

test('public list distinguishes access failures from temporary errors and can retry', async () => {
  let failing = true
  const page = await publicQaList(async () => {
    if (failing) throw new Error('offline')
    return { results: [{ token: 'ok' }], total: 1, next_offset: null }
  })
  await page.mount()
  assert.equal(page.run('accessState.value'), 'load-error')
  assert.equal(
    page.run('accessStateFromError({response:{status:404}})'),
    'not-found'
  )
  assert.equal(
    page.run(
      "accessStateFromError({response:{status:403,data:{code:'ASSISTANT_ACCESS_DENIED'}}})"
    ),
    'forbidden'
  )
  failing = false
  await page.run('load()')
  assert.equal(page.run('accessState.value'), null)
  assert.equal(page.run('items.value[0].token'), 'ok')
})

test('failure while loading more preserves current questions and allows retry', async () => {
  let calls = 0
  const page = await publicQaList(async () => {
    calls++
    if (calls === 2) throw new Error('offline')
    return {
      results: [{ token: calls === 1 ? 'first' : 'second' }],
      total: 2,
      next_offset: calls === 1 ? 20 : null
    }
  })
  await page.mount()
  await page.run('loadMore()')
  assert.equal(page.run('loadMoreError.value'), true)
  assert.equal(page.run('items.value[0].token'), 'first')
  await page.run('loadMore()')
  assert.equal(page.run('loadMoreError.value'), false)
  assert.equal(page.run('items.value.length'), 2)
})

test('a failed search preserves the query and retries against the current assistant', async () => {
  let fail = true
  const queries = []
  const page = await publicQaList(async (slug, { search }) => {
    queries.push(search)
    if (search && fail) throw new Error('provider unavailable')
    return {
      assistant: { slug, name: 'Docs' },
      results: [{ token: search ? 'match' : 'unfiltered' }],
      total: 1
    }
  })
  await page.mount()
  page.run("search.value = ' GitLab '; queueSearch()")
  await page.flushSearch()

  assert.equal(page.run('accessState.value'), null)
  assert.equal(page.run('searchError.value'), true)
  assert.equal(page.run('search.value'), ' GitLab ')
  assert.equal(page.run('assistant.value.slug'), 'docs')

  fail = false
  await page.run('retrySearch()')
  assert.deepEqual(queries, ['', 'GitLab', 'GitLab'])
  assert.equal(page.run('searchError.value'), false)
  assert.equal(page.run('items.value[0].token'), 'match')
})

test('revoking access while searching focuses the gate only if search still had focus', async () => {
  for (const moved of [false, true]) {
    const page = await publicQaList(async (slug, { search }) => {
      if (search) {
        throw {
          response: { status: 403, data: { code: 'ASSISTANT_ACCESS_DENIED' } }
        }
      }
      return {
        assistant: { slug, name: 'Previously accessible' },
        results: [{ token: 'old' }],
        total: 1
      }
    })
    await page.mount()
    page.run(`
      searchInput.value = {};
      Object.defineProperty(document, 'activeElement', {
        get: () => accessState.value ? document.afterLoad : document.beforeLoad
      });
      document.beforeLoad = searchInput.value;
      document.afterLoad = ${moved ? '{}' : 'document.body'};
      accessContainer.value = {
        querySelector: () => ({ focus: () => { document.result = 'access' } })
      };
      search.value = 'query';
      queueSearch();
    `)
    await page.flushSearch()
    assert.equal(page.run('accessState.value'), 'forbidden')
    assert.equal(page.run('assistant.value'), null)
    assert.equal(page.run('items.value.length'), 0)
    assert.equal(page.run('document.result'), moved ? undefined : 'access')
  }
})

test('an access failure during continuation removes the list and focuses the access heading', async () => {
  for (const [status, code, state] of [
    [403, 'ASSISTANT_ACCESS_DENIED', 'forbidden'],
    [403, 'AUTHENTICATION_REQUIRED', 'login-required'],
    [404, undefined, 'not-found']
  ]) {
    const denied = deferred()
    const page = await publicQaList((slug, { offset }) =>
      offset
        ? denied.promise
        : Promise.resolve({
            assistant: { slug, name: 'Previously accessible assistant' },
            results: [{ token: 'previous' }],
            total: 2,
            next_offset: 20
          })
    )
    await page.mount()
    page.run(`
      listScroll.value = { scrollTop: 200 };
      document.activeElement = { inMore: true };
      moreSection.value = {
        contains: (element) => element?.inMore,
        querySelector: () => null
      };
      accessContainer.value = {
        querySelector: () => ({ focus: () => { document.result = 'access heading' } })
      };
    `)
    const more = page.run('loadMore()')
    page.run('document.activeElement = document.body')
    denied.reject({ response: { status, data: { code } } })
    await more
    assert.equal(page.run('accessState.value'), state)
    assert.equal(page.run('assistant.value'), null)
    assert.equal(page.run('items.value.length'), 0)
    assert.equal(page.run('nextOffset.value'), null)
    assert.equal(page.run('total.value'), 0)
    assert.equal(page.run('loadMoreError.value'), false)
    assert.equal(page.run('listScroll.value.scrollTop'), 0)
    assert.equal(page.run('document.result'), 'access heading')
  }
})

test('a pending search ignores older results and errors', async () => {
  const previous = deferred()
  const requests = []
  const page = await publicQaList((slug, params) => {
    requests.push(params.search)
    return requests.length === 1
      ? previous.promise
      : Promise.resolve({ results: [{ token: 'new' }], total: 1 })
  })
  const initial = page.mount()
  page.run("search.value = 'new'; queueSearch()")
  await page.flushSearch()
  previous.reject(new Error('old request failed'))
  await initial
  assert.equal(page.run('items.value[0].token'), 'new')
  assert.equal(page.run('accessState.value'), null)
  assert.equal(page.run('loading.value'), false)
})

test('a previous page cannot append results after the search changes', async () => {
  const more = deferred()
  let calls = 0
  const page = await publicQaList(async (slug, params) => {
    calls++
    if (calls === 2) return more.promise
    return {
      results: [{ token: params.search || 'initial' }],
      total: 2,
      next_offset: calls === 1 ? 20 : null
    }
  })
  await page.mount()
  const oldPage = page.run('loadMore()')
  page.run("search.value = 'filtered'; queueSearch()")
  await page.flushSearch()
  more.resolve({ results: [{ token: 'stale' }], next_offset: null })
  await oldPage
  assert.equal(page.run('items.value.length'), 1)
  assert.equal(page.run('items.value[0].token'), 'filtered')
  assert.equal(page.run('loadingMore.value'), false)
})

test('list retry restores focus to the error or heading and respects a user move', async () => {
  let pending
  const page = await publicQaList(() => pending.promise)
  page.run(`
    document.activeElement = { inError: true };
    accessContainer.value = {
      contains: (element) => element?.inError,
      querySelector: () => ({ focus: () => { document.result = 'retry' } })
    };
    listHeading.value = { focus: () => { document.result = 'heading' } };
  `)
  pending = deferred()
  const failure = page.run('retryLoad()')
  page.run('document.activeElement = document.body')
  pending.reject(new Error('offline'))
  await failure
  assert.equal(page.run('document.result'), 'retry')

  pending = deferred()
  page.run('document.activeElement = { inError: true }')
  const success = page.run('retryLoad()')
  page.run('document.activeElement = document.body')
  pending.resolve({ results: [{ token: 'one' }], total: 1 })
  await success
  assert.equal(page.run('document.result'), 'heading')

  pending = deferred()
  page.run('document.result = null; document.activeElement = { inError: true }')
  const moved = page.run('retryLoad()')
  page.run('document.activeElement = { moved: true }')
  pending.resolve({ results: [], total: 0 })
  await moved
  assert.equal(page.run('document.result'), null)
})

test('load more restores focus to retry or the first added result', async () => {
  let request
  const page = await publicQaList(() => request.promise)
  page.run(`
    items.value = [{ token: 'old' }]; nextOffset.value = 20; loading.value = false;
    document.activeElement = { inMore: true };
    moreSection.value = {
      contains: (element) => element?.inMore,
      querySelector: () => ({ focus: () => { document.result = 'retry' } })
    };
    cardsContainer.value = {
      querySelectorAll: () => [null, { focus: () => { document.result = 'new' } }]
    };
  `)
  request = deferred()
  const failure = page.run('loadMore()')
  page.run('document.activeElement = document.body')
  request.reject(new Error('offline'))
  await failure
  assert.equal(page.run('document.result'), 'retry')

  request = deferred()
  page.run('document.activeElement = { inMore: true }')
  const success = page.run('loadMore()')
  page.run('document.activeElement = document.body')
  request.resolve({ results: [{ token: 'new' }], next_offset: null })
  await success
  assert.equal(page.run('document.result'), 'new')
})
