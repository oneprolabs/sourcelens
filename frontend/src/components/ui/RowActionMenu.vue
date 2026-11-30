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
          :class="{
            'row-action-menu-compact': compact,
            'row-action-menu-mobile-sheet': mobileSheet,
            'row-action-menu-prototype-sheet': mobileSheet && prototypeDesktop
          }"
          :style="menuStyle"
          @keydown="handleMenuKeydown"
        >
          <template v-for="action in actions" :key="action.key">
            <div
              v-if="action.divider"
              role="separator"
              class="my-1 border-t border-line"
            />
            <button
              v-if="!action.divider || action.label"
              type="button"
              role="menuitem"
              class="sl-dropdown-item sl-dropdown-list-item flex w-full items-center gap-2 px-3 text-left transition-colors focus:outline-none focus:ring-2 focus:ring-inset focus:ring-primary-500/20 disabled:cursor-not-allowed disabled:opacity-50"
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
                class="inline-flex h-4 w-4 shrink-0 items-center justify-center"
              >
                <span
                  v-if="action.loading"
                  class="h-3.5 w-3.5 animate-spin rounded-full border-2 border-current border-r-transparent"
                />
                <component
                  :is="action.icon"
                  v-else-if="action.icon"
                  :size="16"
                  :stroke-width="2"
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
import { nextTick, onBeforeUnmount, ref } from 'vue'
import { useI18n } from 'vue-i18n'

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
  compact: {
    type: Boolean,
    default: false
  },
  mobileSheet: {
    type: Boolean,
    default: true
  },
  prototypeDesktop: {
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

function closeMenu({ restoreFocus = false, type, target } = {}) {
  if (type === 'scroll' && target === menuRef.value) return
  open.value = false
  window.removeEventListener('scroll', closeMenu, true)
  window.removeEventListener('resize', closeMenu)
  if (restoreFocus) nextTick(() => triggerRef.value?.focus())
}

function focusAction(index = 0) {
  nextTick(() => {
    const items = [
      ...(menuRef.value?.querySelectorAll('[role="menuitem"]') || [])
    ].filter((item) => !item.disabled)
    items[index]?.focus({ preventScroll: true })
  })
}

function openMenu(focusFirst = false) {
  const rect = triggerRef.value?.getBoundingClientRect()
  if (!rect) return

  const menuWidth = Math.min(204, window.innerWidth - 16)
  const menuGap = props.prototypeDesktop ? 8 : 4
  const estimatedHeight = props.actions.reduce((height, action) => {
    const dividerHeight = action.divider ? 9 : 0
    const itemHeight = !action.divider || action.label ? rect.height : 0
    return height + dividerHeight + itemHeight
  }, 10)
  const below = window.innerHeight - rect.bottom - menuGap - 8
  const above = rect.top - menuGap - 8
  const opensUpward = estimatedHeight > below && above > below
  const rightPosition = rect.right + 4
  const leftPosition = rect.left - menuWidth - 4
  const preferredLeft =
    props.placement === 'right'
      ? rightPosition
      : rect.right - menuWidth - (props.prototypeDesktop ? 8 : 0)
  const fallbackLeft =
    props.placement === 'right' ? leftPosition : preferredLeft
  const boundedLeft =
    preferredLeft + menuWidth <= window.innerWidth - 8
      ? preferredLeft
      : fallbackLeft
  menuStyle.value =
    props.mobileSheet && window.innerWidth <= 820
      ? { left: '8px', right: '8px', bottom: '8px', width: 'auto' }
      : {
          width: `${menuWidth}px`,
          left: `${Math.max(
            8,
            Math.min(boundedLeft, window.innerWidth - menuWidth - 8)
          )}px`,
          top: opensUpward ? undefined : `${rect.bottom + menuGap}px`,
          bottom: opensUpward
            ? `${window.innerHeight - rect.top + menuGap}px`
            : undefined,
          maxHeight: `${Math.max(0, opensUpward ? above : below)}px`
        }
  open.value = true
  window.addEventListener('scroll', closeMenu, true)
  window.addEventListener('resize', closeMenu)
  if (focusFirst) focusAction()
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
  const items = [...menuRef.value.querySelectorAll('[role="menuitem"]')].filter(
    (item) => !item.disabled
  )
  const currentIndex = items.indexOf(document.activeElement)

  if (event.key === 'Escape') {
    event.preventDefault()
    closeMenu({ restoreFocus: true })
  } else if (event.key === 'ArrowDown') {
    event.preventDefault()
    items[(currentIndex + 1) % items.length]?.focus()
  } else if (event.key === 'ArrowUp') {
    event.preventDefault()
    items[(currentIndex - 1 + items.length) % items.length]?.focus()
  } else if (event.key === 'Home') {
    event.preventDefault()
    items[0]?.focus()
  } else if (event.key === 'End') {
    event.preventDefault()
    items.at(-1)?.focus()
  }
}

onBeforeUnmount(() => closeMenu())
</script>

<style scoped>
.row-action-menu-prototype-sheet [role='menuitem'] {
  gap: 9px;
}

.row-action-menu-prototype-sheet [role='menuitem'] > span:first-child {
  flex: none;
  width: 14px;
}

.row-action-menu-prototype-sheet [role='menuitem'] svg {
  width: 14px;
  height: 14px;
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
    gap: 9px;
    margin-block: 1px;
    padding-inline: 9px;
    font-weight: 500;
  }
  .row-action-menu-mobile-sheet [role='menuitem'] > span:first-child {
    width: 14px;
  }
  .row-action-menu-mobile-sheet [role='menuitem'] svg {
    width: 14px;
    height: 14px;
    opacity: 0.7;
  }
  .row-action-menu-mobile-sheet [role='separator'] {
    margin-inline: 6px;
  }
}

@keyframes row-action-sheet-up {
  from {
    transform: translateY(100%);
  }
}

@media (min-width: 821px) {
  .row-action-menu-compact [role='menuitem'] {
    padding-inline: 9px;
    font-weight: 500;
  }
}
</style>
