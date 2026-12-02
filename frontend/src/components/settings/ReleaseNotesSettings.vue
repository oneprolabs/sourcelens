<template>
  <ol class="release-timeline" role="list">
    <li v-for="release in releases" :key="release.version" class="release-item">
      <span
        class="release-marker"
        :class="{ 'release-marker-current': release.current }"
        aria-hidden="true"
      >
        <svg
          class="size-3"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path d="M3 12V4h8l10 10-8 8z" />
          <circle cx="7.5" cy="8.5" r="1" />
        </svg>
      </span>
      <div class="min-w-0">
        <h3 class="release-title">
          <span v-if="release.current" class="sr-only">
            {{ t('settings.releaseNotes.currentVersion') }}:
          </span>
          {{
            release.version === 'dev' ? 'SourceLens dev' : `v${release.version}`
          }}
          <span
            v-if="
              release.current && release.version !== 'dev' && release.summary
            "
            class="release-latest"
          >
            {{ t('settings.releaseNotes.latest') }}
          </span>
        </h3>
        <template v-if="release.date">
          <span class="sr-only"
            >{{ t('settings.releaseNotes.releaseDate') }}:</span
          >
          <time class="release-date" :datetime="release.date">{{
            release.date
          }}</time>
          <br />
        </template>
        <span class="release-summary">
          <span v-if="release.summaryType" class="sr-only">
            {{ t(`settings.releaseNotes.categories.${release.summaryType}`) }}:
          </span>
          <span
            v-if="release.summary?.audience === 'admin'"
            class="release-audience"
          >
            {{ t('settings.releaseNotes.adminOnly') }}
          </span>
          {{ release.summary?.text || t('settings.releaseNotes.empty') }}
        </span>
        <details v-if="release.moreCount" class="release-details">
          <summary>
            {{ t('settings.releaseNotes.moreChanges', release.moreCount) }}
            <ChevronDown class="size-3.5 shrink-0" aria-hidden="true" />
          </summary>
          <section
            v-for="group in release.groups"
            :key="group.type"
            class="release-group"
          >
            <h4>{{ t(`settings.releaseNotes.categories.${group.type}`) }}</h4>
            <ul class="list-disc space-y-1 pl-4">
              <li v-for="(entry, index) in group.entries" :key="index">
                <span
                  v-if="entry.audience === 'admin'"
                  class="release-audience"
                >
                  {{ t('settings.releaseNotes.adminOnly') }}
                </span>
                {{ entry.text }}
              </li>
            </ul>
          </section>
        </details>
      </div>
    </li>
  </ol>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronDown } from '@lucide/vue'
import manifest from '@/generated/release-notes.json'
import { useUserStore } from '@/store/user'
import { selectLocalizedReleaseTimeline } from '@/utils/releaseNotes'

const { locale, t } = useI18n()
const userStore = useUserStore()
const isAdmin = computed(() => userStore.userHasFeature('admin_console'))
const releases = computed(() =>
  selectLocalizedReleaseTimeline(manifest, locale.value, isAdmin.value)
)
</script>

<style scoped>
.release-timeline {
  --release-ink: #17181c;
  --release-muted: #6b6e77;
  --release-chip: #ececf0;
  --release-line: #dcdce1;
  --release-accent-ink: #4a68d8;
  display: grid;
  gap: 14px;
  color: var(--release-ink);
  font-family:
    Inter,
    'SF Pro Text',
    -apple-system,
    BlinkMacSystemFont,
    'PingFang SC',
    'HarmonyOS Sans SC',
    'Microsoft YaHei UI',
    'Microsoft YaHei',
    'Noto Sans SC',
    system-ui,
    sans-serif;
  font-size: 14px;
  line-height: 1.4;
}

:global(:root[data-theme='dark'] .release-timeline) {
  --release-ink: #ececef;
  --release-muted: #9c9fa9;
  --release-chip: #2c2e35;
  --release-line: #3a3c44;
  --release-accent-ink: #aebdfb;
}

.release-item {
  position: relative;
  display: grid;
  grid-template-columns: 22px minmax(0, 1fr);
  gap: 10px;
  padding-bottom: 14px;
  overflow-wrap: anywhere;
}

.release-item:not(:last-child)::before {
  position: absolute;
  inset: 22px auto 0 10.5px;
  width: 1px;
  background: var(--release-line);
  content: '';
}

.release-marker {
  display: grid;
  width: 22px;
  height: 22px;
  place-items: center;
  border-radius: 50%;
  background: var(--release-chip);
  color: var(--release-muted);
}

.release-marker-current,
.release-latest {
  background: var(--settings-accent-soft);
  color: var(--release-accent-ink);
}

.release-title {
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.4;
}

.release-latest {
  display: inline-flex;
  height: 22px;
  align-items: center;
  border-radius: 6px;
  padding-inline: 10px;
  font-size: 12px;
  font-weight: 400;
}

.release-date {
  color: var(--release-muted);
  font:
    400 10.5px / 1 'JetBrains Mono',
    ui-monospace,
    monospace;
}

.release-summary {
  color: var(--release-muted);
  font-size: 11.5px;
  line-height: 1.5;
}

.release-audience {
  display: inline-block;
  border-radius: 4px;
  padding: 0 4px;
  background: var(--release-chip);
  font-weight: 600;
}

.release-details {
  margin-top: 3px;
  color: var(--release-muted);
  font-size: 12px;
}

.release-details summary {
  display: flex;
  width: fit-content;
  min-height: 34px;
  align-items: center;
  gap: 6px;
  border-radius: 6px;
  color: var(--release-accent-ink);
  cursor: pointer;
  list-style: none;
}

.release-details summary::-webkit-details-marker {
  display: none;
}

.release-details summary:focus-visible {
  outline: 2px solid var(--settings-accent);
  outline-offset: 2px;
}

.release-details[open] summary svg {
  transform: rotate(180deg);
}

.release-group + .release-group {
  margin-top: 8px;
}

.release-group h4 {
  margin-bottom: 4px;
  color: var(--release-ink);
  font-weight: 600;
}

@media (max-width: 820px) {
  .release-latest {
    height: 20px;
    padding-inline: 9px;
    font-size: 11.5px;
  }
}

@media (max-width: 820px), (pointer: coarse) {
  .release-details summary {
    min-height: 44px;
  }
}
</style>
