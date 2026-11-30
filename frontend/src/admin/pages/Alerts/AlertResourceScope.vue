<template>
  <fieldset class="resource-scope">
    <legend>{{ t('alertManagement.unified.scopeSection') }}</legend>
    <label :for="inputId">{{ label }}</label>
    <div
      ref="control"
      class="resource-scope-control"
      @focusout="onFocusOut"
      @keydown.esc="onEscape"
    >
      <div class="resource-scope-input">
        <span
          v-for="item in selected"
          :key="item.value"
          class="resource-scope-tag"
        >
          <span>{{ item.label }}</span>
          <button
            type="button"
            :aria-label="
              t('alertManagement.unified.removeResource', { name: item.label })
            "
            @click="removeTag(item.value)"
          >
            <X :size="10" aria-hidden="true" />
          </button>
        </span>
        <input
          :id="inputId"
          ref="searchInput"
          v-model="search"
          :placeholder="t('alertManagement.unified.scopePlaceholder')"
          :aria-controls="open ? optionsId : undefined"
          autocomplete="off"
          @focus="openOptions"
          @click="openOptions"
          @input="openOptions"
        />
      </div>
      <div
        v-if="open"
        :id="optionsId"
        class="resource-scope-options sl-dropdown-panel"
        :class="{ 'resource-scope-options-above': opensAbove }"
        :style="{ maxHeight: optionsMaxHeight }"
        @mousedown.prevent
      >
        <label
          v-if="filtered.length"
          class="resource-scope-option sl-dropdown-item sl-dropdown-list-item"
        >
          <BaseCheckbox
            :model-value="allSelected"
            :indeterminate="someSelected"
            @update:model-value="selectFiltered"
          />
          {{
            search
              ? t('alertManagement.unified.selectFiltered')
              : t('common.selectAll')
          }}
        </label>
        <label
          v-for="item in filtered"
          :key="item.value"
          class="resource-scope-option sl-dropdown-item sl-dropdown-list-item"
        >
          <BaseCheckbox
            :model-value="modelValue.includes(item.value)"
            @update:model-value="select(item.value, $event)"
          />
          <span>{{ item.label }}</span>
        </label>
        <p v-if="!filtered.length" class="resource-scope-empty">
          {{ t('common.noData') }}
        </p>
      </div>
    </div>
    <p>{{ t('alertManagement.unified.scopeHint') }}</p>
  </fieldset>
</template>

<script setup>
import { X } from '@lucide/vue'
import { computed, getCurrentInstance, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import BaseCheckbox from '@/components/ui/BaseCheckbox.vue'
import { setAlertSelection } from './alertOptions'

const props = defineProps({
  modelValue: { type: Array, default: () => [] },
  options: { type: Array, default: () => [] },
  label: { type: String, required: true }
})
const emit = defineEmits(['update:modelValue'])
const { t } = useI18n()
const inputId = `alert-scope-${getCurrentInstance().uid}`
const optionsId = `${inputId}-options`
const search = ref('')
const searchInput = ref(null)
const control = ref(null)
const open = ref(false)
const opensAbove = ref(false)
const optionsMaxHeight = ref('200px')
const selected = computed(() =>
  props.modelValue.map(
    (value) =>
      props.options.find((item) => item.value === value) || {
        value,
        label: String(value)
      }
  )
)
const filtered = computed(() =>
  props.options.filter((item) =>
    item.label.toLowerCase().includes(search.value.trim().toLowerCase())
  )
)
const allSelected = computed(
  () =>
    filtered.value.length > 0 &&
    filtered.value.every((item) => props.modelValue.includes(item.value))
)
const someSelected = computed(
  () =>
    !allSelected.value &&
    filtered.value.some((item) => props.modelValue.includes(item.value))
)
function select(value, checked) {
  emit(
    'update:modelValue',
    setAlertSelection(props.modelValue, [value], checked)
  )
}
function removeTag(value) {
  const wasOpen = open.value
  searchInput.value?.focus({ preventScroll: true })
  open.value = wasOpen
  select(value, false)
}
function selectFiltered(checked) {
  emit(
    'update:modelValue',
    setAlertSelection(
      props.modelValue,
      filtered.value.map((item) => item.value),
      checked
    )
  )
}
function onFocusOut(event) {
  if (!event.currentTarget.contains(event.relatedTarget)) open.value = false
}

function onEscape(event) {
  if (!open.value) return
  event.preventDefault()
  event.stopPropagation()
  searchInput.value?.focus({ preventScroll: true })
  open.value = false
}

function openOptions() {
  if (open.value) return
  updateOptionsPosition()
  open.value = true
}

function updateOptionsPosition() {
  const rect = control.value.getBoundingClientRect()
  const body = control.value
    .closest('[data-drawer-body]')
    ?.getBoundingClientRect()
  const gap = 4
  const above = rect.top - Math.max(0, body?.top ?? 0) - gap
  const below =
    Math.min(window.innerHeight, body?.bottom ?? window.innerHeight) -
    rect.bottom -
    gap
  opensAbove.value = below < 200 && above > below
  optionsMaxHeight.value = `${Math.max(0, Math.min(200, opensAbove.value ? above : below))}px`
}

watch(open, (visible, _, onCleanup) => {
  if (!visible) return
  const body = control.value.closest('[data-drawer-body]')
  const observer = new ResizeObserver(updateOptionsPosition)
  observer.observe(control.value)
  body?.addEventListener('scroll', updateOptionsPosition)
  window.addEventListener('resize', updateOptionsPosition)
  onCleanup(() => {
    observer.disconnect()
    body?.removeEventListener('scroll', updateOptionsPosition)
    window.removeEventListener('resize', updateOptionsPosition)
  })
})
</script>

<style scoped>
.resource-scope legend {
  margin-bottom: 12px;
  font-size: 11px;
  font-weight: 600;
  color: var(--sl-text-muted);
}
.resource-scope > label {
  display: block;
  margin-bottom: 6px;
  font-size: 13px;
  font-weight: 500;
  color: var(--sl-text-primary);
}
.resource-scope-control {
  position: relative;
}
.resource-scope-input {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px;
  min-height: var(--sl-dropdown-height);
  padding: 5px 7px;
  border: 1px solid var(--sl-border-strong);
  border-radius: var(--sl-dropdown-panel-radius);
  background: var(--sl-bg-surface);
}
.resource-scope-input:focus-within {
  border-color: var(--sl-brand-strong);
}
.resource-scope-input input {
  flex: 1 1 80px;
  min-width: 80px;
  height: 22px;
  padding: 0;
  border: 0;
  outline: 0;
  background: transparent;
  color: var(--sl-text-primary);
  font: 400 12.5px / 1 var(--admin-font-family, inherit);
}
.resource-scope-tag {
  display: inline-flex;
  max-width: 100%;
  align-items: center;
  gap: 4px;
  min-height: 22px;
  padding: 0 4px 0 8px;
  border-radius: 4px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-secondary);
  font: 500 11.5px / 1 var(--admin-font-family, inherit);
}
.resource-scope-tag span,
.resource-scope-option span {
  overflow-wrap: anywhere;
}
.resource-scope-tag button {
  display: grid;
  width: 14px;
  height: 22px;
  flex: none;
  place-items: center;
  color: var(--sl-text-muted);
}
@media (max-width: 820px), (pointer: coarse) {
  .resource-scope-tag button {
    width: 32px;
    height: 32px;
  }
}
.resource-scope-options {
  position: absolute;
  z-index: 10;
  top: calc(100% + 4px);
  left: 0;
  right: 0;
  overflow-y: auto;
  overscroll-behavior-y: contain;
  padding: 4px;
}
.resource-scope-options-above {
  top: auto;
  bottom: calc(100% + 4px);
}
.resource-scope-option {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-inline: 8px;
  cursor: pointer;
  color: var(--sl-text-primary);
}
.resource-scope-option:hover {
  background: var(--sl-bg-hover);
}
.resource-scope-empty {
  padding: 8px;
  color: var(--sl-text-muted);
  font-size: 13px;
}
.resource-scope > p {
  margin-top: 6px;
  font-size: 12px;
  color: var(--sl-text-muted);
}
</style>
