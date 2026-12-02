<template>
  <div
    v-if="mode === 'flyout' && isVisible"
    ref="switcherRef"
    class="assistant-switcher-flyout"
    @mouseenter="open = true"
    @mouseleave="open = false"
  >
    <button
      type="button"
      class="assistant-switcher-flyout-trigger sl-dropdown-trigger"
      :class="{ 'assistant-switcher-flyout-trigger-open': open }"
      :aria-label="t('settings.modal.allAssistants')"
      @click="toggleOpen"
    >
      <span class="assistant-switcher-flyout-trigger-label">
        {{ t('settings.modal.allAssistants') }}
      </span>
      <svg
        class="assistant-switcher-flyout-trigger-chevron"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2.5"
        aria-hidden="true"
      >
        <path d="m9 6 6 6-6 6" stroke-linecap="round" stroke-linejoin="round" />
      </svg>
    </button>

    <Transition
      enter-active-class="transition ease-out duration-100"
      enter-from-class="transform opacity-0 translate-x-1 scale-[0.98]"
      enter-to-class="transform opacity-100 translate-x-0 scale-100"
      leave-active-class="transition ease-in duration-75"
      leave-from-class="transform opacity-100 translate-x-0 scale-100"
      leave-to-class="transform opacity-0 translate-x-1 scale-[0.98]"
    >
      <div
        v-if="open"
        class="assistant-switcher-flyout-panel sl-dropdown-panel"
      >
        <div class="assistant-switcher-flyout-panel-head">
          <div class="assistant-switcher-flyout-panel-title">
            {{ t('settings.modal.allAssistants') }}
          </div>
          <div v-if="!loading" class="assistant-switcher-flyout-panel-subtitle">
            {{ assistants.length }}
          </div>
        </div>

        <div v-if="loading" class="assistant-switcher-empty">
          {{ t('settings.modal.assistantLoading') }}
        </div>

        <div
          v-else
          class="assistant-switcher-flyout-grid"
          :style="flyoutGridStyle"
        >
          <button
            v-for="assistant in sortedAssistants"
            :key="assistant.uuid"
            type="button"
            class="assistant-switcher-flyout-item sl-dropdown-item sl-dropdown-list-item"
            :class="
              assistant.slug === currentAssistantSlug
                ? 'assistant-switcher-flyout-item-active'
                : ''
            "
            :title="assistant.name || assistant.slug"
            :aria-label="assistant.name || assistant.slug"
            :disabled="
              Boolean(switchingSlug) && switchingSlug !== assistant.slug
            "
            @click="selectAssistant(assistant.slug)"
          >
            <span
              class="assistant-switcher-flyout-avatar"
              :class="assistantToneClass(assistant)"
            >
              {{ assistantInitial(assistant) }}
            </span>
            <span class="min-w-0 flex-1 truncate text-left text-sm font-medium">
              {{ assistant.name || assistant.slug }}
            </span>
            <svg
              v-if="switchingSlug === assistant.slug"
              class="assistant-switcher-flyout-spinner"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2.5"
              aria-hidden="true"
            >
              <path
                d="M21 12a9 9 0 1 1-3-6.7"
                stroke-linecap="round"
                stroke-linejoin="round"
              />
            </svg>
            <svg
              v-else-if="assistant.slug === currentAssistantSlug"
              class="assistant-switcher-flyout-check"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2.75"
              aria-hidden="true"
            >
              <path
                d="M20 6 9 17l-5-5"
                stroke-linecap="round"
                stroke-linejoin="round"
              />
            </svg>
          </button>
        </div>
      </div>
    </Transition>
  </div>

  <div
    v-if="mode === 'embedded' && isVisible"
    class="assistant-switcher-embedded"
  >
    <div v-if="loading" class="assistant-switcher-empty">
      {{ t('settings.modal.assistantLoading') }}
    </div>
    <div v-else-if="!assistants.length" class="assistant-switcher-empty">
      {{ t('settings.modal.assistantEmpty') }}
    </div>
    <div v-else class="assistant-switcher-embedded-list">
      <button
        v-for="assistant in filteredAssistants"
        :key="assistant.uuid"
        type="button"
        class="assistant-switcher-embedded-item"
        :class="
          assistant.slug === currentAssistantSlug
            ? 'assistant-switcher-embedded-item-active'
            : ''
        "
        :title="assistant.name || assistant.slug"
        :aria-label="assistant.name || assistant.slug"
        :disabled="Boolean(switchingSlug) && switchingSlug !== assistant.slug"
        @click="selectAssistant(assistant.slug)"
      >
        <span class="assistant-switcher-embedded-avatar">
          {{ assistantInitial(assistant) }}
        </span>
        <span class="sr-only">{{ assistant.name || assistant.slug }}</span>
        <svg
          v-if="assistant.slug === currentAssistantSlug"
          class="assistant-switcher-embedded-check"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2.75"
          aria-hidden="true"
        >
          <path
            d="M20 6 9 17l-5-5"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
        </svg>
        <svg
          v-else
          class="assistant-switcher-embedded-arrow"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2.5"
          aria-hidden="true"
        >
          <path
            d="m10 6 6 6-6 6"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
        </svg>
      </button>
    </div>
  </div>

  <div
    v-if="['floating', 'menu', 'header'].includes(mode) && isVisible"
    class="relative"
    :class="{
      'assistant-switcher-header': mode === 'header',
      'assistant-switcher-header-with-detail': mode === 'header' && headerDetail
    }"
    ref="switcherRef"
    @keydown.esc="closeFromKeyboard"
  >
    <button
      v-if="mode === 'header'"
      type="button"
      class="assistant-switcher-header-trigger sl-dropdown-trigger"
      :class="open ? 'assistant-switcher-header-trigger-open' : ''"
      :aria-label="`${t('settings.modal.switchAssistantTitle')}: ${currentAssistantLabel}`"
      :aria-description="headerAccessibleDescription || undefined"
      :aria-expanded="open"
      :title="currentAssistantDescription || currentAssistantLabel"
      @click="toggleOpen"
    >
      <span class="assistant-switcher-header-copy">
        <span class="assistant-switcher-header-face">
          <span class="assistant-switcher-header-name">
            {{ currentAssistantLabel }}
          </span>
          <svg
            class="assistant-switcher-header-chevron"
            :class="{ 'rotate-180': open }"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2.5"
            aria-hidden="true"
          >
            <path
              d="m6 9 6 6 6-6"
              stroke-linecap="round"
              stroke-linejoin="round"
            />
          </svg>
        </span>
        <span v-if="headerDetail" class="assistant-switcher-header-detail">
          {{ headerDetail }}
        </span>
      </span>
    </button>

    <button
      v-else
      type="button"
      class="assistant-switcher-trigger sl-dropdown-trigger"
      :class="[
        mode === 'menu' ? 'assistant-switcher-trigger-menu' : '',
        open ? 'assistant-switcher-trigger-open' : '',
        compact
          ? 'assistant-switcher-trigger-compact sl-dropdown-icon-trigger'
          : ''
      ]"
      :aria-label="t('settings.modal.switchAssistantTitle')"
      :aria-expanded="open"
      @click="toggleOpen"
    >
      <div class="assistant-switcher-mark-wrap">
        <div class="assistant-switcher-mark">
          <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
            <path
              d="M12 2a10 10 0 0 0-8.66 15l-1.2 3.73a1 1 0 0 0 1.27 1.27L7.14 20A10 10 0 1 0 12 2Z"
            />
          </svg>
        </div>
        <span
          v-if="compact && assistants.length > 1"
          class="assistant-switcher-mark-badge"
        >
          {{ assistants.length }}
        </span>
      </div>
      <span
        v-if="!compact"
        class="min-w-0 flex-1 truncate text-sm font-semibold text-theme"
      >
        {{ currentAssistantLabel }}
      </span>
      <div v-if="!compact" class="assistant-switcher-count">
        {{ assistants.length }}
      </div>
      <svg
        v-if="!compact"
        class="assistant-switcher-chevron h-4 w-4 shrink-0 text-theme-muted transition-transform"
        :class="{ 'rotate-180': open }"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2.5"
        aria-hidden="true"
      >
        <path d="m6 9 6 6 6-6" stroke-linecap="round" stroke-linejoin="round" />
      </svg>
    </button>

    <Transition
      enter-active-class="transition ease-out duration-100"
      enter-from-class="transform opacity-0 translate-y-1 scale-95"
      enter-to-class="transform opacity-100 translate-y-0 scale-100"
      leave-active-class="transition ease-in duration-75"
      leave-from-class="transform opacity-100 translate-y-0 scale-100"
      leave-to-class="transform opacity-0 translate-y-1 scale-95"
    >
      <div
        v-if="open"
        class="assistant-switcher-panel sl-dropdown-panel"
        :class="mode === 'header' ? 'assistant-switcher-panel-down' : ''"
      >
        <div v-if="mode !== 'header'" class="assistant-switcher-head">
          <div class="assistant-switcher-title">
            {{ t('settings.modal.switchAssistantTitle') }}
          </div>
          <div class="assistant-switcher-desc">
            {{ t('settings.modal.switchAssistantDesc') }}
          </div>
        </div>

        <div v-if="loading" class="assistant-switcher-empty">
          {{ t('settings.modal.assistantLoading') }}
        </div>
        <div v-else-if="!assistants.length" class="assistant-switcher-empty">
          {{ t('settings.modal.assistantEmpty') }}
        </div>
        <div v-else class="assistant-switcher-list">
          <div
            v-if="assistants.length > (mode === 'header' ? 6 : 2)"
            class="assistant-switcher-search"
          >
            <Search
              v-if="mode === 'header'"
              class="assistant-switcher-search-icon"
              :size="15"
              aria-hidden="true"
            />
            <input
              v-model="query"
              type="search"
              name="assistant-search"
              autocomplete="off"
              inputmode="search"
              autocapitalize="none"
              spellcheck="false"
              class="assistant-switcher-input"
              :aria-label="t('lens.chat.searchParticipatingAssistants')"
              :placeholder="t('lens.chat.searchParticipatingAssistants')"
            />
          </div>
          <div class="assistant-switcher-results">
            <p
              v-if="!showSmartCollaboration && !filteredAssistants.length"
              class="assistant-switcher-empty"
              role="status"
            >
              {{ t('lens.chat.participatingAssistantsEmpty') }}
            </p>
            <button
              v-if="showSmartCollaboration"
              type="button"
              class="assistant-switcher-item assistant-switcher-item-smart sl-dropdown-item sl-dropdown-list-item"
              :class="
                isSmartCollaboration ? 'assistant-switcher-item-active' : ''
              "
              :aria-current="isSmartCollaboration ? 'page' : undefined"
              @click="selectSmartCollaboration"
            >
              <span
                class="assistant-switcher-item-avatar assistant-tone-violet"
                aria-hidden="true"
              >
                ✦
              </span>
              <span class="min-w-0 flex-1 text-left">
                <span class="block truncate font-medium">
                  {{ t('lens.chat.smartCollaboration') }}
                  <span
                    class="ml-1 inline-flex items-center rounded-full bg-amber-100 px-1.5 py-0.5 align-middle text-[10px] font-semibold uppercase tracking-wide text-amber-700"
                  >
                    {{ t('lens.chat.smartCollaborationBeta') }}
                  </span>
                </span>
                <span class="assistant-switcher-item-description">
                  {{ t('lens.chat.smartCollaborationDescription') }}
                </span>
              </span>
              <Check
                v-if="mode === 'header' && isSmartCollaboration"
                class="assistant-switcher-current-mark"
                :size="14"
                aria-hidden="true"
              />
            </button>
            <button
              v-for="assistant in filteredAssistants"
              :key="assistant.uuid"
              type="button"
              class="assistant-switcher-item sl-dropdown-item sl-dropdown-list-item"
              :class="
                assistant.slug === currentAssistantSlug
                  ? 'assistant-switcher-item-active'
                  : ''
              "
              :aria-current="
                assistant.slug === currentAssistantSlug ? 'page' : undefined
              "
              @click="selectAssistant(assistant.slug)"
            >
              <span
                class="assistant-switcher-item-avatar"
                :class="assistantToneClass(assistant)"
                aria-hidden="true"
              >
                {{ assistantInitial(assistant) }}
              </span>
              <span class="min-w-0 flex-1">
                <span
                  class="assistant-switcher-item-name font-medium"
                  :title="assistant.name || assistant.slug"
                >
                  {{ assistant.name || assistant.slug }}
                </span>
                <span
                  v-if="assistant.description?.trim()"
                  class="assistant-switcher-item-description"
                  :title="assistant.description"
                >
                  {{ assistant.description }}
                </span>
              </span>
              <Check
                v-if="
                  mode === 'header' && assistant.slug === currentAssistantSlug
                "
                class="assistant-switcher-current-mark"
                :size="14"
                aria-hidden="true"
              />
              <span
                v-if="
                  mode === 'header' &&
                  ['public', 'tenant', 'private'].includes(assistant.visibility)
                "
                class="assistant-switcher-visibility"
                :class="{
                  'assistant-switcher-visibility-public':
                    assistant.visibility === 'public'
                }"
                :title="
                  t(
                    `lensAdmin.assistantList.visibility.${assistant.visibility}`
                  )
                "
              >
                {{
                  t(
                    `lensAdmin.assistantList.visibility.${assistant.visibility}`
                  )
                }}
              </span>
              <span
                v-else-if="
                  mode !== 'header' && assistant.slug === currentAssistantSlug
                "
                class="assistant-switcher-pill"
              >
                {{ t('common.current') }}
              </span>
            </button>
          </div>
        </div>
      </div>
    </Transition>
  </div>
</template>

<script setup>
import { Check, Search } from '@lucide/vue'
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { useLensStore } from '@/store/lens'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const lensStore = useLensStore()

defineProps({
  mode: {
    type: String,
    default: 'floating',
    validator: (value) =>
      ['floating', 'menu', 'embedded', 'flyout', 'header'].includes(value)
  },
  compact: {
    type: Boolean,
    default: false
  }
})

const open = ref(false)
const query = ref('')
const switchingSlug = ref('')
const switchingStartedAt = ref(0)
const switchingTimer = ref(null)
const switcherRef = ref(null)
let openedFrom = null
const flyoutGridStyle = computed(() => {
  const count = sortedAssistants.value.length
  if (count <= 4) {
    return { gridTemplateColumns: 'repeat(1, minmax(0, 1fr))' }
  }
  if (count <= 12) {
    return { gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }
  }
  return { gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }
})

const assistants = computed(() => lensStore.activeAssistants)
const loading = computed(() => lensStore.loading)
const currentAssistantSlug = computed(() => route.params.slug || '')
const isSmartCollaboration = computed(() => route.name === 'LensSmartChat')
const currentAssistant = computed(() =>
  lensStore.assistants.find((item) => item.slug === currentAssistantSlug.value)
)

const currentAssistantLabel = computed(() => {
  if (isSmartCollaboration.value) return t('lens.chat.smartCollaboration')
  return (
    currentAssistant.value?.name ||
    currentAssistant.value?.slug ||
    t('settings.modal.assistantFallback')
  )
})

const headerDetail = computed(() => {
  if (isSmartCollaboration.value || !currentAssistant.value?.slug) return ''
  const { slug, visibility } = currentAssistant.value
  if (!['public', 'tenant', 'private'].includes(visibility)) return slug
  return `${t(`lensAdmin.assistantList.visibility.${visibility}`)} · ${slug}`
})
const currentAssistantDescription = computed(
  () => currentAssistant.value?.description?.trim() || ''
)
const headerAccessibleDescription = computed(() =>
  [headerDetail.value, currentAssistantDescription.value]
    .filter(Boolean)
    .join('. ')
)

function assistantInitial(assistant) {
  const label = (assistant?.name || assistant?.slug || '').trim()
  return label.charAt(0).toUpperCase() || 'P'
}

function assistantToneClass(assistant) {
  const tones = [
    'assistant-tone-sky',
    'assistant-tone-emerald',
    'assistant-tone-violet',
    'assistant-tone-amber',
    'assistant-tone-rose',
    'assistant-tone-cyan',
    'assistant-tone-indigo',
    'assistant-tone-fuchsia'
  ]
  const key = (assistant?.slug || assistant?.name || '').trim()
  const hash = [...key].reduce(
    (acc, char) => (acc * 33 + char.charCodeAt(0)) % tones.length,
    0
  )
  return tones[hash]
}

const assistantCollator = new Intl.Collator(
  ['zh-Hans-u-co-pinyin', 'zh-Hans', 'en'],
  {
    sensitivity: 'base',
    numeric: true
  }
)

const sortedAssistants = computed(() =>
  [...assistants.value].sort((left, right) => {
    const leftName = left.name || left.slug || ''
    const rightName = right.name || right.slug || ''
    return assistantCollator.compare(leftName, rightName)
  })
)

const searchTerm = computed(() => query.value.trim().toLowerCase())
const showSmartCollaboration = computed(() =>
  t('lens.chat.smartCollaboration').toLowerCase().includes(searchTerm.value)
)

const filteredAssistants = computed(() => {
  const term = searchTerm.value
  if (!term) return assistants.value
  return assistants.value.filter((assistant) =>
    [assistant.name, assistant.slug]
      .filter(Boolean)
      .some((value) => String(value).toLowerCase().includes(term))
  )
})

const isVisible = computed(() => assistants.value.length > 0)

const toggleOpen = () => {
  openedFrom = null
  if (!open.value) query.value = ''
  open.value = !open.value
}

async function openFrom(trigger) {
  openedFrom = trigger
  if (!open.value) query.value = ''
  open.value = true
  await nextTick()
  switcherRef.value
    ?.querySelector('.assistant-switcher-input, .assistant-switcher-item')
    ?.focus()
}

function closeFromKeyboard(event) {
  if (!open.value) return
  event.stopPropagation()
  event.preventDefault()
  closeAndRestoreFocus()
}

function closeAndRestoreFocus() {
  open.value = false
  const trigger = openedFrom || switcherRef.value?.querySelector('button')
  openedFrom = null
  trigger?.focus({ preventScroll: true })
}

defineExpose({ openFrom, isOpen: open })

function clearSwitchingState(delay = 0) {
  if (switchingTimer.value) {
    window.clearTimeout(switchingTimer.value)
    switchingTimer.value = null
  }
  const elapsed = Date.now() - switchingStartedAt.value
  const remain = Math.max(delay, 220 - elapsed)
  switchingTimer.value = window.setTimeout(() => {
    switchingSlug.value = ''
    switchingStartedAt.value = 0
    switchingTimer.value = null
  }, remain)
}

const selectAssistant = async (slug) => {
  if (!slug) return
  closeAndRestoreFocus()
  if (slug === currentAssistantSlug.value) return
  switchingSlug.value = slug
  switchingStartedAt.value = Date.now()
  try {
    await router.push(`/lens/assistants/${slug}/chat`)
  } catch {
    clearSwitchingState(0)
  }
}

const selectSmartCollaboration = async () => {
  closeAndRestoreFocus()
  if (isSmartCollaboration.value) return
  await router.push('/lens/chat')
}

const handleClickOutside = (event) => {
  if (switcherRef.value && !switcherRef.value.contains(event.target)) {
    open.value = false
    openedFrom = null
  }
}

watch(
  () => route.params.slug,
  (nextSlug) => {
    if (switchingSlug.value && nextSlug === switchingSlug.value) {
      clearSwitchingState()
    }
  }
)

const ensureAssistants = async () => {
  if (assistants.value.length > 0) return
  await lensStore.loadAssistants().catch(() => {})
}

onMounted(() => {
  document.addEventListener('click', handleClickOutside)
  void ensureAssistants()
})

onUnmounted(() => {
  document.removeEventListener('click', handleClickOutside)
  if (switchingTimer.value) {
    window.clearTimeout(switchingTimer.value)
  }
})
</script>

<style scoped>
.assistant-switcher-trigger {
  @apply flex w-full items-center gap-2 rounded-lg border border-line bg-surface px-3 text-left shadow-sm transition-colors;
}

.assistant-switcher-trigger-menu {
  @apply border-0 bg-transparent shadow-none;
  box-shadow: none;
}

.assistant-switcher-trigger-menu:hover,
.assistant-switcher-trigger-menu.assistant-switcher-trigger-open {
  @apply bg-line-soft;
  box-shadow: none;
}

.assistant-switcher-trigger:hover,
.assistant-switcher-trigger-open {
  @apply border-primary-200 bg-primary-50;
  box-shadow: 0 10px 24px rgba(73, 93, 125, 0.08);
}

.assistant-switcher-trigger-compact {
  @apply justify-center gap-0 px-0;
}

.assistant-switcher-mark-wrap {
  @apply relative flex shrink-0 items-center justify-center;
}

.assistant-switcher-mark {
  @apply flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-ink-900 text-white;
}

.assistant-switcher-mark svg {
  @apply h-[18px] w-[18px];
}

.assistant-switcher-count {
  @apply flex h-6 min-w-6 items-center justify-center rounded-full bg-primary-100 px-2 text-[11px] font-semibold text-primary-700;
}

.assistant-switcher-mark-badge {
  @apply absolute -right-1 -top-1 flex h-5 min-w-5 items-center justify-center rounded-full bg-primary-500 px-1 text-[10px] font-semibold text-white;
}

.assistant-switcher-chevron {
  @apply ml-auto;
}

.assistant-switcher-header-with-detail {
  @apply flex items-center;
  min-height: 36.4px;
}

.assistant-switcher-header-trigger {
  @apply flex max-w-full items-center rounded-lg text-left;
}

.assistant-switcher-header-copy {
  @apply flex min-w-0 flex-col items-start;
}

.assistant-switcher-header-with-detail .assistant-switcher-header-copy {
  transform: translateY(-1px);
}

.assistant-switcher-header-face {
  @apply flex max-w-full items-center gap-1.5;
  padding: 2px 8px;
  border-radius: 10px;
}

.assistant-switcher-header-trigger:hover .assistant-switcher-header-face,
.assistant-switcher-header-trigger-open .assistant-switcher-header-face {
  background: var(--chat-header-hover, var(--sl-bg-hover));
}

.assistant-switcher-header-detail {
  @apply max-w-full truncate;
  padding-inline: 8px;
  margin-top: 3px;
  color: var(--chat-muted-ink, var(--sl-text-muted));
  font:
    400 11px/1.2 'JetBrains Mono',
    ui-monospace,
    monospace;
}

.assistant-switcher-header-name {
  @apply min-w-0 truncate text-base font-semibold text-theme;
}

.assistant-switcher-header-chevron {
  @apply h-3.5 w-3.5 shrink-0 transition-transform;
  color: var(--chat-muted-ink, var(--sl-text-muted));
}

.assistant-switcher-panel {
  @apply absolute bottom-full left-0 z-50 mb-2 w-[24rem] overflow-hidden;
}

.assistant-switcher-panel-down {
  @apply bottom-auto mb-0 flex flex-col;
  --assistant-switcher-edge: #dcdce1;
  --assistant-switcher-surface: #fff;
  --assistant-switcher-search-bg: #f3f3f5;
  --assistant-switcher-hover: #f1f1f4;
  --assistant-switcher-accent: #6384f4;
  --assistant-switcher-badge-bg: #ececf0;
  --assistant-switcher-public-bg: #e6f7ef;
  --assistant-switcher-public-ink: #147a50;

  top: calc(100% + 6px);
  width: min(340px, calc(100vw - 32px));
  max-height: min(344px, calc(var(--chat-viewport-height, 100dvh) - 64px));
  background: var(--assistant-switcher-surface);
  border-color: var(--assistant-switcher-edge);
}

:global(:root[data-theme='dark'] .assistant-switcher-panel-down) {
  --assistant-switcher-edge: #3a3c44;
  --assistant-switcher-surface: #2a2b31;
  --assistant-switcher-search-bg: #1b1c20;
  --assistant-switcher-hover: #26272c;
  --assistant-switcher-accent: #849df7;
  --assistant-switcher-badge-bg: #2c2e35;
  --assistant-switcher-public-bg: rgb(73 211 154 / 14%);
  --assistant-switcher-public-ink: #49d39a;
}

.assistant-switcher-head {
  @apply border-b border-line px-3 py-3;
}

.assistant-switcher-title {
  @apply text-sm font-semibold text-theme;
}

.assistant-switcher-desc {
  @apply mt-1 text-xs text-theme-muted;
}

.assistant-switcher-search {
  @apply px-2 pb-2 pt-2;
}

.assistant-switcher-input {
  @apply w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-theme-secondary outline-none transition-colors;
}

.assistant-switcher-input:focus {
  @apply border-primary-200;
}

.assistant-switcher-panel-down .assistant-switcher-search {
  @apply relative shrink-0;
  padding: 6px 6px 0;
}

.assistant-switcher-search-icon {
  @apply pointer-events-none absolute left-4 text-theme-muted;
  top: calc(6px + var(--sl-dropdown-height) / 2);
  transform: translateY(-50%);
}

.assistant-switcher-panel-down .assistant-switcher-input {
  height: var(--sl-dropdown-height);
  padding-block: 0;
  padding-inline-start: 33px;
  background: var(--assistant-switcher-search-bg);
  border-color: var(--assistant-switcher-edge);
  border-radius: 999px;
}

.assistant-switcher-panel-down .assistant-switcher-input:focus {
  background: var(--assistant-switcher-surface);
  border-color: var(--assistant-switcher-accent);
}

.assistant-switcher-list {
  @apply pb-2;
}

.assistant-switcher-results {
  @apply max-h-80 space-y-0.5 overflow-y-auto px-2 pb-2 pt-1;
}

.assistant-switcher-panel-down .assistant-switcher-list {
  @apply flex min-h-0 flex-col pb-0;
}

.assistant-switcher-panel-down .assistant-switcher-results {
  @apply min-h-0 max-h-none overscroll-contain px-[5px] pb-[5px];
}

.assistant-switcher-empty {
  @apply px-3 py-4 text-sm text-theme-muted;
}

.assistant-switcher-item {
  @apply flex w-full items-center gap-3 px-2.5 text-left text-theme-secondary transition-colors;
}

.assistant-switcher-item:hover {
  @apply bg-line-soft text-theme;
}

.assistant-switcher-item-active {
  @apply bg-primary-50 text-primary-700;
}

.assistant-switcher-panel-down .assistant-switcher-item-active {
  background: transparent;
  color: var(--chat-heading-ink, var(--sl-text-primary));
}

.assistant-switcher-panel-down .assistant-switcher-item:hover {
  background: var(--assistant-switcher-hover);
}

.assistant-switcher-panel-down .assistant-switcher-item:focus-visible {
  outline: 2px solid var(--assistant-switcher-accent);
  outline-offset: -2px;
}

.assistant-switcher-current-mark {
  flex: none;
  color: var(--assistant-switcher-accent);
}

.assistant-switcher-visibility {
  @apply max-w-[42%] shrink-0 truncate rounded-full px-2 text-[11px] font-medium leading-5;
  background: var(--assistant-switcher-badge-bg);
  color: var(--sl-text-muted);
}

.assistant-switcher-visibility-public {
  background: var(--assistant-switcher-public-bg);
  color: var(--assistant-switcher-public-ink);
}

.assistant-switcher-item-avatar {
  @apply flex h-[26px] w-[26px] shrink-0 items-center justify-center rounded-full text-[11px] font-semibold text-white;
}

.assistant-switcher-item-name {
  @apply line-clamp-2;
  overflow-wrap: anywhere;
}

.assistant-switcher-item-description {
  @apply mt-0.5 overflow-hidden text-xs leading-5 text-theme-muted;
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.assistant-switcher-pill {
  @apply mt-0.5 shrink-0 rounded-full bg-primary-100 px-2 py-0.5 text-xs font-medium text-primary-700;
}

@media (max-width: 1023px) {
  .assistant-switcher-header-name {
    @apply text-sm;
  }
}

.assistant-switcher-embedded {
  @apply w-full;
}

.assistant-switcher-embedded-list {
  @apply space-y-1 px-2 py-1;
}

.assistant-switcher-embedded-item {
  @apply flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left text-sm text-theme-secondary transition-colors;
}

.assistant-switcher-embedded-item:hover {
  @apply bg-line-soft text-theme;
}

.assistant-switcher-embedded-item-active {
  @apply bg-primary-50 text-primary-700;
}

.assistant-switcher-embedded-avatar {
  @apply flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-ink-900 text-[10px] font-semibold text-white;
}

.assistant-switcher-embedded-check {
  @apply h-4 w-4 shrink-0 text-primary-600;
}

.assistant-switcher-embedded-arrow {
  @apply h-4 w-4 shrink-0 text-theme-subtle;
}

.assistant-switcher-flyout {
  @apply relative w-full;
}

.assistant-switcher-flyout-trigger {
  @apply flex w-full items-center justify-between gap-2 rounded-lg px-3 text-left text-sm font-medium text-theme-secondary transition-colors;
}

.assistant-switcher-flyout-trigger:hover,
.assistant-switcher-flyout-trigger-open {
  @apply bg-line-soft text-theme;
}

.assistant-switcher-flyout-trigger-label {
  @apply truncate;
}

.assistant-switcher-flyout-trigger-chevron {
  @apply h-4 w-4 shrink-0 text-theme-subtle;
}

.assistant-switcher-flyout-panel {
  @apply absolute left-full top-0 z-50 ml-2 overflow-hidden;
  min-width: 24rem;
  max-width: min(44rem, calc(100vw - 24rem));
}

.assistant-switcher-flyout-panel-head {
  @apply flex items-center justify-between border-b border-line px-4 py-3;
}

.assistant-switcher-flyout-panel-title {
  @apply text-sm font-semibold text-theme;
}

.assistant-switcher-flyout-panel-subtitle {
  @apply text-xs text-theme-muted;
}

.assistant-switcher-flyout-grid {
  @apply max-h-[24rem] gap-2 overflow-y-auto p-3;
  display: grid;
}

.assistant-switcher-flyout-item {
  @apply flex items-center gap-2 border border-transparent px-3 text-left text-theme-secondary transition-colors;
}

.assistant-switcher-flyout-item:hover {
  @apply bg-line-soft text-theme;
}

.assistant-switcher-flyout-item-active {
  @apply border-primary-100 bg-primary-50 text-primary-700;
}

.assistant-switcher-flyout-item:disabled {
  @apply cursor-wait opacity-70;
}

.assistant-switcher-flyout-avatar {
  @apply flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold text-white;
}

.assistant-tone-sky {
  background: linear-gradient(135deg, #2563eb, #0ea5e9);
}

.assistant-tone-emerald {
  background: linear-gradient(135deg, #059669, #22c55e);
}

.assistant-tone-violet {
  background: linear-gradient(135deg, #7c3aed, #a855f7);
}

.assistant-tone-amber {
  background: linear-gradient(135deg, #d97706, #f59e0b);
}

.assistant-tone-rose {
  background: linear-gradient(135deg, #e11d48, #fb7185);
}

.assistant-tone-cyan {
  background: linear-gradient(135deg, #0891b2, #22d3ee);
}

.assistant-tone-indigo {
  background: linear-gradient(135deg, #4f46e5, #6366f1);
}

.assistant-tone-fuchsia {
  background: linear-gradient(135deg, #c026d3, #d946ef);
}

.assistant-switcher-flyout-check {
  @apply h-4 w-4 shrink-0 text-primary-600;
}

.assistant-switcher-flyout-spinner {
  @apply h-4 w-4 shrink-0 text-primary-600;
  animation: assistant-spin 0.8s linear infinite;
}

@keyframes assistant-spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
