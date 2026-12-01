import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'

async function mountWidget(
  fetchResponse,
  config = { enabled: true, siteKey: 'site-key' }
) {
  const source = await readFile(
    new URL('../src/components/TurnstileWidget.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .match(/<script setup>([\s\S]*?)<\/script>/)[1]
    .replace(/^import .*$/gm, '')
    .replace('import.meta.env.VITE_TURNSTILE_SITE_KEY', '"site-key"')
  let mount
  let unmount
  let exposed
  let preferenceChanged
  const locale = { value: 'zh-CN' }
  const preferences = { resolvedTheme: 'dark' }
  const widgets = []
  const removed = []
  const events = []
  const window = {
    turnstile: {
      render: (_, options) => {
        widgets.push(options)
        return widgets.length
      },
      reset() {},
      remove(id) {
        removed.push(id)
      }
    }
  }
  const run = new Function(
    'onMounted',
    'onBeforeUnmount',
    'ref',
    'watch',
    'useI18n',
    'usePreferencesStore',
    'getTurnstileConfig',
    'defineEmits',
    'defineExpose',
    'fetch',
    'window',
    script
  )
  run(
    (callback) => {
      mount = callback
    },
    (callback) => {
      unmount = callback
    },
    (value) => ({ value }),
    (_, callback) => {
      preferenceChanged = callback
    },
    () => ({ locale }),
    () => preferences,
    () => config,
    () =>
      (...args) =>
        events.push(args),
    (value) => {
      exposed = value
    },
    fetchResponse,
    window
  )
  await mount()
  return {
    renders: widgets.length,
    widgets,
    removed,
    events,
    reset: exposed.reset,
    unmount,
    setAppearance(language, theme) {
      locale.value = language
      preferences.resolvedTheme = theme
      preferenceChanged()
    }
  }
}

test('wrapped required=false skips rendering and remains bypassed after reset', async () => {
  const widget = await mountWidget(async () => ({
    ok: true,
    json: async () => ({
      code: 0,
      message: 'success',
      data: { required: false }
    })
  }))
  assert.equal(widget.renders, 0)
  assert.deepEqual(widget.events, [['verified', '']])
  widget.reset()
  assert.deepEqual(widget.events, [
    ['verified', ''],
    ['verified', '']
  ])
  widget.setAppearance('es', 'light')
  assert.equal(widget.widgets.length, 0)
})

test('required=true renders the challenge', async () => {
  const widget = await mountWidget(async () => ({
    ok: true,
    json: async () => ({ data: { required: true } })
  }))
  assert.equal(widget.renders, 1)
})

test('appearance changes replace the responsive challenge and invalidate its token', async () => {
  const widget = await mountWidget(async () => ({
    ok: true,
    json: async () => ({ data: { required: true } })
  }))
  const [first] = widget.widgets
  assert.equal(first.size, 'flexible')
  assert.equal(first.language, 'zh-cn')
  assert.equal(first.theme, 'dark')
  first.callback('first')

  widget.setAppearance('es', 'light')
  const second = widget.widgets[1]
  assert.equal(second.language, 'es')
  assert.equal(second.theme, 'light')
  assert.deepEqual(widget.removed, [1])
  first.callback('stale')
  first['expired-callback']()
  second.callback('current')
  widget.unmount()
  second.callback('late')
  assert.deepEqual(widget.removed, [1, 2])
  assert.deepEqual(widget.events, [
    ['verified', 'first'],
    ['expired'],
    ['verified', 'current']
  ])
})

test('backend required policy overrides an outdated frontend disabled switch', async () => {
  const widget = await mountWidget(
    async () => ({
      ok: true,
      json: async () => ({ data: { required: true } })
    }),
    { enabled: false, siteKey: 'site-key' }
  )
  assert.equal(widget.renders, 1)
  assert.deepEqual(widget.events, [])
})

test('missing site key never reports verified when backend requires verification', async () => {
  const widget = await mountWidget(
    async () => ({
      ok: true,
      json: async () => ({ data: { required: true } })
    }),
    { enabled: true, siteKey: '' }
  )
  assert.equal(widget.renders, 0)
  assert.equal(widget.events[0]?.[0], 'error')
})

test('failed or malformed policy responses keep the challenge enabled', async () => {
  for (const fetchResponse of [
    async () => {
      throw new Error('offline')
    },
    async () => ({
      ok: false,
      json: async () => ({ data: { required: false } })
    }),
    async () => ({ ok: true, json: async () => ({ required: false }) })
  ]) {
    assert.equal((await mountWidget(fetchResponse)).renders, 1)
  }
})
