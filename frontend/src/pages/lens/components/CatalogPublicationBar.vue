<template>
  <div v-if="selected.length" class="catalog-publication-bar">
    <button
      type="button"
      class="catalog-publication-clear"
      :aria-label="t('catalog.publication.clear')"
      @click="$emit('clear')"
    >
      <X :size="14" aria-hidden="true" />
    </button>
    <span>{{
      t('catalog.publication.selection', { count: selected.length })
    }}</span>
    <BaseButton size="sm" variant="outline" @click="confirming = true">{{
      t('catalog.publication.publish')
    }}</BaseButton>
    <BaseButton size="sm" variant="outline" @click="confirming = false">{{
      t('catalog.publication.unpublish')
    }}</BaseButton>
  </div>
  <BaseModal
    :show="confirming !== null"
    :title="
      t(
        confirming
          ? 'catalog.publication.publishTitle'
          : 'catalog.publication.unpublishTitle'
      )
    "
    @close="close"
  >
    <p class="text-sm text-ink-600">
      {{
        t(
          confirming
            ? 'catalog.publication.publishHint'
            : 'catalog.publication.unpublishHint',
          { count: selected.length }
        )
      }}
    </p>
    <p v-if="error" role="alert" class="mt-3 text-sm text-danger-600">
      {{ error }}
    </p>
    <template #footer>
      <BaseButton :loading="saving" :disabled="saving" @click="submit">{{
        t('common.confirm')
      }}</BaseButton>
      <BaseButton variant="outline" :disabled="saving" @click="close">{{
        t('common.cancel')
      }}</BaseButton>
    </template>
  </BaseModal>
</template>

<script setup>
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { X } from '@lucide/vue'
import { bulkCatalogPublication } from '@/api/lens'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import { useToast } from '@/composables/useToast'
import { extractErrorMessage } from '@/utils/api'

const props = defineProps({
  kind: { type: String, required: true },
  selected: { type: Array, required: true }
})
const emit = defineEmits(['clear', 'completed'])
const { t } = useI18n()
const { showSuccess } = useToast()
const confirming = ref(null)
const saving = ref(false)
const error = ref('')
function close() {
  if (saving.value) return
  confirming.value = null
  error.value = ''
}
async function submit() {
  if (saving.value || confirming.value === null || !props.selected.length)
    return
  saving.value = true
  error.value = ''
  try {
    const items = props.selected.map(({ uuid, updated_at }) => ({
      uuid,
      updated_at
    }))
    const result = await bulkCatalogPublication(
      props.kind,
      items,
      confirming.value
    )
    showSuccess(t('catalog.publication.result', result))
    confirming.value = null
    emit('completed')
  } catch (err) {
    error.value =
      err?.response?.status === 409 || err?.response?.status === 404
        ? t('catalog.publication.stale')
        : extractErrorMessage(err, t('lensAdmin.messages.saveFailed'))
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.catalog-publication-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 10px 16px;
  border-bottom: 1px solid var(--sl-border-default);
  background: var(--sl-bg-sunken);
  font-size: 12.5px;
}
.catalog-publication-clear {
  display: grid;
  width: 28px;
  height: 28px;
  place-items: center;
  border-radius: 5px;
}
.catalog-publication-clear:hover {
  background: var(--sl-bg-hover);
}
@media (max-width: 820px) {
  .catalog-publication-clear {
    width: 44px;
    height: 44px;
  }
}
</style>
