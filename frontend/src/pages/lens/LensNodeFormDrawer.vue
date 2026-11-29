<template>
  <BaseDrawer
    :show="show"
    :title="title"
    :subtitle="
      mode === 'edit'
        ? node?.name || ''
        : t('lensAdmin.nodeForm.enrollSubtitle')
    "
    panel-class="lensnode-form-drawer"
    @close="requestClose"
  >
    <div class="space-y-4">
      <div v-if="mode === 'create'" class="node-enroll-notice">
        <KeyRound :size="16" aria-hidden="true" />
        <span>{{ t('lensAdmin.nodeForm.tokenNotice') }}</span>
      </div>
      <!-- Name -->
      <div>
        <label for="lensnode-name" class="node-form-label block text-ink-700">
          {{ t('lensAdmin.nodeForm.nameLabel') }}
        </label>
        <input
          id="lensnode-name"
          v-model="name"
          class="node-form-input"
          :disabled="creating"
          required
          @change="onNameChange"
          @keyup.enter="onNameChange"
        />
        <p class="node-form-hint mt-1 text-ink-500">
          {{ t('lensAdmin.nodeForm.nameHint') }}
        </p>
      </div>

      <!-- Create mode: mount path + ready-to-run compose -->
      <template v-if="mode === 'create'">
        <div>
          <label
            for="lensnode-host-path"
            class="node-form-label block text-ink-700"
          >
            {{ t('lensAdmin.nodeForm.mountLabel') }}
          </label>
          <input
            id="lensnode-host-path"
            v-model="workspacePath"
            class="node-form-input"
          />
          <p class="node-form-hint mt-1 text-ink-500">
            {{ t('lensAdmin.nodeForm.mountHint') }}
          </p>
        </div>

        <section class="node-enroll-timeline" aria-live="polite">
          <h3>{{ t('lensAdmin.nodeForm.timeline') }}</h3>
          <ol>
            <li v-for="step in enrollmentSteps" :key="step.key">
              <span
                class="node-enroll-dot"
                :class="{
                  'is-complete': step.complete,
                  'is-current': step.current
                }"
              >
                <Check v-if="step.complete" :size="12" aria-hidden="true" />
                <Clock3 v-else :size="12" aria-hidden="true" />
              </span>
              <div>
                <strong>{{ step.label }}</strong
                ><span>{{ step.description }}</span>
              </div>
            </li>
          </ol>
          <p v-if="statusError" class="node-enroll-status-error" role="status">
            {{ t('lensAdmin.nodeForm.statusRetry') }}
          </p>
        </section>

        <div
          v-if="missingLabels.length"
          class="rounded-md border border-warning-200 bg-warning-50 px-3 py-2 text-xs text-warning-700"
        >
          {{ t('lensAdmin.compose.missingHint') }}
          <ul class="mt-1 list-disc pl-4">
            <li v-for="label in missingLabels" :key="label">{{ label }}</li>
          </ul>
        </div>

        <section class="node-compose">
          <h3>docker-compose.yml</h3>
          <div class="node-compose-content">
            <div class="node-compose-actions">
              <button
                type="button"
                :disabled="creating"
                :aria-label="t('lensAdmin.compose.copy')"
                :title="
                  copied
                    ? t('lensAdmin.compose.copied')
                    : t('lensAdmin.compose.copy')
                "
                class="rounded-md p-1.5 text-ink-400 transition-colors hover:bg-surface-sunken hover:text-primary-600"
                @click="copyCompose"
              >
                <Check
                  v-if="copied"
                  :size="16"
                  :stroke-width="2"
                  class="text-success-600"
                />
                <Copy v-else :size="16" :stroke-width="2" />
              </button>
              <button
                type="button"
                :disabled="creating"
                :aria-label="t('lensAdmin.compose.download')"
                :title="t('lensAdmin.compose.download')"
                class="rounded-md p-1.5 text-ink-400 transition-colors hover:bg-surface-sunken hover:text-primary-600"
                @click="downloadCompose"
              >
                <Download :size="16" :stroke-width="2" />
              </button>
            </div>
            <Transition name="compose-fade" mode="out-in">
              <div v-if="creating" key="loading" class="node-compose-loading">
                <svg
                  class="h-4 w-4 animate-spin"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"
                  />
                </svg>
                {{ t('lensAdmin.nodeForm.issuing') }}
              </div>
              <pre v-else key="compose" class="node-compose-code">{{
                composeText
              }}</pre>
            </Transition>
          </div>
        </section>

        <p class="text-xs text-ink-500">
          {{ t('lensAdmin.nodeForm.settingsHint') }}
          <router-link
            v-if="!creating"
            to="/management/platform/node-settings"
            class="text-primary-600 hover:underline"
            @click="$emit('close')"
          >
            {{ t('lensAdmin.nodeForm.settingsLink') }}
          </router-link>
          <span v-else class="text-ink-400">
            {{ t('lensAdmin.nodeForm.settingsLink') }}
          </span>
        </p>

        <p
          v-if="created"
          class="rounded-md border border-success-200 bg-success-50 px-3 py-2 text-sm text-success-700"
        >
          {{ t('lensAdmin.nodeForm.createdBanner') }}
        </p>
        <p v-else class="text-xs text-ink-400">
          {{ t('lensAdmin.nodeForm.createHint') }}
        </p>
      </template>

      <p v-if="formError" class="text-sm text-danger-700">
        {{ formError }}
      </p>
    </div>

    <template #footer>
      <div class="flex items-center justify-between">
        <BaseButton
          variant="outline"
          :disabled="creating || saving"
          @click="requestClose"
        >
          {{ created ? t('lensAdmin.nodeForm.finish') : t('common.cancel') }}
        </BaseButton>
        <BaseButton
          v-if="mode === 'create' && !created"
          variant="primary"
          :loading="creating"
          @click="createNode"
        >
          {{ t('lensAdmin.nodeForm.create') }}
        </BaseButton>
        <BaseButton
          v-else-if="mode === 'edit'"
          variant="primary"
          :loading="saving"
          @click="submitEdit"
        >
          {{ t('common.save') }}
        </BaseButton>
      </div>
    </template>
  </BaseDrawer>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { Check, Clock3, Copy, Download, KeyRound } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { createLensNode, getLensNode, updateLensNode } from '@/api/lens'
import { extractErrorMessage } from '@/utils/api'
import { useToast } from '@/composables/useToast'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'

import { buildLensNodeCompose, lensNodeComposeSettings } from './adminHelpers'
import { useComposeClipboard } from './useComposeClipboard'

const DEFAULT_NODE_NAME = 'lensnode'

const props = defineProps({
  show: Boolean,
  mode: {
    type: String,
    default: 'create'
  },
  node: {
    type: Object,
    default: null
  },
  // Loaded global settings list (for compose image / server url).
  settings: {
    type: Array,
    default: () => []
  }
})

const emit = defineEmits(['close', 'done'])

const { t } = useI18n()
const { showSuccess, showError } = useToast()

const name = ref(DEFAULT_NODE_NAME)
const workspacePath = ref('/workspace')
const creating = ref(false)
const saving = ref(false)
const formError = ref('')
const created = ref(null)
const enrollmentNode = ref(null)
const statusError = ref(false)

const title = computed(() =>
  props.mode === 'edit'
    ? t('lensAdmin.nodeForm.editTitle')
    : t('lensAdmin.nodeForm.createTitle')
)

const composeConfig = computed(() => lensNodeComposeSettings(props.settings))

const enrollmentSteps = computed(() => {
  const issued = !!created.value
  const connected = !!enrollmentNode.value?.last_authenticated_at
  const heartbeat = !!enrollmentNode.value?.last_heartbeat_at
  const online = heartbeat && enrollmentNode.value?.status === 'online'
  return [
    {
      key: 'token',
      label: t('lensAdmin.nodeForm.tokenStep'),
      description: t(
        issued
          ? 'lensAdmin.nodeForm.tokenIssued'
          : 'lensAdmin.nodeForm.tokenPending'
      ),
      complete: issued,
      current: !issued
    },
    {
      key: 'deploy',
      label: t('lensAdmin.nodeForm.deployStep'),
      description: t(
        connected
          ? 'lensAdmin.nodeForm.nodeAuthenticated'
          : issued
            ? 'lensAdmin.nodeForm.deployPending'
            : 'lensAdmin.nodeForm.deployAfterToken'
      ),
      complete: connected,
      current: issued && !connected
    },
    {
      key: 'heartbeat',
      label: t('lensAdmin.nodeForm.heartbeatStep'),
      description: t(
        heartbeat
          ? 'lensAdmin.nodeForm.heartbeatReceived'
          : 'lensAdmin.nodeForm.heartbeatPending'
      ),
      complete: heartbeat,
      current: connected && !heartbeat
    },
    {
      key: 'online',
      label: t('lensAdmin.nodeForm.onlineStep'),
      description: t(
        online
          ? 'lensAdmin.nodeForm.online'
          : 'lensAdmin.nodeForm.onlinePending'
      ),
      complete: online,
      current: heartbeat && !online
    }
  ]
})

function requestClose() {
  if (!creating.value && !saving.value) emit('close')
}

watch(
  [() => props.show, () => created.value?.uuid],
  ([show, uuid], _previous, onCleanup) => {
    let cancelled = false
    let timer
    onCleanup(() => {
      cancelled = true
      clearTimeout(timer)
    })
    enrollmentNode.value = null
    statusError.value = false
    if (!show || !uuid) return
    async function poll() {
      try {
        const node = await getLensNode(uuid)
        if (cancelled) return
        enrollmentNode.value = node
        statusError.value = false
      } catch {
        if (cancelled) return
        statusError.value = true
      }
      if (!cancelled) timer = setTimeout(poll, 10000)
    }
    poll()
  }
)

const missingLabels = computed(() => {
  const config = composeConfig.value
  return config.serverUrl ? [] : [t('lensAdmin.settings.publicBaseUrlTitle')]
})

const composeText = computed(() =>
  buildLensNodeCompose({
    name: name.value || DEFAULT_NODE_NAME,
    token: created.value?.token || t('lensAdmin.nodeForm.tokenPlaceholder'),
    hostPath: workspacePath.value || '/workspace',
    ...composeConfig.value
  })
)

// Create the node once and issue a real token. After this the compose holds a
// usable token and can be copied/downloaded repeatedly within this drawer.
async function createNode() {
  if (creating.value || created.value) return
  if (!name.value.trim()) {
    formError.value = t('lensAdmin.nodeForm.nameRequired')
    return
  }
  creating.value = true
  formError.value = ''
  try {
    created.value = await createLensNode({ name: name.value.trim() })
    emit('done')
  } catch (error) {
    formError.value = extractErrorMessage(
      error,
      t('lensAdmin.messages.saveFailed')
    )
    showError(formError.value)
  } finally {
    creating.value = false
  }
}

async function ensureCreated() {
  if (created.value) return true
  await createNode()
  return !!created.value
}

// Keep the backend node name in sync when the user renames after creation.
async function onNameChange() {
  if (props.mode !== 'create' || !created.value) return
  const newName = name.value.trim()
  if (!newName || newName === created.value.name) return
  try {
    await updateLensNode(created.value.uuid, { name: newName })
    created.value.name = newName
    emit('done')
  } catch (error) {
    showError(extractErrorMessage(error, t('lensAdmin.messages.saveFailed')))
  }
}

async function submitEdit() {
  if (saving.value) return
  if (!name.value.trim()) {
    formError.value = t('lensAdmin.nodeForm.nameRequired')
    return
  }
  saving.value = true
  formError.value = ''
  try {
    await updateLensNode(props.node.uuid, { name: name.value.trim() })
    showSuccess(t('lensAdmin.messages.saveSuccess'))
    emit('done')
    emit('close')
  } catch (error) {
    formError.value = extractErrorMessage(
      error,
      t('lensAdmin.messages.saveFailed')
    )
    showError(formError.value)
  } finally {
    saving.value = false
  }
}

const {
  copied,
  copy: copyCompose,
  download: downloadCompose
} = useComposeClipboard(() => composeText.value, { before: ensureCreated })

watch(
  () => props.show,
  (show) => {
    if (show) {
      name.value =
        props.mode === 'edit' ? props.node?.name || '' : DEFAULT_NODE_NAME
      workspacePath.value = '/workspace'
      created.value = null
      formError.value = ''
      copied.value = false
    }
  }
)
</script>

<style scoped>
:global(:root:has(.layout-admin) .lensnode-form-drawer[data-drawer-panel]) {
  max-width: 860px;
  border-radius: 0;
}
:global(.lensnode-form-drawer [data-drawer-header]) {
  align-items: flex-start;
  gap: 10px;
  padding: 14px 18px;
}
:global(.lensnode-form-drawer [data-drawer-header] h2) {
  font-size: 16px;
  font-weight: 700;
  letter-spacing: -0.015em;
  line-height: 1.3;
}
:global(.lensnode-form-drawer [data-drawer-header] p) {
  margin-top: 4px;
  color: var(--sl-text-subtle);
  font:
    400 11px/1.3 ui-monospace,
    monospace;
  overflow-wrap: anywhere;
  white-space: normal;
}
:global(.lensnode-form-drawer [data-drawer-header] button) {
  position: relative;
  display: grid;
  width: 30px;
  height: 30px;
  place-items: center;
  margin: 0;
  padding: 0;
  border-radius: 10px;
  color: var(--sl-text-muted);
}
:global(.lensnode-form-drawer [data-drawer-header] button svg) {
  width: 16px;
  height: 16px;
}
:global(.lensnode-form-drawer [data-drawer-header] button:focus-visible) {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}
:global(.lensnode-form-drawer [data-drawer-body]) {
  padding: 16px 18px;
}
:global(.lensnode-form-drawer [data-drawer-body]::-webkit-scrollbar) {
  width: 8px;
}
:global(.lensnode-form-drawer [data-drawer-body]::-webkit-scrollbar-thumb) {
  border-radius: 4px;
  background: var(--sl-border-strong);
}
:global(.lensnode-form-drawer [data-drawer-footer]) {
  padding: 12px 18px;
  background: var(--sl-bg-surface);
}
:global(
  :root:has(.layout-admin) .lensnode-form-drawer [data-drawer-footer] button
) {
  height: 34px;
  min-height: 34px;
  border-radius: 8px;
  padding: 0 14px;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
}
.node-enroll-notice {
  --node-notice-color: #3b78d8;
  --node-notice-background: #e8f0fd;

  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid rgb(59 120 216 / 22%);
  border-radius: 8px;
  background: var(--node-notice-background);
  color: var(--node-notice-color);
  font-size: 12.5px;
  line-height: 1.55;
}
:global(:root[data-theme='dark'] .lensnode-form-drawer .node-enroll-notice) {
  --node-notice-color: #7fb0f5;
  --node-notice-background: rgb(127 176 245 / 14%);

  border-color: rgb(127 176 245 / 22%);
}
.node-enroll-notice svg {
  flex: none;
  margin-top: 2px;
}
.node-enroll-timeline h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  color: var(--sl-text-muted);
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.09em;
  line-height: 1;
}
.node-enroll-timeline h3::after {
  height: 1px;
  flex: 1;
  background: var(--sl-border-default);
  content: '';
}
.node-enroll-timeline li {
  position: relative;
  display: grid;
  grid-template-columns: 22px minmax(0, 1fr);
  gap: 10px;
  padding-bottom: 14px;
}
.node-enroll-timeline li:not(:last-child)::before {
  position: absolute;
  top: 22px;
  bottom: 0;
  left: 10px;
  width: 1px;
  background: var(--sl-border-strong);
  content: '';
}
.node-enroll-dot {
  z-index: 1;
  display: grid;
  width: 22px;
  height: 22px;
  place-items: center;
  border-radius: 50%;
  background: var(--sl-bg-hover);
  color: var(--sl-text-muted);
}
.node-enroll-dot.is-complete {
  background: rgb(61 170 111 / 14%);
  color: var(--sl-success);
}
.node-enroll-dot.is-current {
  background: var(--sl-brand-soft);
  color: var(--sl-brand-strong);
}
.node-enroll-timeline li strong,
.node-enroll-timeline li div > span {
  display: block;
}
.node-enroll-timeline li strong {
  color: var(--sl-text-primary);
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.4;
}
.node-enroll-timeline li div > span,
.node-enroll-status-error {
  color: var(--sl-text-muted);
  font-size: 11.5px;
  line-height: 1.5;
}
.node-compose h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  color: var(--sl-text-muted);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 10px;
  font-weight: 600;
  line-height: 1;
}
.node-compose h3::after {
  height: 1px;
  flex: 1;
  background: var(--sl-border-default);
  content: '';
}
.node-compose-content {
  position: relative;
}
.node-compose-actions {
  position: absolute;
  z-index: 1;
  top: 5px;
  right: 7px;
  display: flex;
  gap: 4px;
}
.node-compose-code,
.node-compose-loading {
  border: 1px solid var(--sl-border-default);
  border-radius: 10px;
  background: #ebebee;
  color: #43454c;
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 12px;
  line-height: 1.7;
}
.node-compose-code {
  max-height: 24rem;
  overflow: auto;
  padding: 11px 76px 11px 13px;
}
.node-compose-loading {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 24px;
}
:global(:root[data-theme='dark'] .node-compose-code),
:global(:root[data-theme='dark'] .node-compose-loading) {
  background: #151619;
  color: #c6c8cf;
}
.node-form-input {
  display: block;
  width: 100%;
  height: 34px;
  padding: 0 10px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 8px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
  font-size: 13px;
  line-height: 1;
}
.node-form-input:focus-visible {
  border-color: var(--sl-accent);
  outline: 2px solid var(--sl-brand-soft);
  outline-offset: 2px;
}
.node-form-label {
  margin-bottom: 6px;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
}
.node-form-hint {
  font-size: 11.5px;
  line-height: 1.45;
}

.compose-fade-enter-active,
.compose-fade-leave-active {
  transition: opacity 0.25s ease;
}

.compose-fade-enter-from,
.compose-fade-leave-to {
  opacity: 0;
}
@media (min-width: 821px) {
  :global(.lensnode-form-drawer[data-drawer-panel]) {
    border-inline-start: 1px solid var(--sl-border-default);
  }
}
@media (min-width: 821px) and (pointer: coarse) {
  :global(.lensnode-form-drawer [data-drawer-footer]) {
    padding-block: 7px;
  }
}
@media (max-width: 820px), (pointer: coarse) {
  :global(.lensnode-form-drawer [data-drawer-header] button::after) {
    position: absolute;
    inset: -7px;
    content: '';
  }
  :global(
    :root:has(.layout-admin) .lensnode-form-drawer [data-drawer-footer] button
  ) {
    height: 44px;
    min-height: 44px;
  }
  .node-compose-actions button {
    display: grid;
    width: 44px;
    height: 44px;
    place-items: center;
  }
  .node-compose-code {
    padding-top: 54px;
    padding-right: 13px;
  }
  .node-form-input {
    height: 44px;
    font-size: 15px;
  }
}
@media (max-width: 820px) {
  :global(.lensnode-form-drawer [data-drawer-header]) {
    padding: 12px;
  }
  :global(.lensnode-form-drawer [data-drawer-body]) {
    padding: 14px 12px;
  }
  :global(.lensnode-form-drawer [data-drawer-footer]) {
    padding: 5px 12px;
  }
  :global(.lensnode-form-drawer [data-drawer-footer] > div) {
    gap: 8px;
  }
  :global(.lensnode-form-drawer [data-drawer-footer] button) {
    flex: 1;
  }
}
</style>
