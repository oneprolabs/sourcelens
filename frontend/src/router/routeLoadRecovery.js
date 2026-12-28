import { readonly, ref } from 'vue'

const routeLoadErrorPrefixes = [
  'failed to fetch dynamically imported module',
  'error loading dynamically imported module',
  'importing a module script failed',
  'unable to preload css for '
]

export function createRouteLoadRecovery() {
  const showRefresh = ref(false)

  function dismiss() {
    showRefresh.value = false
  }

  function install(router) {
    router.onError((error, _to, from) => {
      console.error('Route navigation failed:', error)
      const message = String(error?.message ?? '').toLowerCase()
      if (
        router.currentRoute.value === from &&
        routeLoadErrorPrefixes.some((prefix) => message.startsWith(prefix))
      ) {
        showRefresh.value = true
      }
    })
    router.afterEach((_to, _from, failure) => {
      if (!failure) dismiss()
    })
  }

  return { showRefresh: readonly(showRefresh), dismiss, install }
}

export const routeLoadRecovery = createRouteLoadRecovery()
