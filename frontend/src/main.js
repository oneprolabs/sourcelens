import { createApp } from 'vue'
import { createPinia } from 'pinia'
import * as Sentry from '@sentry/vue'
import App from './App.vue'
import router from './router'
import { routeLoadRecovery } from './router/routeLoadRecovery'
import i18n, { initializeUiLanguage } from './i18n'
import { toDocumentLang } from './utils/documentLang'
import { usePreferencesStore } from './store/preferences'
import { requiresLightManagementTheme } from './utils/theme'
import './assets/css/main.css'
import './assets/css/admin-prototype.css'
import './assets/css/dropdown.css'

// Google Analytics (gtag.js) — loaded only when a measurement ID is set,
// so dev builds without VITE_GA_ID never send traffic.
const gaId = import.meta.env.VITE_GA_ID
if (gaId) {
  const gaScript = document.createElement('script')
  gaScript.async = true
  gaScript.src = `https://www.googletagmanager.com/gtag/js?id=${gaId}`
  document.head.appendChild(gaScript)
  window.dataLayer = window.dataLayer || []
  window.gtag = function gtag() {
    window.dataLayer.push(arguments)
  }
  window.gtag('js', new Date())
  window.gtag('config', gaId)
}

const app = createApp(App)
const pinia = createPinia()

// Frontend Sentry (separate project from backend/lensnode). Disabled when
// no DSN is configured.
if (import.meta.env.VITE_SENTRY_DSN) {
  Sentry.init({
    app,
    dsn: import.meta.env.VITE_SENTRY_DSN,
    environment: import.meta.env.VITE_SENTRY_ENVIRONMENT || 'production',
    sendDefaultPii: import.meta.env.VITE_SENTRY_SEND_DEFAULT_PII === 'true',
    tracesSampleRate: Number(
      import.meta.env.VITE_SENTRY_TRACES_SAMPLE_RATE || 0.1
    )
  })
}

app.use(pinia)
app.use(i18n)

const preferencesStore = usePreferencesStore()
preferencesStore.setThemeOverride(
  requiresLightManagementTheme(window.location.pathname) ? 'light' : null
)

routeLoadRecovery.install(router)
router.afterEach((to) => {
  preferencesStore.setThemeOverride(
    requiresLightManagementTheme(to.path) ? 'light' : null
  )
})

async function mountApp() {
  const languageReady = initializeUiLanguage()
  app.use(router)
  await languageReady
  preferencesStore.loadFromLocalStorage()
  document.documentElement.lang = toDocumentLang(i18n.global.locale.value)
  app.mount('#app')
  void router
    .isReady()
    .then(loadOptionalFonts)
    .catch(() => {})
}

function loadOptionalFonts() {
  // System fonts paint the first screen. In particular, avoid the large
  // remote CJK stylesheet: fallback stacks already support Chinese text.
  const stylesheet = document.createElement('link')
  stylesheet.rel = 'stylesheet'
  stylesheet.media = 'print'
  stylesheet.href =
    'https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap'
  stylesheet.addEventListener(
    'load',
    () => {
      stylesheet.media = 'all'
    },
    { once: true }
  )
  document.head.appendChild(stylesheet)
}

void mountApp()
