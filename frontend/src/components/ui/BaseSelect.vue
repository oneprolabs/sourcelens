<template>
  <div ref="rootRef" :class="rootClasses">
    <label
      v-if="label"
      :for="selectId"
      class="block text-sm font-medium text-theme"
    >
      {{ label }}
      <span v-if="required" class="text-danger-600">*</span>
    </label>

    <div class="relative">
      <button
        :id="selectId"
        ref="triggerRef"
        type="button"
        role="combobox"
        aria-haspopup="listbox"
        :aria-activedescendant="activeOptionId"
        :aria-controls="listboxId"
        :aria-describedby="describedBy"
        :aria-expanded="isOpen"
        :aria-invalid="isInvalid ? 'true' : attrs['aria-invalid']"
        :aria-label="attrs['aria-label']"
        :aria-labelledby="attrs['aria-labelledby']"
        :aria-required="required ? 'true' : undefined"
        :disabled="disabled"
        :title="attrs.title"
        :class="selectClasses"
        @blur="$emit('blur', $event)"
        @click="toggleMenu"
        @focus="$emit('focus', $event)"
        @keydown="handleTriggerKeydown"
      >
        <span class="min-w-0 flex-1 truncate">
          <slot name="selected" :option="selectedOption">
            {{ selectedOption?.label || '' }}
          </slot>
        </span>

        <svg
          aria-hidden="true"
          :class="[
            'pointer-events-none absolute right-3 top-1/2 h-4 w-4',
            '-translate-y-1/2 transition-transform duration-150',
            isOpen ? 'rotate-180' : '',
            disabled ? 'text-theme-subtle' : 'text-theme-muted'
          ]"
          fill="none"
          stroke="currentColor"
          viewBox="0 0 24 24"
        >
          <path
            d="m8 10 4 4 4-4"
            stroke-linecap="round"
            stroke-linejoin="round"
            stroke-width="2"
          />
        </svg>
      </button>

      <select
        v-model="selectedValue"
        v-bind="selectAttrs"
        ref="nativeSelectRef"
        aria-hidden="true"
        class="hidden"
        tabindex="-1"
        :disabled="disabled"
        :required="required"
        @change="handleChange"
        @invalid="handleInvalid"
      >
        <slot />
      </select>
    </div>

    <p v-if="error" :id="errorId" class="text-sm text-danger-700">
      {{ error }}
    </p>

    <p v-else-if="help" :id="helpId" class="text-sm text-theme-muted">
      {{ help }}
    </p>

    <Teleport to="body">
      <ul
        v-if="isOpen"
        :id="listboxId"
        ref="menuRef"
        role="listbox"
        tabindex="-1"
        :aria-labelledby="attrs['aria-labelledby'] || selectId"
        :class="{ 'base-select-filter-menu': filterMenu }"
        class="sl-dropdown-panel fixed z-[120] overflow-y-auto overscroll-y-contain p-1"
        @mousedown.prevent
      >
        <li
          v-for="(option, index) in optionItems"
          :id="optionId(index)"
          :key="option.key"
          role="option"
          :aria-disabled="option.disabled ? 'true' : undefined"
          :aria-selected="isSelected(option)"
          :class="optionClasses(option, index)"
          @click="selectOption(option, index)"
          @mouseenter="activateOption(option, index)"
        >
          <span class="min-w-0 flex-1 [overflow-wrap:anywhere]">
            <slot name="option" :option="option">{{ option.label }}</slot>
          </span>

          <svg
            v-if="filterMenu || isSelected(option)"
            aria-hidden="true"
            class="shrink-0 text-primary-600"
            :class="[
              filterMenu ? 'order-first h-3.5 w-3.5' : 'h-4 w-4',
              { invisible: !isSelected(option) }
            ]"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              d="m5 12 4 4L19 6"
              stroke-linecap="round"
              stroke-linejoin="round"
              stroke-width="2"
            />
          </svg>
        </li>
      </ul>
    </Teleport>
  </div>
</template>

<script setup>
import {
  computed,
  nextTick,
  onBeforeUnmount,
  ref,
  useAttrs,
  useSlots,
  watch
} from 'vue'

import {
  applyModelModifiers,
  extractSelectOptions,
  findNextEnabledOption,
  findTypeaheadOption
} from './baseSelect'

defineOptions({ inheritAttrs: false })

const props = defineProps({
  modelValue: {
    default: ''
  },
  modelModifiers: {
    type: Object,
    default: () => ({})
  },
  label: {
    type: String,
    default: ''
  },
  help: {
    type: String,
    default: ''
  },
  error: {
    type: String,
    default: ''
  },
  invalid: {
    type: Boolean,
    default: false
  },
  required: {
    type: Boolean,
    default: false
  },
  disabled: {
    type: Boolean,
    default: false
  },
  size: {
    type: String,
    default: 'md',
    validator: (value) => ['sm', 'md', 'lg'].includes(value)
  },
  variant: {
    type: String,
    default: 'default',
    validator: (value) => ['default', 'unstyled'].includes(value)
  },
  fullWidth: {
    type: Boolean,
    default: true
  },
  menuMinWidth: {
    type: Number
  },
  filterMenu: {
    type: Boolean,
    default: false
  }
})

const emit = defineEmits(['update:modelValue', 'change', 'focus', 'blur'])
const attrs = useAttrs()
const slots = useSlots()
const rootRef = ref(null)
const triggerRef = ref(null)
const nativeSelectRef = ref(null)
const menuRef = ref(null)
const isOpen = ref(false)
const activeIndex = ref(-1)
const generatedId = ref(`select-${Math.random().toString(36).substring(2, 11)}`)
let typeaheadQuery = ''
let typeaheadTimer
let triggerObserver
let triggerIsVisible = true
let viewportFrame

const selectId = computed(() => attrs.id || generatedId.value)
const nativeSelectId = computed(() => `${selectId.value}-native`)
const listboxId = computed(() => `${selectId.value}-listbox`)
const errorId = computed(() => `${selectId.value}-error`)
const helpId = computed(() => `${selectId.value}-help`)
const isInvalid = computed(() => props.invalid || Boolean(props.error))
const optionItems = computed(() =>
  extractSelectOptions(slots.default?.() || [])
)
const selectedIndex = computed(() =>
  optionItems.value.findIndex((option) => isSelected(option))
)
const selectedOption = computed(() =>
  selectedIndex.value >= 0 ? optionItems.value[selectedIndex.value] : null
)
const activeOptionId = computed(() =>
  isOpen.value && activeIndex.value >= 0
    ? optionId(activeIndex.value)
    : undefined
)
const describedBy = computed(() => {
  let feedbackId = ''
  if (props.error) feedbackId = errorId.value
  else if (props.help) feedbackId = helpId.value

  return (
    [attrs['aria-describedby'], feedbackId].filter(Boolean).join(' ') ||
    undefined
  )
})

const selectAttrs = computed(() => {
  const forwardedAttrs = { ...attrs }
  delete forwardedAttrs.class
  delete forwardedAttrs.id
  delete forwardedAttrs.title
  delete forwardedAttrs['aria-describedby']
  delete forwardedAttrs['aria-invalid']
  delete forwardedAttrs['aria-label']
  delete forwardedAttrs['aria-labelledby']

  return {
    ...forwardedAttrs,
    id: nativeSelectId.value
  }
})

const rootClasses = computed(() => [
  'space-y-1',
  props.fullWidth ? 'w-full' : 'inline-block',
  attrs.class
])

const selectedValue = computed({
  get: () => props.modelValue,
  set: (value) => {
    emit('update:modelValue', applyModelModifiers(value, props.modelModifiers))
  }
})

const selectClasses = computed(() => {
  const sizeClasses = {
    sm: 'px-2 pr-8 text-xs',
    md: 'px-3 pr-10 text-sm',
    lg: 'px-4 pr-12 text-base'
  }
  const variantClasses = {
    default: [
      'rounded-lg border bg-surface text-theme shadow-sm',
      'transition-colors hover:border-line-strong',
      'focus:border-primary-500 focus:outline-none focus:ring-2',
      'focus:ring-primary-500/20 disabled:bg-surface-sunken',
      'disabled:text-theme-subtle disabled:opacity-50'
    ].join(' '),
    unstyled: [
      'border-0 bg-transparent text-theme shadow-none',
      'focus:outline-none focus:ring-0',
      'disabled:text-theme-subtle disabled:opacity-50'
    ].join(' ')
  }
  const invalidClasses = isInvalid.value
    ? 'border-danger-600 focus:border-danger-600 focus:ring-danger-600/20'
    : 'border-line'
  const spacingClasses =
    props.variant === 'unstyled' ? 'pl-0 pr-8 text-sm' : sizeClasses[props.size]

  return [
    'sl-dropdown-trigger relative flex w-full appearance-none items-center text-left',
    'disabled:cursor-not-allowed',
    spacingClasses,
    variantClasses[props.variant],
    props.variant === 'default' ? invalidClasses : ''
  ]
    .filter(Boolean)
    .join(' ')
})

const optionSizeClasses = computed(() => {
  const sizeClasses = {
    sm: 'px-2',
    md: 'px-3',
    lg: 'px-4'
  }
  return sizeClasses[props.size]
})

function isSelected(option) {
  return Object.is(option.value, props.modelValue)
}

function optionId(index) {
  return `${listboxId.value}-option-${index}`
}

function optionClasses(option, index) {
  return [
    'sl-dropdown-item sl-dropdown-list-item relative flex select-none items-center gap-2 outline-none',
    optionSizeClasses.value,
    option.disabled
      ? 'cursor-not-allowed text-theme-subtle opacity-60'
      : 'cursor-pointer text-theme',
    !option.disabled && activeIndex.value === index
      ? 'bg-surface-selected text-theme'
      : '',
    !option.disabled && activeIndex.value !== index
      ? 'hover:bg-surface-sunken'
      : '',
    isSelected(option) ? 'font-medium' : ''
  ]
}

function activateOption(option, index) {
  if (!option.disabled) activeIndex.value = index
}

function toggleMenu() {
  if (isOpen.value) closeMenu()
  else openMenu(1)
}

function openMenu(direction) {
  if (props.disabled || !optionItems.value.length) return

  isOpen.value = true
  if (selectedIndex.value >= 0) {
    activeIndex.value = selectedIndex.value
  } else {
    const startIndex = direction < 0 ? 0 : -1
    activeIndex.value = findNextEnabledOption(
      optionItems.value,
      startIndex,
      direction
    )
  }

  nextTick(() => {
    updateMenuPosition()
    scrollActiveOptionIntoView()
  })
}

function closeMenu() {
  isOpen.value = false
  activeIndex.value = -1
  clearTypeahead()
}

function moveActiveOption(direction) {
  const nextIndex = findNextEnabledOption(
    optionItems.value,
    activeIndex.value,
    direction
  )
  if (nextIndex < 0) return

  activeIndex.value = nextIndex
  nextTick(scrollActiveOptionIntoView)
}

function selectOption(option, index) {
  if (option.disabled) return

  activeIndex.value = index
  const changed = !isSelected(option)
  if (changed) selectedValue.value = option.value
  closeMenu()

  if (changed) {
    nextTick(() => {
      const event = new Event('change', { bubbles: true })
      Object.defineProperty(event, 'target', {
        configurable: true,
        value: nativeSelectRef.value
      })
      handleChange(event)
    })
  }
}

function handleTriggerKeydown(event) {
  if (props.disabled) return

  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    const direction = event.key === 'ArrowDown' ? 1 : -1
    if (!isOpen.value) openMenu(direction)
    else moveActiveOption(direction)
    return
  }

  if (event.key === 'Home' || event.key === 'End') {
    event.preventDefault()
    if (!isOpen.value) openMenu(event.key === 'Home' ? 1 : -1)
    const startIndex = event.key === 'Home' ? -1 : 0
    const direction = event.key === 'Home' ? 1 : -1
    activeIndex.value = findNextEnabledOption(
      optionItems.value,
      startIndex,
      direction
    )
    nextTick(scrollActiveOptionIntoView)
    return
  }

  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    if (!isOpen.value) openMenu(1)
    else if (activeIndex.value >= 0) {
      selectOption(optionItems.value[activeIndex.value], activeIndex.value)
    }
    return
  }

  if (event.key === 'Escape' && isOpen.value) {
    event.preventDefault()
    event.stopPropagation()
    closeMenu()
    return
  }

  if (event.key === 'Tab') {
    closeMenu()
    return
  }

  if (
    event.key.length === 1 &&
    !event.altKey &&
    !event.ctrlKey &&
    !event.metaKey
  ) {
    handleTypeahead(event.key)
  }
}

function handleTypeahead(character) {
  typeaheadQuery += character.toLocaleLowerCase()
  window.clearTimeout(typeaheadTimer)
  typeaheadTimer = window.setTimeout(clearTypeahead, 500)

  const startIndex = isOpen.value ? activeIndex.value : selectedIndex.value
  const matchingIndex = findTypeaheadOption(
    optionItems.value,
    typeaheadQuery,
    startIndex
  )
  if (matchingIndex < 0) return

  if (isOpen.value) {
    activeIndex.value = matchingIndex
    nextTick(scrollActiveOptionIntoView)
  } else {
    selectOption(optionItems.value[matchingIndex], matchingIndex)
  }
}

function clearTypeahead() {
  typeaheadQuery = ''
  window.clearTimeout(typeaheadTimer)
  typeaheadTimer = undefined
}

function scrollActiveOptionIntoView() {
  const menu = menuRef.value
  if (!menu || activeIndex.value < 0) return
  const option = document.getElementById(optionId(activeIndex.value))
  if (!option) return

  const top = option.offsetTop
  const bottom = top + option.offsetHeight
  if (top < menu.scrollTop) menu.scrollTop = top
  else if (bottom > menu.scrollTop + menu.clientHeight) {
    menu.scrollTop = Math.min(top, bottom - menu.clientHeight)
  }
}

function usesFilterSheet() {
  return props.filterMenu && window.matchMedia('(max-width: 820px)').matches
}

function getVisibleViewport() {
  const viewport = window.visualViewport
  const { clientWidth, clientHeight } = document.documentElement
  const constrained =
    viewport &&
    (viewport.scale !== 1 ||
      viewport.offsetLeft !== 0 ||
      viewport.offsetTop !== 0 ||
      viewport.width < clientWidth - 1 ||
      viewport.height < clientHeight - 1)

  return constrained ? viewport : null
}

function updateMenuPosition() {
  const trigger = triggerRef.value
  const menu = menuRef.value
  if (!isOpen.value || !trigger || !menu) return
  const viewport = getVisibleViewport()
  const viewportLeft = viewport?.offsetLeft ?? 0
  const viewportTop = viewport?.offsetTop ?? 0
  const viewportWidth = viewport?.width ?? window.innerWidth
  const viewportHeight = viewport?.height ?? window.innerHeight
  const viewportBottom = viewportTop + viewportHeight
  if (usesFilterSheet()) {
    if (viewport) {
      const oneRowHeight = trigger.offsetHeight + 14
      Object.assign(menu.style, {
        top: '',
        left: `${viewportLeft}px`,
        right: 'auto',
        bottom: `${window.innerHeight - viewportBottom}px`,
        width: `${viewportWidth}px`,
        minWidth: '',
        maxWidth: '',
        maxHeight: `${Math.min(viewportHeight, Math.max(oneRowHeight, viewportHeight * 0.52 + 2))}px`
      })
    } else {
      menu.removeAttribute('style')
    }
    return
  }
  if (!triggerIsVisible) {
    closeMenu()
    return
  }

  const rect = trigger.getBoundingClientRect()
  const viewportMargin = 8
  const menuGap = 4
  const maximumHeight = props.filterMenu ? 262 : 256
  const topEdge = viewportTop + viewportMargin
  const bottomEdge = viewportBottom - viewportMargin
  const belowTop = Math.max(rect.bottom + menuGap, topEdge)
  const aboveBottom = Math.min(rect.top - menuGap, bottomEdge)
  const availableBelow = bottomEdge - belowTop
  const availableAbove = aboveBottom - topEdge
  const opensAbove = availableBelow < 160 && availableAbove > availableBelow
  const availableHeight = opensAbove ? availableAbove : availableBelow
  const oneRowHeight = rect.height + 12
  // In a short viewport, overlap the trigger so a full option still fits.
  const overlapTrigger = availableHeight < oneRowHeight
  const positionFromTop = overlapTrigger ? opensAbove : !opensAbove
  const top = overlapTrigger ? topEdge : belowTop
  const bottom =
    window.innerHeight - (overlapTrigger ? bottomEdge : aboveBottom)
  const maxHeight = Math.max(
    0,
    Math.min(
      maximumHeight,
      viewportHeight - viewportMargin * 2,
      overlapTrigger
        ? Math.max(oneRowHeight, viewportHeight / 2)
        : availableHeight
    )
  )
  const availableWidth = Math.max(0, viewportWidth - viewportMargin * 2)
  const preferredWidth = props.menuMinWidth ?? (props.filterMenu ? 240 : 96)
  const minimumWidth = Math.min(
    Math.max(preferredWidth, rect.width),
    availableWidth
  )
  // Fit ordinary labels and indicators before clamping the floating menu.
  const maximumWidth = Math.min(Math.max(360, minimumWidth), availableWidth)
  Object.assign(menu.style, {
    top: positionFromTop ? `${top}px` : '',
    right: '',
    bottom: positionFromTop ? '' : `${bottom}px`,
    maxHeight: `${maxHeight}px`,
    minWidth: `${minimumWidth}px`,
    maxWidth: `${maximumWidth}px`,
    width: 'max-content'
  })
  const width = menu.getBoundingClientRect().width
  const left = Math.max(
    viewportLeft + viewportMargin,
    Math.min(rect.left, viewportLeft + viewportWidth - width - viewportMargin)
  )

  menu.style.left = `${left}px`
}

function handleOutsidePointer(event) {
  if (
    rootRef.value?.contains(event.target) ||
    menuRef.value?.contains(event.target)
  ) {
    return
  }
  closeMenu()
}

function handleInvalid(event) {
  event.preventDefault()
  triggerRef.value?.focus()
}

function handleChange(event) {
  emit('change', event)
}

function handleOpenResize() {
  if (viewportFrame !== undefined) return
  viewportFrame = requestAnimationFrame(() => {
    viewportFrame = undefined
    updateMenuPosition()
    if (isOpen.value) scrollActiveOptionIntoView()
  })
}

function addOpenListeners() {
  triggerIsVisible = true
  if (triggerRef.value) {
    triggerObserver = new IntersectionObserver(([entry]) => {
      triggerIsVisible = entry.isIntersecting
      if (!triggerIsVisible && !usesFilterSheet()) closeMenu()
    })
    triggerObserver.observe(triggerRef.value)
  }
  document.addEventListener('pointerdown', handleOutsidePointer)
  window.addEventListener('resize', handleOpenResize)
  window.addEventListener('scroll', updateMenuPosition, true)
  window.visualViewport?.addEventListener('resize', handleOpenResize)
  window.visualViewport?.addEventListener('scroll', handleOpenResize)
}

function removeOpenListeners() {
  triggerObserver?.disconnect()
  triggerObserver = undefined
  document.removeEventListener('pointerdown', handleOutsidePointer)
  window.removeEventListener('resize', handleOpenResize)
  window.removeEventListener('scroll', updateMenuPosition, true)
  window.visualViewport?.removeEventListener('resize', handleOpenResize)
  window.visualViewport?.removeEventListener('scroll', handleOpenResize)
  if (viewportFrame !== undefined) cancelAnimationFrame(viewportFrame)
  viewportFrame = undefined
}

watch(isOpen, (open) => {
  if (open) addOpenListeners()
  else removeOpenListeners()
})

watch(menuRef, (menu, _, onCleanup) => {
  if (!menu) return
  const observer = new ResizeObserver(updateMenuPosition)
  observer.observe(menu)
  onCleanup(() => observer.disconnect())
})

watch(
  () => props.disabled,
  (disabled) => {
    if (disabled) closeMenu()
  }
)

onBeforeUnmount(() => {
  removeOpenListeners()
  clearTypeahead()
})
</script>

<style scoped>
.base-select-filter-menu {
  padding: 5px;
}
.base-select-filter-menu [role='option'] {
  gap: 9px;
  padding: 0 8px;
  border-radius: 5px;
  color: var(--sl-text-secondary);
}
.base-select-filter-menu [aria-selected='true'] {
  color: var(--sl-text-primary);
  font-weight: 600;
}
.base-select-filter-menu [role='option'] + [role='option'] {
  margin-top: 1px;
}
@media (min-width: 821px) and (pointer: fine) {
  .base-select-filter-menu [role='option'] {
    font-size: 12.5px;
  }
}
@media (max-width: 820px) {
  .base-select-filter-menu {
    z-index: 130;
    inset: auto 0 0;
    max-height: calc(52dvh + 2px);
    padding: 6px 5px calc(6px + env(safe-area-inset-bottom, 0px));
    border-radius: 16px;
    overscroll-behavior: contain;
  }
  .base-select-filter-menu [role='option'] + [role='option'] {
    margin-top: 3px;
  }
}
@media (max-width: 820px) and (prefers-reduced-motion: no-preference) {
  .base-select-filter-menu {
    animation: base-select-sheet-in 240ms cubic-bezier(0.32, 0.72, 0, 1);
  }
}
@keyframes base-select-sheet-in {
  from {
    transform: translateY(100%);
  }
}
</style>
