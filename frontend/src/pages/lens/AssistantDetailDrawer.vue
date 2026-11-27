<template>
  <BaseDrawer
    :show="show"
    :title="assistant?.name || t('lensAdmin.assistantDetail.title')"
    :subtitle="assistant && state ? `${assistant.slug} · ${state.label}` : ''"
    width="6xl"
    panel-class="assistant-drawer assistant-detail-drawer"
    @close="close"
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
          @click="selectTab(tab.id)"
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
        :state="state"
        :lensnode-name="lensnodeName"
        :model-names="modelNames"
        :assistant-type="assistantType"
        :data-editable="runtimeEditable && !busy"
        :can-repair="runtimeEditable && !busy"
        :runtime-editable="runtimeEditable"
        :runtime-form-id="runtimeFormId"
        :node-state="nodeState"
        @copy-share="$emit('copy-share', $event)"
        @edit="$emit('edit', $event)"
        @associate-datasources="$emit('associate-datasources', $event)"
        @review-runtime="focusRuntimeTab"
        @replace-model="$emit('replace-model', $event)"
        @restore="$emit('restore', $event)"
        @runtime-updated="(...args) => $emit('runtime-updated', ...args)"
      />
    </div>
    <template #footer>
      <div class="assistant-detail-actions">
        <BaseButton
          v-if="runtimeActions"
          type="submit"
          :form="runtimeFormId"
          :disabled="!runtimeForm?.canSave || busy"
          :loading="runtimeForm?.saving"
          >{{ t('common.save') }}</BaseButton
        >
        <BaseButton
          v-else-if="runtimeEditable"
          :disabled="busy"
          @click="$emit('edit', assistant)"
          >{{ t('common.edit') }}</BaseButton
        >
        <BaseButton
          v-else-if="assistant?.status === 'archived' && !readonly"
          :disabled="busy"
          :loading="busy"
          @click="$emit('restore', assistant)"
          >{{ t('lensAdmin.pages.assistants.restore') }}</BaseButton
        >
        <BaseButton
          variant="outline"
          :disabled="runtimeForm?.saving"
          @click="close"
          >{{
            t(runtimeActions ? 'common.cancel' : 'common.close')
          }}</BaseButton
        >
        <BaseButton
          v-if="runtimeEditable"
          class="assistant-detail-enablement"
          variant="outline"
          :disabled="runtimeForm?.dirty || runtimeForm?.saving || busy"
          @click="
            $emit('enablement', assistant.is_enabled === false, assistant)
          "
        >
          <Play
            v-if="assistant.is_enabled === false"
            :size="14"
            :stroke-width="1.8"
            aria-hidden="true"
          />
          <svg
            v-else
            width="14"
            height="14"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            aria-hidden="true"
          >
            <path d="M8 5v14M16 5v14" />
          </svg>
          {{
            t(
              assistant.is_enabled === false
                ? 'catalog.enable'
                : 'catalog.disable'
            )
          }}
        </BaseButton>
      </div>
    </template>
  </BaseDrawer>
</template>

<script setup>
import { Play } from '@lucide/vue'
import { computed, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import { useUserStore } from '@/store/user'

import AssistantDetailView from './AssistantDetailView.vue'

const props = defineProps({
  show: { type: Boolean, default: false },
  assistant: { type: Object, default: null },
  lensnodeName: { type: String, default: '' },
  assistantType: { type: String, default: '' },
  busy: { type: Boolean, default: false },
  state: { type: Object, default: null },
  nodeState: { type: String, default: '' },
  modelNames: { type: Object, default: () => ({}) }
})

const emit = defineEmits([
  'close',
  'copy-share',
  'edit',
  'restore',
  'associate-datasources',
  'replace-model',
  'runtime-updated',
  'enablement'
])

const { t } = useI18n()
const tabId = useId()
const runtimeFormId = `${tabId}-runtime-form`
const tabList = ref(null)
const detailView = ref(null)
const userStore = useUserStore()
const readonly = computed(() => userStore.delegation?.mode === 'readonly')
const runtimeEditable = computed(
  () => !readonly.value && props.assistant?.status === 'active'
)
const runtimeActions = computed(
  () => runtimeEditable.value && detailView.value?.activeTab === 'runtime'
)
const runtimeForm = computed(() => detailView.value?.runtimeForm)

function close() {
  if (!runtimeForm.value?.saving) emit('close')
}

function selectTab(id) {
  if (!runtimeForm.value?.saving) detailView.value.activeTab = id
}

function focusTab(index) {
  if (runtimeForm.value?.saving) return
  const length = detailView.value.tabs.length
  const next = (index + length) % length
  detailView.value.activeTab = detailView.value.tabs[next].id
  const tab = tabList.value.children[next]
  tab.focus({ preventScroll: true })
  tab.scrollIntoView({ block: 'nearest', inline: 'nearest' })
}

function focusRuntimeTab() {
  const index = detailView.value?.tabs.findIndex(({ id }) => id === 'runtime')
  if (index >= 0) focusTab(index)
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
