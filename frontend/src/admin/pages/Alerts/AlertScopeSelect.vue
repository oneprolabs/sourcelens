<template>
  <details ref="scope" class="alert-scope-picker" @keydown.esc="closePicker">
    <summary
      class="alert-scope-trigger sl-dropdown-trigger flex cursor-pointer items-center gap-2 rounded-lg border border-line bg-surface px-3 text-sm font-medium text-theme-secondary"
      :title="label"
    >
      <span class="min-w-0 flex-1 truncate">{{ label }}</span>
      <span class="truncate text-xs font-normal text-theme-muted">
        {{
          !modelValue.length && emptyMeansAll
            ? t('alertManagement.unified.allResources')
            : t('alertManagement.unified.selectedCount', {
                count: modelValue.length
              })
        }}
      </span>
      <ChevronDown
        :size="16"
        class="shrink-0 text-theme-muted"
        aria-hidden="true"
      />
    </summary>
    <div class="sl-dropdown-panel mt-1 p-1">
      <input
        v-model="search"
        type="search"
        :aria-label="label"
        :placeholder="label"
        class="block h-[var(--sl-dropdown-height)] w-full rounded-md border border-line bg-surface px-3 text-sm text-theme focus:border-primary-500 focus:outline-none focus:ring-2 focus:ring-primary-500/20"
      />
      <div
        class="mt-2 flex items-center justify-between gap-3 border-b border-line pb-2"
      >
        <label
          class="sl-dropdown-item sl-dropdown-list-item flex cursor-pointer items-center gap-2 px-2 text-theme-secondary hover:bg-surface-hover"
        >
          <BaseCheckbox
            :model-value="allSelected"
            :indeterminate="someSelected"
            :disabled="!filtered.length"
            @update:model-value="selectFiltered"
          />
          {{
            search
              ? t('alertManagement.unified.selectFiltered')
              : t('common.selectAll')
          }}
        </label>
        <BaseButton
          type="button"
          variant="ghost"
          size="sm"
          :disabled="!modelValue.length"
          @click="emit('update:modelValue', [])"
        >
          {{
            emptyMeansAll
              ? t('alertManagement.unified.allResources')
              : t('alertManagement.unified.clearSelection')
          }}
        </BaseButton>
      </div>
      <div class="mt-2 grid max-h-48 gap-1 overflow-y-auto sm:grid-cols-2">
        <label
          v-for="item in filtered"
          :key="item.value"
          class="sl-dropdown-item sl-dropdown-list-item flex cursor-pointer items-center gap-2 px-2 text-theme-secondary hover:bg-surface-hover"
        >
          <BaseCheckbox
            :model-value="modelValue.includes(item.value)"
            @update:model-value="select(item.value, $event)"
          />
          <span class="min-w-0 break-words">{{ item.label }}</span>
        </label>
        <p v-if="!filtered.length" class="py-2 text-sm text-theme-muted">
          {{ t('common.noData') }}
        </p>
      </div>
    </div>
  </details>
</template>
<script setup>
import { ChevronDown } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import BaseCheckbox from '@/components/ui/BaseCheckbox.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import { setAlertSelection } from './alertOptions'
const props = defineProps({
  modelValue: { type: Array, default: () => [] },
  options: { type: Array, default: () => [] },
  label: { type: String, required: true },
  emptyMeansAll: Boolean
})
const emit = defineEmits(['update:modelValue'])
const { t } = useI18n()
const scope = ref(null)
const search = ref('')
const filtered = computed(() =>
  props.options.filter((item) =>
    item.label.toLowerCase().includes(search.value.toLowerCase())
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
function closePicker(event) {
  if (!scope.value?.open) return
  event.preventDefault()
  event.stopPropagation()
  scope.value.open = false
  scope.value.querySelector('summary').focus()
}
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
</script>
<style scoped>
.alert-scope-trigger {
  list-style: none;
}
.alert-scope-trigger::-webkit-details-marker {
  display: none;
}
.alert-scope-picker[open] .alert-scope-trigger svg {
  transform: rotate(180deg);
}
</style>
