<template>
  <section class="space-y-3">
    <div class="flex items-center justify-between gap-2">
      <h2 class="text-sm font-semibold text-theme">
        {{ t('alertManagement.unified.destinations') }}
      </h2>
      <BaseButton
        type="button"
        size="sm"
        variant="outline"
        :disabled="!channels.length"
        @click="add"
        >{{ t('alertManagement.unified.addDestination') }}</BaseButton
      >
    </div>
    <p v-if="!channels.length" class="text-sm text-theme-secondary">
      {{ t('alertManagement.unified.noChannels') }}
      <router-link
        :to="
          route.path.startsWith('/management/platform/')
            ? '/management/platform/notifications/channels'
            : '/management/notifier/channels'
        "
        class="text-primary-600 underline"
        >{{ t('notificationManagement.channels.menuTitle') }}</router-link
      >
    </p>
    <div v-if="channels.length" class="channel-cards">
      <button
        v-for="channel in channels"
        :key="channel.uuid"
        type="button"
        class="channel-card"
        :class="{ 'is-selected': selected(channel.uuid) }"
        :aria-pressed="selected(channel.uuid)"
        @click="toggle(channel.uuid)"
      >
        <span class="channel-card-check" aria-hidden="true"
          ><Check v-if="selected(channel.uuid)" :size="12"
        /></span>
        <span class="channel-card-copy">
          <span>{{ channel.name }}</span>
          <span>{{ notificationTargetLabel(channel.channel_type, t) }}</span>
          <span v-if="disabledCount(channel.uuid)">{{
            t('alertManagement.unified.channelEnabledCount', {
              enabled: enabledCount(channel.uuid),
              total: channelCount(channel.uuid)
            })
          }}</span>
        </span>
      </button>
    </div>
    <p
      v-if="!modelValue.some((item) => item.channel_uuid)"
      class="text-sm text-theme-muted"
    >
      {{ t('alertManagement.unified.noDestinations') }}
    </p>
    <template v-for="(item, index) in modelValue" :key="item.uuid || index">
      <fieldset
        v-if="item.channel_uuid || item.uuid"
        class="space-y-3 rounded-lg border border-line p-3"
      >
        <legend class="px-1 text-sm text-theme-secondary">
          {{
            t('alertManagement.unified.destinationNumber', {
              number: index + 1
            })
          }}
        </legend>

        <BaseSelect
          :label="t('alertManagement.rules.channel')"
          :model-value="item.channel_uuid"
          required
          @update:model-value="change(index, 'channel_uuid', $event)"
        >
          <option value="" disabled>
            {{ t('alertManagement.rules.channelPlaceholder') }}
          </option>
          <option
            v-if="
              item.channel_uuid &&
              !channels.some((channel) => channel.uuid === item.channel_uuid)
            "
            :value="item.channel_uuid"
            disabled
          >
            {{ t('alertManagement.rules.unavailableChannel') }}
          </option>
          <option
            v-for="channel in channels"
            :key="channel.uuid"
            :value="channel.uuid"
          >
            {{ channel.name }} ({{
              notificationTargetLabel(channel.channel_type, t)
            }})
          </option>
        </BaseSelect>

        <template
          v-if="
            channels.find((channel) => channel.uuid === item.channel_uuid)
              ?.channel_type === 'email'
          "
        >
          <label class="block text-sm font-medium text-theme">
            {{ t('alertManagement.rules.emailRecipients') }}
            <textarea
              :value="item.email_recipients"
              rows="2"
              class="mt-1 block w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-theme shadow-sm focus:border-primary-500 focus:outline-none focus:ring-2 focus:ring-primary-500/20"
              :placeholder="
                t('alertManagement.rules.emailRecipientsPlaceholder')
              "
              @input="change(index, 'email_recipients', $event.target.value)"
            />
          </label>
        </template>
        <details class="rounded-lg bg-surface-sunken p-3">
          <summary class="cursor-pointer text-xs text-theme-secondary">
            {{ t('alertManagement.unified.channelOptions') }}
          </summary>
          <div class="mt-3 space-y-3">
            <BaseInput
              :model-value="item.name"
              :label="t('alertManagement.rules.name')"
              @update:model-value="change(index, 'name', $event)"
            />
            <BaseSelect
              :label="t('alertManagement.diagnosis.language')"
              :model-value="item.language || 'en-US'"
              @update:model-value="change(index, 'language', $event)"
            >
              <option value="zh-CN">简体中文</option>
              <option value="en-US">English</option>
              <option value="es">Español</option>
            </BaseSelect>
            <template
              v-if="
                channels.find((channel) => channel.uuid === item.channel_uuid)
                  ?.channel_type === 'email'
              "
            >
              <AlertScopeSelect
                :model-value="item.users"
                :options="users"
                :label="t('alertManagement.unified.users')"
                @update:model-value="change(index, 'users', $event)"
              />
              <AlertScopeSelect
                :model-value="item.groups"
                :options="groups"
                :label="t('alertManagement.unified.groups')"
                @update:model-value="change(index, 'groups', $event)"
              />
            </template>
            <label class="flex items-center gap-2 text-sm"
              ><BaseCheckbox
                :model-value="item.enabled"
                @change="change(index, 'enabled', $event)"
              />{{ t('alertManagement.rules.enabled') }}</label
            >
          </div>
        </details>
        <div class="flex justify-end">
          <BaseButton
            type="button"
            variant="outline"
            size="sm"
            @click="remove(index)"
            >{{ t('common.delete') }}</BaseButton
          >
        </div>
      </fieldset>
    </template>
  </section>
</template>
<script setup>
import { useRoute } from 'vue-router'
import { watch } from 'vue'
import { Check } from '@lucide/vue'
import BaseCheckbox from '@/components/ui/BaseCheckbox.vue'
import { notificationTargetLabel } from '@/admin/utils/notificationTargets'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import { useI18n } from 'vue-i18n'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import AlertScopeSelect from './AlertScopeSelect.vue'
import { createAlertDestination, toggleAlertChannel } from './alertOptions'
const route = useRoute()
const props = defineProps({
  modelValue: { type: Array, required: true },
  channels: { type: Array, required: true },
  users: { type: Array, required: true },
  groups: { type: Array, required: true },
  show: Boolean
})
const emit = defineEmits(['update:modelValue'])
const { t, locale } = useI18n()
const removed = new Map()
watch(
  () => props.show,
  () => removed.clear()
)
function selected(uuid) {
  return props.modelValue.some((row) => row.channel_uuid === uuid)
}
function channelCount(uuid) {
  return props.modelValue.filter((row) => row.channel_uuid === uuid).length
}
function enabledCount(uuid) {
  return props.modelValue.filter(
    (row) => row.channel_uuid === uuid && row.enabled
  ).length
}
function disabledCount(uuid) {
  return channelCount(uuid) - enabledCount(uuid)
}
function toggle(uuid) {
  if (selected(uuid)) {
    removed.set(
      uuid,
      props.modelValue.flatMap((row, index) =>
        row.channel_uuid === uuid ? [{ index, row }] : []
      )
    )
  }
  const next = toggleAlertChannel(
    props.modelValue,
    uuid,
    locale.value,
    removed.get(uuid)
  )
  if (next.some((row) => row.channel_uuid === uuid)) removed.delete(uuid)
  emit('update:modelValue', next)
}
function change(index, key, value) {
  if (key === 'channel_uuid') {
    removed.delete(props.modelValue[index].channel_uuid)
    removed.delete(value)
  }
  emit(
    'update:modelValue',
    props.modelValue.map((row, position) =>
      position === index ? { ...row, [key]: value } : row
    )
  )
}
function add() {
  removed.delete(props.channels[0].uuid)
  const blank = props.modelValue.findIndex((row) => !row.channel_uuid)
  if (blank !== -1) {
    change(blank, 'channel_uuid', props.channels[0].uuid)
    return
  }
  emit('update:modelValue', [
    ...props.modelValue,
    {
      ...createAlertDestination(locale.value),
      channel_uuid: props.channels[0].uuid
    }
  ])
}
function remove(index) {
  removed.delete(props.modelValue[index].channel_uuid)
  emit(
    'update:modelValue',
    props.modelValue.filter((_, position) => position !== index)
  )
}
</script>

<style scoped>
.channel-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 190px), 1fr));
  gap: 10px;
}
.channel-card {
  display: flex;
  min-width: 0;
  min-height: 58px;
  align-items: flex-start;
  gap: 10px;
  padding: 11px 12px;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  color: var(--sl-text-secondary);
  background: var(--sl-bg-surface);
  text-align: left;
}
.channel-card.is-selected {
  border-color: var(--sl-brand-strong);
  background: var(--sl-brand-soft);
}
.channel-card:focus-visible {
  outline: 2px solid var(--sl-brand-strong);
  outline-offset: 2px;
}
.channel-card-check {
  display: grid;
  flex: none;
  width: 17px;
  height: 17px;
  place-items: center;
  border: 1px solid var(--sl-border-default);
  border-radius: 4px;
}
.is-selected .channel-card-check {
  border-color: var(--sl-brand-strong);
  color: white;
  background: var(--sl-brand-strong);
}
.channel-card-copy {
  display: flex;
  min-width: 0;
  flex-direction: column;
  overflow-wrap: anywhere;
  font-size: 12px;
  line-height: 17px;
}
.channel-card-copy span:first-child {
  font-weight: 600;
}
.channel-card-copy span:last-child {
  color: var(--sl-text-muted);
}
</style>
