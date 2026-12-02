<template>
  <BaseDrawer
    show
    :title="title"
    panel-class="tenant-key-extension"
    :close-on-backdrop="!busy"
    @close="$emit('close')"
  >
    <template #title>
      <Clock :size="14" aria-hidden="true" />{{ ' ' }}
      <span>{{ title }}</span>
    </template>

    <div v-if="!result" class="key-extension-content">
      <p class="key-extension-lead">{{ t(`${prefix}.lead`) }}</p>
      <fieldset
        class="key-extension-options"
        :disabled="busy || stale"
        :aria-label="t(`${bulkPrefix}.duration`)"
      >
        <label
          v-for="duration in durations"
          :key="duration"
          class="key-extension-option"
        >
          <input
            type="radio"
            name="key-extension-duration"
            class="sr-only"
            :value="duration"
            :checked="days === duration"
            :autofocus="days === duration"
            @change="$emit('update:days', duration)"
          />
          <span class="key-extension-radio" aria-hidden="true" />
          <span>
            <strong>{{
              t(`${prefix}.duration`, {
                duration: t(`management.apiKeyDays${duration}`)
              })
            }}</strong>
            <span>{{ t(`${prefix}.fromExpiry`) }}</span>
          </span>
        </label>
      </fieldset>
      <div v-if="review.skipped" class="key-extension-preview">
        <Info :size="16" aria-hidden="true" />
        <p>
          <span v-for="reason in reasons" :key="reason">
            <template v-if="review[reason]"
              >{{ t(`${prefix}.${reason}`, { count: review[reason] })
              }}{{ ' ' }}</template
            >
          </span>
          {{ t(`${prefix}.preview`, review) }}
        </p>
      </div>
      <p class="key-extension-hint">{{ t(`${prefix}.hint`) }}</p>
      <p v-if="error" class="key-extension-error" role="alert">{{ error }}</p>
    </div>

    <div v-else class="key-extension-content" role="status">
      <p class="key-extension-lead">{{ t(`${bulkPrefix}.result`, result) }}</p>
      <ul v-if="result.skipped_items?.length" class="key-extension-skipped">
        <li v-for="item in result.skipped_items" :key="item.uuid">
          <strong>{{
            keys.find((key) => key.uuid === item.uuid)?.name || item.uuid
          }}</strong>
          <p>{{ operationSkipMessage(item.reason, bulkPrefix, t) }}</p>
        </li>
      </ul>
    </div>

    <template #footer>
      <div class="key-extension-actions">
        <BaseButton
          ref="closeButton"
          variant="outline"
          :disabled="busy"
          @click="$emit('close')"
        >
          {{ t(result || stale ? 'common.close' : 'common.cancel') }}
        </BaseButton>
        <BaseButton
          v-if="!result"
          ref="submitButton"
          :loading="busy"
          :disabled="stale"
          @click="$emit('submit')"
        >
          {{
            review.eligible
              ? t(`${prefix}.submit`, { count: review.eligible })
              : t(`${prefix}.checkResult`)
          }}
        </BaseButton>
      </div>
    </template>
  </BaseDrawer>
</template>

<script setup>
import { Clock, Info } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import { operationSkipMessage } from '@/utils/operationSkipMessages'

const props = defineProps({
  days: { type: Number, required: true },
  keys: { type: Array, required: true },
  busy: Boolean,
  stale: Boolean,
  error: { type: String, default: '' },
  result: { type: Object, default: null }
})
defineEmits(['close', 'submit', 'update:days'])

const { t } = useI18n()
const bulkPrefix = 'management.apiKeyBulk'
const prefix = `${bulkPrefix}.extensionDrawer`
const durations = [30, 90, 365]
const reasons = ['never', 'expired', 'revoked']
const reviewedAt = Date.now()
const closeButton = ref(null)
const submitButton = ref(null)
const title = computed(() =>
  props.result
    ? t(`${prefix}.resultTitle`)
    : t(`${prefix}.title`, { count: props.keys.length })
)

const review = computed(() => {
  const counts = { eligible: 0, skipped: 0, never: 0, expired: 0, revoked: 0 }
  for (const key of props.keys) {
    if (key.status === 'revoked') counts.revoked++
    else if (
      key.status === 'expired' ||
      Date.parse(key.expires_at) <= reviewedAt
    )
      counts.expired++
    else if (!key.expires_at) counts.never++
    else counts.eligible++
  }
  counts.skipped = props.keys.length - counts.eligible
  return counts
})

watch(
  () => props.busy,
  (busy) => {
    if (busy || (!props.result && !props.error)) return
    const target = props.result || props.stale ? closeButton : submitButton
    target.value?.$el?.focus()
  },
  { flush: 'post' }
)
</script>

<style>
:root:has(.layout-admin) .tenant-key-extension[data-drawer-panel] {
  --key-extension-lead-bg: #ebebee;
  --key-extension-info: #3b78d8;
  --key-extension-info-text: #2b5fa8;
  --key-extension-info-bg: #e8f0fd;
  --key-extension-error: #ac382b;
  width: min(620px, 100%);
  max-width: none;
  border-inline-start: 1px solid var(--sl-border-default);
  border-radius: 0;
  box-shadow:
    0 6px 20px rgb(23 24 28 / 10%),
    0 18px 48px rgb(23 24 28 / 8%);
}
:root[data-theme='dark'] .tenant-key-extension[data-drawer-panel] {
  --key-extension-lead-bg: #151619;
  --key-extension-info: #7fb0f5;
  --key-extension-info-text: var(--key-extension-info);
  --key-extension-info-bg: rgb(127 176 245 / 14%);
  --key-extension-error: #f2806f;
  box-shadow:
    0 8px 24px rgb(0 0 0 / 50%),
    0 20px 48px rgb(0 0 0 / 40%);
}
[role='dialog'] > :has(+ .tenant-key-extension) {
  background: rgb(23 24 28 / 38%);
}
:root[data-theme='dark'] [role='dialog'] > :has(+ .tenant-key-extension) {
  background: rgb(0 0 0 / 55%);
}
.tenant-key-extension [data-drawer-header] {
  gap: 10px;
  padding: 16px 20px;
}
.tenant-key-extension [data-drawer-header] h2 {
  display: block;
  width: fit-content;
  font-size: 15px;
  font-weight: 700;
  line-height: 1.3;
  white-space: normal;
}
.tenant-key-extension [data-drawer-header] button {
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
.tenant-key-extension [data-drawer-header] svg {
  width: 16px;
  height: 16px;
  flex: none;
}
.tenant-key-extension [data-drawer-header] h2 svg {
  display: inline-block;
  width: 14px;
  height: 14px;
  vertical-align: baseline;
}
.tenant-key-extension [data-drawer-body] {
  padding: 20px;
}
.tenant-key-extension [data-drawer-footer] {
  padding: 14px 20px;
}
.tenant-key-extension .key-extension-content {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.tenant-key-extension .key-extension-lead {
  padding: 10px 12px;
  border-inline-start: 3px solid var(--sl-accent);
  border-radius: 8px;
  background: var(--key-extension-lead-bg);
  color: var(--sl-text-primary);
  font-size: 13px;
  line-height: 1.55;
}
.tenant-key-extension .key-extension-options {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 10px;
  min-width: 0;
  margin-top: 14px;
}
.tenant-key-extension .key-extension-option {
  display: flex;
  align-items: flex-start;
  gap: 11px;
  padding: 11px 13px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 18px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-muted);
  cursor: pointer;
  font-size: 12px;
  line-height: 1.5;
}
.tenant-key-extension .key-extension-option strong {
  display: block;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.3;
}
.tenant-key-extension .key-extension-option:hover {
  background: var(--sl-bg-hover);
}
.tenant-key-extension .key-extension-option:has(:checked) {
  border-color: var(--sl-accent);
  background: var(--sl-brand-soft);
}
.tenant-key-extension .key-extension-option:has(:focus-visible),
.tenant-key-extension [data-drawer-header] button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}
.tenant-key-extension .key-extension-options:disabled .key-extension-option {
  cursor: default;
  opacity: 0.65;
}
.tenant-key-extension .key-extension-radio {
  position: relative;
  width: 16px;
  height: 16px;
  flex: none;
  margin-top: 2px;
  border: 1.5px solid var(--sl-border-strong);
  border-radius: 50%;
  background: var(--sl-bg-surface);
}
.tenant-key-extension :checked + .key-extension-radio {
  border-color: var(--sl-accent);
}
.tenant-key-extension :checked + .key-extension-radio::after {
  position: absolute;
  inset: 3px;
  border-radius: inherit;
  background: var(--sl-accent);
  content: '';
}
.tenant-key-extension .key-extension-preview {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid
    color-mix(in srgb, var(--key-extension-info) 22%, transparent);
  border-radius: 8px;
  background: var(--key-extension-info-bg);
  color: var(--key-extension-info-text);
  font-size: 12.5px;
  line-height: 1.55;
}
.tenant-key-extension .key-extension-preview svg {
  flex: none;
  margin-top: 2px;
  color: var(--key-extension-info);
}
.tenant-key-extension .key-extension-hint {
  color: var(--sl-text-muted);
  font-size: 11.5px;
  line-height: 1.5;
}
.tenant-key-extension .key-extension-skipped {
  display: grid;
  gap: 8px;
  color: var(--sl-text-secondary);
  font-size: 13px;
  overflow-wrap: anywhere;
}
.tenant-key-extension .key-extension-skipped li {
  padding: 8px 12px;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
}
.tenant-key-extension .key-extension-error {
  color: var(--key-extension-error);
  font-size: 13px;
}
.tenant-key-extension .key-extension-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
.tenant-key-extension .key-extension-actions [data-ui-button] {
  height: 34px;
  min-height: 34px;
  padding: 0 14px;
  border-radius: 6px;
  font-size: 12.5px;
  line-height: 1;
}
@media (max-width: 820px) {
  :root:has(.layout-admin) .tenant-key-extension[data-drawer-panel] {
    border-inline-start: 0;
  }
  .tenant-key-extension .key-extension-options {
    grid-template-columns: 1fr;
  }
  .tenant-key-extension .key-extension-actions {
    flex-direction: column-reverse;
  }
}
@media (max-width: 820px), (pointer: coarse) {
  .tenant-key-extension [data-drawer-header] button::after {
    position: absolute;
    inset: -7px;
    content: '';
  }
  .tenant-key-extension .key-extension-actions [data-ui-button] {
    min-height: 44px;
  }
}
</style>
