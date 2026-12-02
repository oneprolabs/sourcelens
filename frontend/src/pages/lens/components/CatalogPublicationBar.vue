<template>
  <div v-if="selected.length" class="catalog-publication-bar">
    <div class="catalog-publication-selection">
      <button
        type="button"
        class="catalog-publication-clear"
        :aria-label="t('catalog.publication.clear')"
        @click="$emit('clear')"
      >
        <X :size="15" :stroke-width="1.8" aria-hidden="true" />
      </button>
      <span role="status">{{
        t('catalog.publication.selection', { count: selected.length })
      }}</span>
    </div>
    <span class="catalog-publication-divider" aria-hidden="true" />
    <button
      type="button"
      class="catalog-publication-action"
      @click="confirming = true"
    >
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M7 5v14l12-7z" />
      </svg>
      {{ t('catalog.publication.publish') }}
    </button>
    <button
      type="button"
      class="catalog-publication-action catalog-publication-unpublish"
      @click="confirming = false"
    >
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" />
      </svg>
      {{ t('catalog.publication.unpublish') }}
    </button>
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
    <p
      v-if="errorKey"
      ref="publicationError"
      role="alert"
      tabindex="-1"
      class="mt-3 text-sm text-danger-600"
    >
      {{ t(errorKey) }}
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
import { nextTick, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { X } from '@lucide/vue'
import { bulkCatalogPublication } from '@/api/lens'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import { useToast } from '@/composables/useToast'

const props = defineProps({
  kind: { type: String, required: true },
  selected: { type: Array, required: true }
})
const emit = defineEmits(['clear', 'completed'])
const { t } = useI18n()
const { showSuccess } = useToast()
const confirming = ref(null)
const saving = ref(false)
const errorKey = ref('')
const publicationError = ref(null)
function close() {
  if (saving.value) return
  confirming.value = null
  errorKey.value = ''
}
async function submit() {
  if (saving.value || confirming.value === null || !props.selected.length)
    return
  saving.value = true
  errorKey.value = ''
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
    errorKey.value =
      err?.response?.status === 409 || err?.response?.status === 404
        ? 'catalog.publication.stale'
        : 'lensAdmin.messages.saveFailed'
    await nextTick()
    if (document.activeElement === document.body) {
      publicationError.value?.focus()
    }
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.catalog-publication-bar {
  --catalog-publication-danger: #d4503f;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 10px 16px;
  border-bottom: 1px solid var(--sl-border-default);
  background: var(--sl-brand-soft);
}
:global(:root[data-theme='dark'] .catalog-publication-bar) {
  --catalog-publication-danger: #f2806f;
}
.catalog-publication-selection {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: var(--sl-brand-strong);
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
}
.catalog-publication-divider {
  width: 1px;
  height: 18px;
  flex: none;
  background: var(--sl-accent);
  opacity: 0.25;
}
.catalog-publication-clear {
  position: relative;
  display: grid;
  width: 28px;
  height: 28px;
  place-items: center;
  border: 1px solid transparent;
  border-radius: 5px;
  color: var(--sl-text-muted);
}
.catalog-publication-clear:hover {
  background: var(--sl-bg-hover);
  color: var(--sl-text-primary);
}
.catalog-publication-action {
  position: relative;
  display: inline-flex;
  height: 28px;
  align-items: center;
  gap: 6px;
  padding: 0 10px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 8px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-secondary);
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
}
.catalog-publication-action:hover {
  background: var(--sl-bg-hover);
}
.catalog-publication-action svg {
  width: 13px;
  height: 13px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.8px;
  stroke-linecap: round;
  stroke-linejoin: round;
  opacity: 0.75;
}
.catalog-publication-unpublish {
  border-color: var(--catalog-publication-danger);
  color: var(--catalog-publication-danger);
}
.catalog-publication-bar button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}
@media (max-width: 820px) {
  .catalog-publication-bar {
    padding: 8px 14px;
  }
}
@media (max-width: 820px), (hover: none), (any-pointer: coarse) {
  .catalog-publication-bar {
    row-gap: 16px;
  }
  .catalog-publication-bar button::after {
    position: absolute;
    inset: -9px 0;
    content: '';
  }
  .catalog-publication-bar .catalog-publication-clear::after {
    inset-inline: -9px;
  }
}
</style>
