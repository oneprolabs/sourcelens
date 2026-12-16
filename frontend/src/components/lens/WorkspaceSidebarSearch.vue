<template>
  <label class="workspace-sidebar-search">
    <Search :size="15" :stroke-width="2" class="shrink-0" aria-hidden="true" />
    <slot />
  </label>
</template>

<script setup>
import { Search } from '@lucide/vue'
</script>

<style scoped>
.workspace-sidebar-search {
  @apply flex h-[38px] w-full items-center gap-2 rounded-full border px-3 text-left text-[13.5px] transition-colors;
  --search-surface: #fff;
  --search-edge: #e8e8ec;
  --search-muted: #6b6e77;
  background: var(--search-surface);
  border-color: var(--search-edge);
  color: var(--search-label, var(--search-muted));
  line-height: normal;
  font-family:
    Inter,
    'SF Pro Text',
    -apple-system,
    BlinkMacSystemFont,
    'PingFang SC',
    'HarmonyOS Sans SC',
    'Microsoft YaHei UI',
    'Microsoft YaHei',
    'Noto Sans SC',
    system-ui,
    sans-serif;
}

:global(:root[data-theme='dark'] .workspace-sidebar-search) {
  --search-surface: #222328;
  --search-edge: #2e3036;
  --search-muted: #9c9fa9;
}

.workspace-sidebar-search:hover,
.workspace-sidebar-search:focus-within {
  --search-label: var(--sl-text-primary);
  border-color: var(--sl-border-strong);
}

.workspace-sidebar-search:focus-within {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}

:slotted(input) {
  @apply min-w-0 flex-1 bg-transparent;
  color: var(--sl-text-primary);
  font: inherit;
  outline: none;
}

:slotted(input)::placeholder {
  color: var(--search-label, var(--search-muted));
  opacity: 1;
}

@media (max-width: 820px) {
  .workspace-sidebar-search {
    @apply h-11;
    font-size: 1rem;
  }
}
</style>
