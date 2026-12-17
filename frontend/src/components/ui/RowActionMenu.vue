<template>
  <div
    class="row-action-menu inline-flex"
    :class="{ 'row-action-menu-open': open }"
  >
    <button
      ref="triggerRef"
      type="button"
      class="row-action-trigger sl-dropdown-trigger sl-dropdown-icon-trigger inline-flex items-center justify-center rounded-lg border border-transparent text-ink-500 transition-colors hover:border-line hover:bg-line-soft hover:text-ink-900 focus:outline-none focus:ring-2 focus:ring-primary-500/20"
      :aria-label="label || t('common.moreActions')"
      aria-haspopup="menu"
      :aria-expanded="open"
      @click="toggleMenu"
      @keydown.down.prevent="openMenu(true)"
    >
      <MoreVertical :size="18" :stroke-width="2" aria-hidden="true" />
    </button>

    <Teleport to="body">
      <template v-if="open">
        <div
          class="fixed inset-0 z-40"
          @click="closeMenu({ restoreFocus: true })"
        />
        <div
          ref="menuRef"
          role="menu"
          class="sl-dropdown-panel fixed z-50 max-h-[calc(100dvh-1rem)] overflow-y-auto overscroll-contain p-1"
          :class="{ 'row-action-menu-mobile-sheet': mobileSheet }"
          :style="menuStyle"
          @keydown="handleMenuKeydown"
        >
          <template v-for="action in actions" :key="action.key">
            <div
              v-if="action.divider"
              role="separator"
              class="mx-1.5 my-1 border-t border-line"
            />
            <button
              v-if="!action.divider || action.label"
              type="button"
              role="menuitem"
              class="row-action-item sl-dropdown-item sl-dropdown-list-item flex w-full items-center gap-[9px] px-[9px] text-left font-medium transition-colors focus:outline-none focus:ring-2 focus:ring-inset focus:ring-primary-500/20 disabled:cursor-not-allowed disabled:opacity-50"
              :class="[
                action.variant === 'danger'
                  ? 'text-danger-600 hover:bg-danger-50'
                  : 'text-ink-700 hover:bg-line-soft',
                action.disabled ? 'cursor-not-allowed opacity-50' : ''
              ]"
              :disabled="action.loading"
              :aria-disabled="action.disabled || undefined"
              :aria-label="actionAriaLabel(action)"
              :title="action.disabledReason || action.label"
              @click="selectAction(action)"
            >
              <span
                class="inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center"
              >
                <span
                  v-if="action.loading"
                  class="h-3.5 w-3.5 animate-spin rounded-full border-2 border-current border-r-transparent"
                />
                <component
                  :is="action.icon"
                  v-else-if="action.icon"
                  :size="14"
                  :stroke-width="2"
                  class="opacity-70"
                  aria-hidden="true"
                />
              </span>
              <span class="min-w-0 [overflow-wrap:anywhere]">{{
                action.label
              }}</span>
            </button>
          </template>
        </div>
      </template>
    </Teleport>
  </div>
</template>

<script setup>
import { MoreVertical } from '@lucide/vue'
import { nextTick, onBeforeUnmount, onDeactivated, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { rowActionMenuPosition } from './rowActionMenuPosition'

const props = defineProps({
  actions: {
    type: Array,
    required: true
  },
  label: {
    type: String,
    default: ''
  },
  placement: {
    type: String,
    default: 'left'
  },
  mobileSheet: {
    type: Boolean,
    default: true
  },
  prototypeDesktop: {
    type: Boolean,
    default: false
  },
  iconAnchor: {
    type: Boolean,
    default: false
  }
})

const emit = defineEmits(['select'])

const { t } = useI18n()
const menuRef = ref(null)
const menuStyle = ref({})
const open = ref(false)
const triggerRef = ref(null)
let viewportFrame

function closeMenu({ restoreFocus = false, type, target } = {}) {
  if (type === 'scroll' && target === menuRef.value) return
  open.value = false
  window.removeEventListener('scroll', closeMenu, true)
  window.removeEventListener('resize', handleViewportChange)
  window.visualViewport?.removeEventListener('resize', handleViewportChange)
  window.visualViewport?.removeEventListener('scroll', handleViewportChange)
  if (viewportFrame !== undefined) {
    cancelAnimationFrame(viewportFrame)
    viewportFrame = undefined
  }
  if (restoreFocus) nextTick(() => triggerRef.value?.focus())
}

function menuItems() {
  return [
    ...(menuRef.value?.querySelectorAll('[role="menuitem"]') || [])
  ].filter((item) => !item.disabled)
}

function revealFocusedAction() {
  const menu = menuRef.value
  const item = document.activeElement
  if (
    !open.value ||
    !item?.matches('[role="menuitem"]') ||
    !menu?.contains(item)
  )
    return
  const panel = menu.getBoundingClientRect()
  const option = item.getBoundingClientRect()
  if (option.top < panel.top + menu.clientTop) {
    menu.scrollTop += option.top - panel.top - menu.clientTop
  } else if (option.bottom > panel.top + menu.clientHeight + menu.clientTop) {
    menu.scrollTop +=
      option.bottom - panel.top - menu.clientHeight - menu.clientTop
  }
}

function focusItem(item) {
  item?.focus({ preventScroll: true })
  revealFocusedAction()
}

function updateMenuPosition() {
  const rect = triggerRef.value?.getBoundingClientRect()
  if (!rect) return
  menuStyle.value = rowActionMenuPosition(rect, props, {
    width: window.innerWidth,
    height: window.innerHeight,
    visualViewport: window.visualViewport
  })
}

function handleViewportChange() {
  if (viewportFrame !== undefined) return
  viewportFrame = requestAnimationFrame(() => {
    viewportFrame = undefined
    if (!open.value) return
    updateMenuPosition()
    nextTick(revealFocusedAction)
  })
}

function openMenu(focusFirst = false) {
  if (open.value || !triggerRef.value) return
  updateMenuPosition()
  open.value = true
  window.addEventListener('scroll', closeMenu, true)
  window.addEventListener('resize', handleViewportChange)
  window.visualViewport?.addEventListener('resize', handleViewportChange)
  window.visualViewport?.addEventListener('scroll', handleViewportChange)
  if (focusFirst) nextTick(() => focusItem(menuItems()[0]))
}

function toggleMenu() {
  if (open.value) {
    closeMenu()
    return
  }
  openMenu(true)
}

function selectAction(action) {
  if (action.disabled || action.loading) return
  closeMenu({ restoreFocus: true })
  emit('select', action.key, triggerRef.value)
}

function actionAriaLabel(action) {
  if (action.disabled && action.disabledReason) {
    return `${action.label}. ${action.disabledReason}`
  }
  return action.label
}

function handleMenuKeydown(event) {
  const items = menuItems()
  const currentIndex = items.indexOf(document.activeElement)

  if (event.key === 'Escape') {
    event.preventDefault()
    closeMenu({ restoreFocus: true })
  } else if (event.key === 'ArrowDown') {
    event.preventDefault()
    focusItem(items[(currentIndex + 1) % items.length])
  } else if (event.key === 'ArrowUp') {
    event.preventDefault()
    focusItem(items[(currentIndex - 1 + items.length) % items.length])
  } else if (event.key === 'Home') {
    event.preventDefault()
    focusItem(items[0])
  } else if (event.key === 'End') {
    event.preventDefault()
    focusItem(items.at(-1))
  }
}

onBeforeUnmount(() => closeMenu())
onDeactivated(() => {
  if (open.value) closeMenu()
})
</script>

<style scoped>
@media (width > 820px) and (hover: hover) and (not (any-pointer: coarse)) {
  .row-action-item {
    font-size: 12.5px;
  }
}

@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .row-action-item {
    padding-block: 2px;
  }
}

@media (max-width: 820px) {
  .row-action-menu-mobile-sheet {
    display: flex;
    flex-direction: column;
    min-width: 0;
    padding: 6px;
  }
  .row-action-menu-mobile-sheet > * {
    flex-shrink: 0;
  }
  @media (prefers-reduced-motion: no-preference) {
    .row-action-menu-mobile-sheet {
      animation: row-action-sheet-up 240ms cubic-bezier(0.32, 0.72, 0, 1);
    }
  }
  .row-action-menu-mobile-sheet [role='menuitem'] {
    margin-block: 1px;
  }
}

@keyframes row-action-sheet-up {
  from {
    transform: translateY(100%);
  }
}
</style>
