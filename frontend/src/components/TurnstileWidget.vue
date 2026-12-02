<template>
  <div class="turnstile-widget">
    <div ref="container" class="turnstile-target"></div>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { getTurnstileConfig } from '@/config/runtime'
import { usePreferencesStore } from '@/store/preferences'

const SCRIPT_SRC =
  'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit'

const emit = defineEmits(['verified', 'expired', 'error'])
const { locale } = useI18n()
const preferences = usePreferencesStore()

const { siteKey } = getTurnstileConfig(import.meta.env.VITE_TURNSTILE_SITE_KEY)
const container = ref(null)
let widgetId = null
let bypassed = false
let disposed = false
let renderVersion = 0

/**
 * Load the Cloudflare Turnstile script once and resolve when ready.
 */
function loadScript() {
  if (window.turnstile) {
    return Promise.resolve()
  }
  if (window.__turnstileLoading) {
    return window.__turnstileLoading
  }
  window.__turnstileLoading = new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = SCRIPT_SRC
    script.async = true
    script.defer = true
    script.onload = () => resolve()
    script.onerror = () => reject(new Error('Turnstile script failed'))
    document.head.appendChild(script)
  })
  return window.__turnstileLoading
}

onMounted(async () => {
  try {
    const response = await fetch('/api/v1/auth/turnstile/status', {
      cache: 'no-store',
      signal: AbortSignal.timeout(5000)
    })
    const policy = await response.json()
    if (disposed) return
    if (response.ok && policy.data?.required === false) {
      bypassed = true
      emit('verified', '')
      return
    }
  } catch (err) {
    // Fall through to the normal Turnstile challenge when policy discovery fails.
  }

  if (disposed) return
  if (!siteKey) {
    emit('error', new Error('Turnstile site key is not configured'))
    return
  }
  try {
    await loadScript()
    if (!disposed) renderWidget()
  } catch (err) {
    if (!disposed) emit('error', err)
  }
})

/**
 * Apply the app's appearance and locale without reusing a previous token.
 */
function renderWidget() {
  const version = ++renderVersion
  if (widgetId !== null) {
    window.turnstile.remove(widgetId)
    widgetId = null
    emit('expired')
  }

  const report =
    (event) =>
    (...args) => {
      if (!disposed && version === renderVersion) emit(event, ...args)
    }

  try {
    widgetId = window.turnstile.render(container.value, {
      sitekey: siteKey,
      size: 'flexible',
      theme: preferences.resolvedTheme,
      language: locale.value.toLowerCase(),
      callback: report('verified'),
      'expired-callback': report('expired'),
      'error-callback': report('error')
    })
  } catch (err) {
    emit('error', err)
  }
}

watch([locale, () => preferences.resolvedTheme], () => {
  if (widgetId !== null) renderWidget()
})

/**
 * Reset the widget so the user can solve the challenge again.
 */
function reset() {
  if (widgetId !== null && window.turnstile) {
    window.turnstile.reset(widgetId)
  } else if (bypassed) {
    // Bypass mode: verification always passes, so re-emit a fresh token
    // to restore the consumer's state after a failed submit.
    emit('verified', '')
  }
}

onBeforeUnmount(() => {
  disposed = true
  if (widgetId !== null && window.turnstile) {
    window.turnstile.remove(widgetId)
  }
})

defineExpose({ reset, hasSiteKey: !!siteKey })
</script>

<style scoped>
.turnstile-widget {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  justify-items: center;
}

.turnstile-widget:has(.turnstile-target:empty) {
  display: none;
}

.turnstile-target {
  /* Keep the provider's 300px minimum out of the form's intrinsic size. */
  inline-size: max(100%, 300px);
  line-height: 0;
}
</style>
