<template>
  <header class="layout-admin-header">
    <button
      type="button"
      class="admin-navigation-toggle"
      aria-controls="admin-sidebar"
      :aria-expanded="showMobileMenu"
      :aria-label="t('management.openNavigation')"
      @click="$emit('open-menu')"
    >
      <AdminNavIcon name="menu" width="16" height="16" />
    </button>
    <nav class="admin-breadcrumb" :aria-label="t('management.breadcrumb')">
      <span class="admin-breadcrumb-context">
        <span class="admin-breadcrumb-label" :title="consoleTitle">{{
          consoleTitle
        }}</span>
        <span class="admin-breadcrumb-separator">/</span>
        <template v-if="sectionTitle">
          <span class="admin-breadcrumb-label" :title="sectionTitle">{{
            sectionTitle
          }}</span>
          <span class="admin-breadcrumb-separator">/</span>
        </template>
      </span>
      <strong aria-current="page" :title="pageTitle">{{ pageTitle }}</strong>
    </nav>
    <div class="admin-header-actions">
      <AdminNotificationInbox
        :key="inboxScopeKey"
        :platform="route.meta.console === 'platform'"
        :read-only="
          route.meta.console !== 'platform' &&
          userStore.delegation?.mode === 'readonly'
        "
      />
      <router-link
        :to="assistantReturnPath"
        :aria-label="t('management.backToUserPlatform')"
        :title="t('management.backToUserPlatform')"
        class="admin-workbench-link"
        @click="clearAssistantReturnPath"
      >
        <ArrowLeft :size="14" aria-hidden="true" />
        <span>{{ t('management.workbench') }}</span>
      </router-link>
    </div>
  </header>
</template>

<script setup>
import { ArrowLeft } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useUserStore } from '@/store/user'
import {
  consumeAdminReturnPath,
  getAdminReturnPath
} from '@/utils/platformAccess'
import AdminNavIcon from './AdminNavIcon.vue'
import AdminNotificationInbox from './AdminNotificationInbox.vue'

defineProps({ showMobileMenu: { type: Boolean, default: false } })
defineEmits(['open-menu'])
const { t } = useI18n()
const route = useRoute()
const userStore = useUserStore()
const inboxScopeKey = computed(() =>
  [
    route.meta.console,
    userStore.userInfo?.id,
    userStore.userInfo?.tenant?.id,
    userStore.delegation?.delegation_id
  ].join(':')
)
const assistantReturnPath = ref(getAdminReturnPath())
function clearAssistantReturnPath() {
  consumeAdminReturnPath()
}
const consoleTitle = computed(() => {
  if (route.meta.console === 'platform') return t('management.platformConsole')
  const tenant =
    userStore.delegation?.tenant?.name || userStore.userInfo?.tenant?.name
  return [t('management.manage'), tenant].filter(Boolean).join(' · ')
})
const sectionTitle = computed(() => {
  const path = route.path
  if (
    /^\/management\/platform\/(tenants|tenant-stats|members|api-keys)(\/|$)/.test(
      path
    )
  )
    return t('management.tenantManagement')
  if (/^\/management\/platform\/(nodes|node-settings)(\/|$)/.test(path))
    return t('management.platformNodeManagement')
  if (/^\/management\/platform\/catalog\//.test(path))
    return t('catalog.officialCatalog')
  if (/^\/management\/platform\/(audit|settings)(\/|$)/.test(path))
    return t('management.platformAuditAndConfig')
  if (/^\/management\/(users|groups|api-keys|tenant)(\/|$)/.test(path))
    return t('management.tenantManagement')
  if (path.includes('/llm/')) return t('llm.menuTitle')
  if (
    path.includes('/notifier/') ||
    path.includes('/alerts/') ||
    path.includes('/platform/notifications/')
  )
    return t('notificationManagement.menuTitle')
  if (path.includes('/lens/datasources'))
    return t('management.knowledgeManagement')
  if (path.includes('/lens/resources/')) return t('management.pluginManagement')
  if (path.includes('/lens/')) return t('lensAdmin.menuTitle')
  return ''
})
const pageTitle = computed(() => {
  const routeNames = {
    ManagementTenantOverview: t('tenantOverview.title'),
    ManagementTenantSetup: t('tenantSetup.title'),
    ManagementTenant: t('management.tenantInfo'),
    ManagementPlatformTenants: t('management.platformTenantsTitle'),
    ManagementPlatformOverview: t('management.platformOverviewTitle'),
    ManagementPlatformTenantStats: t('management.platformStatsTitle'),
    ManagementPlatformMembers: t('management.platformMembersTitle'),
    ManagementPlatformApiKeys: t('management.platformApiKeysTitle'),
    ManagementPlatformAudit: t('management.platformAuditTitle'),
    PlatformNodes: t('lensAdmin.pages.lensnodes.title'),
    PlatformNodeSettings: t('management.platformNodeSettings'),
    PlatformSettings: t('lensAdmin.pages.settings.title'),
    ManagementUsers: t('management.userManagement'),
    ManagementGroups: t('management.groupManagement'),
    ManagementApiKeys: t('management.tenantApiKeyTitle'),
    LensAutomations: t('automation.title'),
    LensAssistants: t('lensAdmin.pages.assistants.title'),
    LensEnvironmentVariables: t('lensAdmin.pages.environmentVariables.title'),
    LensNodes: t('lensAdmin.pages.lensnodes.title'),
    LensDataSources: t('lensAdmin.pages.datasources.title'),
    LensConnections: t('lensAdmin.pages.connections.title'),
    LensMarketplace: t('catalog.marketplace'),
    PlatformCatalogSkills: t('catalog.skills'),
    PlatformCatalogConnectors: t('catalog.connectors'),
    PlatformCatalogMcp: t('lensAdmin.pages.mcp.label'),
    LensSkills: t('lensAdmin.pages.skills.title'),
    LensMcp: t('lensAdmin.pages.mcp.title'),
    LensResourceSettings: t('lensAdmin.pages.resourceSettings.title'),
    LensSettings: t('lensAdmin.pages.settings.title'),
    LensRunObservation: t('lensRuns.title'),
    LensEvaluation: t('evaluation.datasets.title'),
    LensEvaluationDataset: t('evaluation.datasets.detailTitle'),
    LensEvaluationReport: t('evaluation.report.title'),
    LensShareReview: t('lens.qa.adminTitle'),
    LLMStats: t('llm.stats.title'),
    LLMUsage: t('llm.usage.title'),
    LLMConfig: t('llm.config.title'),
    LLMDataSettings: t('llm.dataSettings.title'),
    PlatformLLMStats: t('llm.stats.title'),
    PlatformLLMUsage: t('llm.usage.title'),
    PlatformLLMConfig: t('llm.config.title'),
    PlatformLLMDataSettings: t('llm.dataSettings.title'),
    TaskManagementList: t('taskManagement.list.title'),
    TaskManagementStats: t('taskManagement.stats.title'),
    TaskManagementSettings: t('taskManagement.settings.title'),
    AdminAlertRules: t('alertManagement.rules.title'),
    AdminAlertEvents: t('alertManagement.events.title'),
    AdminAlertMessages: t('alertManagement.messages.title'),
    PlatformNotificationsRules: t('alertManagement.rules.title'),
    PlatformNotificationsEvents: t('alertManagement.events.title'),
    PlatformNotificationsMessages: t('alertManagement.messages.title'),
    PlatformNotificationsStats: t('notificationManagement.stats.title'),
    PlatformNotificationsRecords: t('notificationManagement.records.title'),
    PlatformNotificationsChannels: t(
      'notificationManagement.channels.menuTitle'
    ),
    PlatformNotificationsSettings: t(
      'notificationManagement.settings.menuTitle'
    ),
    AdminNotificationsStats: t('notificationManagement.stats.title'),
    AdminNotificationsRecords: t('notificationManagement.records.title'),
    AdminNotificationsChannels: t('notificationManagement.channels.menuTitle'),
    AdminNotificationsSettings: t('notificationManagement.settings.menuTitle')
  }
  return routeNames[route.name] || t('management.logoTitle')
})
</script>
