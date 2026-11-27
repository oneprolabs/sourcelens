<template>
  <div class="space-y-5">
    <div class="flex items-start gap-2.5">
      <span
        class="release-marker flex size-[22px] shrink-0 items-center justify-center rounded-full"
        aria-hidden="true"
      >
        <Tag class="size-3" />
      </span>
      <div class="min-w-0 break-words">
        <h3 class="text-[13px] font-semibold leading-[1.4] text-theme">
          <span class="sr-only"
            >{{ t('settings.releaseNotes.currentVersion') }}:
          </span>
          SourceLens {{ manifest.version }}
        </h3>
        <p
          v-if="manifest.releaseDate"
          class="mt-1 font-mono text-[11px] text-theme-muted"
        >
          <span class="sr-only"
            >{{ t('settings.releaseNotes.releaseDate') }}:
          </span>
          <time :datetime="manifest.releaseDate">{{
            manifest.releaseDate
          }}</time>
        </p>
      </div>
    </div>

    <div v-if="groups.length" class="space-y-5">
      <section
        v-for="group in groups"
        :key="group.type"
        :aria-labelledby="`release-notes-${group.type}`"
      >
        <div class="mb-2 flex items-center justify-between gap-3">
          <h3
            :id="`release-notes-${group.type}`"
            class="inline-flex rounded-md px-2 py-1 text-xs font-semibold"
            :class="categoryStyles[group.type].badge"
          >
            {{ t(`settings.releaseNotes.categories.${group.type}`) }}
          </h3>
          <span class="text-xs text-theme-muted">
            {{
              t('settings.releaseNotes.entryCount', {
                count: group.entries.length
              })
            }}
          </span>
        </div>
        <ul class="space-y-2">
          <li
            v-for="(entry, index) in group.entries"
            :key="`${group.type}-${entry.audience}-${index}`"
            class="break-words border-l-2 bg-surface py-2 pl-3 pr-2 text-sm leading-6 text-theme-secondary"
            :class="categoryStyles[group.type].border"
          >
            <span class="sr-only">
              {{ t(`settings.releaseNotes.categories.${group.type}`) }}:
            </span>
            <span
              v-if="entry.audience === 'admin'"
              class="mr-2 inline-flex rounded bg-gray-100 px-1.5 py-0.5 text-xs font-medium text-gray-600"
            >
              {{ t('settings.releaseNotes.adminOnly') }}
            </span>
            {{ entry.text }}
          </li>
        </ul>
      </section>
    </div>

    <p
      v-else
      class="rounded-xl border border-dashed border-line px-4 py-8 text-center text-sm text-theme-muted"
    >
      {{ t('settings.releaseNotes.empty') }}
    </p>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { Tag } from '@lucide/vue'

import manifest from '@/generated/release-notes.json'
import { useUserStore } from '@/store/user'
import { selectLocalizedReleaseNotes } from '@/utils/releaseNotes'

const { locale, t } = useI18n()
const userStore = useUserStore()
const isAdmin = computed(() => userStore.userHasFeature('admin_console'))

const categoryStyles = {
  feature: {
    badge: 'bg-emerald-50 text-emerald-700',
    border: 'border-emerald-300'
  },
  improvement: {
    badge: 'bg-blue-50 text-blue-700',
    border: 'border-blue-300'
  },
  fix: {
    badge: 'bg-amber-50 text-amber-700',
    border: 'border-amber-300'
  }
}

const groups = computed(() =>
  selectLocalizedReleaseNotes(manifest, locale.value, isAdmin.value)
)
</script>

<style scoped>
.release-marker {
  background: var(--settings-accent-soft);
  color: var(--settings-accent);
}
</style>
