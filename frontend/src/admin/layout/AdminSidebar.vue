<template>
  <Transition
    enter-active-class="transition-opacity duration-200"
    enter-from-class="opacity-0"
    enter-to-class="opacity-100"
    leave-active-class="transition-opacity duration-150"
    leave-from-class="opacity-100"
    leave-to-class="opacity-0"
  >
    <div
      v-if="showMobileMenu && isMobile"
      @click="$emit('close')"
      class="layout-admin-overlay fixed inset-0 z-40 lg:hidden"
    />
  </Transition>

  <aside
    id="admin-sidebar"
    :inert="isMobile && !showMobileMenu"
    :aria-hidden="isMobile && !showMobileMenu"
    :class="[
      'layout-admin-sidebar flex h-full w-[282px] flex-shrink-0 flex-col  transition-transform duration-300 ease-in-out',
      isMobile ? 'fixed inset-y-0 left-0 z-50' : 'static',
      isMobile && !showMobileMenu ? '-translate-x-full' : 'translate-x-0'
    ]"
  >
    <div class="admin-nav-brand">
      <router-link
        to="/management"
        class="tenant-brand"
        @click="isMobile && $emit('close')"
      >
        <img v-if="tenantLogo" :src="tenantLogo" alt="" class="tenant-logo" />
        <span class="admin-brand-label">
          <strong>SourceLens</strong>
          <small>{{ t('management.tenantManagement') }}</small>
        </span>
      </router-link>
      <button
        v-if="isMobile"
        type="button"
        :aria-label="`${t('common.close')} ${t('management.logoTitle')}`"
        @click="$emit('close')"
        class="h-11 w-11 rounded-md p-2 text-ink-400 hover:bg-white/10 hover:text-white"
      >
        <svg
          class="w-5 h-5"
          fill="none"
          stroke="currentColor"
          viewBox="0 0 24 24"
        >
          <path
            stroke-linecap="round"
            stroke-linejoin="round"
            stroke-width="2"
            d="M6 18L18 6M6 6l12 12"
          />
        </svg>
      </button>
    </div>

    <SidebarMenuSearch
      v-model:searching="searching"
      :items="searchItems"
      :active="!isMobile || showMobileMenu"
      @navigate="handleSearchNavigate"
    />
    <nav
      v-show="!searching"
      ref="navigation"
      :aria-label="t('management.adminConsole')"
      class="admin-sidebar-navigation flex flex-1 flex-col overflow-y-auto px-3 py-4"
      tabindex="0"
      @keydown="handleNavigationKeydown"
      @scroll.passive="saveScrollPosition"
      @click="handleSubmenuClick"
    >
      <div class="flex-1">
        <div
          v-if="userStore.userHasFeature('admin_console')"
          class="overview-group"
        >
          <button
            type="button"
            class="admin-nav-item admin-nav-item-parent overview-heading w-full"
            :aria-expanded="overviewMenuOpen"
            aria-controls="admin-sidebar-overview-menu"
            @click="toggleMenu('overview')"
          >
            {{ t('tenantOverview.group') }}
            <ChevronDown
              :class="overviewMenuOpen ? '' : '-rotate-90'"
              aria-hidden="true"
            />
          </button>
          <div
            v-show="overviewMenuOpen"
            id="admin-sidebar-overview-menu"
            class="submenu"
          >
            <router-link
              v-for="item in [
                { path: '/management/overview', label: 'tenantOverview.title' },
                { path: '/management/setup', label: 'tenantSetup.title' }
              ]"
              :key="item.path"
              :to="item.path"
              class="admin-nav-item"
              :class="isActive(item.path) ? 'admin-nav-item-active' : ''"
              @click="isMobile && $emit('close')"
            >
              <AdminNavIcon
                :name="item.path.endsWith('setup') ? 'zap' : 'sparkles'"
              /><span>{{ t(item.label) }}</span>
            </router-link>
          </div>
        </div>
        <div
          v-if="userStore.userHasFeature('admin_console')"
          class="menu-group"
        >
          <button
            @click="toggleLensMenu"
            :aria-expanded="lensMenuOpen"
            aria-controls="admin-sidebar-lens-menu"
            :class="[
              'admin-nav-item admin-nav-item-parent w-full',
              parentActiveClass('lens')
            ]"
          >
            <svg
              class="w-5 h-5"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                stroke-linecap="round"
                stroke-linejoin="round"
                stroke-width="2"
                d="M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z"
              />
            </svg>
            <span class="flex-1 text-left">{{ t('lensAdmin.menuTitle') }}</span>
            <svg
              class="w-4 h-4 transition-transform"
              :class="lensMenuOpen ? 'rotate-90' : ''"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                stroke-linecap="round"
                stroke-linejoin="round"
                stroke-width="2"
                d="M9 5l7 7-7 7"
              />
            </svg>
          </button>
          <Transition
            @after-enter="keepActiveItemVisible"
            enter-active-class="transition-all duration-200 ease-out"
            enter-from-class="opacity-0 max-h-0"
            enter-to-class="opacity-100 max-h-96"
            leave-active-class="transition-all duration-200 ease-in"
            leave-from-class="opacity-100 max-h-96"
            leave-to-class="opacity-0 max-h-0"
          >
            <div
              v-if="lensMenuOpen"
              id="admin-sidebar-lens-menu"
              class="submenu"
            >
              <router-link
                to="/management/lens/assistants"
                class="admin-nav-item admin-nav-item-child"
                :class="
                  isActive('/management/lens/assistants')
                    ? 'admin-nav-item-active'
                    : ''
                "
                @click="isMobile && $emit('close')"
                @mouseenter="preloadRoute('/management/lens/assistants')"
              >
                <AdminNavIcon name="assistant" />
                <span>{{ t('lensAdmin.pages.assistants.title') }}</span>
              </router-link>
              <router-link
                v-if="canManageAutomations"
                to="/management/lens/automations"
                class="admin-nav-item admin-nav-item-child"
                :class="{
                  'admin-nav-item-active': isActive(
                    '/management/lens/automations'
                  )
                }"
                @click="isMobile && $emit('close')"
                @mouseenter="preloadRoute('/management/lens/automations')"
              >
                <CalendarClock :stroke-width="1.8" aria-hidden="true" />
                <span>{{ t('automation.title') }}</span>
              </router-link>
              <router-link
                to="/management/lens/runs"
                class="admin-nav-item admin-nav-item-child"
                :class="
                  isActive('/management/lens/runs')
                    ? 'admin-nav-item-active'
                    : ''
                "
                @click="isMobile && $emit('close')"
                @mouseenter="preloadRoute('/management/lens/runs')"
              >
                <AdminNavIcon name="activity" />
                <span>{{ t('lensRuns.menu') }}</span>
              </router-link>
              <router-link
                v-if="userStore.userHasFeature('run_evaluations')"
                to="/management/lens/evaluation"
                class="admin-nav-item admin-nav-item-child"
                :class="
                  isActive('/management/lens/evaluation')
                    ? 'admin-nav-item-active'
                    : ''
                "
                @click="isMobile && $emit('close')"
                @mouseenter="preloadRoute('/management/lens/evaluation')"
              >
                <AdminNavIcon name="flask" />
                <span>{{ t('management.assistantEvaluation') }}</span>
              </router-link>
              <router-link
                to="/management/lens/shares"
                class="admin-nav-item admin-nav-item-child"
                :class="
                  isActive('/management/lens/shares')
                    ? 'admin-nav-item-active'
                    : ''
                "
                @click="isMobile && $emit('close')"
                @mouseenter="preloadRoute('/management/lens/shares')"
              >
                <AdminNavIcon name="share" />
                <span>{{ t('lens.qa.adminTitle') }}</span>
              </router-link>
              <router-link
                to="/management/lens/environment-variables"
                class="admin-nav-item admin-nav-item-child"
                :class="
                  isActive('/management/lens/environment-variables')
                    ? 'admin-nav-item-active'
                    : ''
                "
                @click="isMobile && $emit('close')"
                @mouseenter="
                  preloadRoute('/management/lens/environment-variables')
                "
              >
                <AdminNavIcon name="key" />
                <span>{{
                  t('lensAdmin.pages.environmentVariables.title')
                }}</span>
              </router-link>
            </div>
          </Transition>
        </div>

        <div
          v-if="userStore.userHasFeature('admin_console')"
          class="menu-group"
        >
          <button
            @click="toggleDataManagementMenu"
            :aria-expanded="dataManagementMenuOpen"
            aria-controls="admin-sidebar-data-menu"
            :class="[
              'admin-nav-item admin-nav-item-parent w-full',
              parentActiveClass('data')
            ]"
          >
            <svg
              class="w-5 h-5"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                stroke-linecap="round"
                stroke-linejoin="round"
                stroke-width="2"
                d="M4 7v10c0 2.21 3.582 4 8 4s8-1.79 8-4V7M4 7c0 2.21 3.582 4 8 4s8-1.79 8-4"
              />
            </svg>
            <span class="flex-1 text-left">{{
              t('management.knowledgeManagement')
            }}</span>
            <svg
              class="w-4 h-4 transition-transform"
              :class="dataManagementMenuOpen ? 'rotate-90' : ''"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                stroke-linecap="round"
                stroke-linejoin="round"
                stroke-width="2"
                d="M9 5l7 7-7 7"
              />
            </svg>
          </button>
          <Transition
            @after-enter="keepActiveItemVisible"
            enter-active-class="transition-all duration-200 ease-out"
            enter-from-class="opacity-0 max-h-0"
            enter-to-class="opacity-100 max-h-96"
            leave-active-class="transition-all duration-200 ease-in"
            leave-from-class="opacity-100 max-h-96"
            leave-to-class="opacity-0 max-h-0"
          >
            <div
              v-if="dataManagementMenuOpen"
              id="admin-sidebar-data-menu"
              class="submenu"
            >
              <router-link
                to="/management/lens/datasources"
                class="admin-nav-item admin-nav-item-child"
                :class="
                  isActive('/management/lens/datasources')
                    ? 'admin-nav-item-active'
                    : ''
                "
                @click="isMobile && $emit('close')"
                @mouseenter="preloadRoute('/management/lens/datasources')"
              >
                <AdminNavIcon name="database" />
                <span>{{ t('lensAdmin.pages.datasources.title') }}</span>
              </router-link>
              <router-link
                to="/management/lens/resources/settings"
                class="admin-nav-item admin-nav-item-child"
                :class="
                  isActive('/management/lens/resources/settings')
                    ? 'admin-nav-item-active'
                    : ''
                "
                @click="isMobile && $emit('close')"
                @mouseenter="
                  preloadRoute('/management/lens/resources/settings')
                "
              >
                <svg
                  class="w-4 h-4"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z"
                  />
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"
                  />
                </svg>
                <span>{{ t('lensAdmin.pages.resourceSettings.title') }}</span>
              </router-link>
            </div>
          </Transition>
        </div>

        <div
          v-if="userStore.userHasFeature('admin_console')"
          class="menu-group"
        >
          <button
            class="admin-nav-item admin-nav-item-parent w-full"
            :aria-expanded="pluginMenuOpen"
            aria-controls="admin-sidebar-plugin-menu"
            @click="toggleMenu('plugins')"
          >
            <span class="flex-1 text-left">{{
              t('management.pluginManagement')
            }}</span>
            <ChevronDown
              :size="12"
              :class="pluginMenuOpen ? '' : '-rotate-90'"
              aria-hidden="true"
            />
          </button>
          <div
            v-if="pluginMenuOpen"
            id="admin-sidebar-plugin-menu"
            class="submenu"
          >
            <router-link
              to="/management/lens/resources/marketplace"
              class="admin-nav-item admin-nav-item-child"
              :class="
                isActive('/management/lens/resources/marketplace')
                  ? 'admin-nav-item-active'
                  : ''
              "
              @click="isMobile && $emit('close')"
            >
              <AdminNavIcon name="sparkles" />
              <span>{{ t('catalog.marketplace') }}</span>
            </router-link>
            <router-link
              to="/management/lens/resources/connections"
              class="admin-nav-item admin-nav-item-child"
              :class="
                isActive('/management/lens/resources/connections')
                  ? 'admin-nav-item-active'
                  : ''
              "
              @click="isMobile && $emit('close')"
              @mouseenter="
                preloadRoute('/management/lens/resources/connections')
              "
            >
              <AdminNavIcon name="key" />
              <span>{{ t('lensAdmin.pages.connections.title') }}</span>
            </router-link>
          </div>
        </div>

        <div
          v-if="userStore.userHasFeature('admin_console')"
          class="menu-group"
        >
          <button
            @click="toggleUserManagementMenu"
            :aria-expanded="userManagementMenuOpen"
            aria-controls="admin-sidebar-users-menu"
            :class="[
              'admin-nav-item admin-nav-item-parent w-full',
              parentActiveClass('users')
            ]"
          >
            <svg
              class="w-5 h-5"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                stroke-linecap="round"
                stroke-linejoin="round"
                stroke-width="2"
                d="M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197M13 7a4 4 0 11-8 0 4 4 0 018 0z"
              />
            </svg>
            <span class="flex-1 text-left">{{
              t('management.tenantManagement')
            }}</span>
            <svg
              class="w-4 h-4 transition-transform"
              :class="userManagementMenuOpen ? 'rotate-90' : ''"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                stroke-linecap="round"
                stroke-linejoin="round"
                stroke-width="2"
                d="M9 5l7 7-7 7"
              />
            </svg>
          </button>
          <Transition
            @after-enter="keepActiveItemVisible"
            enter-active-class="transition-all duration-200 ease-out"
            enter-from-class="opacity-0 max-h-0"
            enter-to-class="opacity-100 max-h-96"
            leave-active-class="transition-all duration-200 ease-in"
            leave-from-class="opacity-100 max-h-96"
            leave-to-class="opacity-0 max-h-0"
          >
            <div
              v-if="userManagementMenuOpen"
              id="admin-sidebar-users-menu"
              class="submenu"
            >
              <router-link
                to="/management/tenant"
                class="admin-nav-item admin-nav-item-child"
                :class="
                  isActive('/management/tenant') ? 'admin-nav-item-active' : ''
                "
                @click="isMobile && $emit('close')"
                @mouseenter="preloadRoute('/management/tenant')"
              >
                <AdminNavIcon name="layers" />
                <span>{{ t('management.tenantInfo') }}</span>
              </router-link>
              <router-link
                v-if="!userStore.delegation"
                to="/management/users"
                class="admin-nav-item admin-nav-item-child"
                :class="
                  isActive('/management/users') ? 'admin-nav-item-active' : ''
                "
                @click="isMobile && $emit('close')"
                @mouseenter="preloadRoute('/management/users')"
              >
                <AdminNavIcon name="users" />
                <span>{{ t('management.userManagement') }}</span>
              </router-link>
              <router-link
                v-if="!userStore.delegation"
                to="/management/groups"
                class="admin-nav-item admin-nav-item-child"
                :class="
                  isActive('/management/groups') ? 'admin-nav-item-active' : ''
                "
                @click="isMobile && $emit('close')"
                @mouseenter="preloadRoute('/management/groups')"
              >
                <AdminNavIcon name="layers" />
                <span>{{ t('management.groupManagement') }}</span>
              </router-link>
              <router-link
                v-if="!userStore.delegation"
                to="/management/api-keys"
                class="admin-nav-item admin-nav-item-child"
                :class="
                  isActive('/management/api-keys')
                    ? 'admin-nav-item-active'
                    : ''
                "
                @click="isMobile && $emit('close')"
                @mouseenter="preloadRoute('/management/api-keys')"
              >
                <AdminNavIcon name="key" />
                <span>{{ t('management.tenantApiKeyTitle') }}</span>
              </router-link>
            </div>
          </Transition>
        </div>

        <div
          v-if="userStore.userHasFeature('admin_console')"
          class="menu-group"
        >
          <button
            @click="toggleLLMMenu"
            :aria-expanded="llmMenuOpen"
            aria-controls="admin-sidebar-llm"
            :class="[
              'admin-nav-item admin-nav-item-parent w-full',
              parentActiveClass('llm')
            ]"
          >
            <svg
              class="w-5 h-5"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                stroke-linecap="round"
                stroke-linejoin="round"
                stroke-width="2"
                d="M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z"
              />
            </svg>
            <span class="flex-1 text-left">{{ t('llm.menuTitle') }}</span>
            <svg
              class="w-4 h-4 transition-transform"
              :class="llmMenuOpen ? 'rotate-90' : ''"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                stroke-linecap="round"
                stroke-linejoin="round"
                stroke-width="2"
                d="M9 5l7 7-7 7"
              />
            </svg>
          </button>
          <Transition
            @after-enter="keepActiveItemVisible"
            enter-active-class="transition-all duration-200 ease-out"
            enter-from-class="opacity-0 max-h-0"
            enter-to-class="opacity-100 max-h-96"
            leave-active-class="transition-all duration-200 ease-in"
            leave-from-class="opacity-100 max-h-96"
            leave-to-class="opacity-0 max-h-0"
          >
            <div v-if="llmMenuOpen" id="admin-sidebar-llm" class="submenu">
              <router-link
                to="/management/llm/stats"
                class="admin-nav-item admin-nav-item-child"
                :class="
                  isActive('/management/llm/stats')
                    ? 'admin-nav-item-active'
                    : ''
                "
                @click="isMobile && $emit('close')"
                @mouseenter="preloadRoute('/management/llm/stats')"
              >
                <AdminNavIcon name="chart" />
                <span>{{ t('llm.stats.title') }}</span>
              </router-link>
              <router-link
                to="/management/llm/usage"
                class="admin-nav-item admin-nav-item-child"
                :class="
                  isActive('/management/llm/usage')
                    ? 'admin-nav-item-active'
                    : ''
                "
                @click="isMobile && $emit('close')"
                @mouseenter="preloadRoute('/management/llm/usage')"
              >
                <AdminNavIcon name="list" />
                <span>{{ t('llm.usage.title') }}</span>
              </router-link>
              <router-link
                to="/management/llm/config"
                class="admin-nav-item admin-nav-item-child"
                :class="
                  isActive('/management/llm/config')
                    ? 'admin-nav-item-active'
                    : ''
                "
                @click="isMobile && $emit('close')"
                @mouseenter="preloadRoute('/management/llm/config')"
              >
                <AdminNavIcon name="key" />
                <span>{{ t('llm.config.title') }}</span>
              </router-link>
            </div>
          </Transition>
        </div>

        <div
          v-if="userStore.userHasFeature('admin_console')"
          class="menu-group"
        >
          <button
            @click="toggleNotificationManagementMenu"
            :aria-expanded="notificationManagementMenuOpen"
            aria-controls="admin-sidebar-notifications-menu"
            :class="[
              'admin-nav-item admin-nav-item-parent w-full',
              parentActiveClass('notifications')
            ]"
          >
            <svg
              class="w-5 h-5"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                stroke-linecap="round"
                stroke-linejoin="round"
                stroke-width="2"
                d="M15 17h5l-1.405-1.405A2.032 2.032 0 0118 14.158V11a6.002 6.002 0 00-4-5.659V5a2 2 0 10-4 0v.341C7.67 6.165 6 8.388 6 11v3.159c0 .538-.214 1.055-.595 1.436L4 17h5m6 0v1a3 3 0 11-6 0v-1m6 0H9"
              />
            </svg>
            <span class="flex-1 text-left">{{
              t('notificationManagement.menuTitle')
            }}</span>
            <svg
              class="w-4 h-4 transition-transform"
              :class="notificationManagementMenuOpen ? 'rotate-90' : ''"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                stroke-linecap="round"
                stroke-linejoin="round"
                stroke-width="2"
                d="M9 5l7 7-7 7"
              />
            </svg>
          </button>
          <Transition
            @after-enter="keepActiveItemVisible"
            enter-active-class="transition-all duration-200 ease-out"
            enter-from-class="opacity-0 max-h-0"
            enter-to-class="opacity-100 max-h-screen"
            leave-active-class="transition-all duration-200 ease-in"
            leave-from-class="opacity-100 max-h-screen"
            leave-to-class="opacity-0 max-h-0"
          >
            <div
              v-if="notificationManagementMenuOpen"
              id="admin-sidebar-notifications-menu"
              class="submenu"
            >
              <router-link
                to="/management/notifier/channels"
                class="admin-nav-item admin-nav-item-child"
                :class="
                  isActive('/management/notifier/channels')
                    ? 'admin-nav-item-active'
                    : ''
                "
                @click="isMobile && $emit('close')"
                @mouseenter="preloadRoute('/management/notifier/channels')"
              >
                <AdminNavIcon name="send" />
                <span>{{
                  t('notificationManagement.channels.menuTitle')
                }}</span>
              </router-link>
              <router-link
                to="/management/alerts/rules"
                class="admin-nav-item admin-nav-item-child"
                :class="
                  isActive('/management/alerts/rules')
                    ? 'admin-nav-item-active'
                    : ''
                "
                @click="isMobile && $emit('close')"
                @mouseenter="preloadRoute('/management/alerts/rules')"
              >
                <AdminNavIcon name="bell" />
                <span>{{ t('alertManagement.rules.menuTitle') }}</span>
              </router-link>
              <router-link
                to="/management/alerts/events"
                class="admin-nav-item admin-nav-item-child"
                :class="
                  isActive('/management/alerts/events')
                    ? 'admin-nav-item-active'
                    : ''
                "
                @click="isMobile && $emit('close')"
                @mouseenter="preloadRoute('/management/alerts/events')"
              >
                <AdminNavIcon name="list" />
                <span>{{ t('alertManagement.events.menuTitle') }}</span>
              </router-link>
            </div>
          </Transition>
        </div>
      </div>
    </nav>
    <AdminAccountMenu />
  </aside>
</template>

<script setup>
import { CalendarClock, ChevronDown } from '@lucide/vue'
import { computed, nextTick, onMounted, ref, toRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import {
  getAdminSidebarMenu,
  getTenantMenuSearchItems,
  toggleAdminSidebarMenu
} from '@/admin/layout/adminSidebarState'
import AdminAccountMenu from './AdminAccountMenu.vue'
import AdminNavIcon from './AdminNavIcon.vue'
import SidebarMenuSearch from './SidebarMenuSearch.vue'
import { useIsMobile } from '@/composables/useIsMobile'
import { useTenantLogo } from '@/composables/useTenantLogo'
import { useUiStore } from '@/store/ui'
import { useUserStore } from '@/store/user'
import { canManageTenantAutomations } from '@/utils/platformAccess'

const props = defineProps({
  showMobileMenu: {
    type: Boolean,
    default: false
  },
  logoVersion: { type: Number, default: 0 }
})

const emit = defineEmits(['close'])

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const uiStore = useUiStore()
const userStore = useUserStore()
const tenantLogo = useTenantLogo(toRef(props, 'logoVersion'))
const canManageAutomations = computed(() =>
  canManageTenantAutomations(userStore.userInfo, userStore.delegation)
)
const searching = ref(false)
const searchItems = computed(() =>
  getTenantMenuSearchItems({
    adminConsole: userStore.userHasFeature('admin_console'),
    automations: canManageAutomations.value,
    evaluations: userStore.userHasFeature('run_evaluations'),
    delegated: !!userStore.delegation
  }).map((item) => ({
    ...item,
    label: t(item.label),
    group: t(item.group)
  }))
)
const navigation = ref(null)
const activeMenu = computed(() => getAdminSidebarMenu(route.path))
const openMenus = computed({
  get: () => uiStore.adminSidebarOpenMenus,
  set: (value) => (uiStore.adminSidebarOpenMenus = value)
})
const overviewMenuOpen = computed(() => openMenus.value.has('overview'))
const userManagementMenuOpen = computed(() => openMenus.value.has('users'))
const lensMenuOpen = computed(() => openMenus.value.has('lens'))
const pluginMenuOpen = computed(() => openMenus.value.has('plugins'))
const dataManagementMenuOpen = computed(() => openMenus.value.has('data'))
const llmMenuOpen = computed(() => openMenus.value.has('llm'))
const notificationManagementMenuOpen = computed(() =>
  openMenus.value.has('notifications')
)

const { isMobile } = useIsMobile(821)

const saveScrollPosition = () => {
  if (!navigation.value) return
  uiStore.adminSidebarScrollTop = navigation.value.scrollTop
}

const handleNavigationKeydown = (event) => {
  const container = navigation.value
  if (!container || event.target !== container) return

  const scrollAmounts = {
    ArrowDown: 40,
    ArrowUp: -40,
    PageDown: container.clientHeight,
    PageUp: -container.clientHeight
  }
  const top = scrollAmounts[event.key]
  if (top === undefined) return

  event.preventDefault()
  container.scrollBy({ top })
}

const keepActiveItemVisible = () => {
  const container = navigation.value
  const activeItem = container?.querySelector('.admin-nav-item-active')
  if (!container || !activeItem) return

  const containerRect = container.getBoundingClientRect()
  const activeRect = activeItem.getBoundingClientRect()

  if (activeRect.top < containerRect.top) {
    container.scrollTop -= containerRect.top - activeRect.top
  } else if (activeRect.bottom > containerRect.bottom) {
    container.scrollTop += activeRect.bottom - containerRect.bottom
  }

  uiStore.adminSidebarScrollTop = container.scrollTop
}

const isActive = (path) => {
  return route.path === path || route.path.startsWith(path + '/')
}

const parentActiveClass = (menu) => {
  return activeMenu.value === menu && !openMenus.value.has(menu)
    ? 'admin-nav-item-parent-active'
    : ''
}

const toggleMenu = (menu) => {
  openMenus.value = new Set(toggleAdminSidebarMenu(openMenus.value, menu))
}

const toggleUserManagementMenu = () => toggleMenu('users')
const toggleLensMenu = () => toggleMenu('lens')
const toggleDataManagementMenu = () => toggleMenu('data')
const toggleLLMMenu = () => toggleMenu('llm')
const toggleNotificationManagementMenu = () => toggleMenu('notifications')

const handleSubmenuClick = (event) => {
  if (
    (event.button !== undefined && event.button !== 0) ||
    event.altKey ||
    event.ctrlKey ||
    event.metaKey ||
    event.shiftKey
  )
    return

  const link = event.target?.closest?.('a')
  const menu = getAdminSidebarMenu(link?.getAttribute('href') || '')
  if (menu) {
    openMenus.value = new Set([menu])
  }
}

const handleSearchNavigate = (item) => {
  const menu = getAdminSidebarMenu(item.path)
  if (menu) openMenus.value = new Set([menu])
  if (isMobile.value) emit('close')
}

watch(
  () => route.path,
  async (newPath) => {
    const routeMenu = getAdminSidebarMenu(newPath)
    if (routeMenu) {
      openMenus.value.add(routeMenu)
    }

    if (navigation.value) {
      await nextTick()
      keepActiveItemVisible()
    }
  },
  { immediate: true }
)

onMounted(async () => {
  await nextTick()
  navigation.value.scrollTop = uiStore.adminSidebarScrollTop
  keepActiveItemVisible()
})

const preloadCache = new Set()
const preloadRoute = (path) => {
  if (preloadCache.has(path)) return
  try {
    const r = router.resolve(path)
    if (r.matched.length > 0 && r.matched[0].components) {
      Object.values(r.matched[0].components).forEach((component) => {
        if (typeof component === 'function') {
          preloadCache.add(path)
          component().catch(() => preloadCache.delete(path))
        }
      })
    }
  } catch (_) {
    preloadCache.delete(path)
  }
}
</script>

<style scoped>
.admin-sidebar-navigation {
  padding: 8px;
}
.admin-nav-item {
  display: flex;
  min-height: 40px;
  align-items: center;
  gap: 9px;
  border-radius: 12px;
  padding: 0 8px;
  color: var(--admin-nav-fg);
  font-size: 14px;
  font-weight: 500;
  line-height: 1;
  transition: background-color 150ms;
}
.admin-nav-item:hover {
  background: var(--admin-nav-hover);
}
.admin-nav-item-active,
.admin-nav-item-child.admin-nav-item-active {
  background: var(--admin-nav-selected);
  color: var(--admin-nav-on);
  font-weight: 600;
  box-shadow: var(--admin-nav-selected-shadow);
}
.admin-nav-item-parent {
  min-height: 32px;
  border-radius: 0;
  padding: 14px 8px 6px;
  color: var(--admin-nav-muted);
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
}
.admin-nav-item-parent > svg:first-child:not(:last-child) {
  display: none;
}
.admin-nav-item-parent > svg:last-child {
  width: 12px;
  height: 12px;
  margin-left: auto;
}
.admin-nav-item-parent[aria-expanded='true'] {
  margin-bottom: 1px;
}
.admin-nav-item-child {
  margin: 0;
}
.admin-nav-item svg {
  width: 18px;
  height: 18px;
  flex-shrink: 0;
}
.admin-nav-item:not(.admin-nav-item-parent) svg {
  opacity: 0.85;
}
.menu-group {
  margin: 1px 0 0;
}
.submenu {
  display: flex;
  flex-direction: column;
  gap: 1px;
  margin: 0;
  padding: 0;
}
.admin-sidebar-navigation > div > .overview-group {
  margin-bottom: 0;
}
.overview-heading {
  min-height: 22px;
  padding-top: 4px;
}
@media (max-width: 820px), (pointer: coarse) {
  .admin-nav-item {
    min-height: 44px;
  }
}
</style>
