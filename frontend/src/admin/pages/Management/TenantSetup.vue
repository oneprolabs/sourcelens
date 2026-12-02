<template>
  <AdminLayout>
    <div class="tenant-setup-page">
      <header
        class="admin-page-heading tenant-summary-heading tenant-setup-heading"
      >
        <div class="admin-heading-copy">
          <h1>
            {{ t('tenantSetup.title') }}
          </h1>
          <p>
            {{ t('tenantSetup.subtitle') }}
          </p>
        </div>
        <BaseButton
          class="tenant-summary-refresh tenant-setup-refresh"
          variant="ghost"
          size="sm"
          :aria-label="t('common.refresh')"
          :aria-describedby="
            overview?.generated_at ? 'tenant-setup-stamp' : undefined
          "
          :title="t('common.refresh')"
          :aria-disabled="loading || finishing"
          :aria-busy="loading"
          @click="refreshAll"
        >
          <RefreshCw
            :size="14"
            :class="{ 'motion-safe:animate-spin': loading }"
            aria-hidden="true"
          />
        </BaseButton>
      </header>
      <div
        v-if="error"
        role="alert"
        class="rounded-lg border border-danger-200 bg-danger-50 p-4 text-sm text-danger-700"
      >
        {{ error }}
        <button
          ref="summaryRetry"
          class="ml-3 underline"
          :aria-disabled="loading || finishing"
          @click="retrySummary"
        >
          {{ t('common.tryAgain') }}
        </button>
      </div>
      <BaseLoading v-if="loading && !overview" />
      <template v-if="overview">
        <section class="tenant-setup-summary">
          <div class="tenant-setup-summary-top">
            <div class="tenant-setup-summary-copy">
              <h2
                ref="summaryHeading"
                tabindex="-1"
                class="font-semibold text-ink-900"
              >
                {{ t(setupHeading, attentionStages.length) }}
              </h2>
              <p class="tenant-setup-progress-caption">
                {{
                  t('tenantSetup.progress', {
                    done: completedRequired,
                    total: requiredCount
                  })
                }}
                <template v-if="attentionStages.length">
                  ·
                  {{
                    t('tenantSetup.attention.progress', attentionStages.length)
                  }}
                </template>
              </p>
            </div>
            <BaseButton
              v-if="attentionStages.length"
              size="sm"
              @click="focusFirstIssue"
            >
              <span>{{
                t('tenantSetup.attention.review', {
                  stage: t(attentionStages[0].title)
                })
              }}</span>
            </BaseButton>
            <router-link
              v-else-if="overview.setup.complete && !userStore.delegation"
              to="/"
              data-ui-button
              data-variant="primary"
            >
              <span>{{ t('tenantSetup.tryChat') }}</span>
            </router-link>
            <BaseButton
              v-else-if="
                !overview.setup.complete && nextPendingStage && !readonly
              "
              size="sm"
              :disabled="finishing || loading"
              @click="openEditor(nextStage)"
            >
              <span>{{
                t('tenantSetup.startStage', {
                  stage: t(nextPendingStage.title)
                })
              }}</span>
            </BaseButton>
          </div>
          <div
            class="tenant-setup-progress"
            role="progressbar"
            :aria-label="t('tenantSetup.title')"
            :aria-valuenow="completedRequired"
            :aria-valuemin="0"
            :aria-valuemax="requiredCount"
          >
            <i
              :style="{
                width: `${(completedRequired / requiredCount) * 100}%`
              }"
            />
          </div>
        </section>
        <i18n-t
          keypath="tenantSetup.intro"
          tag="p"
          scope="global"
          class="tenant-setup-intro"
        >
          <template #heading>
            <strong>{{ t('tenantSetup.introTitle') }}</strong>
          </template>
          <template #drawers>
            <strong>{{ t('tenantSetup.introDrawers') }}</strong>
          </template>
          <template #minimum>
            <strong>{{ t('tenantSetup.introMinimum') }}</strong>
          </template>
          <template #knowledge>
            <strong>{{ t('tenantSetup.introKnowledge') }}</strong>
          </template>
        </i18n-t>
        <p
          v-if="readonly"
          role="status"
          class="rounded-lg bg-warning-50 p-4 text-sm text-warning-700"
        >
          {{ t('tenantSetup.readonly') }}
        </p>
        <p v-if="attentionStages.length" class="tenant-setup-issue-banner">
          <TriangleAlert :size="16" aria-hidden="true" />
          <span>
            <strong>{{
              t('tenantSetup.attention.affectedStages', attentionStages.length)
            }}</strong>
            {{ t('tenantSetup.attention.hint') }}
          </span>
        </p>
        <ol class="tenant-setup-stages">
          <li
            v-for="(stage, index) in stages"
            :key="stage.key"
            :id="`setup-stage-${stage.key}`"
            :aria-current="
              (activeStage || nextStage) === stage.key ? 'step' : undefined
            "
            class="tenant-setup-stage"
            :data-state="stage.state"
            :data-attention="stage.attentionCount > 0 || undefined"
          >
            <div class="tenant-setup-rail">
              <span class="tenant-setup-dot" aria-hidden="true">
                <template v-if="stage.attentionCount > 0">!</template>
                <Check v-else-if="stage.state === 'done'" :size="16" />
                <template v-else>{{ index + 1 }}</template>
              </span>
            </div>
            <section class="tenant-setup-stage-body">
              <div class="tenant-setup-stage-title">
                <component
                  :is="
                    stage.key === 'model'
                      ? KeyRound
                      : stage.key === 'datasource'
                        ? Database
                        : stage.key === 'assistant'
                          ? Bot
                          : Users
                  "
                  :size="14"
                  :stroke-width="1.8"
                  aria-hidden="true"
                />
                <h2 tabindex="-1" class="font-semibold text-ink-900">
                  {{ t(stage.title) }}
                </h2>
                <span
                  class="tenant-setup-requirement"
                  :data-optional="stage.key === 'members'"
                  >{{ t(stage.requirement) }}</span
                >
                <span
                  class="tenant-setup-state"
                  :data-display-state="stageDisplayState(stage)"
                  >{{
                    t(`tenantSetup.states.${stageDisplayState(stage)}`)
                  }}</span
                >
                <div class="tenant-setup-stage-actions">
                  <BaseButton
                    v-if="stage.key === 'datasource' && canSkipDatasource"
                    size="sm"
                    variant="outline"
                    :disabled="readonly || finishing"
                    @click="skipDatasource"
                  >
                    <span>{{ t('tenantSetup.skipDatasource') }}</span>
                  </BaseButton>
                  <BaseButton
                    v-if="
                      (stage.key !== 'members' || !userStore.delegation) &&
                      !(readonly && stage.attentionCount > 0)
                    "
                    size="sm"
                    :variant="
                      stage.attentionCount > 0
                        ? 'outline'
                        : stage.key === nextStage
                          ? 'primary'
                          : 'ghost'
                    "
                    :disabled="readonly || finishing"
                    @click="openEditor(stage.key)"
                  >
                    <span>{{ t(stage.action) }}</span>
                  </BaseButton>
                  <router-link
                    v-if="stage.key !== 'members' || !userStore.delegation"
                    :to="stage.to"
                    :class="{
                      'tenant-setup-issue-action': stage.attentionCount > 0
                    }"
                  >
                    <span>{{
                      stage.attentionCount > 0
                        ? t(
                            `tenantSetup.attention.${stage.key}.${readonly ? 'view' : 'manage'}`
                          )
                        : t(
                            stage.key === 'members'
                              ? 'tenantSetup.manageMembers'
                              : 'tenantSetup.advanced'
                          )
                    }}</span>
                  </router-link>
                </div>
              </div>
              <p class="tenant-setup-stage-description">
                {{ t(stage.description) }}
              </p>
              <p
                v-for="message in stage.issueMessages"
                :key="message"
                class="tenant-setup-issue-message"
              >
                <TriangleAlert :size="14" aria-hidden="true" />
                <span>{{ message }}</span>
              </p>
              <p
                v-if="
                  ['model', 'datasource'].includes(stage.key) &&
                  !stage.items?.length
                "
                class="tenant-setup-resource-count"
                :data-empty="!stage.count || undefined"
              >
                {{
                  stage.count
                    ? t('tenantSetup.resourceCount', { count: stage.count })
                    : t(
                        stage.key !== 'datasource'
                          ? 'tenantSetup.empty'
                          : stageDisplayState(stage) === 'skipped'
                            ? 'tenantSetup.datasourceSkipped'
                            : 'tenantSetup.noSources'
                      )
                }}
              </p>
              <template v-if="stage.key === 'members'">
                <p
                  v-if="stage.count > 1 || stage.groupCount > 0"
                  class="tenant-setup-chips"
                >
                  <span class="tenant-setup-chip">{{
                    memberSummary(stage)
                  }}</span>
                </p>
                <p v-else class="tenant-setup-resource-count" data-empty="true">
                  {{ t('tenantSetup.membersEmpty') }}
                </p>
              </template>
              <template v-else-if="stage.key === 'assistant'">
                <ul v-if="stage.items?.length" class="tenant-setup-assistants">
                  <li v-for="item in stage.items" :key="item.uuid">
                    <span class="tenant-setup-assistant-icon">
                      <Bot :stroke-width="1.8" aria-hidden="true" />
                    </span>
                    <span class="tenant-setup-assistant-name">{{
                      item.name
                    }}</span>
                    <div class="tenant-setup-assistant-details">
                      <span class="tenant-setup-assistant-count">
                        <span class="tenant-setup-assistant-count-label">
                          {{
                            t(
                              'tenantSetup.assistantSources',
                              item.datasource_count
                            )
                          }}
                        </span>
                        <span
                          class="tenant-setup-assistant-count-compact"
                          aria-hidden="true"
                        >
                          <Database :stroke-width="1.8" />
                          {{ n(item.datasource_count) }}
                        </span>
                      </span>
                      <span class="tenant-setup-assistant-count">
                        <span class="tenant-setup-assistant-count-label">
                          {{
                            t(
                              'tenantSetup.assistantTools',
                              item.skill_count + item.mcp_count
                            )
                          }}
                        </span>
                        <span
                          class="tenant-setup-assistant-count-compact"
                          aria-hidden="true"
                        >
                          <Blocks :stroke-width="1.8" />
                          {{ n(item.skill_count + item.mcp_count) }}
                        </span>
                      </span>
                      <span
                        v-if="item.model_name"
                        class="tenant-setup-assistant-model"
                      >
                        {{ item.model_name }}
                      </span>
                    </div>
                    <span
                      class="tenant-setup-assistant-state"
                      :data-enabled="item.is_enabled"
                      :data-attention="item.needs_attention || undefined"
                    >
                      {{
                        t(
                          item.needs_attention
                            ? 'tenantSetup.states.attention'
                            : item.is_enabled
                              ? 'tenantSetup.assistantEnabled'
                              : 'tenantSetup.assistantDisabled'
                        )
                      }}
                    </span>
                  </li>
                </ul>
                <p
                  v-if="stage.count > (stage.items?.length ?? 0)"
                  class="tenant-setup-assistant-note"
                >
                  {{
                    t(
                      'tenantSetup.moreAssistants',
                      stage.count - (stage.items?.length ?? 0)
                    )
                  }}
                </p>
                <p
                  v-else-if="!stage.items?.length && assistantPrerequisites"
                  class="tenant-setup-assistant-prerequisite"
                >
                  <Lock :size="13" aria-hidden="true" />
                  <span>{{
                    t('tenantSetup.assistantPrerequisite', {
                      stages: assistantPrerequisites
                    })
                  }}</span>
                </p>
                <p
                  v-else-if="!stage.items?.length"
                  class="tenant-setup-assistant-note"
                >
                  {{ t('tenantSetup.noAssistants') }}
                </p>
              </template>
              <ul v-else-if="stage.items?.length" class="tenant-setup-chips">
                <li
                  v-for="item in stage.items"
                  :key="item.uuid"
                  class="tenant-setup-chip"
                  :data-health="
                    stage.key === 'datasource' ? item.health_state : undefined
                  "
                >
                  <template v-if="stage.key === 'model'">
                    {{ modelSummaryLabel(item) }}
                  </template>
                  <template v-else>
                    {{ item.name }}
                    <template v-if="sourceStatusLabel(item)">
                      · {{ sourceStatusLabel(item) }}
                    </template>
                  </template>
                </li>
                <li
                  v-if="stage.count > stage.items.length"
                  class="tenant-setup-chip tenant-setup-chip-more"
                >
                  {{
                    t(
                      stage.key === 'model'
                        ? 'tenantSetup.moreModels'
                        : 'tenantSetup.moreSources',
                      { count: stage.count - stage.items.length }
                    )
                  }}
                </li>
              </ul>
              <div
                v-if="stage.key === 'datasource'"
                class="tenant-setup-connections"
              >
                <div class="tenant-setup-sub-row tenant-setup-node-row">
                  <h3 class="tenant-setup-subtitle">
                    {{ t('tenantSetup.syncNodes') }}
                  </h3>
                  <p v-if="nodesLoading" class="tenant-setup-sub-content">
                    {{ t('common.loading') }}
                  </p>
                  <p
                    v-else-if="nodesError"
                    class="tenant-setup-sub-content"
                    role="alert"
                  >
                    {{ t('tenantSetup.nodesLoadError') }}
                    <button
                      type="button"
                      class="tenant-setup-retry"
                      @click="loadNodes"
                    >
                      {{ t('common.tryAgain') }}
                    </button>
                  </p>
                  <p v-else-if="!nodes.length" class="tenant-setup-sub-content">
                    {{ t('tenantSetup.noNodes') }}
                  </p>
                  <ul
                    v-else
                    class="tenant-setup-sub-content tenant-setup-chips"
                  >
                    <li
                      v-for="node in nodes"
                      :key="node.uuid"
                      class="tenant-setup-chip"
                      :data-health="
                        node.status === 'offline' || node.token_revoked
                          ? 'failed'
                          : undefined
                      "
                    >
                      {{ nodePreviewLabel(node) }}
                    </li>
                  </ul>
                  <div class="tenant-setup-sub-actions">
                    <BaseButton
                      size="sm"
                      variant="outline"
                      :disabled="readonly || finishing"
                      @click="nodeSelectionOpen = true"
                    >
                      <span>{{ t('tenantSetup.nodeSelection.title') }}</span>
                    </BaseButton>
                  </div>
                </div>
                <div class="tenant-setup-sub-row tenant-setup-connection-row">
                  <h3 class="tenant-setup-subtitle">
                    {{ t('tenantSetup.connectionLabel') }}
                    <span class="tenant-setup-sub-optional">{{
                      t('tenantSetup.optional')
                    }}</span>
                  </h3>
                  <ul
                    v-if="overview.setup.connections?.length"
                    class="tenant-setup-sub-content tenant-setup-chips tenant-setup-connection-list"
                    role="list"
                  >
                    <li
                      v-for="connection in overview.setup.connections"
                      :key="connection.uuid"
                    >
                      <button
                        type="button"
                        :disabled="readonly || finishing"
                        @click="openConnection(connection.uuid)"
                      >
                        <span class="tenant-setup-chip">
                          {{ connection.name }} ·
                          {{ connectionStatusLabel(connection.status) }}
                        </span>
                      </button>
                    </li>
                    <li
                      v-if="
                        overview.setup.connection_count >
                        overview.setup.connections.length
                      "
                      class="tenant-setup-chip tenant-setup-chip-more"
                    >
                      {{
                        t('tenantSetup.moreConnections', {
                          count:
                            overview.setup.connection_count -
                            overview.setup.connections.length
                        })
                      }}
                    </li>
                  </ul>
                  <p v-else class="tenant-setup-sub-content">
                    {{ t('tenantSetup.noConnections') }}
                  </p>
                  <div class="tenant-setup-sub-actions">
                    <router-link
                      to="/management/lens/resources/connections"
                      :aria-label="t('tenantSetup.connections')"
                      :title="t('tenantSetup.connections')"
                    >
                      <span class="tenant-setup-sub-icon">
                        <Settings :size="14" aria-hidden="true" />
                      </span>
                    </router-link>
                    <BaseButton
                      size="sm"
                      variant="outline"
                      :disabled="readonly || finishing"
                      @click="openConnection()"
                    >
                      <span>{{ t('tenantSetup.addConnection') }}</span>
                    </BaseButton>
                  </div>
                </div>
              </div>
            </section>
          </li>
        </ol>
        <p
          v-if="overview.generated_at"
          id="tenant-setup-stamp"
          class="tenant-setup-stamp"
        >
          {{ t('platformOverview.generatedAt') }}
          <time :datetime="overview.generated_at">{{
            formatTime(overview.generated_at)
          }}</time>
        </p>
      </template>
    </div>
    <component
      :is="editors[editor]"
      v-if="editor && editor !== 'members'"
      :key="editor"
      embedded
      :continue-label="continueLabel"
      v-bind="
        editor === 'datasource'
          ? {
              skipLabel: canSkipDatasource
                ? t('tenantSetup.skipDatasource')
                : '',
              onSkip: skipDatasource,
              onConnectionSaved: load
            }
          : editor === 'connection'
            ? {
                initialConnectionUuid: selectedConnectionUuid,
                setupLayout: true
              }
            : {}
      "
      @saved="saved"
      @close="closeEditor"
    />
    <TenantInvitationDrawer
      :show="editor === 'members'"
      setup-invite
      @close="closeEditor"
      @saved="saved"
    />
    <TenantNodeSelectionDrawer
      v-if="nodeSelectionOpen"
      @close="nodeSelectionOpen = false"
      @saved="loadNodes"
    />
  </AdminLayout>
</template>

<script setup>
import {
  Blocks,
  Bot,
  Check,
  Database,
  KeyRound,
  Lock,
  RefreshCw,
  Settings,
  TriangleAlert,
  Users
} from '@lucide/vue'
import {
  computed,
  defineAsyncComponent,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch
} from 'vue'
import { useI18n } from 'vue-i18n'
import { listLensNodes } from '@/api/lens'
import { getTenantOverview } from '@/api/tenant'
import { useUserStore } from '@/store/user'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import { providerLabel } from '@/admin/utils/llmProviderLabel'
import { getTenantSetupProgress } from '@/admin/utils/tenantSetupProgress'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import TenantInvitationDrawer from './TenantInvitationDrawer.vue'
import TenantNodeSelectionDrawer from './TenantNodeSelectionDrawer.vue'

const { t, n, locale } = useI18n()
const userStore = useUserStore()
const overview = ref(null)
const loading = ref(false)
const error = ref('')
const editor = ref('')
const finishing = ref(false)
const summaryRetry = ref(null)
const summaryHeading = ref(null)
const activeStage = ref('')
const selectedConnectionUuid = ref('')
const nodes = ref([])
const nodesLoading = ref(false)
const nodesError = ref(false)
const nodeSelectionOpen = ref(false)
let nodeRequest = 0
const readonly = computed(() => userStore.delegation?.mode === 'readonly')
const canSkipDatasource = computed(
  () => overview.value?.setup?.knowledge_required === false
)
const assistantPrerequisites = computed(() => {
  const setup = overview.value?.setup
  const prerequisites = []
  if (!setup?.model_configured) prerequisites.push(t('tenantSetup.model'))
  if (setup?.knowledge_required && !setup.datasource_configured)
    prerequisites.push(t('tenantSetup.datasource'))
  return new Intl.ListFormat(locale.value).format(prerequisites)
})
const editors = {
  model: defineAsyncComponent(() => import('@/admin/pages/LLM/Config.vue')),
  connection: defineAsyncComponent(
    () => import('@/pages/lens/Connections.vue')
  ),
  datasource: defineAsyncComponent(
    () => import('@/pages/lens/DataSources.vue')
  ),
  assistant: defineAsyncComponent(() => import('@/pages/lens/Assistants.vue'))
}
const continueLabel = computed(() => {
  const next = {
    model: 'datasource',
    connection: 'datasource',
    datasource: 'assistant',
    assistant: 'members'
  }[editor.value]
  if (!next || (next === 'members' && userStore.delegation)) return ''
  return t('tenantSetup.saveAndContinue', { stage: t(`tenantSetup.${next}`) })
})
const setupProgress = computed(() =>
  getTenantSetupProgress(overview.value?.setup)
)
const setupHeading = computed(() => {
  if (attentionStages.value.length) return 'tenantSetup.attention.title'
  if (!overview.value?.setup?.complete) {
    return completedRequired.value
      ? 'tenantSetup.inProgress'
      : 'tenantSetup.getStarted'
  }
  return overview.value.tenant?.status === 'pending'
    ? 'tenantSetup.configuredPending'
    : 'tenantSetup.configured'
})
const requiredCount = computed(() => setupProgress.value.total)
const completedRequired = computed(() => setupProgress.value.completed)
const stages = computed(() => {
  const data = overview.value || {}
  const setup = data.setup || {}
  const attention = data.attention || {}
  const failedSources = attention.failed_datasource_count || 0
  const credentialFailures = Math.min(
    attention.datasource_credential_failure_count || 0,
    failedSources
  )
  const otherFailures = failedSources - credentialFailures
  const datasourceIssues = []
  if (credentialFailures > 0) {
    datasourceIssues.push(
      t('tenantSetup.attention.datasource.credentials', credentialFailures)
    )
  }
  if (otherFailures > 0) {
    const name = attention.datasource_sync_failure_name
    datasourceIssues.push(
      otherFailures === 1 && name
        ? t('tenantSetup.attention.datasource.namedFailure', { name })
        : t('tenantSetup.attention.datasource.message', otherFailures)
    )
  }
  const assistantAttention = attention.assistant_attention_count || 0
  return [
    {
      key: 'model',
      title: 'tenantSetup.model',
      description: 'tenantSetup.modelHint',
      requirement: 'tenantSetup.required',
      count: setup.model_count || 0,
      items: setup.models,
      state: setup.model_configured ? 'done' : 'pending',
      action: 'tenantSetup.addModel',
      to: '/management/llm/config'
    },
    {
      key: 'datasource',
      title: 'tenantSetup.datasource',
      description: 'tenantSetup.datasourceHint',
      requirement: 'tenantSetup.knowledgeRequirement',
      count: data.datasource_count || 0,
      attentionCount: failedSources,
      issueMessages: datasourceIssues,
      items: setup.datasources,
      state: setup.datasource_configured
        ? 'done'
        : setup.knowledge_required
          ? 'pending'
          : 'skipped',
      action: 'tenantSetup.addDatasource',
      to: '/management/lens/datasources'
    },
    {
      key: 'assistant',
      title: 'tenantSetup.assistant',
      description: 'tenantSetup.assistantHint',
      requirement: 'tenantSetup.required',
      count: data.assistant_count || 0,
      attentionCount: assistantAttention,
      issueMessages: assistantAttention
        ? [t('tenantSetup.attention.assistant.message', assistantAttention)]
        : [],
      items: setup.assistants,
      state: setup.assistant_configured ? 'done' : 'pending',
      action: 'tenantSetup.addAssistant',
      to: '/management/lens/assistants'
    },
    {
      key: 'members',
      title: 'tenantSetup.members',
      description: 'tenantSetup.membersHint',
      requirement: 'tenantSetup.optional',
      count: data.member_count || 0,
      groupCount: setup.group_count,
      state: data.member_count > 1 ? 'done' : 'optional',
      action: 'invitations.title',
      to: '/management/users'
    }
  ]
})
const attentionStages = computed(() =>
  stages.value.filter((stage) => stage.attentionCount > 0)
)
const nextPendingStage = computed(() =>
  stages.value.find((stage) => stage.state === 'pending')
)
const nextStage = computed(() => nextPendingStage.value?.key || '')
function stageDisplayState(stage) {
  if (stage.attentionCount > 0) return 'attention'
  if (stage.state === 'optional')
    return stage.groupCount > 0 ? 'inProgress' : 'pending'
  if (stage.state === 'pending')
    return stage.key === nextStage.value ? 'next' : 'pending'
  if (stage.state === 'skipped' && !overview.value?.setup?.assistant_configured)
    return 'pending'
  return stage.state
}
function memberSummary(stage) {
  const members = t(
    'tenantSetup.memberTotal',
    { count: n(stage.count) },
    stage.count
  )
  if (!Number.isInteger(stage.groupCount)) return members
  const groups = t(
    'tenantSetup.groupTotal',
    { count: n(stage.groupCount) },
    stage.groupCount
  )
  return t('tenantSetup.memberSummary', { members, groups })
}
function focusFirstIssue() {
  const stage = attentionStages.value[0]
  if (!stage) return
  document
    .getElementById(`setup-stage-${stage.key}`)
    ?.querySelector('.tenant-setup-issue-action')
    ?.focus()
}
function formatTime(value) {
  return value ? new Date(value).toLocaleString(locale.value) : '—'
}
function nodeStatusLabel(node) {
  if (node.token_revoked) return t('tenantSetup.nodeRevoked')
  const status = node.status
  const known = ['online', 'offline', 'unresponsive', 'draining'].includes(
    status
  )
  return t(`management.createTenant.nodeStatus.${known ? status : 'unknown'}`)
}
function nodePreviewLabel(node) {
  const label = `${node.name} · ${nodeStatusLabel(node)}`
  if (typeof node.is_private !== 'boolean') return label
  return t('tenantSetup.nodeScopeLabel', {
    label,
    scope: t(
      node.is_private ? 'tenantSetup.nodePrivate' : 'tenantSetup.nodeShared'
    )
  })
}
function modelSummaryLabel(model) {
  const label = [model.name, model.provider && providerLabel(model.provider)]
    .filter(Boolean)
    .join(' · ')
  return model.is_default ? t('tenantSetup.defaultModel', { label }) : label
}
function sourceStatusLabel(source) {
  const known = ['synced', 'running', 'failed', 'waiting', 'disabled']
  return known.includes(source.health_state)
    ? t(`tenantOverview.sourceStates.${source.health_state}`)
    : ''
}
function connectionStatusLabel(status) {
  const known = ['active', 'disabled'].includes(status)
  return t(`common.status.${known ? status : 'unknown'}`)
}
async function loadNodes() {
  const request = ++nodeRequest
  nodesLoading.value = true
  nodesError.value = false
  try {
    const result = await listLensNodes()
    if (!Array.isArray(result)) throw new Error('Invalid node list')
    if (request === nodeRequest) nodes.value = result
  } catch {
    if (request === nodeRequest) {
      nodes.value = []
      nodesError.value = true
    }
  } finally {
    if (request === nodeRequest) nodesLoading.value = false
  }
}
function refreshAll() {
  if (loading.value || finishing.value) return
  load()
  loadNodes()
}
async function load() {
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
async function retrySummary() {
  if (loading.value || finishing.value) return
  const retryWasFocused =
    summaryRetry.value && document.activeElement === summaryRetry.value
  const refreshed = await load()
  if (!refreshed || !retryWasFocused) return
  await nextTick()
  if (document.activeElement === document.body) summaryHeading.value?.focus()
}
function openEditor(key) {
  if (key === 'members' && userStore.delegation) return
  if (!readonly.value && !finishing.value) {
    activeStage.value = key === 'connection' ? 'datasource' : key
    editor.value = key
  }
}
function closeEditor() {
  if (!finishing.value) {
    if (editor.value === 'connection') load()
    editor.value = ''
    activeStage.value = ''
  }
}
function openConnection(uuid = '') {
  if (readonly.value || finishing.value) return
  selectedConnectionUuid.value = uuid
  openEditor('connection')
}
function skipDatasource() {
  if (canSkipDatasource.value) openEditor('assistant')
}
async function saved({ advance = false, keepOpen = false } = {}) {
  if (finishing.value) return
  const previous = editor.value
  if (previous === 'members' && keepOpen) {
    await load()
    return
  }
  finishing.value = true
  const refreshed = await load()
  editor.value = ''
  activeStage.value = ''
  await nextTick()
  finishing.value = false
  if (!refreshed) {
    await nextTick()
    summaryRetry.value?.focus()
    return
  }
  const next =
    advance &&
    !readonly.value &&
    {
      model: 'datasource',
      connection: 'datasource',
      datasource: 'assistant',
      assistant: userStore.delegation ? '' : 'members'
    }[previous]
  if (next) activeStage.value = next
  await nextTick()
  const stageKey = next || (previous === 'connection' ? 'datasource' : previous)
  const stage = document.getElementById(`setup-stage-${stageKey}`)
  stage?.scrollIntoView({ block: 'nearest' })
  stage?.querySelector('h2')?.focus({ preventScroll: true })
  if (next) openEditor(next)
}
watch(
  () => userStore.delegation?.delegation_id,
  () => {
    nodeSelectionOpen.value = false
    nodes.value = []
    loadNodes()
  }
)
onMounted(refreshAll)
onBeforeUnmount(() => nodeRequest++)
</script>
