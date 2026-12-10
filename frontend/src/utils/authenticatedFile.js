import api from '@/api'

export async function fetchAuthenticatedFile(url) {
  // Bypass fresh entries from before protected downloads started using no-store.
  const response = await api.get(url.replace(/^\/api/, ''), {
    responseType: 'blob',
    adapter: 'fetch',
    fetchOptions: { cache: 'no-store' }
  })
  return response.data
}
