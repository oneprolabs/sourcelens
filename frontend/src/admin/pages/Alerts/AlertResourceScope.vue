<template>
  <fieldset class="resource-scope">
    <legend>{{ t('alertManagement.unified.scopeSection') }}</legend>
    <label :for="inputId">{{ label }}</label>
    <div
      class="resource-scope-control"
      @focusout="onFocusOut"
      @keydown.esc.stop="open = false"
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
            @click="select(item.value, false)"
          >
            ×
          </button>
        </span>
        <input
          :id="inputId"
          v-model="search"
          :placeholder="t('alertManagement.unified.scopePlaceholder')"
          autocomplete="off"
          @focus="open = true"
          @click="open = true"
        />
      </div>
      <div v-if="open" class="resource-scope-options" @mousedown.prevent>
        <label v-if="filtered.length" class="resource-scope-option">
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
          class="resource-scope-option"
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
import { computed, getCurrentInstance, ref } from 'vue'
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
const search = ref('')
const open = ref(false)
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
  gap: 4px;
  min-height: 34px;
  padding: 5px 7px;
  border: 1px solid var(--sl-border-default);
  border-radius: 6px;
  background: var(--sl-bg-surface);
}
.resource-scope-input:focus-within {
  border-color: var(--sl-brand-strong);
}
.resource-scope-input input {
  flex: 1 1 120px;
  min-width: 0;
  padding: 0 2px;
  border: 0;
  outline: 0;
  background: transparent;
  color: var(--sl-text-primary);
  font-size: 13px;
}
.resource-scope-tag {
  display: inline-flex;
  max-width: 100%;
  align-items: center;
  gap: 4px;
  padding: 2px 6px;
  border-radius: 4px;
  background: var(--sl-bg-hover);
  color: var(--sl-text-primary);
  font-size: 12px;
}
.resource-scope-tag span,
.resource-scope-option span {
  overflow-wrap: anywhere;
}
.resource-scope-tag button {
  flex: none;
  font-size: 16px;
  line-height: 1;
}
.resource-scope-options {
  position: absolute;
  z-index: 10;
  top: calc(100% + 4px);
  left: 0;
  right: 0;
  max-height: 200px;
  overflow-y: auto;
  padding: 4px;
  border: 1px solid var(--sl-border-default);
  border-radius: 6px;
  background: var(--sl-bg-surface);
  box-shadow: 0 4px 12px rgb(0 0 0 / 12%);
}
.resource-scope-option {
  display: flex;
  min-height: 32px;
  align-items: center;
  gap: 8px;
  padding: 4px 8px;
  border-radius: 4px;
  cursor: pointer;
  color: var(--sl-text-primary);
  font-size: 13px;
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
