<template>
  <div class="tool-card-heading">
    <span class="tool-card-icon" aria-hidden="true">
      <component :is="icon" :size="16" />
    </span>
    <div class="tool-card-copy">
      <h4>{{ title }}</h4>
      <span class="tool-card-badge">{{
        t('lensAdmin.wizard.toolOptional')
      }}</span>
      <span class="tool-card-badge">{{
        t('lensAdmin.wizard.toolCount', { count })
      }}</span>
      <br />
      <small>{{ description }}</small>
    </div>
    <BaseButton
      size="sm"
      variant="outline"
      :aria-expanded="expanded"
      :aria-label="
        t('lensAdmin.wizard.toolCatalogAction', { category: title, action })
      "
      @click="$emit('toggle')"
    >
      <Plus v-if="!expanded" :size="14" aria-hidden="true" />
      {{ action }}
    </BaseButton>
  </div>
</template>

<script setup>
import { Plus } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import BaseButton from '@/components/ui/BaseButton.vue'

const props = defineProps({
  icon: { type: [Object, Function], required: true },
  title: { type: String, required: true },
  description: { type: String, required: true },
  count: { type: Number, required: true },
  expanded: Boolean
})
defineEmits(['toggle'])
const { t } = useI18n()
const action = computed(() =>
  t(props.expanded ? 'common.collapse' : 'common.add')
)
</script>

<style scoped>
.tool-card-heading {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}

.tool-card-icon {
  display: grid;
  width: 30px;
  height: 30px;
  flex: none;
  place-items: center;
  border-radius: 8px;
  background: var(--sl-bg-sunken);
  color: var(--sl-text-muted);
}

.tool-card-copy {
  min-width: 0;
  flex: 1;
  overflow-wrap: anywhere;
  font-size: 12.5px;
  line-height: 1.4;
}

.tool-card-copy h4 {
  display: inline;
  margin-inline-end: 6px;
  font-weight: 600;
}

.tool-card-badge {
  display: inline-flex;
  height: 20px;
  align-items: center;
  margin-inline-end: 4px;
  padding-inline: 7px;
  border-radius: 4px;
  background: var(--sl-bg-sunken);
  color: var(--sl-text-muted);
  font-size: 11px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}

.tool-card-copy small {
  color: var(--sl-text-muted);
  font-size: 13px;
  line-height: 1.5;
}

:global(:root:has(.layout-admin)) .tool-card-heading [data-ui-button] {
  min-height: 28px;
  height: auto;
  flex-shrink: 0;
  padding-inline: 9px;
}

@media (max-width: 820px), (pointer: coarse) {
  :global(:root:has(.layout-admin)) .tool-card-heading [data-ui-button] {
    min-width: 44px;
    min-height: 44px;
  }
}
</style>
