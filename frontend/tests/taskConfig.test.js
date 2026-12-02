import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { computed, reactive, ref } from 'vue'

const component = await readFile(
  new URL(
    '../src/components/task-management/TaskConfigSection.vue',
    import.meta.url
  ),
  'utf8'
)
const script = component
  .split('<script setup>')[1]
  .split('</script>')[0]
  .replace(/^import\s[\s\S]*?from\s+['"][^'"]+['"]\s*$/gm, '')
const config = {
  timeout_minutes: 10,
  retention_days: 180,
  cleanup_crontab: '0 2 * * *',
  mark_timeout_crontab: '*/30 * * * *',
  cleanup_enabled: true,
  mark_timeout_enabled: true,
  cleanup_available: true,
  mark_timeout_available: true
}
function setup(api, extra = {}) {
  const context = vm.createContext({
    computed,
    reactive,
    ref,
    onMounted() {},
    onBeforeUnmount() {},
    onBeforeRouteLeave() {},
    useI18n: () => ({ t: (key) => key }),
    useToast: () => ({ showSuccess() {} }),
    taskManagementApi: api,
    extractResponseData: (response) => response.data,
    extractErrorMessage: (error) => error.message,
    nextTick: async () => {},
    ...extra
  })
  vm.runInContext(script, context)
  return (code) => vm.runInContext(code, context)
}

test('reset restores scheduler switches and expressions together', async () => {
  const run = setup({ getConfig: async () => ({ data: config }) })
  await run('loadConfig()')
  run("form.cleanup_enabled = false; form.cleanup_crontab = '15 4 * * *'")
  assert.equal(run('dirty.value'), true)
  run('resetForm()')
  assert.equal(run('form.cleanup_enabled'), true)
  assert.equal(run('form.cleanup_crontab'), config.cleanup_crontab)
  assert.equal(run('dirty.value'), false)
})

test('saving a disabled schedule preserves its cron and marks returned settings clean', async () => {
  let sent
  const run = setup({
    getConfig: async () => ({ data: config }),
    updateConfig: async (payload) => {
      sent = payload
      return { data: { ...config, ...payload } }
    }
  })
  await run('loadConfig()')
  run('form.cleanup_enabled = false')
  await run('saveConfig()')
  assert.equal(sent.cleanup_enabled, false)
  assert.equal(Object.keys(sent).join(','), 'cleanup_enabled')
  assert.equal(run('form.cleanup_crontab'), '0 2 * * *')
  assert.equal(run('dirty.value'), false)
})

test('load failure remains retryable and never presents loaded defaults', async () => {
  let calls = 0
  const run = setup({
    getConfig: async () => {
      if (++calls === 1) throw new Error('offline')
      return { data: config }
    }
  })
  await run('loadConfig()')
  assert.equal(run('loadError.value'), 'taskManagement.settings.loadFailed')
  assert.equal(run('Object.keys(form).length'), 0)
  await run('loadConfig()')
  assert.equal(run('loadError.value'), '')
  assert.equal(run('form.timeout_minutes'), 10)
})

test('failed save keeps edited inputs and warns on page close', async () => {
  const run = setup({
    getConfig: async () => ({ data: config }),
    updateConfig: async () => {
      throw new Error('Invalid cron')
    }
  })
  await run('loadConfig()')
  run("form.cleanup_crontab = 'invalid'")
  await run('saveConfig()')
  assert.equal(run('saveError.value'), 'taskManagement.settings.saveFailed')
  assert.equal(run('dirty.value'), true)
  assert.equal(run('saving.value'), false)
  assert.equal(
    run(
      'let prevented = false; beforeUnload({ preventDefault() { prevented = true } }); prevented'
    ),
    true
  )
})

test('field validation retains drafts and only maps known configuration keys', async () => {
  const diagnostic = 'FIXTURE_CRON_CONFIG=invalid /private/settings'
  const run = setup({
    getConfig: async () => ({ data: config }),
    updateConfig: async () => {
      throw {
        response: {
          status: 400,
          data: {
            data: {
              cleanup_crontab: [diagnostic],
              mark_timeout_crontab: [diagnostic],
              [diagnostic]: [diagnostic]
            }
          }
        }
      }
    }
  })
  await run('loadConfig()')
  run("form.cleanup_crontab = 'bad'; form.mark_timeout_crontab = 'broken'")
  await run('saveConfig()')
  assert.equal(run('form.cleanup_crontab'), 'bad')
  assert.equal(run('form.mark_timeout_crontab'), 'broken')
  assert.equal(
    run('JSON.stringify(fieldErrors.value)'),
    JSON.stringify({
      cleanup_crontab: 'taskManagement.settings.invalidCrontab',
      mark_timeout_crontab: 'taskManagement.settings.invalidCrontab'
    })
  )
  assert.equal(run('saveError.value'), 'taskManagement.settings.reviewFields')
  run("clearFieldError('cleanup_crontab')")
  assert.equal(
    run('Object.keys(fieldErrors.value).join(",")'),
    'mark_timeout_crontab'
  )
  run('resetForm()')
  assert.equal(run('Object.keys(fieldErrors.value).length'), 0)
  assert.equal(run('saveError.value'), '')
  assert.equal(run('dirty.value'), false)
})

test('save supports keyboard submission and preserves intentional focus after failure', async () => {
  for (const moved of [false, true]) {
    let rejectSave
    let requests = 0
    const body = {}
    const other = {}
    const doc = { body, activeElement: null }
    const button = {
      ownerDocument: doc,
      isConnected: true,
      disabled: false,
      focus() {
        doc.activeElement = this
      },
      form: {
        requestSubmit(submitter) {
          assert.equal(submitter, button)
          requests++
        }
      }
    }
    doc.activeElement = button
    const run = setup(
      {
        getConfig: async () => ({ data: config }),
        updateConfig: () => new Promise((_, reject) => (rejectSave = reject))
      },
      { button, event: { submitter: button } }
    )
    await run('loadConfig()')
    run('form.retention_days = 181')
    run("submitOnKeyboard({ type: 'click', currentTarget: button })")
    run("submitOnKeyboard({ type: 'keydown', currentTarget: button })")
    assert.equal(requests, 1)
    const pending = run('saveConfig(event)')
    doc.activeElement = moved ? other : body
    rejectSave(new Error('Invalid cron'))
    await pending
    assert.equal(doc.activeElement, moved ? other : button)
    assert.equal(run('dirty.value'), true)
  }
})

test('task statistics keeps the current history-backed owner options', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/TaskManagement/Stats.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('async function fetchUserOptions()')
  const end = source.indexOf('\n}', start) + 2
  const userOptions = ref([])
  const requests = []
  const errors = []
  const context = vm.createContext({
    userOptions,
    optionsRequestId: 0,
    showError: (message) => errors.push(message),
    t: (key) => key,
    taskManagementApi: {
      getFilterOptions: () =>
        new Promise((resolve, reject) => requests.push({ resolve, reject }))
    }
  })
  vm.runInContext(source.slice(start, end), context)
  const older = vm.runInContext('fetchUserOptions()', context)
  const current = vm.runInContext('fetchUserOptions()', context)
  const owners = [{ id: 7, label: 'platform-owner' }]
  requests[1].resolve({ owners })
  await current
  requests[0].resolve({ owners: [] })
  await older
  assert.deepEqual(userOptions.value, owners)
  const superseded = vm.runInContext('fetchUserOptions()', context)
  const failed = vm.runInContext('fetchUserOptions()', context)
  requests[2].reject(new Error('Superseded'))
  await superseded
  assert.deepEqual(errors, [])
  requests[3].reject(new Error('Offline'))
  await failed
  assert.deepEqual(userOptions.value, owners)
  assert.deepEqual(errors, ['management.platformOverviewRetryHint'])
  const recovered = vm.runInContext('fetchUserOptions()', context)
  requests[4].resolve({ owners: [{ id: 9, label: 'tenant-owner' }] })
  await recovered
  assert.deepEqual(userOptions.value, [{ id: 9, label: 'tenant-owner' }])
})
