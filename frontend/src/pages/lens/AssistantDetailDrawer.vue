<template>
  <BaseDrawer
    :show="show"
    :title="assistant?.name || t('lensAdmin.assistantDetail.title')"
    :subtitle="`${assistant?.slug || ''} · ${assistant?.status === 'archived' ? t('lensAdmin.pages.assistants.archived') : assistant?.is_enabled === false ? t('lensAdmin.enablement.disabled') : t('lensAdmin.enablement.enabled')}`"
    width="6xl"
    panel-class="assistant-drawer assistant-detail-drawer"
    @close="$emit('close')"
  >
    <template #tabs>
      <nav
        ref="tabList"
        class="assistant-detail-tabs"
        role="tablist"
        :aria-label="t('lensAdmin.assistantDetail.title')"
      >
        <button
          v-for="(tab, index) in detailView?.tabs || []"
          :id="`${tabId}-${tab.id}`"
          :key="tab.id"
          type="button"
          role="tab"
          :aria-selected="detailView.activeTab === tab.id"
          :aria-controls="tabId"
          :tabindex="detailView.activeTab === tab.id ? 0 : -1"
          @click="detailView.activeTab = tab.id"
          @keydown.left.prevent="focusTab(index - 1)"
          @keydown.right.prevent="focusTab(index + 1)"
          @keydown.home.prevent="focusTab(0)"
          @keydown.end.prevent="focusTab(-1)"
        >
          {{ tab.label
          }}<small v-if="tab.count !== undefined">{{ tab.count }}</small>
        </button>
      </nav>
    </template>
    <div
      v-if="assistant"
      :id="tabId"
      role="tabpanel"
      :aria-labelledby="`${tabId}-${detailView?.activeTab || 'overview'}`"
      tabindex="0"
    >
      <AssistantDetailView
        ref="detailView"
        embedded
        :assistant="assistant"
        :lensnode-name="lensnodeName"
        :model-names="modelNames"
        :assistant-type="assistantType"
        @copy-share="$emit('copy-share', $event)"
        @edit="$emit('edit', $event)"
        @restore="$emit('restore', $event)"
      />
    </div>
    <template #footer>
      <div class="assistant-detail-actions">
        <BaseButton
          v-if="assistant?.status === 'active'"
          :disabled="readonly || busy"
          @click="$emit('edit', assistant)"
          >{{ t('common.edit') }}</BaseButton
        >
        <BaseButton
          v-else
          :disabled="readonly || busy"
          :loading="busy"
          @click="$emit('restore', assistant)"
          >{{ t('lensAdmin.pages.assistants.restore') }}</BaseButton
        >
        <BaseButton variant="outline" @click="$emit('close')">{{
          t('common.close')
        }}</BaseButton>
        <BaseButton
          class="assistant-detail-copy"
          variant="ghost"
          :disabled="
            assistant?.status !== 'active' || assistant?.is_enabled === false
          "
          @click="$emit('copy-share', assistant)"
          >{{ t('lens.share.copyLink') }}</BaseButton
        >
      </div>
    </template>
  </BaseDrawer>
</template>

<script setup>
import { computed, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import { useUserStore } from '@/store/user'

import AssistantDetailView from './AssistantDetailView.vue'

defineProps({
  show: { type: Boolean, default: false },
  assistant: { type: Object, default: null },
  lensnodeName: { type: String, default: '' },
  assistantType: { type: String, default: '' },
  busy: { type: Boolean, default: false },
  modelNames: { type: Object, default: () => ({}) }
})

defineEmits(['close', 'copy-share', 'edit', 'restore'])

const { t } = useI18n()
const tabId = useId()
const tabList = ref(null)
const detailView = ref(null)
const userStore = useUserStore()
const readonly = computed(() => userStore.delegation?.mode === 'readonly')

function focusTab(index) {
  const length = detailView.value.tabs.length
  const next = (index + length) % length
  detailView.value.activeTab = detailView.value.tabs[next].id
  tabList.value.children[next].focus()
}

watch(
  () => detailView.value?.activeTab,
  () => {
    const body = tabList.value
      ?.closest('[data-drawer-panel]')
      ?.querySelector('[data-drawer-body]')
    if (body) body.scrollTop = 0
  }
)
</script>
