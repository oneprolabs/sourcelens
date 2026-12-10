import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { createServer } from 'vite'
import { createI18n } from 'vue-i18n'

import { toDocumentLang } from '../src/utils/documentLang.js'

const readSource = (path) =>
  readFileSync(new URL(`../src/${path}`, import.meta.url), 'utf8')

const flattenKeys = (value, prefix = '', output = new Set()) => {
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    for (const [key, child] of Object.entries(value)) {
      const next = prefix ? `${prefix}.${key}` : key
      flattenKeys(child, next, output)
    }
    return output
  }

  output.add(prefix)
  return output
}

test('Spanish is registered as a supported UI language', () => {
  const i18n = readSource('i18n/index.js')
  const languages = readSource('utils/languages.js')
  const notificationChannels = readSource(
    'admin/pages/Notifications/Channels.vue'
  )

  assert.match(i18n, /SUPPORTED_UI_LANGUAGES = \['en', 'zh-CN', 'es'\]/)
  assert.match(languages, /es: '🇪🇸'/)
  assert.match(notificationChannels, /<option value="es">/)
  assert.match(notificationChannels, /channels\.languageEs/)
})

test('loads only requested translations and retains the English fallback', async () => {
  const vite = await createServer({
    appType: 'custom',
    root: new URL('../', import.meta.url).pathname,
    logLevel: 'silent',
    server: { middlewareMode: true }
  })
  try {
    const { default: i18n, loadUiLanguage } =
      await vite.ssrLoadModule('/src/i18n/index.js')
    assert.deepEqual(i18n.global.availableLocales, ['en'])

    await Promise.all([loadUiLanguage('es'), loadUiLanguage('es')])
    assert.deepEqual(i18n.global.availableLocales, ['en', 'es'])
    i18n.global.locale.value = 'es'
    assert.equal(i18n.global.t('common.save'), 'Guardar')
    assert.equal(
      i18n.global.t('lensRuns.title'),
      'Historial de preguntas y respuestas'
    )

    await loadUiLanguage('zh-CN')
    i18n.global.locale.value = 'zh-CN'
    assert.equal(i18n.global.t('lens.chat.followUps.expand'), '更多追问建议')
    assert.equal(i18n.global.t('common.save', {}, { locale: 'en' }), 'Save')
  } finally {
    await vite.close()
  }
})

test('Spanish locale files cover every English message key', () => {
  for (const directory of ['locales', 'admin/locales']) {
    const english = JSON.parse(readSource(`${directory}/en.json`))
    const spanish = JSON.parse(readSource(`${directory}/es.json`))
    const missing = [...flattenKeys(english)].filter(
      (key) => !flattenKeys(spanish).has(key)
    )

    assert.deepEqual(missing, [], `Missing Spanish keys in ${directory}`)
  }
})

test('core Spanish messages are translated from their English source', () => {
  const app = JSON.parse(readSource('locales/es.json'))

  assert.equal(app.common.save, 'Guardar')
  assert.equal(app.auth.loginTitle, 'Inicie sesión en SourceLens')
  assert.equal(app.settings.preferences.languages.es, 'Español')
})

test('Spanish maps to its BCP-47 document language', () => {
  assert.equal(toDocumentLang('es'), 'es')
})

test('Spanish translations preserve interpolation placeholders', () => {
  for (const directory of ['locales', 'admin/locales']) {
    const english = JSON.parse(readSource(`${directory}/en.json`))
    const spanish = JSON.parse(readSource(`${directory}/es.json`))
    const mismatches = []

    const compare = (source, translation, key = '') => {
      if (source && typeof source === 'object' && !Array.isArray(source)) {
        for (const childKey of Object.keys(source)) {
          compare(
            source[childKey],
            translation[childKey],
            key ? `${key}.${childKey}` : childKey
          )
        }
        return
      }

      if (typeof source !== 'string') return
      const sourcePlaceholders = source.match(/\{[^{}]+\}/g) || []
      const translatedPlaceholders = translation.match(/\{[^{}]+\}/g) || []
      if (
        sourcePlaceholders.sort().join() !==
        translatedPlaceholders.sort().join()
      ) {
        mismatches.push(key)
      }
    }

    compare(english, spanish)
    assert.deepEqual(mismatches, [], `Invalid placeholders in ${directory}`)
  }
})

test('Spanish literal interpolations follow Spanish punctuation', () => {
  const spanish = JSON.parse(readSource('locales/es.json'))
  const i18n = createI18n({
    legacy: false,
    locale: 'es',
    messages: { es: spanish }
  })

  assert.equal(
    i18n.global.t('lens.chat.mentionAssistantQuestionRequired'),
    'Introduce la pregunta que se procesará después de elegir @.'
  )
})

test('critical Spanish product copy is accurate and fully translated', () => {
  const app = JSON.parse(readSource('locales/es.json'))
  const admin = JSON.parse(readSource('admin/locales/es.json'))
  const packageGuide = admin.lensAdmin.skills.packageGuidePrompt

  assert.equal(app.lens.chat.deleteSession, 'Eliminar sesión')
  assert.match(app.lens.chat.deleteSessionConfirm, /no se puede deshacer/i)
  assert.equal(app.settings.modal.allAssistants, 'Todos los asistentes')
  assert.equal(admin.lensRuns.title, 'Historial de preguntas y respuestas')
  assert.equal(
    admin.lensAdmin.skills.boundAssistants,
    'Asistentes vinculados ({count})'
  )
  assert.match(packageGuide, /como máximo 50 MB/i)
  assert.match(packageGuide, /\^\[A-Z_\]\[A-Z0-9_\]\*\$/)
  assert.doesNotMatch(packageGuide, /al menos 50 MB/i)
  assert.doesNotMatch(JSON.stringify(app), /auxiliar|período de sesiones/i)
  assert.doesNotMatch(JSON.stringify(admin), /habilidad|cremallera/i)
})

test('long Spanish copy does not silently fall back to English', () => {
  for (const directory of ['locales', 'admin/locales']) {
    const english = JSON.parse(readSource(`${directory}/en.json`))
    const spanish = JSON.parse(readSource(`${directory}/es.json`))
    const untranslated = []

    const compare = (source, translation, key = '') => {
      if (source && typeof source === 'object' && !Array.isArray(source)) {
        for (const childKey of Object.keys(source)) {
          compare(
            source[childKey],
            translation[childKey],
            key ? `${key}.${childKey}` : childKey
          )
        }
        return
      }

      if (
        typeof source === 'string' &&
        source.length > 40 &&
        key !== 'invitations.bulk.placeholder' &&
        source === translation
      ) {
        untranslated.push(key)
      }
    }

    compare(english, spanish)
    assert.deepEqual(untranslated, [], `Untranslated copy in ${directory}`)
  }
})
