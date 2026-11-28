<template>
  <div ref="root" class="flex flex-wrap items-center justify-end gap-2">
    <template v-if="confirming">
      <BaseButton size="sm" variant="danger" @click="confirmDelete">
        {{ t('common.confirm') }}
      </BaseButton>
      <BaseButton size="sm" variant="outline" @click="cancelDelete">
        {{ t('common.cancel') }}
      </BaseButton>
    </template>
    <RowActionMenu
      v-else
      :actions="actions"
      :label="label"
      :compact="prototype"
      :mobile-sheet="prototype"
      :prototype-desktop="prototype"
      @select="handleAction"
    />
  </div>
</template>

<script setup>
import { Download, Pencil, Trash2 } from '@lucide/vue'
import { computed, nextTick, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import BaseButton from '@/components/ui/BaseButton.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'

const props = defineProps({
  row: {
    type: Object,
    required: true
  },
  confirmInline: {
    type: Boolean,
    default: true
  },
  showDownload: {
    type: Boolean,
    default: false
  },
  prototype: Boolean,
  label: {
    type: String,
    default: ''
  }
})
const emit = defineEmits(['download', 'edit', 'delete'])

const { t } = useI18n()
const confirming = ref(false)
const root = ref(null)

const actions = computed(() => {
  const items = []
  if (props.showDownload) {
    items.push({
      key: 'download',
      label: t('lensAdmin.skills.download'),
      icon: Download
    })
  }
  items.push(
    {
      key: 'edit',
      label: t('common.edit'),
      icon: Pencil
    },
    {
      key: 'delete',
      label: t('common.delete'),
      icon: Trash2,
      variant: 'danger',
      divider: true
    }
  )
  return items
})

function confirmDelete() {
  confirming.value = false
  emit('delete', props.row)
}

async function cancelDelete() {
  confirming.value = false
  await nextTick()
  root.value?.querySelector('.row-action-trigger')?.focus()
}

async function requestDelete() {
  if (props.confirmInline) {
    confirming.value = true
    await nextTick()
    root.value?.querySelector('button[data-variant="outline"]')?.focus()
    return
  }
  emit('delete', props.row)
}

function handleAction(action) {
  if (action === 'download') {
    emit('download', props.row)
    return
  }
  if (action === 'edit') {
    emit('edit', props.row)
    return
  }
  requestDelete()
}
</script>
