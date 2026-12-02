<template>
  <div class="tool-card-heading">
    <span class="tool-card-icon" aria-hidden="true">
      <component :is="icon" :size="15" />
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
      class="tool-card-action"
      variant="ghost"
      :aria-expanded="expanded"
      :aria-label="
        t('lensAdmin.wizard.toolCatalogAction', { category: title, action })
      "
      @click="$emit('toggle')"
    >
      <Plus v-if="!expanded" :size="12" aria-hidden="true" />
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
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-muted);
}

.tool-card-copy {
  min-width: 0;
  flex: 1;
  overflow-wrap: anywhere;
  font-size: 14px;
  line-height: 1.4;
}

.tool-card-copy h4 {
  display: inline;
  margin-inline-end: 4px;
  font-weight: 600;
}

.tool-card-badge {
  display: inline-flex;
  height: 20px;
  align-items: center;
  margin-inline-end: 4px;
  padding-inline: 9px;
  border-radius: 4px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-muted);
  font-size: 11px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}

.tool-card-copy small {
  color: var(--sl-text-muted);
  font-size: 12px;
  line-height: 1.5;
}

@media (min-width: 821px) {
  .tool-card-icon {
    width: 34px;
    height: 34px;
  }
  .tool-card-icon svg {
    width: 17px;
    height: 17px;
  }
  .tool-card-badge {
    height: 22px;
    font-size: 12px;
  }
  .tool-card-copy small {
    font-size: 13px;
  }
}
</style>
