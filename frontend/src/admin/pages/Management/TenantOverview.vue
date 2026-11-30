<template>
  <AdminLayout>
    <div class="tenant-overview-page">
      <header class="admin-page-heading tenant-summary-heading">
        <div class="admin-heading-copy">
          <h1>{{ t('tenantOverview.title') }}</h1>
          <p>{{ overviewSubtitle }}</p>
        </div>
        <BaseButton
          ref="refreshButton"
          class="tenant-summary-refresh"
          variant="ghost"
          size="sm"
          :aria-label="t('common.refresh')"
          :aria-describedby="overview ? 'tenant-overview-stamp' : undefined"
          :title="t('common.refresh')"
          :aria-disabled="loading"
          :aria-busy="loading"
          @click="load"
        >
          <RefreshCw
            :size="14"
            :class="{ 'motion-safe:animate-spin': loading }"
            aria-hidden="true"
          />
        </BaseButton>
      </header>
      <div v-if="error" role="alert" class="tenant-summary-error">
        {{ error }}
        <button
          type="button"
          class="tenant-summary-retry"
          :aria-disabled="loading"
          @click="retry"
        >
          {{ t('common.tryAgain') }}
        </button>
      </div>
      <BaseLoading v-if="loading && !overview" />
      <template v-if="overview">
        <router-link
          v-if="!overview.setup.complete"
          to="/management/setup"
          class="tenant-setup-link"
        >
          <Zap :size="16" :stroke-width="1.8" aria-hidden="true" />
          <span class="tenant-setup-copy">
            <strong>{{ t('tenantOverview.setupIncomplete') }}</strong
            >{{ setupProgressLabel }}
            <span class="tenant-setup-action">
              {{ t('tenantOverview.continueSetup') }}
              <span aria-hidden="true">›</span>
            </span>
          </span>
        </router-link>
        <dl class="tenant-overview-kpis">
          <div
            v-for="card in cards"
            :key="card.key"
            class="tenant-overview-kpi"
          >
            <dt>
              <component :is="card.icon" :size="14" aria-hidden="true" />
              <span>{{ t(card.label) }}</span>
            </dt>
            <dd class="tenant-kpi-value">{{ formatNumber(card.value) }}</dd>
            <dd
              v-if="card.key === 'runs' && questionChange"
              class="tenant-kpi-change"
              :data-direction="questionChange.direction"
            >
              <span v-if="questionChange.arrow" aria-hidden="true">{{
                questionChange.arrow
              }}</span>
              <span>{{ questionChange.value }}</span>
              <span class="sr-only">{{
                t('platformOverview.previousWeek')
              }}</span>
            </dd>
          </div>
        </dl>
        <div class="tenant-overview-grid">
          <section class="tenant-overview-panel">
            <header class="tenant-panel-heading">
              <div>
                <h2>{{ t('tenantOverview.attention') }}</h2>
                <p>{{ t('tenantOverview.attentionHint') }}</p>
              </div>
              <span
                v-if="attentionItems.length"
                class="tenant-attention-count"
                >{{
                  t('tenantOverview.attentionCount', attentionItems.length)
                }}</span
              >
            </header>
            <div v-if="attentionItems.length" class="tenant-overview-todos">
              <router-link
                v-for="item in attentionItems"
                :key="item.label"
                :to="{
                  path: `/management/lens/${item.to}`,
                  query: item.to === 'shares' ? { tab: 'pending' } : undefined
                }"
                class="tenant-overview-todo"
              >
                <span
                  class="tenant-todo-icon"
                  :data-tone="item.to === 'shares' ? 'info' : 'warning'"
                  ><component :is="item.icon" :size="17" aria-hidden="true"
                /></span>
                <span class="tenant-todo-copy">
                  <strong>{{
                    t(
                      `tenantOverview.${item.label}`,
                      { count: formatNumber(item.count) },
                      item.count
                    )
                  }}</strong>
                  <small>{{ t(`tenantOverview.${item.label}Hint`) }}</small>
                </span>
                <ChevronRight :size="14" aria-hidden="true" />
              </router-link>
            </div>
            <div v-else class="tenant-overview-empty">
              <span class="tenant-empty-icon">
                <CircleCheck :size="22" aria-hidden="true" />
              </span>
              <h3>{{ t('tenantOverview.noAttention') }}</h3>
              <p>{{ t('tenantOverview.noAttentionHint') }}</p>
            </div>
          </section>
          <section class="tenant-overview-panel">
            <header class="tenant-panel-heading">
              <div>
                <h2>{{ t('tenantOverview.sourceHealth') }}</h2>
                <p>{{ t('tenantOverview.sourceHealthHint') }}</p>
              </div>
              <router-link to="/management/lens/datasources">{{
                t('tenantOverview.viewSources')
              }}</router-link>
            </header>
            <ul v-if="overview.datasource_count" class="tenant-source-health">
              <li
                v-for="row in sourceHealthRows"
                :key="row.state"
                :data-state="row.state"
              >
                <span class="tenant-source-icon"
                  ><component :is="row.icon" :size="17" aria-hidden="true"
                /></span>
                <span class="tenant-source-label"
                  ><b>{{ t(`tenantOverview.sourceStates.${row.state}`) }}</b
                  ><small>{{
                    t('tenantOverview.sourceCount', {
                      count: formatNumber(row.count),
                      total: formatNumber(overview.datasource_count)
                    })
                  }}</small></span
                >
                <span class="tenant-source-bar"
                  ><i
                    :style="{
                      width: `${(row.count / overview.datasource_count) * 100}%`
                    }"
                /></span>
              </li>
            </ul>
            <div v-else class="tenant-overview-empty">
              <span class="tenant-empty-icon">
                <Database :size="22" aria-hidden="true" />
              </span>
              <h3>{{ t('tenantOverview.noSourcesTitle') }}</h3>
              <p>{{ t('tenantOverview.noSources') }}</p>
              <router-link
                v-if="userStore.delegation?.mode !== 'readonly'"
                class="tenant-empty-action"
                :to="{
                  path: '/management/lens/datasources',
                  query: { create: '1' }
                }"
              >
                <span>{{ t('tenantOverview.addSource') }}</span>
              </router-link>
            </div>
          </section>
        </div>
        <div class="tenant-overview-grid">
          <section class="tenant-overview-panel tenant-overview-trend">
            <header class="tenant-panel-heading">
              <div>
                <h2>{{ t('tenantOverview.questions') }}</h2>
                <p v-if="hasQuestions">
                  {{ t('tenantOverview.questionsHint') }}
                </p>
              </div>
            </header>
            <QuestionTrendChart
              v-if="hasQuestions"
              :series="overview.question_series_7d"
              :label="t('tenantOverview.questions')"
              scale-from-peak
            />
            <div v-else class="tenant-overview-empty">
              <span class="tenant-empty-icon">
                <ChartColumn :size="22" aria-hidden="true" />
              </span>
              <h3>{{ t('tenantOverview.noQuestionsTitle') }}</h3>
              <p>{{ t('tenantOverview.noQuestions') }}</p>
            </div>
          </section>
          <section class="tenant-overview-panel">
            <header class="tenant-panel-heading">
              <div>
                <h2>{{ t('tenantOverview.activity') }}</h2>
                <p>{{ t('tenantOverview.activityHint') }}</p>
              </div>
            </header>
            <ol v-if="recentActivity.length" class="tenant-overview-activity">
              <li v-for="(event, index) in recentActivity" :key="index">
                <i aria-hidden="true" :data-kind="event.kind" />
                <p>{{ event.label }}</p>
                <time :datetime="event.at" :title="formatTime(event.at)">
                  {{ formatActivityTime(event.at) }}
                </time>
              </li>
            </ol>
            <div v-else class="tenant-overview-empty">
              <span class="tenant-empty-icon">
                <Activity :size="22" aria-hidden="true" />
              </span>
              <h3>{{ t('tenantOverview.noActivityTitle') }}</h3>
              <p>{{ t('tenantOverview.noActivity') }}</p>
            </div>
          </section>
        </div>
        <TenantOverviewMetricDefinitions />
        <p id="tenant-overview-stamp" class="tenant-overview-stamp">
          {{ t('platformOverview.generatedAt') }}
          <time :datetime="overview.generated_at">{{
            formatTime(overview.generated_at)
          }}</time>
        </p>
      </template>
    </div>
  </AdminLayout>
</template>

<script setup>
import {
  Activity,
  Bot,
  ChartColumn,
  ChevronRight,
  CircleCheck,
  CirclePause,
  Clock3,
  Database,
  MessageSquare,
  RefreshCw,
  Share2,
  TriangleAlert,
  Users,
  Zap
} from '@lucide/vue'
import { computed, nextTick, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { getTenantOverview } from '@/api/tenant'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import { getTenantSetupProgress } from '@/admin/utils/tenantSetupProgress'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import { useUserStore } from '@/store/user'
import TenantOverviewMetricDefinitions from './TenantOverviewMetricDefinitions.vue'
import QuestionTrendChart from '@/components/ui/QuestionTrendChart.vue'

const { t, locale } = useI18n()
const userStore = useUserStore()
const refreshButton = ref(null)
const overview = ref(null)
const loading = ref(false)
const error = ref('')
const activityKinds = new Set([
  'assistant_created',
  'datasource_created',
  'datasource_synced',
  'member_joined'
])
const recentActivity = computed(() =>
  (overview.value?.recent_activity || []).map(({ at, kind, name }) =>
    activityKinds.has(kind)
      ? { at, kind, label: t(`tenantOverview.events.${kind}`, { name }) }
      : { at, kind: 'unknown', label: t('tenantOverview.events.unknown') }
  )
)
const overviewSubtitle = computed(() => {
  const delegation = userStore.delegation
  const tenant = delegation?.tenant?.name || overview.value?.tenant?.name
  if (!tenant) return t('tenantOverview.subtitle')
  if (delegation) return t('tenantOverview.delegatedSubtitle', { tenant })

  const user = userStore.userInfo
  const name = user?.display_name || user?.username
  return name ? t('tenantOverview.welcomeSubtitle', { name, tenant }) : tenant
})
const setupProgressLabel = computed(() => {
  const { steps, total, completed } = getTenantSetupProgress(
    overview.value?.setup
  )
  return t('tenantOverview.setupProgress', {
    done: formatNumber(completed),
    total: formatNumber(total),
    steps: steps.map((step) => t(`tenantSetup.${step}`)).join(' → ')
  })
})
const cards = computed(() => [
  {
    icon: Users,
    key: 'members',
    label: 'tenantOverview.members',
    value: overview.value?.member_count || 0
  },
  {
    icon: Bot,
    key: 'assistants',
    label: 'tenantSetup.assistant',
    value: overview.value?.assistant_count || 0
  },
  {
    icon: Database,
    key: 'sources',
    label: 'tenantSetup.datasource',
    value: overview.value?.datasource_count || 0
  },
  {
    icon: MessageSquare,
    key: 'runs',
    label: 'tenantOverview.questions',
    value: overview.value?.run_count_7d || 0
  }
])
const sourceHealthRows = computed(() => {
  const health = overview.value?.datasource_health || {}
  const icons = {
    synced: CircleCheck,
    running: RefreshCw,
    failed: TriangleAlert,
    waiting: Clock3,
    disabled: CirclePause
  }
  return Object.keys(icons)
    .filter(
      (state) =>
        ['synced', 'running', 'failed'].includes(state) || health[state] > 0
    )
    .map((state) => ({
      state,
      count: health[state] || 0,
      icon: icons[state]
    }))
})
const attentionItems = computed(() => {
  const attention = overview.value?.attention || {}
  return [
    {
      count: attention.failed_datasource_count,
      label: 'failedSources',
      to: 'datasources',
      icon: TriangleAlert
    },
    {
      count: attention.pending_share_count,
      label: 'pendingShares',
      to: 'shares',
      icon: Share2
    },
    {
      count: attention.assistant_attention_count,
      label: 'assistantAttention',
      to: 'assistants',
      icon: Bot
    }
  ].filter((item) => item.count > 0)
})
const hasQuestions = computed(() =>
  overview.value?.question_series_7d?.some((row) => row.count > 0)
)
const questionChange = computed(() => {
  const change = overview.value?.run_change_percent
  if (change == null) return null
  return {
    value: new Intl.NumberFormat(locale.value, {
      style: 'percent',
      signDisplay: 'exceptZero',
      maximumFractionDigits: 1
    }).format(change / 100),
    direction: change > 0 ? 'up' : change < 0 ? 'down' : 'flat',
    arrow: change > 0 ? '▲' : change < 0 ? '▼' : ''
  }
})
const relativeTime = computed(
  () => new Intl.RelativeTimeFormat(locale.value, { numeric: 'auto' })
)
function formatNumber(value) {
  return new Intl.NumberFormat(locale.value).format(value)
}
function formatTime(value) {
  return value ? new Date(value).toLocaleString(locale.value) : '—'
}
function formatActivityTime(value) {
  const minutes = Math.floor(
    (Date.parse(overview.value.generated_at) - Date.parse(value)) / 60_000
  )
  const format = relativeTime.value
  if (minutes < 1) return format.format(0, 'second')
  if (minutes < 60) return format.format(-minutes, 'minute')
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return format.format(-hours, 'hour')
  const days = Math.floor(hours / 24)
  if (days < 7) return format.format(-days, 'day')
  return new Date(value).toLocaleDateString(locale.value, {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit'
  })
}
async function load() {
  if (loading.value) return false
  loading.value = true
  try {
    overview.value = await getTenantOverview()
    error.value = ''
    return true
  } catch {
    error.value = t('tenantOverview.loadFailed')
    return false
  } finally {
    loading.value = false
  }
}
async function retry(event) {
  const retryWasFocused = event.currentTarget === document.activeElement
  if (!(await load()) || !retryWasFocused) return
  await nextTick()
  if (document.activeElement === document.body) refreshButton.value?.$el.focus()
}
onMounted(load)
</script>
