<template>
  <router-link
    :to="`/lens/qa/${item.token}`"
    :aria-labelledby="`public-qa-title-${item.token}`"
    class="shared-qa-card flex min-w-0 flex-col gap-2 rounded-[18px] border px-4 py-3.5 text-sm/[1.4] no-underline min-[821px]:rounded-[16px]"
  >
    <div
      :id="`public-qa-title-${item.token}`"
      class="shared-qa-title line-clamp-2 break-words text-sm font-semibold leading-[1.5]"
    >
      {{ item.title }}
    </div>
    <p
      v-if="item.answer_snippet"
      :lang="answerLang"
      class="shared-qa-snippet line-clamp-2 break-words text-[12.5px] leading-[1.7]"
    >
      {{ item.answer_snippet }}
    </p>
    <p v-if="languageMismatch" class="text-xs">
      {{
        t('lens.qa.contentLanguageNotice', { language: contentLanguageLabel })
      }}
    </p>
    <div
      class="shared-qa-meta mt-auto flex min-h-[22px] flex-wrap items-center gap-x-2 gap-y-1 text-[11px]/none"
    >
      <time
        v-if="item.published_at"
        :datetime="item.published_at"
        :title="formatDate(item.published_at, 'yyyy-MM-dd HH:mm')"
      >
        {{ formatRelativeTime(item.published_at, locale) }}
      </time>
      <span class="inline-flex items-center gap-2">
        <span v-if="item.published_at" aria-hidden="true">·</span>
        {{ t('lens.qa.viewCount', { count: item.view_count }) }}
      </span>
    </div>
  </router-link>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { toAnswerLocale, toDocumentLang } from '@/utils/documentLang'
import { formatDate } from '@/utils/formatting'
import { formatRelativeTime } from '@/utils/timezone'

const props = defineProps({ item: { type: Object, required: true } })

const { t, locale } = useI18n()
const contentLanguageKey = computed(() =>
  toAnswerLocale(props.item.content_language)
)
const answerLang = computed(() =>
  contentLanguageKey.value
    ? toDocumentLang(contentLanguageKey.value)
    : undefined
)
const contentLanguageLabel = computed(() =>
  t(`settings.preferences.languages.${contentLanguageKey.value}`)
)
const languageMismatch = computed(
  () =>
    Boolean(contentLanguageKey.value) &&
    contentLanguageKey.value !== locale.value
)
</script>

<style scoped>
.shared-qa-card {
  background: var(--qa-panel);
  border-color: var(--qa-line);
  color: var(--qa-muted);
  box-shadow: var(--qa-card-shadow);
}
.shared-qa-title {
  color: var(--qa-text);
}
.shared-qa-title,
.shared-qa-snippet {
  font-family:
    'Inter',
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
  letter-spacing: 0.07px;
}
.shared-qa-meta {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
}
.shared-qa-card:hover {
  border-color: var(--qa-accent);
}
.shared-qa-card:focus-visible {
  outline: 2px solid var(--qa-focus);
  outline-offset: 2px;
}
@media (min-width: 821px) {
  .shared-qa-card {
    box-shadow: none;
  }
}
</style>
