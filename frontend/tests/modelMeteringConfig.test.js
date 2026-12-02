import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { computed, reactive, ref } from 'vue'

const source = await readFile(
  new URL('../src/admin/pages/LLM/DataSettings.vue', import.meta.url),
  'utf8'
)
const script = source
  .split('<script setup>')[1]
  .split('</script>')[0]
  .replace(/^import\s[\s\S]*?from\s+['"][^'"]+['"]\s*$/gm, '')
const config = {
  retention_days: 365,
  cleanup_enabled: true,
  cleanup_crontab: '0 2 * * *',
  aggregation_crontab: '5 * * * *'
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
    usePreferencesStore: () => ({ currentTimezone: 'UTC' }),
    useToast: () => ({ showSuccess() {}, showError() {} }),
    llmAdminApi: api,
    nextTick: async () => {},
    ...extra
  })
  vm.runInContext(script, context)
  return (code) => vm.runInContext(code, context)
}

test('metering settings reject invalid edits without changing the persisted state', async () => {
  const run = setup({
    updateMeteringConfig: async () => {
      throw {
        response: {
          data: {
            cleanup_crontab: [
              'Invalid cron: CELERY_SCHEDULE_TOKEN=fixture-only'
            ]
          }
        }
      }
    }
  })
  run(`assignFromValue(${JSON.stringify(config)})`)
  run("form.cleanup_crontab = '99 99 * * *'; form.cleanup_enabled = false")
  await run('saveConfig()')
  assert.equal(run('saveError.value'), 'llm.dataSettings.invalidSchedule')
  assert.equal(run('dirty.value'), true)
  run('resetForm()')
  assert.equal(run('form.cleanup_enabled'), true)
  assert.equal(run('form.cleanup_crontab'), config.cleanup_crontab)
  assert.equal(run('dirty.value'), false)
})

test('failed save restores focus only when the user has not moved it', async () => {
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
        updateMeteringConfig: () =>
          new Promise((_, reject) => (rejectSave = reject))
      },
      { event: { submitter: button } }
    )
    run(`assignFromValue(${JSON.stringify(config)})`)
    run('form.retention_days = 366')
    const pending = run('saveConfig(event)')
    doc.activeElement = moved ? other : body
    rejectSave(new Error('save failed'))
    await pending
    assert.equal(doc.activeElement, moved ? other : button)
    assert.equal(run('dirty.value'), true)
  }
})

test('keyboard activation requests native form submission without duplicating clicks', () => {
  let submissions = 0
  const button = {
    form: {
      requestSubmit: (submitter) => {
        assert.equal(submitter, button)
        submissions++
      }
    }
  }
  const run = setup({}, { button })
  run("submitOnKeyboard({ type: 'click', currentTarget: button })")
  assert.equal(submissions, 0)
  run("submitOnKeyboard({ type: 'keydown', currentTarget: button })")
  assert.equal(submissions, 1)
})

test('metering settings only submit changed fields and accept actual scheduler state', async () => {
  let payload
  const registered = {
    enabled: true,
    cron: config.cleanup_crontab,
    timezone: 'UTC',
    last_scheduled_at: '2026-11-29T10:00:00Z'
  }
  const run = setup({
    updateMeteringConfig: async (value) => {
      payload = JSON.parse(JSON.stringify(value))
      return {
        ...config,
        ...value,
        schedules: {
          cleanup: { ...registered, enabled: false, last_scheduled_at: null }
        }
      }
    }
  })
  run(
    `assignFromValue(${JSON.stringify({
      ...config,
      schedules: { cleanup: registered, aggregation: null }
    })})`
  )
  run('form.cleanup_enabled = false')
  assert.equal(run("scheduleState('cleanup')"), 'enabled')
  assert.equal(run("scheduleState('aggregation')"), 'notRegistered')
  await run('saveConfig()')
  assert.deepEqual(payload, { cleanup_enabled: false })
  assert.equal(run("scheduleState('cleanup')"), 'disabled')
  assert.equal(run('form.cleanup_crontab'), config.cleanup_crontab)
  assert.equal(run('dirty.value'), false)
})
