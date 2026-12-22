<template>
  <section class="admin-list-panel p-4" :aria-busy="loading">
    <div class="flex flex-wrap items-start justify-between gap-3">
      <div>
        <h2 class="font-semibold">{{ label('title') }}</h2>
        <p class="text-sm text-theme-subtle">{{ label('description') }}</p>
      </div>
      <BaseButton v-if="!readonly" size="sm" :disabled="loading" @click="open()">
        {{ label('add') }}
      </BaseButton>
    </div>
    <div v-if="loadError" role="alert" class="mt-3 flex flex-wrap items-center gap-2 text-sm">
      {{ label('loadFailed') }}
      <BaseButton size="sm" variant="outline" :disabled="loading" @click="load">
        {{ t('common.tryAgain') }}
      </BaseButton>
    </div>
    <p v-else-if="loading || !rows.length" class="mt-3 text-sm text-theme-subtle" role="status">
      {{ loading ? t('common.loading') : label('empty') }}
    </p>
    <ul v-else class="mt-3 border-t border-line-soft">
      <li
        v-for="row in rows"
        :key="row.uuid"
        class="flex flex-wrap items-center justify-between gap-2 border-b border-line-soft py-3 last:border-0 last:pb-0"
      >
        <div class="min-w-0 break-words">
          <p class="font-medium">{{ row.name }}</p>
          <p class="text-sm text-theme-subtle">
            {{ runtimeNames[row.runtime_id] }} ·
            {{ row.lensnode_name || label('automatic') }} ·
            {{ t(row.enabled ? 'common.status.active' : 'common.status.disabled') }}
            <template v-if="row.allow_subscription"> · {{ label('subscriptionAllowed') }}</template>
          </p>
        </div>
        <BaseButton v-if="!readonly" size="sm" variant="outline" @click="open(row)">
          {{ t('common.edit') }}
        </BaseButton>
      </li>
    </ul>

    <BaseModal
      :show="Boolean(draft)"
      :title="label(draft?.uuid ? 'editTitle' : 'add')"
      @close="close"
    >
      <form v-if="draft" id="runtime-connection-form" class="grid gap-4" @submit.prevent="save">
        <BaseInput v-model="draft.name" :label="t('lensAdmin.fields.name')" required maxlength="120" />
        <BaseSelect v-model="draft.runtime_id" :label="label('runtime')" :disabled="Boolean(draft.uuid)">
          <option v-for="(name, id) in runtimeNames" :key="id" :value="id">{{ name }}</option>
        </BaseSelect>
        <BaseSelect
          v-model="draft.lensnode_uuid"
          :label="label('target')"
          :disabled="loadingTargets || Boolean(targetError)"
        >
          <option value="">{{ label('automatic') }}</option>
          <option v-if="missingTarget" :value="draft.lensnode_uuid" disabled>
            {{ draft.lensnode_name }} · {{ t('lensAdmin.assistantRuntime.unavailable') }}
          </option>
          <option v-for="node in targets" :key="node.uuid" :value="node.uuid">{{ node.name }}</option>
        </BaseSelect>
        <div v-if="targetError" role="alert" class="flex flex-wrap items-center gap-2 text-sm">
          {{ label('targetsFailed') }}
          <BaseButton size="sm" variant="outline" @click="loadTargets">{{ t('common.tryAgain') }}</BaseButton>
        </div>
        <label v-if="draft.runtime_id === 'codex'" class="flex items-center gap-2 text-sm">
          <input v-model="draft.allow_subscription" type="checkbox" />
          {{ label('allowSubscription') }}
        </label>
        <label class="flex items-center gap-2 text-sm">
          <input v-model="draft.enabled" type="checkbox" />
          {{ label('enabled') }}
        </label>
        <p v-if="saveError" role="alert" class="text-sm text-danger">{{ saveError }}</p>
      </form>
      <template #footer>
        <BaseButton variant="outline" :disabled="saving" @click="close">{{ t('common.cancel') }}</BaseButton>
        <BaseButton
          type="submit"
          form="runtime-connection-form"
          :loading="saving"
          :disabled="readonly || !draft?.name.trim() || loadingTargets"
        >
          {{ t('common.save') }}
        </BaseButton>
      </template>
    </BaseModal>
  </section>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { listRuntimeConnections, listRuntimeConnectionTargets, saveRuntimeConnection } from '@/api/lens'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import { readApiErrorDetail } from '@/utils/api'

const props = defineProps({ readonly: Boolean })
const { t } = useI18n()
const label = (key) => t(`lensAdmin.runtimeConnections.${key}`)
const runtimeNames = { 'deep-agents': 'Deep Agents', codex: 'Codex ACP' }
const rows = ref([])
const targets = ref([])
const draft = ref(null)
const loading = ref(true)
const loadingTargets = ref(false)
const saving = ref(false)
const loadError = ref(false)
const targetError = ref(false)
const saveError = ref('')
const missingTarget = computed(
  () => draft.value?.lensnode_uuid && !targets.value.some(({ uuid }) => uuid === draft.value.lensnode_uuid)
)

async function load() {
  loading.value = true
  loadError.value = false
  try {
    rows.value = await listRuntimeConnections()
  } catch {
    loadError.value = true
  } finally {
    loading.value = false
  }
}

async function loadTargets() {
  if (loadingTargets.value) return
  loadingTargets.value = true
  targetError.value = false
  try {
    targets.value = await listRuntimeConnectionTargets()
  } catch {
    targetError.value = true
  } finally {
    loadingTargets.value = false
  }
}

function open(row) {
  if (props.readonly) return
  draft.value = row ? { ...row, lensnode_uuid: row.lensnode_uuid || '' } : {
    name: '', runtime_id: 'deep-agents', lensnode_uuid: '', enabled: true, allow_subscription: false
  }
  saveError.value = ''
  loadTargets()
}

function close() {
  if (!saving.value) draft.value = null
}

async function save() {
  if (!draft.value?.name.trim() || saving.value || props.readonly) return
  const { uuid, name, runtime_id, enabled, allow_subscription, lensnode_uuid } = draft.value
  const original = rows.value.find((row) => row.uuid === uuid)
  saving.value = true
  saveError.value = ''
  try {
    await saveRuntimeConnection(uuid, {
      name: name.trim(), runtime_id, enabled,
      allow_subscription: runtime_id === 'codex' && allow_subscription,
      ...((original?.lensnode_uuid || '') !== lensnode_uuid && { lensnode_uuid: lensnode_uuid || null })
    })
    draft.value = null
    await load()
  } catch (error) {
    saveError.value = readApiErrorDetail(error) || label('saveFailed')
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>
