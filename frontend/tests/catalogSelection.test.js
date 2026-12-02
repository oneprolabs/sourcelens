import assert from 'node:assert/strict'
import test from 'node:test'
import { computed, ref } from 'vue'
import { useCatalogSelection } from '../src/pages/lens/catalogSelection.js'

test('selection keeps the original version across pages and supports page deselection', () => {
  const rows = ref([
    { uuid: 'one', updated_at: 'first', name: 'One', enabled: false },
    { uuid: 'two', updated_at: 'second', name: 'Two', enabled: true }
  ])
  const selection = useCatalogSelection(computed(() => rows.value))
  selection.toggleRow(rows.value[0], true)
  rows.value = [{ uuid: 'three', updated_at: 'third', name: 'Three' }]
  selection.togglePage(true)
  assert.deepEqual(
    selection.selected.value.map((row) => row.uuid),
    ['one', 'three']
  )
  selection.togglePage(false)
  assert.deepEqual(
    selection.selected.value.map((row) => row.updated_at),
    ['first']
  )
  rows.value = [{ uuid: 'one', updated_at: 'newer', name: 'One' }]
  assert.equal(selection.selected.value[0].updated_at, 'first')
})

test('selection never exceeds the server limit', () => {
  const rows = ref(
    Array.from({ length: 101 }, (_, i) => ({
      uuid: String(i),
      updated_at: 'v'
    }))
  )
  const selection = useCatalogSelection(computed(() => rows.value))
  assert.equal(selection.pageDisabled.value, true)
  selection.togglePage(true)
  assert.equal(selection.selected.value.length, 0)
  for (const row of rows.value) selection.toggleRow(row, true)
  assert.equal(selection.selected.value.length, 100)
})

test('a partially selected page can be cleared when selecting it would exceed the limit', () => {
  const rows = ref(
    Array.from({ length: 99 }, (_, i) => ({ uuid: `other-${i}` }))
  )
  const selection = useCatalogSelection(computed(() => rows.value))
  selection.togglePage(true)
  rows.value = [{ uuid: 'current-1' }, { uuid: 'current-2' }]
  selection.toggleRow(rows.value[0], true)
  assert.equal(selection.pageDisabled.value, true)
  assert.equal(selection.somePageSelected.value, true)
  selection.togglePage(true)
  assert.equal(selection.selected.value.length, 99)
  assert.equal(selection.somePageSelected.value, false)
})
