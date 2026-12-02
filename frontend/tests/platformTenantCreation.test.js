import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import * as vue from 'vue'
import { createI18n } from 'vue-i18n'

for (const locale of ['en', 'es', 'zh-CN']) {
  test(`creation renders the email example in ${locale}`, async () => {
    const messages = JSON.parse(
      await readFile(
        new URL(`../src/admin/locales/${locale}.json`, import.meta.url),
        'utf8'
      )
    )
    const { global } = createI18n({
      legacy: false,
      locale,
      messages: { [locale]: messages }
    })

    assert.equal(
      global.t('management.createTenant.emailPlaceholder'),
      'admin@xinghai.com'
    )
  })
}

async function createDrawer(
  createPlatformTenant,
  listLensNodes = async () => []
) {
  const source = await readFile(
    new URL(
      '../src/admin/pages/Platform/TenantCreateDrawer.vue',
      import.meta.url
    ),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[^]*? from ['"][^'"]+['"]\n/gm, '')
  const events = []
  const context = vm.createContext({
    ...vue,
    defineProps: () => vue.reactive({ show: true }),
    defineEmits:
      () =>
      (...event) =>
        events.push(event),
    useI18n: () => ({ t: (key) => key }),
    createPlatformTenant,
    listLensNodes
  })
  vm.runInContext(script, context)
  return { events, run: (code) => vm.runInContext(code, context) }
}

test('creation keeps the reviewed form stable and prevents duplicate submissions', async () => {
  let resolve
  let calls = 0
  const drawer = await createDrawer((payload) => {
    calls++
    assert.equal(payload.slug, 'new-tenant')
    return new Promise((done) => {
      resolve = done
    })
  })
  drawer.run(
    "form.name = 'Tenant'; form.slug = 'new-tenant'; form.admin_email = 'a@example.com'"
  )
  const request = drawer.run('submit()')
  await drawer.run('submit()')
  drawer.run('close()')
  assert.equal(calls, 1)
  assert.equal(drawer.events.length, 0)
  resolve({ invitation_delivered: false })
  await request
  assert.equal(drawer.events[0][0], 'created')
  assert.equal(drawer.events[0][1].invitation_delivered, false)
})

test('creating without opting into platform setup leaves configuration to the tenant', async () => {
  const drawer = await createDrawer(async () => ({
    tenant: { uuid: 'tenant' }
  }))
  await drawer.run('submit()')
  assert.equal(drawer.events[0][2], 'self')

  const helpDrawer = await createDrawer(async () => ({
    tenant: { uuid: 'tenant' }
  }))
  helpDrawer.run("setupMode.value = 'proxy'")
  await helpDrawer.run('submit()')
  assert.equal(helpDrawer.events[0][2], 'proxy')
})

test('node choices are sent with the tenant and can be empty', async () => {
  let payload
  const drawer = await createDrawer(
    async (value) => {
      payload = value
      return {}
    },
    async () => [{ uuid: 'one' }, { uuid: 'two' }]
  )
  await drawer.run('loadNodes(true)')
  drawer.run("toggleNode('one'); toggleNode('two')")
  await drawer.run('submit()')
  assert.deepEqual(Array.from(payload.node_ids), [])
})

test('node load failure can be retried without losing the surviving selection', async () => {
  let call = 0
  const drawer = await createDrawer(
    async () => ({}),
    async () => {
      if (++call === 2) throw new Error('offline')
      return call === 1 ? [{ uuid: 'one' }, { uuid: 'two' }] : [{ uuid: 'two' }]
    }
  )
  await drawer.run('loadNodes(true)')
  await drawer.run('loadNodes(false)')
  assert.equal(drawer.run('nodesError.value'), true)
  await drawer.run('loadNodes(false)')
  assert.equal(drawer.run('nodesError.value'), false)
  assert.deepEqual(Array.from(drawer.run('selectedNodes.value')), ['two'])
})

test('retry after the first node load fails applies the default selection', async () => {
  let call = 0
  const drawer = await createDrawer(
    async () => ({}),
    async () => {
      if (++call === 1) throw new Error('offline')
      return [{ uuid: 'one' }]
    }
  )
  await drawer.run('loadNodes(true)')
  await drawer.run('loadNodes(initialSelectionPending.value)')
  assert.deepEqual(Array.from(drawer.run('selectedNodes.value')), ['one'])
})

test('unavailable selected nodes return to the selection step and preserve the form', async () => {
  const drawer = await createDrawer(
    async () => {
      throw { response: { data: { node_ids: ['NODES_UNAVAILABLE'] } } }
    },
    async () => [{ uuid: 'two' }]
  )
  drawer.run(
    "form.name = 'Tenant'; selectedNodes.value = ['one', 'two']; step.value = 3"
  )
  await drawer.run('submit()')
  assert.equal(drawer.run('step.value'), 2)
  assert.equal(drawer.run('form.name'), 'Tenant')
  assert.equal(
    drawer.run('error.value'),
    'management.createTenant.nodesChanged'
  )
  assert.deepEqual(Array.from(drawer.run('selectedNodes.value')), ['two'])
})

test('a duplicate identifier returns to the field without losing the reviewed draft', async () => {
  const drawer = await createDrawer(async () => {
    throw {
      response: { data: { data: { slug: ['TENANT_SLUG_UNAVAILABLE'] } } }
    }
  })
  drawer.run(
    "form.slug = 'existing'; form.admin_email = 'admin@example.com'; step.value = 4; selectedNodes.value = ['one']; setupMode.value = 'self'"
  )
  await drawer.run('submit()')
  assert.equal(drawer.run('step.value'), 1)
  assert.equal(drawer.run('form.slug'), 'existing')
  assert.equal(drawer.run('form.admin_email'), 'admin@example.com')
  assert.equal(drawer.run('setupMode.value'), 'self')
  assert.deepEqual(Array.from(drawer.run('selectedNodes.value')), ['one'])
  assert.equal(
    drawer.run('fieldError.slug'),
    'management.createTenant.slugUnavailable'
  )
  assert.equal(drawer.run('error.value'), '')
  assert.equal(drawer.events.length, 0)
})

test('a duplicate administrator email returns to the email field', async () => {
  const drawer = await createDrawer(async () => {
    throw { response: { data: { email: ['INVITATION_EMAIL_UNAVAILABLE'] } } }
  })
  drawer.run("form.slug = 'new-tenant'; step.value = 4")
  await drawer.run('submit()')
  assert.equal(drawer.run('step.value'), 1)
  assert.equal(drawer.run('form.slug'), 'new-tenant')
  assert.equal(drawer.run('fieldError.slug'), '')
  assert.equal(
    drawer.run('fieldError.admin_email'),
    'management.createTenant.emailError'
  )
  assert.equal(drawer.events.length, 0)
})

test('an interrupted request warns that the tenant may already exist', async () => {
  const drawer = await createDrawer(async () => {
    throw new Error('Network error')
  })
  await drawer.run('submit()')
  assert.equal(drawer.run('error.value'), 'management.createTenant.uncertain')
})
