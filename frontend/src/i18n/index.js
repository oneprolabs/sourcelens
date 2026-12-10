import { createI18n } from 'vue-i18n'

import en from '../locales/en.json'
import adminEn from '../admin/locales/en.json'
import tableActionMessages from '../locales/tableActions'

export const SUPPORTED_UI_LANGUAGES = ['en', 'zh-CN', 'es']

const isPlainObject = (value) =>
  value !== null && typeof value === 'object' && !Array.isArray(value)

const deepMergeMessages = (base, extra) => {
  const output = { ...base }

  Object.entries(extra).forEach(([key, value]) => {
    if (isPlainObject(value) && isPlainObject(output[key])) {
      output[key] = deepMergeMessages(output[key], value)
      return
    }
    output[key] = value
  })

  return output
}

export const normalizeUiLanguage = (language) =>
  SUPPORTED_UI_LANGUAGES.includes(language) ? language : 'en'

// Get language from localStorage or default to 'en'.
const getStoredLanguage = () => {
  const stored = localStorage.getItem('userLanguage')
  const normalized = normalizeUiLanguage(stored)

  if (stored && stored !== normalized) {
    localStorage.setItem('userLanguage', normalized)
  }

  return normalized
}

const localeLoaders = {
  'zh-CN': () =>
    Promise.all([
      import('../locales/zh-CN.json'),
      import('../admin/locales/zh-CN.json')
    ]),
  es: () =>
    Promise.all([
      import('../locales/es.json'),
      import('../admin/locales/es.json')
    ])
}
const pendingLocales = new Map()

const i18n = createI18n({
  legacy: false,
  locale: 'en',
  fallbackLocale: 'en',
  messages: {
    en: deepMergeMessages(
      deepMergeMessages(en, adminEn),
      tableActionMessages.en
    )
  }
})

export async function loadUiLanguage(language) {
  const locale = normalizeUiLanguage(language)
  if (i18n.global.availableLocales.includes(locale)) return
  if (!pendingLocales.has(locale)) {
    pendingLocales.set(
      locale,
      localeLoaders[locale]()
        .then(([app, admin]) => {
          i18n.global.setLocaleMessage(
            locale,
            deepMergeMessages(
              deepMergeMessages(app.default, admin.default),
              tableActionMessages[locale]
            )
          )
        })
        .finally(() => pendingLocales.delete(locale))
    )
  }
  await pendingLocales.get(locale)
}

export async function initializeUiLanguage() {
  const locale = getStoredLanguage()
  try {
    await loadUiLanguage(locale)
    i18n.global.locale.value = locale
  } catch (error) {
    // Keep the app usable in English if a locale chunk is unavailable.
    console.warn('Unable to load the saved UI language', error)
  }
}

export default i18n
