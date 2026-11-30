import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { computed, reactive, ref } from 'vue'
import { formatDate } from '../src/utils/timezone.js'

async function setup(extras = {}) {
  const source = await readFile(
    new URL('../src/admin/pages/Management/Tenant.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
  let dispose
  const context = vm.createContext({
    computed,
    reactive,
    ref,
    onMounted() {},
    onBeforeUnmount(fn) {
      dispose = fn
    },
    formatDate,
    useI18n: () => ({ t: (key) => key, locale: ref('zh-CN') }),
    usePreferencesStore: () => reactive({ timezone: 'Asia/Shanghai' }),
    useToast: () => ({ showSuccess() {}, showError() {} }),
    URL: { createObjectURL: () => 'blob:new', revokeObjectURL() {} },
    ...extras
  })
  vm.runInContext(script, context)
  return {
    run: (code) => vm.runInContext(code, context),
    dispose: () => dispose()
  }
}

test('tenant creation dates follow UI language and timezone without showing malformed source data', async () => {
  const locale = ref('zh-CN')
  const preferences = reactive({ timezone: 'Asia/Shanghai' })
  const { run } = await setup({
    useI18n: () => ({ t: (key) => key, locale }),
    usePreferencesStore: () => preferences
  })
  run("applyTenant({ created_at: '2026-08-12T00:00:00Z' })")
  assert.equal(run('createdAtLabel.value'), '2026-08-12')
  locale.value = 'en'
  assert.equal(run('createdAtLabel.value'), '08/12/2026')
  locale.value = 'es'
  preferences.timezone = 'America/Los_Angeles'
  assert.equal(run('createdAtLabel.value'), '11/08/2026')
  run("applyTenant({ created_at: 'PRIVATE_TENANT_DATETIME_VALUE' })")
  assert.equal(run('createdAtLabel.value'), '—')
})

test('the tenant status distinguishes explicit lifecycle states from unknown values', async () => {
  const { run } = await setup()
  for (const [status, label] of [
    ['active', 'management.tenantActive'],
    ['pending', 'management.tenantPending'],
    ['suspended', 'management.tenantSuspended'],
    ['MISSING_PRIVATE_STATUS_ENV', 'common.status.unknown']
  ]) {
    run(`applyTenant({ status: ${JSON.stringify(status)} })`)
    assert.equal(run('statusLabel.value'), label)
  }
})

test('uploading a logo preserves unsaved tenant edits', async () => {
  let refreshes = 0
  const { run } = await setup({
    uploadTenantLogo: async () => ({ logo_url: '/new-logo' }),
    getTenantLogo: async () => new Blob(['image']),
    notify: () => refreshes++
  })
  run("applyTenant({name:'Saved', description:'Saved description'})")
  run("form.description = 'Draft'")
  run('adminLayout.value = { refreshTenantLogo: notify }')
  await run("onLogoChange({target:{files:[{}],value:'file'}})")
  assert.equal(run('form.description'), 'Draft')
  assert.equal(run('tenant.value.description'), 'Saved description')
  assert.equal(run('tenant.value.logo_url'), '/new-logo')
  assert.equal(run('dirty.value'), true)
  assert.equal(refreshes, 1)
})

test('a rejected logo keeps the existing preview and draft until a replacement succeeds', async () => {
  let attempts = 0
  const { run } = await setup({
    uploadTenantLogo: async () => {
      if (++attempts === 1) {
        throw {
          response: {
            status: 400,
            data: { data: { logo: 'LOGO_UNSUPPORTED_TYPE' } }
          }
        }
      }
      return { logo_url: '/replacement' }
    },
    getTenantLogo: async () => new Blob(['replacement'])
  })
  run("applyTenant({name:'Saved', description:'Original'})")
  run(
    "tenant.value.logo_url = '/original'; logoPreview.value = 'blob:original'; form.description = 'Draft'"
  )
  const event = "onLogoChange({target:{files:[{}],value:'file'}})"
  await run(event)
  assert.equal(run('logoError.value'), 'management.logoUnsupported')
  assert.equal(run('logoPreview.value'), 'blob:original')
  assert.equal(run('tenant.value.logo_url'), '/original')
  assert.equal(run('form.description'), 'Draft')
  assert.equal(run('logoUploading.value'), false)

  await run(event)
  assert.equal(run('logoError.value'), '')
  assert.equal(run('logoPreview.value'), 'blob:new')
  assert.equal(run('tenant.value.logo_url'), '/replacement')
  assert.equal(run('form.description'), 'Draft')
  assert.equal(run('dirty.value'), true)
})

test('an upload that completes after leaving does not load a logo', async () => {
  let finishUpload
  let imageRequests = 0
  const { run, dispose } = await setup({
    uploadTenantLogo: () => new Promise((resolve) => (finishUpload = resolve)),
    getTenantLogo: async () => imageRequests++
  })
  run("applyTenant({name:'Saved'})")
  const upload = run("onLogoChange({target:{files:[{}],value:'file'}})")
  dispose()
  finishUpload({ logo_url: '/new-logo' })
  await upload
  assert.equal(imageRequests, 0)
})
