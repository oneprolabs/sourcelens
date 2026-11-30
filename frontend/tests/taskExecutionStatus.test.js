import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { compileScript, parse } from '@vue/compiler-sfc'
import { renderToString } from '@vue/server-renderer'
import * as vue from 'vue'
import { createI18n, useI18n } from 'vue-i18n'

test('task status renders distinct localized execution states', async () => {
  const source = await readFile(
    new URL(
      '../src/components/task-management/TaskExecutionStatus.vue',
      import.meta.url
    ),
    'utf8'
  )
  const helpers = { useI18n }
  const compiled = compileScript(parse(source).descriptor, {
    id: 'task-status',
    inlineTemplate: true
  })
    .content.replace(/import \{([^}]+)\} from ['"]vue['"]/g, (_, names) => {
      for (const item of names.split(',')) {
        const [name, alias] = item.trim().split(/\s+as\s+/)
        helpers[alias || name] = vue[name]
      }
      return ''
    })
    .replace(/import \{ useI18n \} from 'vue-i18n'/, '')
    .replace('export default', 'globalThis.component =')
  const context = vm.createContext(helpers)
  vm.runInContext(compiled, context)

  for (const locale of ['zh-CN', 'en', 'es']) {
    const messages = JSON.parse(
      await readFile(
        new URL(`../src/admin/locales/${locale}.json`, import.meta.url),
        'utf8'
      )
    )
    const common = JSON.parse(
      await readFile(
        new URL(`../src/locales/${locale}.json`, import.meta.url),
        'utf8'
      )
    )
    const expected = messages.taskManagement.stats
    const i18n = createI18n({
      legacy: false,
      locale,
      messages: { [locale]: { ...messages, common: common.common } }
    })
    for (const [status, key] of [
      ['PENDING', 'pending'],
      ['STARTED', 'started'],
      ['RETRY', 'retry'],
      ['SUCCESS', 'success'],
      ['FAILURE', 'failure'],
      ['REVOKED', 'revoked']
    ]) {
      const app = vue.createSSRApp(context.component, { status })
      app.use(i18n)
      const html = await renderToString(app)
      assert.match(html, new RegExp(`task-state--${key}`))
      assert.ok(html.includes(expected[key]), `${locale}: ${status}`)
    }
    const diagnostic = 'PRIVATE_WORKER_TOKEN=fixture-value at /test/settings'
    const unknown = vue.createSSRApp(context.component, { status: diagnostic })
    unknown.use(i18n)
    const unknownHtml = await renderToString(unknown)
    assert.match(unknownHtml, /task-state--unknown/)
    assert.doesNotMatch(
      unknownHtml,
      /PRIVATE_WORKER_TOKEN|fixture-value|\/test\/settings/
    )
    assert.ok(unknownHtml.includes(common.common.status.unknown), locale)
  }
})
