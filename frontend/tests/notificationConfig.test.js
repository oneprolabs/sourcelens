import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { computed, reactive, ref } from 'vue'

const source = await readFile(
  new URL('../src/admin/pages/Notifications/Config.vue', import.meta.url),
  'utf8'
)
const script = source
  .split('<script setup>')[1]
  .split('</script>')[0]
  .replace(/^import\s[\s\S]*?from\s+['"][^'"]+['"]\s*$/gm, '')
const config = {
  retention_days: 180,
  cleanup_enabled: true,
  cleanup_crontab: '0 2 * * *'
}

function setup(api, extra = {}) {
  const context = vm.createContext({
    computed,
    reactive,
    ref,
    onMounted() {},
    onBeforeUnmount() {},
    onBeforeRouteLeave() {},
    setTimeout() {},
    useI18n: () => ({ t: (key) => key }),
    useToast: () => ({ showSuccess() {}, showError() {} }),
    notificationsAdminApi: api,
    nextTick: async () => {},
    ...extra
  })
  vm.runInContext(script, context)
  return (code) => vm.runInContext(code, context)
}

test('notification configuration rejection preserves the draft and displays field validation', async () => {
  const run = setup({
    putGlobalConfig: async () => {
      throw {
        response: {
          data: {
            code: 400,
            message: 'failed',
            data: {
              cleanup_crontab: [
                'Invalid cron at /private/config for PRIVATE_MCP_TOKEN'
              ]
            }
          }
        }
      }
    }
  })
  run(`assignFromValue(${JSON.stringify(config)})`)
  run("form.cleanup_crontab = '99 99 * * *'")
  await run('saveConfig()')
  assert.equal(
    run('saveErrorKey.value'),
    'notificationManagement.invalidCleanupSchedule'
  )
  assert.equal(run('dirty.value'), true)
  assert.equal(run('saving.value'), false)
  assert.equal(run('initialValues.cleanup_crontab'), config.cleanup_crontab)
  run('resetForm()')
  assert.equal(run('dirty.value'), false)
  assert.equal(run('saveErrorKey.value'), '')
})

test('failed save restores button focus without overriding user navigation', async () => {
  for (const moved of [false, true]) {
    let rejectSave
    const body = {}
    const other = {}
    const doc = { body, activeElement: null }
    const button = {
      ownerDocument: doc,
      isConnected: true,
      disabled: false,
      focus() {
        doc.activeElement = this
      }
    }
    doc.activeElement = button
    const run = setup(
      {
        putGlobalConfig: () =>
          new Promise((_, reject) => {
            rejectSave = reject
          })
      },
      { event: { currentTarget: button } }
    )
    run(`assignFromValue(${JSON.stringify(config)})`)
    run('form.retention_days = 181')
    const pending = run('saveConfig(event)')
    doc.activeElement = moved ? other : body
    rejectSave(new Error('failed'))
    await pending
    assert.equal(doc.activeElement, moved ? other : button)
    assert.equal(run('dirty.value'), true)
  }
})

test('notification configuration sends changed fields and accepts the persisted state', async () => {
  let payload
  const run = setup({
    putGlobalConfig: async (value) => {
      payload = JSON.parse(JSON.stringify(value))
      return { value: { ...config, ...value } }
    }
  })
  run(`assignFromValue(${JSON.stringify(config)})`)
  run('form.cleanup_enabled = false')
  await run('saveConfig()')
  assert.deepEqual(payload, { cleanup_enabled: false })
  assert.equal(run('form.cleanup_crontab'), config.cleanup_crontab)
  assert.equal(run('dirty.value'), false)
})

test('invalid retention values never submit or report success', async () => {
  for (const value of [0, -1, 3651, 1.5, '']) {
    let calls = 0
    const run = setup({
      putGlobalConfig: async () => {
        calls++
      }
    })
    run(`assignFromValue(${JSON.stringify(config)})`)
    run(`form.retention_days = ${JSON.stringify(value)}`)
    await run('saveConfig()')
    assert.equal(calls, 0)
    assert.equal(run('saveSuccess.value'), false)
    assert.equal(run('dirty.value'), true)
  }
})
