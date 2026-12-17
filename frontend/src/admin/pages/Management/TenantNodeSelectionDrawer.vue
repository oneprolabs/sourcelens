<template>
  <BaseDrawer
    :show="true"
    :title="t('tenantSetup.nodeSelection.title')"
    :subtitle="t('tenantSetup.nodeSelection.subtitle')"
    panel-class="tenant-node-selection-drawer setup-form-drawer"
    @close="close"
  >
    <p class="setup-drawer-info">
      <Info :size="16" aria-hidden="true" />
      <span>{{ t('tenantSetup.nodeSelection.intro') }}</span>
    </p>
    <div class="setup-node-method">
      <h3 id="setup-node-method-label" class="setup-node-label">
        {{ t('tenantSetup.nodeSelection.method') }}
      </h3>
      <div
        class="setup-drawer-choices"
        role="radiogroup"
        aria-labelledby="setup-node-method-label"
      >
        <label v-for="option in ['shared', 'private']" :key="option">
          <input
            v-model="tab"
            type="radio"
            name="setup-node-method"
            :value="option"
            :disabled="saving || !!created"
            class="sr-only"
          />
          <span>{{
            t(
              `tenantSetup.nodeSelection.${option === 'private' ? 'register' : 'shared'}`
            )
          }}</span>
        </label>
      </div>
    </div>
    <template v-if="tab === 'shared'">
      <p id="setup-node-shared-hint" class="setup-node-hint">
        {{ t('tenantSetup.nodeSelection.hint') }}
      </p>
      <p v-if="loading" class="text-sm text-theme-muted">
        {{ t('common.loading') }}
      </p>
      <p v-else-if="error" role="alert" class="text-sm text-red-600">
        {{ t(error) }}
        <button
          v-if="error === 'tenantSetup.nodeSelection.loadError'"
          class="ml-2 underline"
          type="button"
          @click="load"
        >
          {{ t('common.tryAgain') }}
        </button>
      </p>
      <p
        v-if="!loading && !error && !nodes.length"
        class="text-sm text-theme-muted"
      >
        {{ t('tenantSetup.nodeSelection.empty') }}
      </p>
      <fieldset
        v-if="nodes.length"
        :disabled="saving"
        class="setup-node-list"
        :aria-label="t('tenantSetup.nodeSelection.shared')"
        aria-describedby="setup-node-shared-hint"
      >
        <label v-for="node in nodes" :key="node.uuid" class="setup-node-row">
          <input
            v-model="selected"
            type="checkbox"
            :value="node.uuid"
            class="sr-only"
          />
          <span class="setup-node-tick" aria-hidden="true"
            ><Check :size="11"
          /></span>
          <span class="setup-node-row-text">
            <strong>{{ node.name }}</strong>
            <small>{{ nodeStatus(node) }}</small>
          </span>
        </label>
      </fieldset>
      <p class="mt-4 text-xs text-theme-muted">
        {{ t('tenantSetup.nodeSelection.impact') }}
      </p>
    </template>
    <template v-else>
      <label class="setup-node-label" for="private-node-name">
        {{ t('tenantSetup.nodeSelection.name') }}
        <span aria-hidden="true" class="text-danger-700">*</span>
      </label>
      <input
        id="private-node-name"
        v-model.trim="privateName"
        maxlength="160"
        :disabled="saving || !!created"
        class="form-input setup-node-name"
        :placeholder="t('tenantSetup.nodeSelection.namePlaceholder')"
        aria-describedby="setup-node-private-hint"
        required
      />
      <p id="setup-node-private-hint" class="setup-node-private-hint">
        {{ t('tenantSetup.nodeSelection.privateHint') }}
      </p>
      <p v-if="dirty" role="status" class="mb-4 text-sm text-theme-muted">
        {{ t('tenantSetup.nodeSelection.saveSharedFirst') }}
      </p>
      <p v-if="privateLoading" class="text-sm text-theme-muted">
        {{ t('common.loading') }}
      </p>
      <p v-else-if="privateError" role="alert" class="text-sm text-red-600">
        {{ t('tenantSetup.nodeSelection.privateLoadError') }}
        <button class="underline" @click="loadPrivate">
          {{ t('common.tryAgain') }}
        </button>
      </p>
      <ul
        v-else-if="privateNodes.length"
        class="mb-5 overflow-hidden rounded-lg border border-line"
      >
        <li
          v-for="node in privateNodes"
          :key="node.uuid"
          class="flex flex-wrap justify-between gap-2 border-b border-line px-4 py-3 text-sm last:border-0"
        >
          <span class="break-all text-theme">{{ node.name }}</span
          ><span class="text-theme-muted">{{ privateStatus(node) }}</span>
        </li>
      </ul>
      <template v-if="created">
        <label
          class="mt-5 block text-sm font-medium text-theme"
          for="private-node-server"
          >{{ t('tenantSetup.nodeSelection.server') }}</label
        >
        <input
          id="private-node-server"
          v-model.trim="serverUrl"
          class="form-input mt-2"
        />
        <p class="mt-4 text-sm text-theme-muted">
          {{ t('tenantSetup.nodeSelection.commandHint') }}
        </p>
        <pre
          class="mt-3 overflow-x-auto whitespace-pre-wrap break-all rounded-lg bg-ink-900 p-4 text-xs text-white"
          >{{ command }}</pre
        >
        <button
          type="button"
          class="mt-2 text-sm text-brand-700 underline"
          @click="copyCommand"
        >
          {{
            t(
              copied
                ? 'tenantSetup.nodeSelection.copied'
                : 'tenantSetup.nodeSelection.copy'
            )
          }}
        </button>
        <p class="mt-3 text-xs text-theme-muted">
          {{ t('tenantSetup.nodeSelection.tokenOnce') }}
        </p>
      </template>
      <p v-if="privateSaveError" role="alert" class="mt-3 text-sm text-red-600">
        {{ t('tenantSetup.nodeSelection.privateSaveError') }}
      </p>
    </template>
    <div
      v-if="confirmClose"
      role="alert"
      class="mt-4 rounded-lg border border-line p-3 text-sm text-theme"
    >
      <p>
        {{
          t(
            created
              ? 'tenantSetup.nodeSelection.loseTokenPrompt'
              : 'tenantSetup.nodeSelection.discardPrompt'
          )
        }}
      </p>
      <div class="mt-2 flex gap-2">
        <BaseButton size="sm" variant="outline" @click="confirmClose = false">{{
          t('tenantSetup.nodeSelection.keepEditing')
        }}</BaseButton>
        <BaseButton size="sm" variant="outline" @click="emit('close')">{{
          t('tenantSetup.nodeSelection.discard')
        }}</BaseButton>
      </div>
    </div>
    <template #footer>
      <AdminFormActions>
        <template #primary>
          <BaseButton
            v-if="tab === 'shared'"
            :disabled="
              loading ||
              saving ||
              [
                'tenantSetup.nodeSelection.loadError',
                'tenantSetup.nodeSelection.conflict'
              ].includes(error)
            "
            @click="save"
            >{{ t('tenantSetup.nodeSelection.save') }}</BaseButton
          >
          <BaseButton
            v-else
            :disabled="
              saving ||
              (!created &&
                (!privateName || privateLoading || privateError || dirty))
            "
            @click="savePrivate"
            >{{
              t(
                created
                  ? 'tenantSetup.nodeSelection.finish'
                  : 'tenantSetup.nodeSelection.createCommand'
              )
            }}</BaseButton
          >
        </template>
        <template #cancel>
          <BaseButton variant="outline" :disabled="saving" @click="close">{{
            t('common.cancel')
          }}</BaseButton>
        </template>
      </AdminFormActions>
    </template>
  </BaseDrawer>
</template>

<script setup>
import { Check, Info } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  createPrivateLensNode,
  getTenantNodeSelection,
  listPublicConfig,
  listPrivateLensNodes,
  saveTenantNodeSelection
} from '@/api/lens'
import { copyToClipboard } from '@/utils/clipboard'
import { DEFAULT_NODE_IMAGE } from '@/pages/lens/adminHelpers'
import AdminFormActions from '@/components/ui/AdminFormActions.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'

const emit = defineEmits(['close', 'saved'])
const { t } = useI18n()
const nodes = ref([])
const selected = ref([])
const original = ref([])
const version = ref(0)
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const confirmClose = ref(false)
const tab = ref('shared')
const privateNodes = ref([])
const privateLoading = ref(false)
const privateError = ref(false)
const privateSaveError = ref(false)
const privateName = ref('')
const created = ref(null)
const copied = ref(false)
const serverUrl = ref(window.location.origin)
let active = true
const dirty = computed(
  () =>
    [...selected.value].sort().join(',') !==
    [...original.value].sort().join(',')
)
const shellQuote = (value) => `'${String(value).replaceAll("'", "'\\''")}'`
const command = computed(() =>
  [
    'docker run -d --restart unless-stopped',
    `  -e LENSNODE_NAME=${shellQuote(created.value?.name || '')}`,
    `  -e LENSNODE_SERVER_URL=${shellQuote(serverUrl.value)}`,
    `  -e LENSNODE_TOKEN=${shellQuote(created.value?.token || '')}`,
    '  -e LENSNODE_WORKSPACE_PATH=/workspace',
    '  -v /workspace:/workspace',
    `  ${shellQuote(created.value?.image || DEFAULT_NODE_IMAGE)}`
  ].join(' \\\n')
)

function privateStatus(node) {
  if (node.enrollment_status !== 'approved')
    return t(`tenantSetup.nodeSelection.${node.enrollment_status}`)
  return nodeStatus(node)
}
async function loadPrivate() {
  privateLoading.value = true
  privateError.value = false
  try {
    const result = await listPrivateLensNodes()
    if (active) privateNodes.value = result
  } catch {
    if (active) privateError.value = true
  } finally {
    if (active) privateLoading.value = false
  }
}
async function loadServerUrl() {
  const initial = serverUrl.value
  try {
    const settings = await listPublicConfig()
    const configured = settings.find(
      (item) => item.key === 'public_base_url'
    )?.value
    if (
      active &&
      serverUrl.value === initial &&
      typeof configured === 'string' &&
      configured.trim()
    ) {
      serverUrl.value = configured.trim()
    }
  } catch {
    // The browser origin remains an editable fallback.
  }
}
async function savePrivate() {
  if (created.value) {
    emit('saved')
    emit('close')
    return
  }
  saving.value = true
  privateSaveError.value = false
  try {
    const result = await createPrivateLensNode(privateName.value)
    if (active) created.value = result
  } catch {
    if (active) privateSaveError.value = true
  } finally {
    if (active) saving.value = false
  }
}
async function copyCommand() {
  copied.value = await copyToClipboard(command.value)
}

function nodeStatus(node) {
  if (node.token_revoked) return t('tenantSetup.nodeRevoked')
  const known = ['online', 'offline', 'unresponsive', 'draining'].includes(
    node.status
  )
  return t(
    `management.createTenant.nodeStatus.${known ? node.status : 'unknown'}`
  )
}
async function load() {
  loading.value = true
  error.value = ''
  try {
    const result = await getTenantNodeSelection()
    if (!active) return
    nodes.value = result.nodes
    selected.value = result.nodes
      .filter((node) => node.selected)
      .map((node) => node.uuid)
    original.value = [...selected.value]
    version.value = result.version
  } catch {
    if (active) error.value = 'tenantSetup.nodeSelection.loadError'
  } finally {
    if (active) loading.value = false
  }
}
function close() {
  if (saving.value) return
  if (dirty.value || created.value) confirmClose.value = true
  else emit('close')
}
async function save() {
  saving.value = true
  error.value = ''
  try {
    await saveTenantNodeSelection({
      version: version.value,
      node_ids: selected.value
    })
    if (active) {
      emit('saved')
      emit('close')
    }
  } catch (err) {
    if (active)
      error.value =
        err?.response?.status === 409
          ? 'tenantSetup.nodeSelection.conflict'
          : 'tenantSetup.nodeSelection.saveError'
  } finally {
    if (active) saving.value = false
  }
}
onMounted(() => {
  load()
  loadPrivate()
  loadServerUrl()
})
onBeforeUnmount(() => {
  active = false
})
</script>
