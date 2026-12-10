import { onBeforeUnmount, ref, watch } from 'vue'
import { getTenantLogo } from '@/api/tenant'
import { useUserStore } from '@/store/user'

export function useTenantLogo(version = ref(0)) {
  const userStore = useUserStore()
  const logo = ref('')
  let generation = 0

  function clear() {
    if (logo.value) URL.revokeObjectURL(logo.value)
    logo.value = ''
  }

  watch(
    [
      () => userStore.userInfo?.id,
      () => userStore.delegation?.delegation_id,
      () =>
        userStore.delegation?.tenant?.uuid || userStore.userInfo?.tenant?.uuid,
      version
    ],
    async ([userId, , tenantId]) => {
      const request = ++generation
      clear()
      if (!userId || !tenantId) return
      try {
        const image = await getTenantLogo()
        if (request === generation && image?.size) {
          logo.value = URL.createObjectURL(image)
        }
      } catch {
        if (request === generation) clear()
      }
    },
    { immediate: true }
  )

  onBeforeUnmount(() => {
    generation++
    clear()
  })
  return logo
}
