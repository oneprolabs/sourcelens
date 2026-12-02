<template>
  <section class="space-y-3 border-t border-line pt-4">
    <div class="flex items-center justify-between gap-2">
      <h2 class="text-sm font-semibold text-theme">
        {{ t('settings.alertSubscriptions.title') }}
      </h2>
      <BaseButton
        type="button"
        variant="ghost"
        size="sm"
        :aria-disabled="pending"
        class="subscription-action"
        @click="load"
      >
        {{ t(loadFailed ? 'common.tryAgain' : 'common.refresh') }}
      </BaseButton>
    </div>
    <p class="text-xs text-theme-secondary">
      {{ t('settings.alertSubscriptions.description') }}
    </p>
    <p
      v-if="loadFailed || saveFailed"
      role="alert"
      class="break-words text-sm text-danger-700"
    >
      {{
        t(
          loadFailed
            ? 'settings.alertSubscriptions.loadFailed'
            : 'settings.alertSubscriptions.failed'
        )
      }}
    </p>
    <p v-if="loading" role="status" class="text-sm text-theme-secondary">
      {{ t('common.loading') }}
    </p>
    <ul
      v-if="rows.length"
      class="divide-y divide-line overflow-hidden rounded-xl border border-line"
    >
      <li
        v-for="rule in rows"
        :key="rule.uuid"
        class="flex flex-wrap items-center justify-between gap-3 px-4 py-3"
      >
        <span
          class="min-w-0 flex-1 basis-28 break-words text-sm font-medium text-theme"
          >{{ rule.name
          }}<span
            v-if="rule.topic"
            class="mt-1 block text-xs text-theme-secondary"
            >{{ rule.topic }}</span
          ></span
        >
        <BaseButton
          type="button"
          :variant="subscribed(rule) ? 'outline' : 'primary'"
          size="sm"
          class="subscription-action shrink-0"
          :aria-disabled="pending"
          @click="toggle(rule)"
        >
          {{
            t(
              subscribed(rule)
                ? 'settings.alertSubscriptions.unsubscribe'
                : 'settings.alertSubscriptions.subscribe'
            )
          }}
        </BaseButton>
      </li>
    </ul>
    <p
      v-else-if="!loading && !loadFailed"
      class="rounded-xl border border-line px-4 py-8 text-center text-sm text-theme-secondary"
    >
      {{ t('settings.alertSubscriptions.empty') }}
    </p>
  </section>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { personalAlertsApi } from '@/api/alerts'
import BaseButton from '@/components/ui/BaseButton.vue'

const { t } = useI18n()
const rules = ref([])
const subscriptions = ref([])
const loading = ref(false)
const loadFailed = ref(false)
const saveFailed = ref(false)
const saving = ref(false)
const pending = computed(() => loading.value || saving.value)
const rows = computed(() => {
  const result = new Map(rules.value.map((rule) => [rule.uuid, rule]))
  for (const item of subscriptions.value) {
    if (!result.has(item.rule_uuid))
      result.set(item.rule_uuid, { uuid: item.rule_uuid, name: item.rule_name })
  }
  return [...result.values()]
})

const subscribed = (rule) =>
  subscriptions.value.find((item) => item.rule_uuid === rule.uuid)

async function load() {
  if (pending.value) return
  loading.value = true
  loadFailed.value = false
  saveFailed.value = false
  try {
    ;[rules.value, subscriptions.value] = await Promise.all([
      personalAlertsApi.rules(),
      personalAlertsApi.subscriptions()
    ])
  } catch {
    loadFailed.value = true
  } finally {
    loading.value = false
  }
}

async function toggle(rule) {
  if (pending.value) return
  saving.value = true
  loadFailed.value = false
  saveFailed.value = false
  try {
    const existing = subscribed(rule)
    if (existing) {
      await personalAlertsApi.unsubscribe(existing.uuid)
      subscriptions.value = subscriptions.value.filter(
        (item) => item.uuid !== existing.uuid
      )
    } else {
      subscriptions.value.push(await personalAlertsApi.subscribe(rule.uuid))
    }
  } catch {
    saveFailed.value = true
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.subscription-action {
  min-height: 34px;
}

.subscription-action[aria-disabled='true'] {
  cursor: wait;
  opacity: 0.6;
}

@media (max-width: 820px), (any-pointer: coarse) {
  .subscription-action {
    min-height: 44px;
  }
}
</style>
