import { computed, ref } from 'vue'

export function useCatalogSelection(pageRows) {
  const selected = ref([])
  const isSelected = (row) =>
    selected.value.some((item) => item.uuid === row.uuid)
  const allPageSelected = computed(
    () => pageRows.value.length > 0 && pageRows.value.every(isSelected)
  )
  const somePageSelected = computed(() => pageRows.value.some(isSelected))
  const pageDisabled = computed(
    () =>
      selected.value.length +
        pageRows.value.filter((row) => !isSelected(row)).length >
      100
  )
  function toggleRow(row, checked) {
    if (checked && !isSelected(row) && selected.value.length < 100) {
      selected.value.push({
        uuid: row.uuid,
        updated_at: row.updated_at,
        name: row.name,
        enabled: row.enabled
      })
    } else if (!checked) {
      selected.value = selected.value.filter((item) => item.uuid !== row.uuid)
    }
  }
  function togglePage(checked) {
    if (checked && pageDisabled.value) {
      if (!somePageSelected.value) return
      checked = false
    }
    pageRows.value.forEach((row) => toggleRow(row, checked))
  }
  function clear() {
    selected.value = []
  }
  return {
    selected,
    isSelected,
    allPageSelected,
    somePageSelected,
    pageDisabled,
    toggleRow,
    togglePage,
    clear
  }
}
