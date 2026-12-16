import { ref } from 'vue'

const sidebarCollapsed = ref(false)

export function useWorkspaceSidebar() {
  return { sidebarCollapsed }
}
