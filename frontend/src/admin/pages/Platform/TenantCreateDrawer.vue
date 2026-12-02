<template>
  <BaseDrawer
    :show="show"
    :title="t('management.createTenant.title')"
    :subtitle="t('management.createTenant.step', { current: step })"
    width="2xl"
    panel-class="tenant-create-drawer"
    :close-on-backdrop="!saving"
    @close="close"
  >
    <ol ref="stepList" class="create-steps">
      <li
        :class="{ active: step === 1, done: step > 1 }"
        :aria-current="step === 1 ? 'step' : undefined"
        :tabindex="step === 1 ? -1 : undefined"
      >
        <span class="step-number" aria-hidden="true">{{
          step > 1 ? '✓' : '1'
        }}</span>
        <span>{{ t('management.createTenant.basic') }}</span>
      </li>
      <li class="step-line" aria-hidden="true"></li>
      <li
        :class="{ active: step === 2, done: step > 2 }"
        :aria-current="step === 2 ? 'step' : undefined"
        :tabindex="step === 2 ? -1 : undefined"
      >
        <span class="step-number" aria-hidden="true">{{
          step > 2 ? '✓' : '2'
        }}</span>
        <span>{{ t('management.createTenant.nodesStep') }}</span>
      </li>
      <li class="step-line" aria-hidden="true"></li>
      <li
        :class="{ active: step === 3, done: step > 3 }"
        :aria-current="step === 3 ? 'step' : undefined"
        :tabindex="step === 3 ? -1 : undefined"
      >
        <span class="step-number" aria-hidden="true">{{
          step > 3 ? '✓' : '3'
        }}</span>
        <span>{{ t('management.createTenant.setupLabel') }}</span>
      </li>
      <li class="step-line" aria-hidden="true"></li>
      <li
        :class="{ active: step === 4 }"
        :aria-current="step === 4 ? 'step' : undefined"
        :tabindex="step === 4 ? -1 : undefined"
      >
        <span class="step-number" aria-hidden="true">4</span>
        <span>{{ t('management.createTenant.confirm') }}</span>
      </li>
    </ol>
    <form
      v-if="step === 1"
      ref="formRef"
      class="create-fields"
      @submit.prevent="moveToStep(2)"
    >
      <BaseInput
        v-model="form.name"
        :disabled="saving"
        :label="t('management.createTenant.name')"
        :placeholder="t('management.createTenant.namePlaceholder')"
        required
      />
      <BaseInput
        v-model="form.slug"
        class="create-slug"
        name="slug"
        :disabled="saving"
        :error="fieldError.slug"
        :label="t('management.createTenant.slug')"
        :placeholder="t('management.createTenant.slugPlaceholder')"
        required
        :help="t('management.createTenant.slugHelp')"
        @update:model-value="fieldError.slug = ''"
      />
      <BaseInput
        v-model="form.admin_email"
        name="admin_email"
        :disabled="saving"
        :error="fieldError.admin_email"
        type="email"
        :label="t('management.createTenant.email')"
        :placeholder="t('management.createTenant.emailPlaceholder')"
        required
        :help="t('management.createTenant.emailHelp')"
        @update:model-value="fieldError.admin_email = ''"
      />
    </form>
    <div v-else-if="step === 2" class="create-nodes">
      <p>{{ t('management.createTenant.nodesHint') }}</p>
      <p v-if="nodesLoading">{{ t('common.loading') }}</p>
      <p v-else-if="nodesError" role="alert">
        {{ t('management.createTenant.nodesLoadError') }}
        <button
          type="button"
          class="create-retry"
          @click="loadNodes(initialSelectionPending)"
        >
          {{ t('common.tryAgain') }}
        </button>
      </p>
      <p v-else-if="!nodes.length">
        {{ t('management.createTenant.nodesEmpty') }}
      </p>
      <div v-else class="create-node-list">
        <button
          v-for="node in nodes"
          :key="node.uuid"
          type="button"
          class="create-node"
          :class="{ selected: selectedNodes.includes(node.uuid) }"
          :aria-pressed="selectedNodes.includes(node.uuid)"
          @click="toggleNode(node.uuid)"
        >
          <span class="node-check" aria-hidden="true">
            <svg
              v-if="selectedNodes.includes(node.uuid)"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
            >
              <path d="m5 12 5 5L20 7" />
            </svg>
          </span>
          <span class="node-text"
            ><strong>{{ node.name }}</strong
            ><small>{{ nodeStatusLabel(node.status) }}</small></span
          >
        </button>
      </div>
    </div>
    <div
      v-else-if="step === 3"
      class="setup-options"
      role="radiogroup"
      :aria-label="t('management.createTenant.setupLabel')"
    >
      <label
        v-for="mode in ['proxy', 'self']"
        :key="mode"
        class="setup-option"
        :class="{ selected: setupMode === mode }"
      >
        <input
          v-model="setupMode"
          type="radio"
          name="tenant-setup-mode"
          :value="mode"
        />
        <span class="setup-check" aria-hidden="true">{{
          setupMode === mode ? '✓' : ''
        }}</span>
        <span class="setup-text">
          <strong>{{ t(`management.createTenant.${mode}Title`) }}</strong>
          <small>{{ t(`management.createTenant.${mode}Description`) }}</small>
        </span>
      </label>
    </div>
    <div v-else class="create-confirm">
      <section aria-labelledby="tenant-create-review-title">
        <h3 id="tenant-create-review-title">
          {{ t('management.createTenant.review') }}
        </h3>
        <dl>
          <dt>{{ t('management.createTenant.tenantLabel') }}</dt>
          <dd>{{ form.name }}（{{ form.slug }}）</dd>
          <dt>{{ t('management.createTenant.adminLabel') }}</dt>
          <dd>{{ form.admin_email }}</dd>
          <dt>{{ t('management.createTenant.nodesLabel') }}</dt>
          <dd>
            {{
              t('management.createTenant.nodesCount', {
                count: selectedNodes.length
              })
            }}
          </dd>
          <dt>{{ t('management.createTenant.setupLabel') }}</dt>
          <dd>{{ t(`management.createTenant.${setupMode}Value`) }}</dd>
        </dl>
      </section>
      <p class="create-notice">
        {{ t('management.createTenant.activationNotice') }}
      </p>
    </div>
    <p v-if="error" class="create-error" role="alert">{{ error }}</p>
    <template #footer>
      <div class="create-actions">
        <BaseButton
          variant="outline"
          :disabled="saving"
          @click="step === 1 ? close() : back()"
        >
          {{
            step === 1 ? t('common.cancel') : t('management.createTenant.back')
          }}
        </BaseButton>
        <BaseButton v-if="step === 1" @click="formRef?.requestSubmit()">
          {{ t('management.createTenant.next') }}
        </BaseButton>
        <BaseButton
          v-else-if="step === 2"
          :disabled="nodesLoading || nodesError"
          @click="moveToStep(3)"
        >
          {{ t('management.createTenant.next') }}
        </BaseButton>
        <BaseButton v-else-if="step === 3" @click="moveToStep(4)">
          {{ t('management.createTenant.next') }}
        </BaseButton>
        <BaseButton v-else :loading="saving" :disabled="saving" @click="submit">
          {{ t('management.createTenant.title') }}
        </BaseButton>
      </div>
    </template>
  </BaseDrawer>
</template>

<script setup>
import { nextTick, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { listLensNodes } from '@/api/lens'
import { createPlatformTenant } from '@/api/platform'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseInput from '@/components/ui/BaseInput.vue'

const props = defineProps({ show: Boolean })
const emit = defineEmits(['close', 'created'])
const { t } = useI18n()
const formRef = ref(null)
const stepList = ref(null)
const form = reactive({ name: '', slug: '', admin_email: '' })
const fieldError = reactive({ slug: '', admin_email: '' })
const step = ref(1)
const setupMode = ref('proxy')
const saving = ref(false)
const error = ref('')
const nodes = ref([])
const selectedNodes = ref([])
const nodesLoading = ref(false)
const nodesError = ref(false)
const initialSelectionPending = ref(true)
let nodeRequest = 0

watch(
  () => props.show,
  (show) => {
    if (!show) {
      nodeRequest++
      return
    }
    Object.assign(form, { name: '', slug: '', admin_email: '' })
    Object.assign(fieldError, { slug: '', admin_email: '' })
    step.value = 1
    setupMode.value = 'proxy'
    error.value = ''
    nodes.value = []
    selectedNodes.value = []
    initialSelectionPending.value = true
    loadNodes(true)
  }
)

function close() {
  if (!saving.value) emit('close')
}

function moveToStep(target) {
  step.value = target
  nextTick(() => {
    const steps = stepList.value
    steps?.closest('[data-drawer-body]')?.scrollTo(0, 0)
    steps
      ?.querySelector('[aria-current="step"]')
      ?.focus({ preventScroll: true })
  })
}

function back() {
  moveToStep(step.value - 1)
  error.value = ''
}

async function loadNodes(selectAll) {
  const request = ++nodeRequest
  nodesLoading.value = true
  nodesError.value = false
  try {
    const result = await listLensNodes()
    if (!Array.isArray(result)) throw new Error('Invalid node list')
    if (request !== nodeRequest) return
    nodes.value = result
    const available = new Set(result.map((node) => node.uuid))
    selectedNodes.value = selectAll
      ? [...available]
      : selectedNodes.value.filter((id) => available.has(id))
    initialSelectionPending.value = false
  } catch {
    if (request === nodeRequest) nodesError.value = true
  } finally {
    if (request === nodeRequest) nodesLoading.value = false
  }
}

function toggleNode(id) {
  selectedNodes.value = selectedNodes.value.includes(id)
    ? selectedNodes.value.filter((item) => item !== id)
    : [...selectedNodes.value, id]
}

function nodeStatusLabel(status) {
  const known = ['online', 'offline', 'unresponsive', 'draining'].includes(
    status
  )
  return t(`management.createTenant.nodeStatus.${known ? status : 'unknown'}`)
}

function showFieldError(field, message) {
  fieldError[field] = message
  step.value = 1
  nextTick(() => formRef.value?.elements.namedItem(field)?.focus())
}

async function submit() {
  if (saving.value) return
  saving.value = true
  error.value = ''
  try {
    const result = await createPlatformTenant({
      ...form,
      node_ids: [...selectedNodes.value]
    })
    emit('created', result, setupMode.value)
  } catch (err) {
    const response = err?.response?.data
    const data = response?.data || response
    if (data?.node_ids) {
      moveToStep(2)
      await loadNodes(false)
      error.value = t('management.createTenant.nodesChanged')
      return
    }
    if (data?.slug) {
      const code = [data.slug].flat()[0]
      const message =
        code === 'TENANT_SLUG_UNAVAILABLE'
          ? t('management.createTenant.slugUnavailable', { slug: form.slug })
          : t('management.createTenant.slugError')
      showFieldError('slug', message)
    } else if (data?.email || data?.admin_email) {
      showFieldError('admin_email', t('management.createTenant.emailError'))
    } else {
      error.value = t(
        response
          ? 'management.createTenant.failed'
          : 'management.createTenant.uncertain'
      )
    }
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.create-steps {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 16px;
  color: var(--sl-text-subtle);
  font-size: 12.5px;
  line-height: 1;
}
.create-steps li:not(.step-line) {
  display: flex;
  align-items: center;
  gap: 8px;
  white-space: nowrap;
  font-weight: 500;
}
.step-number {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border: 1.5px solid var(--sl-border-strong);
  border-radius: 50%;
  font-size: 10.5px;
  font-weight: 600;
}
.step-line {
  width: 24px;
  height: 1.5px;
  background: var(--sl-border-strong);
}
.create-steps .active {
  color: var(--sl-text-primary);
  font-weight: 600;
}
.create-steps .active:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
  border-radius: 4px;
}
.create-steps .done {
  color: var(--sl-text-secondary);
}
.create-steps .active .step-number {
  color: var(--sl-on-accent, #fff);
  background: var(--sl-accent);
  border-color: var(--sl-accent);
}
.create-steps .done .step-number {
  color: #fff;
  background: #1fa56f;
  border-color: #1fa56f;
}
:global(
  :root[data-theme='dark']
    .tenant-create-drawer
    .create-steps
    .done
    .step-number
) {
  background: #49d39a;
  border-color: #49d39a;
}
.create-fields {
  display: grid;
  gap: 14px;
}
.create-nodes > p {
  margin-bottom: 8px;
  color: var(--sl-text-muted);
  font-size: 11.5px;
  line-height: 1.5;
}
.create-node-list {
  overflow: hidden;
  margin-top: 24px;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
}
.create-node {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 12px;
  padding: 11px 14px;
  text-align: left;
}
.create-node + .create-node {
  border-top: 1px solid var(--sl-border-soft);
}
.create-node.selected {
  background: var(--sl-brand-soft);
}
.node-check {
  display: grid;
  flex: 0 0 18px;
  height: 18px;
  place-items: center;
  border: 1.5px solid var(--sl-border-strong);
  border-radius: 5px;
}
.node-check svg {
  width: 11px;
  height: 11px;
}
.selected .node-check {
  border-color: var(--sl-accent);
  background: var(--sl-accent);
  color: var(--sl-on-accent, #fff);
}
.node-text {
  display: grid;
  min-width: 0;
  gap: 2px;
}
.node-text strong {
  overflow-wrap: anywhere;
  font-size: 13.5px;
  line-height: 1.3;
}
.node-text small {
  color: var(--sl-text-muted);
  font-size: 12px;
  line-height: 1.4;
}
.create-retry {
  color: var(--sl-brand-strong);
}
.setup-options {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.setup-option {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 11px;
  padding: 11px 13px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 18px;
  cursor: pointer;
}
.setup-option.selected {
  border-color: var(--sl-accent);
  background: var(--sl-brand-soft);
}
.setup-option:has(input:focus-visible) {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}
.setup-option input {
  position: absolute;
  width: 1px;
  height: 1px;
  opacity: 0;
}
.setup-check {
  flex: 0 0 auto;
  color: var(--sl-text-muted);
  font-size: 12px;
  line-height: 18px;
}
.setup-option.selected .setup-check {
  width: 14px;
}
.setup-text {
  font-size: 14px;
  line-height: 1.4;
}
.setup-text strong {
  display: block;
  color: var(--sl-text-primary);
  font-size: 13px;
  line-height: 1.3;
}
.setup-text small {
  color: var(--sl-text-primary);
  font-size: 11.6667px;
  line-height: 1.4;
}
@media (max-width: 820px) {
  .create-steps {
    flex-wrap: nowrap;
  }
  .step-line {
    flex: 0 1 24px;
    min-width: 0;
  }
  .create-steps li:not(.step-line):not(.active) > span:not(.step-number) {
    position: absolute;
    width: 1px;
    height: 1px;
    padding: 0;
    margin: -1px;
    overflow: hidden;
    clip: rect(0, 0, 0, 0);
    white-space: nowrap;
    border: 0;
  }
  .setup-options {
    grid-template-columns: minmax(0, 1fr);
  }
}
.create-confirm {
  display: grid;
  gap: 16px;
}
.create-confirm h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--sl-text-subtle);
  font-size: 10px;
  font-weight: 600;
  line-height: 1;
}
.create-confirm h3::after {
  flex: 1;
  height: 1px;
  background: var(--sl-border-default);
  content: '';
}
.create-confirm dl {
  display: grid;
  grid-template-columns: 110px minmax(0, 1fr);
  align-items: baseline;
  gap: 9px 12px;
  margin: 24px 0 14px;
}
@media (max-width: 820px) {
  .create-confirm dl {
    grid-template-columns: 88px minmax(0, 1fr);
  }
}
.create-confirm dt {
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.5;
}
.create-confirm dd {
  color: var(--sl-text-primary);
  font-size: 12.5px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.create-notice {
  padding: 12px 14px;
  border-radius: 8px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-secondary);
  font-size: 12.5px;
  line-height: 1.65;
}
.create-error {
  margin-top: 16px;
  color: #c43a3a;
  font-size: 13px;
}
.create-actions {
  display: flex;
  justify-content: space-between;
  gap: 12px;
}
@media (max-width: 820px) {
  .create-actions {
    gap: 16px;
  }
  .create-actions > * {
    flex: 1;
    min-width: 0;
  }
}
</style>
