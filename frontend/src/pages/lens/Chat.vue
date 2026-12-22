<template>
  <ErrorPage
    v-if="archivedAssistantName !== null"
    :code="410"
    :title="t('archivedAssistantLink.title')"
    :description="
      t('archivedAssistantLink.description', { name: archivedAssistantName })
    "
    @workspace="router.push({ name: 'Dashboard' })"
  >
    <template #recovery>
      <BaseButton
        class="error-retry"
        variant="ghost"
        :aria-busy="assistantLoadRetrying"
        @click="retryAssistantLoad"
      >
        {{ t('applicationError.retry') }}
      </BaseButton>
    </template>
  </ErrorPage>
  <div
    v-else
    class="lens-chat-page qa-screen-view"
    :class="{
      'visual-viewport-constrained': visualViewportConstrained
    }"
    :style="mobileViewportStyle"
  >
    <Transition
      enter-active-class="transition-opacity duration-200"
      enter-from-class="opacity-0"
      enter-to-class="opacity-100"
      leave-active-class="transition-opacity duration-150"
      leave-from-class="opacity-100"
      leave-to-class="opacity-0"
    >
      <div
        v-if="sidebarOpen && isMobile"
        class="fixed inset-0 z-20 bg-[#2a2722]/35"
        @click="closeMobileSidebar"
      />
    </Transition>

    <aside
      v-if="!isAnonymous"
      id="chat-sidebar"
      ref="sidebarElement"
      class="sidebar"
      :aria-label="t('lens.chat.sessionLists')"
      :inert="isMobile && !sidebarOpen"
      :aria-hidden="isMobile && !sidebarOpen"
      :class="[
        sidebarOpen && isMobile ? 'sidebar-open' : '',
        sidebarCollapsedActive ? 'sidebar-collapsed' : 'sidebar-expanded'
      ]"
    >
      <div class="sidebar-navigation">
        <div class="side-head">
          <div
            class="sidebar-brand"
            :class="sidebarCollapsedActive ? 'sidebar-brand-collapsed' : ''"
          >
            <button
              type="button"
              class="sidebar-brand-link"
              :aria-label="
                sidebarCollapsedActive
                  ? t('common.expand')
                  : t('management.logoTitle')
              "
              @click="handleSidebarLogoClick"
            >
              <span
                class="sidebar-logo-stage"
                :class="
                  sidebarCollapsedActive ? 'sidebar-logo-stage-collapsed' : ''
                "
              >
                <div
                  v-if="tenantLogo"
                  class="sidebar-logo-layer sidebar-wordmark-layer"
                >
                  <img :src="tenantLogo" alt="" class="tenant-sidebar-logo" />
                  <BrandLogo variant="wordmark" />
                </div>
                <BrandLogo
                  v-else
                  variant="wordmark"
                  wrapperClass="sidebar-logo-layer sidebar-wordmark-layer"
                />
                <div
                  v-if="tenantLogo"
                  class="sidebar-logo-layer sidebar-mark-layer"
                >
                  <img :src="tenantLogo" alt="" class="tenant-sidebar-logo" />
                </div>
                <BrandLogo
                  v-else
                  variant="mark"
                  wrapperClass="sidebar-logo-layer sidebar-mark-layer"
                />
              </span>
            </button>
            <button
              v-if="!isMobile && !sidebarToggleInHeader"
              ref="desktopSidebarToggle"
              class="sidebar-collapse-btn"
              type="button"
              :aria-label="
                sidebarCollapsedActive
                  ? t('common.expand')
                  : t('common.collapse')
              "
              :aria-expanded="!sidebarCollapsedActive"
              aria-controls="chat-sidebar"
              @click="sidebarCollapsed = !sidebarCollapsed"
            >
              <PanelLeftClose
                v-if="!sidebarCollapsedActive"
                :size="20"
                :stroke-width="2.1"
                aria-hidden="true"
              />
              <PanelLeftOpen
                v-else
                :size="20"
                :stroke-width="2.1"
                aria-hidden="true"
              />
            </button>
            <button
              v-else-if="isMobile"
              ref="mobileSidebarClose"
              class="sidebar-collapse-btn"
              type="button"
              :aria-label="t('common.close')"
              @click="closeMobileSidebar"
            >
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="2.25"
                aria-hidden="true"
              >
                <path
                  d="M6 18L18 6M6 6l12 12"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                />
              </svg>
            </button>
          </div>

          <WorkspaceMode :compact="sidebarCollapsedActive && !isMobile" />
          <WorkspaceSidebarSearch
            v-if="!sidebarCollapsedActive || isMobile"
            class="sidebar-search"
          >
            <input
              ref="sessionSearchInput"
              v-model="sessionSearchQuery"
              type="search"
              :disabled="!booted || !hasAssistant"
              :placeholder="t('lens.chat.searchSessions')"
              :aria-label="t('lens.chat.searchSessions')"
              :aria-keyshortcuts="isMobile ? undefined : '/'"
              @keydown.esc="clearSessionSearchOnEscape"
            />
            <kbd v-if="!isMobile" aria-hidden="true">/</kbd>
          </WorkspaceSidebarSearch>
          <button
            ref="newChatButton"
            class="new-chat-btn"
            :class="sidebarCollapsedActive ? 'new-chat-btn-collapsed' : ''"
            type="button"
            :disabled="
              selectedAssistant?.is_enabled === false || noAvailableAssistant
            "
            @click="startSidebarConversation"
          >
            <Plus :size="18" :stroke-width="2.25" aria-hidden="true" />
            <span v-if="!sidebarCollapsedActive || isMobile">
              {{ t('lens.chat.newSession') }}
            </span>
          </button>
        </div>

        <div class="side-scroll">
          <section
            v-if="!sidebarCollapsedActive || isMobile"
            class="sessions-section"
          >
            <div
              v-if="sessionSearchActive"
              class="sessions-list"
              :aria-busy="sessionSearchStatus === 'loading'"
            >
              <p
                v-if="sessionSearchStatus === 'loading'"
                class="session-list-empty"
                role="status"
              >
                {{ t('common.loading') }}
              </p>
              <div
                v-else-if="sessionSearchStatus === 'error'"
                class="session-list-error"
                role="alert"
              >
                <p>{{ t('lens.chat.searchSessionsFailed') }}</p>
                <button type="button" @click="retrySessionSearch">
                  {{ t('lens.chat.retryAction') }}
                </button>
              </div>
              <p
                v-else-if="!searchedSessions.length"
                class="session-list-empty"
                role="status"
              >
                {{ t('lens.chat.noSearchResults') }}
              </p>
              <template v-else>
                <button
                  v-for="session in searchedSessions"
                  :key="session.uuid"
                  type="button"
                  class="session-search-result"
                  @click="selectSearchedSession(session)"
                >
                  <span class="truncate">
                    {{ session.title || t('lens.chat.untitledSession') }}
                  </span>
                  <span class="session-search-result-state">
                    {{
                      t(
                        session.archived
                          ? 'lens.chat.archivedSessions'
                          : 'lens.chat.sessions'
                      )
                    }}
                  </span>
                </button>
              </template>
            </div>
            <div
              v-else-if="sessionHistoryCollapsed && !isMobile"
              class="sessions-collapsed"
            >
              <button
                type="button"
                class="sessions-collapsed-trigger"
                :aria-label="t('lens.chat.sessions')"
                :title="t('lens.chat.sessions')"
                @click="sessionHistoryCollapsed = false"
              >
                <span>{{ t('lens.chat.sessions') }}</span>
                <ChevronRight :size="15" :stroke-width="2" aria-hidden="true" />
              </button>
              <button
                type="button"
                class="sessions-collapsed-action"
                :aria-label="t('lens.chat.newSession')"
                :title="t('lens.chat.newSession')"
                :disabled="
                  selectedAssistant?.is_enabled === false ||
                  noAvailableAssistant
                "
                @click="createNewSession"
              >
                <Pencil :size="16" :stroke-width="2" aria-hidden="true" />
              </button>
            </div>
            <template v-else>
              <div class="sessions-head">
                <h2 class="sr-only">{{ t('lens.chat.sessionLists') }}</h2>
                <div
                  class="session-filters"
                  role="group"
                  :aria-label="t('lens.chat.sessionLists')"
                >
                  <button
                    type="button"
                    :class="{ 'session-filter-active': !showArchivedSessions }"
                    :aria-pressed="!showArchivedSessions"
                    @click="switchSessionView(false)"
                  >
                    {{ t('lens.chat.sessions') }}
                  </button>
                  <button
                    type="button"
                    :class="{ 'session-filter-active': showArchivedSessions }"
                    :aria-pressed="showArchivedSessions"
                    @click="switchSessionView(true)"
                  >
                    {{ t('lens.chat.archivedSessions') }}
                  </button>
                  <button
                    v-if="!isMobile"
                    type="button"
                    class="sessions-collapse-toggle"
                    :aria-label="t('common.collapse')"
                    :title="t('common.collapse')"
                    @click="sessionHistoryCollapsed = true"
                  >
                    <ChevronUp
                      :size="15"
                      :stroke-width="2"
                      aria-hidden="true"
                    />
                  </button>
                </div>
              </div>
              <div ref="sessionListRef" class="sessions-list">
                <div v-if="sessionsLoading" class="session-list-loading">
                  <BaseLoading />
                </div>
                <template v-else>
                  <template
                    v-for="group in sidebarSessionGroups"
                    :key="group.key"
                  >
                    <h3 class="sidebar-session-group">
                      {{
                        t(
                          group.key === 'pinned'
                            ? 'lens.chat.pinned'
                            : 'lens.history.' + group.key
                        )
                      }}
                    </h3>
                    <div
                      v-for="session in group.sessions"
                      :key="session.uuid"
                      class="session-item"
                      :class="{
                        'session-item-active':
                          selectedSessionUuid === session.uuid
                      }"
                    >
                      <input
                        v-if="renamingSessionUuid === session.uuid"
                        v-model="renameDraft"
                        class="session-rename-input"
                        :placeholder="t('lens.chat.untitledSession')"
                        @click.stop
                        @keydown.enter.stop.prevent="saveRename(session)"
                        @keydown.esc.stop="cancelRename"
                        @blur="saveRename(session)"
                      />
                      <template v-else>
                        <button
                          type="button"
                          class="session-select"
                          :aria-current="
                            selectedSessionUuid === session.uuid
                              ? 'true'
                              : undefined
                          "
                          :title="
                            session.title || t('lens.chat.untitledSession')
                          "
                          @click="selectSidebarSession(session)"
                        >
                          <div class="session-title-row">
                            <Pin
                              v-if="session.pinned_at"
                              class="session-pinned-icon"
                              :size="13"
                              :stroke-width="2.2"
                              :aria-label="t('lens.chat.pinned')"
                            />
                            <MessageSquare
                              v-else
                              class="session-icon"
                              :size="14"
                              :stroke-width="1.8"
                              aria-hidden="true"
                            />
                            <div class="session-title">
                              {{
                                session.title || t('lens.chat.untitledSession')
                              }}
                            </div>
                          </div>
                        </button>

                        <div class="flex shrink-0 items-center gap-1">
                          <span
                            v-if="sessionActivity.hasActivity(session.uuid)"
                            class="session-activity-indicator"
                            :title="t('lens.chat.sessionActive')"
                          >
                            <LoaderCircle
                              :size="15"
                              :stroke-width="2.2"
                              aria-hidden="true"
                            />
                            <span class="sr-only">
                              {{ t('lens.chat.sessionActive') }}
                            </span>
                          </span>
                          <span
                            v-else-if="sessionHasUnreadAnswer(session.uuid)"
                            class="session-unread-indicator"
                            :title="t('lens.chat.unreadAnswer')"
                          >
                            <span class="sr-only">
                              {{ t('lens.chat.unreadAnswer') }}
                            </span>
                          </span>
                          <RowActionMenu
                            class="session-overflow"
                            placement="right"
                            :actions="sessionActions(session)"
                            :label="
                              t('lens.chat.sessionActions', {
                                title:
                                  session.title ||
                                  t('lens.chat.untitledSession')
                              })
                            "
                            @click.stop
                            @select="handleSessionAction(session, $event)"
                          />
                        </div>
                      </template>
                    </div>
                  </template>
                </template>
                <div
                  v-if="sessionsError"
                  class="session-list-error"
                  role="alert"
                >
                  <p>{{ t('lens.chat.sessionHistoryLoadFailed') }}</p>
                  <button
                    ref="sessionRetryButton"
                    type="button"
                    @click="retrySessions"
                  >
                    {{ t('lens.chat.retryAction') }}
                  </button>
                </div>
                <p
                  v-else-if="!sessionsLoading && !sessions.length"
                  class="session-list-empty"
                >
                  {{
                    showArchivedSessions
                      ? t('lens.chat.noArchivedSessions')
                      : t('lens.chat.noRecentSessions')
                  }}
                </p>
              </div>
            </template>
          </section>
        </div>
      </div>

      <div class="sidebar-footer">
        <UserDock
          v-if="chatRouteActive"
          :collapsed="sidebarCollapsedActive"
          :is-mobile="isMobile"
          @require-login="requireLogin"
          @open-my-shares="openMyShares"
        />
      </div>
    </aside>

    <main
      class="main-shell"
      :class="{
        'main-shell-empty':
          isEmptyConversation && !showMyShares && !historyOpen,
        'main-shell-guest': isAnonymous
      }"
    >
      <header v-if="isAnonymous" class="chat-header chat-guest-header">
        <span class="chat-guest-brand" aria-hidden="true">
          <BrandLogo variant="mark" />
        </span>
        <div class="chat-guest-identity">
          <div class="chat-header-title" :title="publicAssistant?.name">
            {{ publicAssistant?.name || 'SourceLens' }}
          </div>
          <p
            v-if="publicAssistant"
            class="chat-guest-meta"
            :title="publicAssistant.slug"
          >
            {{ t('lens.chat.guestMeta', { slug: publicAssistant.slug }) }}
          </p>
        </div>
        <button type="button" class="chat-guest-login" @click="requireLogin">
          {{ t('auth.login') }}
        </button>
      </header>
      <div
        v-else-if="isMobile"
        ref="mobileTopbar"
        class="mobile-topbar"
        :class="{ 'mobile-topbar-panel': showMyShares || historyOpen }"
      >
        <button
          ref="mobileSidebarToggle"
          type="button"
          class="sidebar-collapse-btn"
          :aria-label="
            t(
              showMyShares || historyOpen
                ? 'management.openNavigation'
                : 'lens.chat.sessions'
            )
          "
          :aria-expanded="sidebarOpen"
          aria-controls="chat-sidebar"
          @click="openMobileSidebar"
        >
          <Menu v-if="showMyShares || historyOpen" aria-hidden="true" />
          <PanelLeftOpen
            v-else
            :size="20"
            :stroke-width="2.1"
            aria-hidden="true"
          />
        </button>
        <button
          v-if="showMyShares || historyOpen"
          ref="mobilePanelBack"
          type="button"
          class="sidebar-collapse-btn"
          :aria-label="t('common.back')"
          @click="closePanel"
        >
          <ArrowLeft aria-hidden="true" />
        </button>
        <div class="mobile-topbar-title">
          <span v-if="showMyShares" class="mobile-topbar-title-text">
            {{ t('lens.qa.mineTitle') }}
          </span>
          <span
            v-else-if="historyOpen"
            class="mobile-topbar-title-text"
            :title="historyPanelTitle"
          >
            {{ historyPanelTitle }}
          </span>
          <AssistantSwitcher
            v-else-if="switchable"
            ref="headerAssistantSwitcher"
            mode="header"
          />
          <span v-else class="mobile-topbar-title-text">
            {{ assistantName }}
          </span>
        </div>
        <router-link
          v-if="assistantSlug && !isAnonymous && !historyOpen && !showMyShares"
          :to="{
            name: 'LensAssistantHistory',
            params: { slug: assistantSlug }
          }"
          class="sidebar-collapse-btn"
          :aria-label="t('lens.history.title')"
        >
          <History :size="20" :stroke-width="2.1" aria-hidden="true" />
        </router-link>
        <button
          v-if="hasAssistant && !showMyShares && !historyOpen"
          type="button"
          class="sidebar-collapse-btn"
          :aria-label="t('lens.chat.newSession')"
          :disabled="selectedAssistant?.is_enabled === false"
          @click="createNewSession"
        >
          <Plus :size="20" :stroke-width="2.1" aria-hidden="true" />
        </button>
      </div>
      <header
        v-else-if="showMyShares || historyOpen || assistantName"
        ref="desktopHeader"
        class="chat-header"
        :class="{ 'chat-header-list': showMyShares || historyOpen }"
      >
        <template v-if="showMyShares">
          <button
            type="button"
            class="chat-header-back"
            :aria-label="t('common.back')"
            @click="closeMyShares"
          >
            <ArrowLeft :size="18" :stroke-width="2.1" aria-hidden="true" />
          </button>
          <span class="chat-header-title">{{ t('lens.qa.mineTitle') }}</span>
        </template>
        <template v-else-if="historyOpen">
          <button
            type="button"
            class="chat-header-back"
            :aria-label="t('common.back')"
            @click="closePanel"
          >
            <ArrowLeft :size="18" :stroke-width="2.1" aria-hidden="true" />
          </button>
          <span class="chat-header-title"
            >{{ assistantName }} / {{ t('lens.history.title') }}</span
          >
        </template>
        <template v-else>
          <div class="chat-header-leading">
            <button
              ref="desktopSidebarToggle"
              type="button"
              class="sidebar-collapse-btn chat-header-sidebar-toggle"
              :aria-label="
                sidebarCollapsedActive
                  ? t('common.expand')
                  : t('common.collapse')
              "
              :aria-expanded="!sidebarCollapsedActive"
              aria-controls="chat-sidebar"
              @click="sidebarCollapsed = !sidebarCollapsed"
            >
              <component
                :is="sidebarCollapsedActive ? PanelLeftOpen : PanelLeftClose"
                :stroke-width="2.1"
                aria-hidden="true"
              />
            </button>
            <div class="chat-header-assistant">
              <AssistantSwitcher
                v-if="switchable"
                ref="headerAssistantSwitcher"
                mode="header"
              />
              <div v-else class="chat-header-title">{{ assistantName }}</div>
              <p
                v-if="
                  assistantDescription &&
                  (!switchable || isSmartCollaborationRoute)
                "
                class="chat-header-description"
                :title="assistantDescription"
              >
                {{ assistantDescription }}
              </p>
            </div>
          </div>
          <router-link
            v-if="assistantSlug"
            :to="`/lens/assistants/${assistantSlug}/qa`"
            class="chat-header-link chat-header-link-public"
            :aria-label="t('lens.qa.publicListLink')"
            :title="t('lens.qa.publicListLink')"
          >
            <MessagesSquare :size="15" :stroke-width="2" aria-hidden="true" />
            <span>{{ t('lens.qa.publicListLink') }}</span>
          </router-link>
          <router-link
            v-if="assistantSlug && !isAnonymous"
            :to="{
              name: 'LensAssistantHistory',
              params: { slug: assistantSlug }
            }"
            class="chat-header-link chat-header-link-history"
            :aria-label="t('lens.history.title')"
            :title="t('lens.history.title')"
          >
            <History :size="15" :stroke-width="2" aria-hidden="true" />
          </router-link>
        </template>
      </header>
      <MySharesPanel
        v-if="showMyShares"
        @go-to-chat="closeMyShares"
        @share-updated="handleShareUpdated"
        @share-removed="handleShareRemoved"
      />
      <SessionHistoryPanel
        v-else-if="historyOpen && assistantSlug"
        :assistant-slug="assistantSlug"
        :assistant-name="assistantName"
        :disabled="selectedAssistant?.is_enabled === false"
        :share-revision="shareRevision"
        @open="openHistorySession"
        @share="openSessionShare"
        @new-chat="createNewSession"
        @deleted="historyDeleted"
        @back="closePanel"
      />
      <template v-else>
        <ModelSetupNotice
          v-if="booted && !isAnonymous && !assistantError"
          class="chat-model-setup"
        />
        <div
          v-if="booted && selectedAssistant?.is_enabled === false"
          class="chat-assistant-disabled"
        >
          <svg
            width="16"
            height="16"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            aria-hidden="true"
          >
            <circle cx="12" cy="12" r="9" />
            <path d="m5.7 5.7 12.6 12.6" />
          </svg>
          <p class="chat-assistant-disabled-copy" role="status">
            <strong>{{ t('lens.chat.assistantPausedTitle') }}</strong
            >{{ t('lens.chat.assistantPausedDescription') }}
          </p>
          <div v-if="switchable" class="chat-assistant-disabled-action">
            <button
              type="button"
              class="sl-dropdown-trigger"
              :aria-expanded="headerAssistantSwitcher?.isOpen || false"
              @click.stop="
                headerAssistantSwitcher?.openFrom($event.currentTarget)
              "
            >
              {{ t('settings.modal.switchAssistantTitle') }}
            </button>
          </div>
        </div>
        <div
          v-if="
            booted &&
            hasAssistant &&
            !isAnonymous &&
            (isOffline || streamRetryAttempt)
          "
          class="chat-connection-banner"
          role="status"
        >
          <WifiOff :size="16" aria-hidden="true" />
          <div class="min-w-0 flex-1">
            <strong>{{
              t(
                isOffline
                  ? 'lens.chat.networkOffline'
                  : 'lens.chat.streamInterrupted'
              )
            }}</strong>
            {{
              streamRetryAttempt
                ? t('lens.chat.reconnectingAttempt', {
                    attempt: streamRetryAttempt
                  })
                : t('lens.chat.reconnecting')
            }}
          </div>
          <LoaderCircle
            class="motion-safe:animate-spin"
            :size="14"
            aria-hidden="true"
          />
        </div>
        <div
          ref="scrollRef"
          class="thread-scroll"
          tabindex="-1"
          @scroll.passive="handleThreadScroll"
        >
          <div v-if="!booted && !assistantLoadRetrying" class="thread-loading">
            <BaseLoading />
          </div>
          <section
            v-else-if="isAnonymous && publicAssistant"
            class="chat-guest-overview"
            aria-labelledby="chat-guest-title"
          >
            <div class="chat-guest-banner">
              <Info :size="16" aria-hidden="true" />
              <p class="min-w-0 flex-1">{{ t('lens.chat.guestBanner') }}</p>
              <button
                type="button"
                class="chat-guest-login"
                @click="requireLogin"
              >
                {{ t('auth.login') }}
              </button>
            </div>
            <div class="chat-guest-about">
              <h1 id="chat-guest-title" class="chat-welcome-title">
                {{ assistantName }}
              </h1>
              <p v-if="assistantDescription" class="chat-welcome-description">
                {{ assistantDescription }}
              </p>
              <router-link
                :to="{
                  name: 'PublicQaList',
                  params: { slug: publicAssistant.slug }
                }"
                class="chat-header-link chat-guest-public-link"
              >
                <MessagesSquare :size="15" aria-hidden="true" />
                {{ t('lens.qa.publicListLink') }}
              </router-link>
            </div>
          </section>
          <div
            v-else-if="
              isAnonymous && assistantError === 'lens.chat.assistantNotFound'
            "
            class="thread-loading"
          >
            <p class="px-4 text-center text-theme-muted" role="status">
              {{ t('lens.chat.loginRequired') }}
            </p>
          </div>
          <AssistantEmptyState
            v-else-if="
              !isAnonymous &&
              ((!booted && assistantLoadRetrying) ||
                assistantError === 'lens.chat.loadFailed')
            "
            variant="error"
            :refreshing="assistantLoadRetrying"
            :error-status="assistantLoadStatus"
            @refresh="retryAssistantLoad"
          />
          <div v-else-if="assistantError" class="thread-loading">
            <p class="max-w-md px-6 text-center text-ink-500" role="alert">
              {{ t(assistantError) }}
            </p>
          </div>
          <div
            v-else-if="!hasAssistant"
            class="thread-loading thread-empty-state"
          >
            <ChatEmptyState :can-create="canCreateAssistant" />
          </div>
          <div v-else class="thread">
            <div v-if="messageLoading" class="thread-loading">
              <BaseLoading />
            </div>
            <div v-else-if="messageError" class="thread-load-error">
              <p>{{ t('lens.chat.sessionHistoryLoadFailed') }}</p>
              <button type="button" @click="retrySelectedSession">
                {{ t('lens.chat.retryAction') }}
              </button>
            </div>
            <div v-else-if="isEmptyConversation" class="chat-welcome">
              <h1 class="chat-welcome-title">
                {{ t('lens.chat.startTitle') }}
              </h1>
              <i18n-t
                keypath="lens.chat.startDescription"
                scope="global"
                tag="p"
                class="chat-welcome-description"
              >
                <template #assistant>
                  <span class="chat-welcome-assistant" :title="assistantName">
                    {{ assistantName }}
                  </span>
                </template>
              </i18n-t>
            </div>
            <div
              v-for="message in decoratedMessages"
              :key="message.uuid"
              class="message-row"
              :class="
                message.role === 'user'
                  ? 'message-row-user'
                  : 'message-row-assistant'
              "
            >
              <span
                v-if="message.role === 'assistant'"
                class="message-avatar-assistant"
                aria-hidden="true"
              >
                <Bot :size="15" />
              </span>
              <div class="message-body">
                <details
                  v-if="
                    structuredProgress(message._runtimeState).items.length ||
                    delegatedTaskGroups(message._runtimeState).length
                  "
                  :open="isProgressExpanded(message)"
                  class="runtime-progress-card"
                  :class="{
                    'is-flat-plan':
                      structuredProgress(message._runtimeState).kind === 'plan'
                  }"
                  @toggle="handleProgressToggle(message, $event)"
                >
                  <summary class="runtime-progress-summary">
                    <span
                      class="runtime-progress-badge"
                      :class="progressBadgeClass(message)"
                      aria-hidden="true"
                    >
                      <span
                        v-if="progressBadgeClass(message) === 'is-running'"
                        class="runtime-progress-badge-spinner"
                      />
                      <svg
                        v-else
                        viewBox="0 0 12 12"
                        fill="none"
                        stroke="currentColor"
                        stroke-width="1.8"
                      >
                        <path
                          v-if="progressBadgeClass(message) === 'is-failed'"
                          d="M3.4 3.4 8.6 8.6M8.6 3.4 3.4 8.6"
                          stroke-linecap="round"
                          stroke-linejoin="round"
                        />
                        <path
                          v-else
                          d="M2.4 6.2 4.8 8.6 9.6 3.4"
                          stroke-linecap="round"
                          stroke-linejoin="round"
                        />
                      </svg>
                    </span>
                    <span class="runtime-progress-title">
                      {{ progressSummaryTitle(message) }}
                      <span
                        v-if="
                          isSmartCollaborationConversation &&
                          assistantNamesLabel(message._runtimeState)
                        "
                        class="runtime-assistant-names"
                      >
                        · {{ assistantNamesLabel(message._runtimeState) }}
                      </span>
                    </span>
                    <span class="runtime-progress-meta">
                      {{ progressSummaryMeta(message) }}
                    </span>
                    <span class="runtime-progress-hint">
                      {{
                        isProgressExpanded(message)
                          ? t('lens.chat.progress.collapse')
                          : t('lens.chat.progress.expand')
                      }}
                    </span>
                    <span class="runtime-progress-chevron" aria-hidden="true">
                      <svg
                        viewBox="0 0 12 12"
                        fill="none"
                        stroke="currentColor"
                        stroke-width="1.5"
                      >
                        <path d="M3 4.5 6 7.5 9 4.5" />
                      </svg>
                    </span>
                  </summary>
                  <div class="runtime-progress-body">
                    <AssistantActivityGroups
                      v-if="
                        structuredProgress(message._runtimeState).kind ===
                          'workflow' &&
                        delegatedTaskGroups(message._runtimeState).length
                      "
                      :groups="delegatedTaskGroups(message._runtimeState)"
                      :live="!isTerminalRunStatus(message.thinking.status)"
                    />
                    <div
                      v-if="
                        structuredProgress(message._runtimeState).kind ===
                        'workflow'
                      "
                      class="runtime-workflow"
                    >
                      <div
                        v-for="task in structuredProgress(message._runtimeState)
                          .tasks"
                        :key="task.id"
                        class="runtime-workflow-task"
                        :class="{
                          'is-direct': !structuredProgress(
                            message._runtimeState
                          ).hasPlan
                        }"
                      >
                        <div
                          v-if="
                            structuredProgress(message._runtimeState).hasPlan
                          "
                          class="runtime-plan-step runtime-task-row"
                          :class="{
                            'is-active-ancestor': isActiveProgressAncestor(
                              task,
                              task.stages
                            )
                          }"
                        >
                          <span
                            class="runtime-plan-status"
                            :class="[
                              `is-${task.status}`,
                              {
                                'is-active-ancestor': isActiveProgressAncestor(
                                  task,
                                  task.stages
                                )
                              }
                            ]"
                            aria-hidden="true"
                          >
                            {{ progressStatusIcon(task.status) }}
                          </span>
                          <span>{{ workflowTaskTitle(task) }}</span>
                        </div>
                        <div
                          v-for="stage in task.stages"
                          :key="stage.id"
                          class="runtime-workflow-stage"
                        >
                          <div
                            class="runtime-plan-step runtime-stage-row"
                            :class="{
                              'is-active-ancestor': isActiveProgressAncestor(
                                stage,
                                stage.steps
                              )
                            }"
                          >
                            <span
                              class="runtime-plan-status"
                              :class="[
                                `is-${stage.status}`,
                                {
                                  'is-active-ancestor':
                                    isActiveProgressAncestor(stage, stage.steps)
                                }
                              ]"
                              aria-hidden="true"
                            >
                              {{ progressStatusIcon(stage.status) }}
                            </span>
                            <span>{{ workflowStageTitle(stage.kind) }}</span>
                          </div>
                          <div class="runtime-workflow-steps">
                            <div
                              v-for="step in stage.steps"
                              :key="step.id"
                              class="runtime-plan-step runtime-step-row"
                            >
                              <span
                                class="runtime-plan-status"
                                :class="`is-${step.status}`"
                                aria-hidden="true"
                              >
                                {{ progressStatusIcon(step.status) }}
                              </span>
                              <span>{{ workflowStepTitle(step) }}</span>
                            </div>
                          </div>
                        </div>
                      </div>
                    </div>
                    <AssistantActivityGroups
                      v-else-if="
                        structuredProgress(message._runtimeState).kind ===
                        'activity'
                      "
                      :groups="
                        assistantActivityGroups(
                          message._runtimeState,
                          structuredProgress(message._runtimeState).items
                        )
                      "
                      :live="!isTerminalRunStatus(message.thinking.status)"
                    />
                    <div
                      v-else
                      v-for="(item, index) in structuredProgress(
                        message._runtimeState
                      ).items"
                      :key="item.id"
                      class="runtime-plan-node"
                    >
                      <div
                        class="runtime-plan-step"
                        :class="{
                          'is-active': item.status === 'in_progress',
                          'is-failed': item.status === 'failed',
                          'is-pending': item.status === 'pending'
                        }"
                      >
                        <span class="runtime-plan-index" aria-hidden="true">
                          <template
                            v-if="
                              structuredProgress(message._runtimeState).kind ===
                              'plan'
                            "
                          >
                            <Check v-if="item.status === 'completed'" />
                            <span
                              v-else-if="item.status === 'in_progress'"
                              class="runtime-progress-badge-spinner"
                            />
                            <template v-else>{{ index + 1 }}</template>
                          </template>
                          <template v-else>{{
                            progressStepIndex(index)
                          }}</template>
                        </span>
                        <span class="runtime-step-content">
                          <span
                            v-if="
                              structuredProgress(message._runtimeState).kind ===
                              'plan'
                            "
                            class="sr-only"
                          >
                            {{
                              t('lens.chat.progress.stepStatus.' + item.status)
                            }}:
                          </span>
                          <span>{{ item.title }}</span>
                          <span
                            v-if="item.summary"
                            class="runtime-step-summary"
                          >
                            {{ item.summary }}
                          </span>
                        </span>
                        <span class="runtime-plan-duration">
                          {{
                            progressStepDuration(
                              message._runtimeState,
                              item,
                              item.status
                            )
                          }}
                        </span>
                      </div>
                      <div
                        v-if="
                          nodeActivities(message._runtimeState, item.id).length
                        "
                        class="runtime-node-activities"
                      >
                        <div
                          v-for="activity in nodeActivities(
                            message._runtimeState,
                            item.id
                          )"
                          :key="activity.id"
                          class="runtime-node-activity"
                        >
                          <span class="runtime-activity-indicator">{{
                            progressStatusIcon(activity.status || 'completed')
                          }}</span>
                          <span
                            v-if="activity.assistantName"
                            class="runtime-activity-assistant"
                          >
                            {{ activity.assistantName }}
                          </span>
                          <span>{{ activityLabel(activity.kind) }}</span>
                          <span
                            v-if="activity.delegatedTask"
                            class="runtime-activity-task-inline"
                          >
                            · {{ activity.delegatedTask }}
                          </span>
                          <span
                            v-if="activity.count > 1"
                            class="runtime-activity-count"
                          >
                            ×{{ activity.count }}
                          </span>
                        </div>
                      </div>
                    </div>
                  </div>
                </details>

                <div
                  v-if="
                    runtimeOutcomeNotice(message._runtimeState).kind ===
                    'capability'
                  "
                  class="runtime-block-card"
                  role="status"
                >
                  <div class="runtime-card-title">
                    {{ t('lens.chat.runtime.blockedTitle') }}
                  </div>
                  <div>
                    {{
                      capabilityRecovery(message._runtimeState.capabilityBlock)
                    }}
                  </div>
                </div>

                <div
                  v-if="
                    runtimeOutcomeNotice(message._runtimeState).kind ===
                    'execution'
                  "
                  class="runtime-block-card"
                  role="status"
                >
                  <div class="runtime-card-title">
                    {{ t('lens.chat.runtime.executionFailedTitle') }}
                  </div>
                  <div>
                    {{ executionFailureRecovery(message._runtimeState) }}
                  </div>
                </div>

                <div
                  v-if="
                    runtimeOutcomeNotice(message._runtimeState).kind ===
                    'verification'
                  "
                  class="runtime-outcome-card"
                  role="status"
                >
                  <div class="runtime-card-title">
                    {{ t('lens.chat.runtime.verificationFailedTitle') }}
                  </div>
                  <div>
                    {{ verificationFailureRecovery(message._runtimeState) }}
                  </div>
                </div>

                <div
                  v-if="
                    runtimeOutcomeNotice(message._runtimeState).kind ===
                    'blocked'
                  "
                  class="runtime-outcome-card"
                  role="status"
                >
                  {{ t('lens.chat.runtime.outcomeBlocked') }}
                </div>

                <AnswerReviewStatus
                  :detail="message._runtimeState?.terminationDetail"
                  :show-not-requested="false"
                />

                <div
                  v-if="clarificationRequestFor(message)"
                  class="clarification-card"
                  role="status"
                >
                  <div class="runtime-card-title">
                    {{ t('lens.chat.runtime.clarificationTitle') }}
                  </div>
                  <p class="clarification-question">
                    {{ clarificationRequestFor(message).question }}
                  </p>
                  <label
                    class="clarification-label"
                    :for="`clarification-${message.run}`"
                  >
                    {{ t('lens.chat.runtime.clarificationHint') }}
                  </label>
                  <textarea
                    :id="`clarification-${message.run}`"
                    class="clarification-input"
                    rows="2"
                    :value="clarificationAnswerFor(message)"
                    :placeholder="
                      t('lens.chat.runtime.clarificationPlaceholder')
                    "
                    :disabled="
                      isClarificationAnswered(message) ||
                      isClarificationSubmitting(message)
                    "
                    @input="setClarificationAnswer(message, $event)"
                  />
                  <div class="clarification-actions">
                    <span
                      v-if="isClarificationAnswered(message)"
                      class="clarification-submitted"
                    >
                      {{ t('lens.chat.runtime.clarificationAnswered') }}
                    </span>
                    <span
                      v-if="clarificationErrorFor(message)"
                      class="clarification-error"
                      role="alert"
                    >
                      {{ clarificationErrorFor(message) }}
                    </span>
                    <button
                      v-if="!isClarificationAnswered(message)"
                      type="button"
                      class="clarification-submit"
                      :disabled="isClarificationSubmitting(message)"
                      @click="submitClarification(message)"
                    >
                      {{
                        isClarificationSubmitting(message)
                          ? t('lens.chat.runtime.clarificationSubmitting')
                          : t('lens.chat.runtime.clarificationSubmit')
                      }}
                    </button>
                  </div>
                </div>

                <div class="message-card" :class="message.role">
                  <div
                    v-if="
                      message.role === 'assistant' &&
                      (messageContentForDisplay(message) ||
                        hasHtmlDeliverable(message))
                    "
                    class="message-markdown"
                  >
                    <MarkdownRenderer
                      :content="messageContentForDisplay(message)"
                      :references="messageReferences(message)"
                      @reference-click="openInlineCitation(message, $event)"
                    />
                  </div>
                  <template v-else>
                    <div
                      v-if="message.attachments && message.attachments.length"
                      class="message-attachments"
                    >
                      <AuthImage
                        v-for="img in message.attachments.filter(
                          (item) => item.kind !== 'document'
                        )"
                        :key="img.uuid || img.localUrl"
                        :src="img.localUrl || img.url"
                        :alt="img.original_name || 'image'"
                        zoomable
                      />
                      <button
                        v-for="file in message.attachments.filter(
                          (item) => item.kind === 'document'
                        )"
                        :key="file.uuid"
                        type="button"
                        class="message-document-card"
                        :title="file.original_name"
                        @click="downloadAttachmentFile(file)"
                      >
                        <span class="message-document-icon">
                          <FileText :size="18" aria-hidden="true" />
                        </span>
                        <span class="message-document-meta">
                          <strong>{{
                            compactFilename(file.original_name)
                          }}</strong>
                          <small>{{ formatBytes(file.byte_size) }}</small>
                        </span>
                        <Download
                          :size="15"
                          class="message-document-download"
                          aria-hidden="true"
                        />
                      </button>
                    </div>
                    <div v-if="message.content" class="message-text">
                      <template
                        v-for="(segment, index) in messageMentionSegments(
                          message.content,
                          assistants
                        )"
                        :key="`${message.uuid || 'message'}-${index}`"
                      >
                        <span
                          v-if="segment.mentioned"
                          class="font-semibold text-blue-600"
                          >{{ segment.text }}</span
                        >
                        <span v-else>{{ segment.text }}</span>
                      </template>
                    </div>
                  </template>
                  <div
                    v-if="message.output_files && message.output_files.length"
                    class="message-deliverables"
                  >
                    <div
                      v-for="file in message.output_files"
                      :key="file.uuid"
                      class="deliverable-card"
                    >
                      <div class="deliverable-file">
                        <span class="deliverable-thumb">
                          <FileText :size="17" />
                        </span>
                        <span class="deliverable-meta">
                          <span class="deliverable-name">{{
                            file.filename
                          }}</span>
                          <span class="deliverable-sub">{{
                            fileTypeLabel(file)
                          }}</span>
                        </span>
                      </div>
                      <span class="deliverable-actions">
                        <button
                          v-if="isPreviewable(file)"
                          type="button"
                          class="deliverable-action-btn"
                          :title="t('lens.chat.preview')"
                          @click="openPreview(file)"
                        >
                          <Eye :size="14" aria-hidden="true" />
                          {{ t('lens.chat.preview') }}
                        </button>
                        <button
                          type="button"
                          class="deliverable-action-btn is-primary"
                          :title="t('lens.chat.download')"
                          @click="downloadOutputFile(file)"
                        >
                          <Download :size="14" aria-hidden="true" />
                          {{ t('lens.chat.download') }}
                        </button>
                      </span>
                    </div>
                  </div>
                </div>

                <div class="message-time" :class="message.role">
                  {{ formatTime(getMessageTimestamp(message)) }}
                </div>

                <div
                  v-if="message.role === 'assistant'"
                  class="message-actions"
                >
                  <button
                    type="button"
                    class="icon-btn"
                    :title="t('common.copy')"
                    :aria-label="t('common.copy')"
                    @click="copyMessage(message)"
                  >
                    <svg
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      stroke-width="2"
                      aria-hidden="true"
                    >
                      <rect x="9" y="9" width="13" height="13" rx="2" />
                      <path
                        d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"
                      />
                    </svg>
                  </button>
                  <button
                    v-if="isMobile && canRetryLastQuestion(message)"
                    type="button"
                    class="icon-btn"
                    :title="t('lens.chat.retryAction')"
                    :aria-label="t('lens.chat.retryAction')"
                    @click="retryLastQuestion(message)"
                  >
                    <svg
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      stroke-width="2"
                      aria-hidden="true"
                    >
                      <path
                        d="M3 12a9 9 0 1 0 3-6.7L3 8"
                        stroke-linecap="round"
                        stroke-linejoin="round"
                      />
                      <path
                        d="M3 3v5h5"
                        stroke-linecap="round"
                        stroke-linejoin="round"
                      />
                    </svg>
                  </button>
                  <button
                    v-if="isMobile && !isAnonymous && message.run"
                    type="button"
                    class="icon-btn mobile-share-btn"
                    :class="{ 'icon-btn-shared': isMessageShared(message) }"
                    :title="
                      isMessageShared(message)
                        ? t('lens.qa.sharedButton')
                        : t('lens.qa.shareButton')
                    "
                    :aria-label="
                      isMessageShared(message)
                        ? t('lens.qa.sharedButton')
                        : t('lens.qa.shareButton')
                    "
                    @click="openShare(message)"
                  >
                    <svg
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      stroke-width="2"
                      aria-hidden="true"
                    >
                      <circle cx="18" cy="5" r="3" />
                      <circle cx="6" cy="12" r="3" />
                      <circle cx="18" cy="19" r="3" />
                      <path
                        d="M8.59 13.51l6.83 3.98M15.41 6.51l-6.82 3.98"
                        stroke-linecap="round"
                        stroke-linejoin="round"
                      />
                    </svg>
                  </button>
                  <RowActionMenu
                    v-if="isMobile && message.content"
                    class="message-more-actions"
                    :actions="answerMoreActions(message)"
                    @select="handleAnswerMoreAction(message, $event)"
                  />
                  <template v-if="!isMobile">
                    <button
                      v-if="message.content"
                      type="button"
                      class="icon-btn"
                      :title="t('lens.qa.exportPdf')"
                      :aria-label="t('lens.qa.exportPdf')"
                      @click="exportQa(message)"
                    >
                      <Download :size="16" aria-hidden="true" />
                    </button>
                    <button
                      v-if="!isAnonymous && message.run && message.content"
                      type="button"
                      class="icon-btn"
                      :class="{
                        'icon-btn-feedback-positive':
                          message.feedback === 'positive'
                      }"
                      :title="t('lens.chat.feedbackHelpful')"
                      :aria-label="t('lens.chat.feedbackHelpful')"
                      :aria-pressed="message.feedback === 'positive'"
                      :disabled="isFeedbackUpdating(message.run)"
                      @click="setFeedback(message, 'positive')"
                    >
                      <ThumbsUp :size="16" />
                    </button>
                    <button
                      v-if="!isAnonymous && message.run && message.content"
                      type="button"
                      class="icon-btn"
                      :class="{
                        'icon-btn-feedback-negative':
                          message.feedback === 'negative'
                      }"
                      :title="t('lens.chat.feedbackUnhelpful')"
                      :aria-label="t('lens.chat.feedbackUnhelpful')"
                      :aria-pressed="message.feedback === 'negative'"
                      :disabled="isFeedbackUpdating(message.run)"
                      @click="setFeedback(message, 'negative')"
                    >
                      <ThumbsDown :size="16" />
                    </button>
                    <button
                      v-if="!isAnonymous && message.run"
                      type="button"
                      class="icon-btn"
                      :class="{ 'icon-btn-shared': isMessageShared(message) }"
                      :title="
                        isMessageShared(message)
                          ? t('lens.qa.sharedButton')
                          : t('lens.qa.shareButton')
                      "
                      :aria-label="
                        isMessageShared(message)
                          ? t('lens.qa.sharedButton')
                          : t('lens.qa.shareButton')
                      "
                      @click="openShare(message)"
                    >
                      <svg
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        stroke-width="2"
                        aria-hidden="true"
                      >
                        <circle cx="18" cy="5" r="3" />
                        <circle cx="6" cy="12" r="3" />
                        <circle cx="18" cy="19" r="3" />
                        <path
                          d="M8.59 13.51l6.83 3.98M15.41 6.51l-6.82 3.98"
                          stroke-linecap="round"
                          stroke-linejoin="round"
                        />
                      </svg>
                    </button>
                  </template>
                  <button
                    v-if="!isMobile && canRetryLastQuestion(message)"
                    type="button"
                    class="icon-btn"
                    :title="t('lens.chat.retryAction')"
                    :aria-label="t('lens.chat.retryAction')"
                    @click="retryLastQuestion(message)"
                  >
                    <svg
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      stroke-width="2"
                      aria-hidden="true"
                    >
                      <path
                        d="M3 12a9 9 0 1 0 3-6.7L3 8"
                        stroke-linecap="round"
                        stroke-linejoin="round"
                      />
                      <path
                        d="M3 3v5h5"
                        stroke-linecap="round"
                        stroke-linejoin="round"
                      />
                    </svg>
                  </button>
                </div>
              </div>
            </div>

            <div
              v-if="runFailureNotice"
              class="message-row message-row-assistant"
            >
              <span class="message-avatar-assistant" aria-hidden="true">
                <Bot :size="15" />
              </span>
              <div class="message-body">
                <div class="chat-run-failure" role="status">
                  <div class="chat-run-failure-label">
                    <TriangleAlert :size="14" aria-hidden="true" />
                    {{ t('lens.chat.runFailureTitle') }}
                  </div>
                  <div class="chat-run-failure-body">
                    <p>{{ runFailureNotice }}</p>
                    <router-link
                      v-if="
                        modelSetupErrorKey(
                          failedRunError,
                          userStore.userInfo,
                          userStore.delegation
                        ) === 'lens.modelSetup.assistantAdmin'
                      "
                      to="/management/lens/assistants"
                      class="chat-run-retry"
                    >
                      {{ t('lens.modelSetup.configureAssistant') }}
                    </router-link>
                    <button
                      v-if="canCompose && canRetryLastQuestion()"
                      type="button"
                      class="chat-run-retry"
                      :disabled="isOffline"
                      @click="retryLastQuestion()"
                    >
                      <RotateCw :size="14" aria-hidden="true" />
                      {{ t('lens.chat.retryAction') }}
                    </button>
                  </div>
                </div>
              </div>
            </div>

            <!-- Empty-answer hint: a finished turn returned no text -->
            <div
              v-else-if="showRetryHint"
              class="message-row message-row-assistant"
            >
              <span class="message-avatar-assistant" aria-hidden="true">
                <Bot :size="15" />
              </span>
              <div class="message-body">
                <div class="retry-hint">
                  <span class="retry-hint-text">
                    {{ t('lens.chat.emptyAnswerHint') }}
                  </span>
                  <button
                    v-if="canRetryLastQuestion()"
                    type="button"
                    class="retry-hint-btn"
                    @click="retryLastQuestion()"
                  >
                    {{ t('lens.chat.retryAction') }}
                  </button>
                </div>
              </div>
            </div>

            <!-- Live answer: one row for progress and streaming markdown -->
            <div
              v-if="showLiveAnswer"
              class="message-row message-row-assistant live-progress-row"
            >
              <span class="message-avatar-assistant" aria-hidden="true">
                <Bot :size="15" />
              </span>
              <div class="message-body">
                <details
                  v-if="
                    isRunActive &&
                    (liveStructuredProgress.items.length ||
                      delegatedTaskGroups(runtimeState).length ||
                      runtimeState.activeTools)
                  "
                  :open="liveProgressExpanded"
                  class="runtime-progress-card runtime-progress-live"
                  :class="{
                    'is-flat-plan': liveStructuredProgress.kind === 'plan'
                  }"
                  role="status"
                  aria-live="polite"
                  @toggle="liveProgressExpanded = $event.target.open"
                >
                  <summary
                    class="runtime-progress-summary runtime-progress-live-summary"
                  >
                    <span
                      class="runtime-progress-badge is-running"
                      aria-hidden="true"
                    >
                      <span class="runtime-progress-badge-spinner" />
                    </span>
                    <span class="runtime-progress-title">
                      {{
                        liveStructuredProgress.kind === 'plan'
                          ? t('lens.chat.progress.planRunning')
                          : t('lens.chat.runtime.running')
                      }}
                      <span
                        v-if="
                          isSmartCollaborationConversation &&
                          assistantNamesLabel(runtimeState)
                        "
                        class="runtime-assistant-names"
                      >
                        · {{ assistantNamesLabel(runtimeState) }}
                      </span>
                    </span>
                    <span class="runtime-progress-meta">
                      {{ liveProgressText }}
                      <template v-if="elapsedText">
                        · {{ elapsedText }}
                      </template>
                    </span>
                    <span class="runtime-progress-hint">
                      {{
                        liveProgressExpanded
                          ? t('lens.chat.progress.collapse')
                          : t('lens.chat.progress.expand')
                      }}
                    </span>
                    <span class="runtime-progress-chevron" aria-hidden="true">
                      <svg
                        viewBox="0 0 12 12"
                        fill="none"
                        stroke="currentColor"
                        stroke-width="1.5"
                      >
                        <path d="M3 4.5 6 7.5 9 4.5" />
                      </svg>
                    </span>
                  </summary>
                  <div class="runtime-progress-content">
                    <AssistantActivityGroups
                      v-if="
                        liveStructuredProgress.kind === 'workflow' &&
                        delegatedTaskGroups(runtimeState).length
                      "
                      :groups="delegatedTaskGroups(runtimeState)"
                      :live="true"
                    />
                    <div
                      v-if="liveStructuredProgress.kind === 'workflow'"
                      class="runtime-workflow"
                    >
                      <div
                        v-for="task in liveStructuredProgress.tasks"
                        :key="task.id"
                        class="runtime-workflow-task"
                        :class="{
                          'is-direct': !liveStructuredProgress.hasPlan
                        }"
                      >
                        <div
                          v-if="liveStructuredProgress.hasPlan"
                          class="runtime-plan-step runtime-task-row"
                          :class="{
                            'is-active-ancestor': isActiveProgressAncestor(
                              task,
                              task.stages
                            )
                          }"
                        >
                          <span
                            class="runtime-plan-status"
                            :class="[
                              `is-${livePlanStatus(
                                task,
                                liveStructuredProgress.tasks
                              )}`,
                              {
                                'is-active-ancestor': isActiveProgressAncestor(
                                  task,
                                  task.stages
                                )
                              }
                            ]"
                            aria-hidden="true"
                          >
                            {{
                              progressStatusIcon(
                                livePlanStatus(
                                  task,
                                  liveStructuredProgress.tasks
                                )
                              )
                            }}
                          </span>
                          <span>{{ workflowTaskTitle(task) }}</span>
                        </div>
                        <div
                          v-for="stage in task.stages"
                          :key="stage.id"
                          class="runtime-workflow-stage"
                        >
                          <div
                            class="runtime-plan-step runtime-stage-row"
                            :class="{
                              'is-active-ancestor': isActiveProgressAncestor(
                                stage,
                                stage.steps
                              )
                            }"
                          >
                            <span
                              class="runtime-plan-status"
                              :class="[
                                `is-${stage.status}`,
                                {
                                  'is-active-ancestor':
                                    isActiveProgressAncestor(stage, stage.steps)
                                }
                              ]"
                              aria-hidden="true"
                            >
                              {{ progressStatusIcon(stage.status) }}
                            </span>
                            <span>{{ workflowStageTitle(stage.kind) }}</span>
                          </div>
                          <div
                            :ref="
                              stage.status === 'in_progress'
                                ? 'liveActivityScrollRef'
                                : undefined
                            "
                            class="runtime-workflow-steps"
                          >
                            <div
                              v-for="step in stage.steps"
                              :key="step.id"
                              class="runtime-plan-step runtime-step-row"
                            >
                              <span
                                class="runtime-plan-status"
                                :class="`is-${step.status}`"
                                aria-hidden="true"
                              >
                                {{ progressStatusIcon(step.status) }}
                              </span>
                              <span>{{ workflowStepTitle(step) }}</span>
                            </div>
                          </div>
                        </div>
                      </div>
                    </div>
                    <AssistantActivityGroups
                      v-else-if="liveStructuredProgress.kind === 'activity'"
                      ref="liveActivityScrollRef"
                      :groups="
                        assistantActivityGroups(
                          runtimeState,
                          liveStructuredProgress.items
                        )
                      "
                      :live="true"
                    />
                    <div
                      v-else
                      v-for="(item, index) in liveStructuredProgress.items"
                      :key="item.id"
                      class="runtime-plan-node"
                    >
                      <div
                        class="runtime-plan-step"
                        :class="{
                          'is-active':
                            (liveStructuredProgress.kind === 'plan'
                              ? livePlanStatus(
                                  item,
                                  liveStructuredProgress.items
                                )
                              : item.status) === 'in_progress',
                          'is-failed': item.status === 'failed',
                          'is-pending': item.status === 'pending'
                        }"
                      >
                        <span class="runtime-plan-index" aria-hidden="true">
                          <template
                            v-if="liveStructuredProgress.kind === 'plan'"
                          >
                            <Check v-if="item.status === 'completed'" />
                            <span
                              v-else-if="
                                livePlanStatus(
                                  item,
                                  liveStructuredProgress.items
                                ) === 'in_progress'
                              "
                              class="runtime-progress-badge-spinner"
                            />
                            <template v-else>{{ index + 1 }}</template>
                          </template>
                          <template v-else>{{
                            progressStepIndex(index)
                          }}</template>
                        </span>
                        <span class="runtime-step-content">
                          <span
                            v-if="liveStructuredProgress.kind === 'plan'"
                            class="sr-only"
                          >
                            {{
                              t(
                                'lens.chat.progress.stepStatus.' +
                                  livePlanStatus(
                                    item,
                                    liveStructuredProgress.items
                                  )
                              )
                            }}:
                          </span>
                          <span>{{ item.title }}</span>
                          <span
                            v-if="item.summary"
                            class="runtime-step-summary"
                          >
                            {{ item.summary }}
                          </span>
                        </span>
                        <span class="runtime-plan-duration">
                          {{
                            progressStepDuration(
                              runtimeState,
                              item,
                              livePlanStatus(item, liveStructuredProgress.items)
                            )
                          }}
                        </span>
                      </div>
                      <div
                        v-if="nodeActivities(runtimeState, item.id).length"
                        :ref="
                          item.status === 'in_progress'
                            ? 'liveActivityScrollRef'
                            : undefined
                        "
                        class="runtime-node-activities"
                      >
                        <div
                          v-for="activity in nodeActivities(
                            runtimeState,
                            item.id
                          )"
                          :key="activity.id"
                          class="runtime-node-activity"
                        >
                          <span
                            class="runtime-activity-indicator"
                            :class="{
                              'is-current': isCurrentActivity(activity, item)
                            }"
                            aria-hidden="true"
                          >
                            {{ isCurrentActivity(activity, item) ? '' : '✓' }}
                          </span>
                          <span
                            v-if="activity.assistantName"
                            class="runtime-activity-assistant"
                          >
                            {{ activity.assistantName }}
                          </span>
                          <span>{{ activityLabel(activity.kind) }}</span>
                          <span
                            v-if="activity.delegatedTask"
                            class="runtime-activity-task-inline"
                          >
                            · {{ activity.delegatedTask }}
                          </span>
                          <span
                            v-if="activity.count > 1"
                            class="runtime-activity-count"
                          >
                            ×{{ activity.count }}
                          </span>
                        </div>
                      </div>
                    </div>
                  </div>
                </details>

                <div v-else-if="isRunQueued" class="chat-queue-card">
                  <div role="status">
                    <div class="chat-queue-title">
                      <LoaderCircle
                        class="motion-safe:animate-spin"
                        :size="12"
                        aria-hidden="true"
                      />
                      <strong>{{ t('lens.chat.queuedTitle') }}</strong>
                    </div>
                    <p v-if="currentRun.datasource_waiting">
                      {{ t('datasourceWaiting') }}
                    </p>
                    <p v-else>{{ liveStatusText }}</p>
                  </div>
                  <button
                    type="button"
                    class="chat-queue-cancel"
                    :disabled="isOffline"
                    @click="cancel"
                  >
                    {{ t('common.cancel') }}
                  </button>
                </div>

                <div
                  v-else-if="isRunActive"
                  class="live-status-card"
                  role="status"
                  aria-live="polite"
                >
                  <span class="live-progress-dot" />
                  <span class="live-status-text">
                    {{ liveProgressText }}
                  </span>
                  <span v-if="elapsedText" class="thinking-elapsed">
                    {{ elapsedText }}
                  </span>
                </div>

                <div
                  v-if="
                    isRunActive &&
                    !isRunQueued &&
                    !liveStructuredProgress.items.length &&
                    !delegatedTaskGroups(runtimeState).length &&
                    !partialAnswer &&
                    !streamError
                  "
                  class="live-answer-skeleton"
                  aria-hidden="true"
                >
                  <span />
                  <span />
                  <span />
                </div>

                <div
                  v-if="
                    runtimeOutcomeNotice(runtimeState).kind === 'capability'
                  "
                  class="runtime-block-card"
                  role="status"
                >
                  <div class="runtime-card-title">
                    {{ t('lens.chat.runtime.blockedTitle') }}
                  </div>
                  <div>
                    {{ capabilityRecovery(runtimeState.capabilityBlock) }}
                  </div>
                </div>

                <div
                  v-if="runtimeOutcomeNotice(runtimeState).kind === 'execution'"
                  class="runtime-block-card"
                  role="status"
                >
                  <div class="runtime-card-title">
                    {{ t('lens.chat.runtime.executionFailedTitle') }}
                  </div>
                  <div>
                    {{ executionFailureRecovery(runtimeState) }}
                  </div>
                </div>

                <div
                  v-if="
                    runtimeOutcomeNotice(runtimeState).kind === 'verification'
                  "
                  class="runtime-outcome-card"
                  role="status"
                >
                  <div class="runtime-card-title">
                    {{ t('lens.chat.runtime.verificationFailedTitle') }}
                  </div>
                  <div>
                    {{ verificationFailureRecovery(runtimeState) }}
                  </div>
                </div>

                <div
                  v-if="runtimeState.artifacts.length"
                  class="runtime-artifact-card"
                  role="status"
                >
                  <div class="runtime-card-title">
                    {{ t('lens.chat.runtime.artifactTitle') }}
                  </div>
                  <div
                    v-for="artifact in runtimeState.artifacts"
                    :key="artifact.filename"
                  >
                    {{ artifact.filename }}
                  </div>
                </div>

                <div
                  v-if="runtimeOutcomeNotice(runtimeState).kind === 'blocked'"
                  class="runtime-outcome-card"
                  role="status"
                >
                  {{ t('lens.chat.runtime.outcomeBlocked') }}
                </div>

                <AnswerReviewStatus
                  :detail="runtimeState.terminationDetail"
                  :show-not-requested="false"
                />

                <div
                  v-if="partialAnswer || streamError"
                  class="message-card assistant"
                >
                  <div v-if="streamError" class="live-text">
                    {{ streamError }}
                  </div>
                  <div
                    v-else
                    class="message-markdown live-markdown"
                    :class="{ 'is-streaming': showCursor }"
                  >
                    <MarkdownRenderer
                      :content="partialAnswer"
                      :streaming="showCursor"
                    />
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div
          v-if="selectedSessionArchived"
          class="archived-session-notice"
          role="status"
        >
          <Archive :size="18" :stroke-width="2" aria-hidden="true" />
          <span>{{ t('lens.chat.archivedReadOnly') }}</span>
          <button type="button" @click="restoreManagedSession(selectedSession)">
            {{ t('lens.chat.restoreSession') }}
          </button>
        </div>

        <div
          v-else-if="canCompose"
          ref="composerWrapRef"
          class="composer-wrap"
          :class="{ 'composer-wrap-empty': isEmptyConversation }"
        >
          <div class="composer-inner">
            <div
              v-if="followUpSuggestions.length"
              class="follow-up-suggestions"
              :class="{
                'follow-up-suggestions-compact': compactFollowUps,
                'follow-up-suggestions-expanded': compactFollowUps && followUpsExpanded
              }"
              data-testid="follow-up-suggestions"
            >
              <button
                v-for="(suggestion, index) in visibleFollowUpSuggestions"
                :key="suggestion"
                type="button"
                class="follow-up-chip"
                :class="{ 'follow-up-chip-extra': index > 0 }"
                :title="suggestion"
                @click="applyPromptSuggestion(suggestion)"
              >
                <span>{{ suggestion }}</span>
              </button>
              <button
                v-if="compactFollowUps && followUpSuggestions.length > 1"
                type="button"
                class="follow-up-chip follow-up-toggle"
                :aria-expanded="followUpsExpanded"
                :aria-label="
                  t(followUpsExpanded ? 'lens.chat.followUps.collapse' : 'lens.chat.followUps.expand')
                "
                @click="followUpsExpanded = !followUpsExpanded"
              >
                <ChevronUp v-if="followUpsExpanded" :size="16" aria-hidden="true" />
                <ChevronDown v-else :size="16" aria-hidden="true" />
              </button>
            </div>
            <div class="composer-shell relative">
              <ParticipatingAssistantsPicker
                v-if="isSmartCollaborationConversation"
                v-model:draft="routingScopeDraft"
                v-model:query="routingScopeQuery"
                :all-selected="routingAllSelected"
                :candidates="routingCandidates"
                :candidate-count="routingCandidates.length"
                :filtered-candidates="filteredRoutingCandidates"
                :mobile="isMobile"
                :open="routingScopeOpen"
                :selected-uuids="routingScopeAssistantUuids"
                :readonly="isFixedSmartAssistant"
                @cancel="cancelRoutingScope"
                @open="openRoutingScope"
                @save="saveRoutingScope"
                @toggle-all="toggleAllRoutingAssistants"
              />
              <div class="composer" :class="{ 'composer-offline': isOffline }">
                <div
                  v-if="showMentionPicker"
                  class="sl-dropdown-panel absolute bottom-full left-0 z-20 mb-3 flex max-h-[min(20rem,35dvh)] w-full max-w-md flex-col overflow-hidden"
                >
                  <div
                    class="shrink-0 border-b border-line px-3 py-2 text-xs text-ink-500"
                  >
                    {{ t('lens.chat.mentionAssistantHint') }}
                  </div>
                  <div
                    v-if="mentionCandidates.length"
                    ref="mentionListRef"
                    class="min-h-0 overflow-y-auto overscroll-contain p-1"
                  >
                    <button
                      v-for="(assistant, index) in mentionCandidates"
                      :key="assistant.uuid"
                      type="button"
                      class="sl-dropdown-item sl-dropdown-list-item flex w-full items-center gap-3 px-3 text-left hover:bg-surface-sunken"
                      :class="{
                        'bg-surface-selected': index === mentionActiveIndex
                      }"
                      @mousedown.prevent
                      @click="selectAssistantMention(assistant)"
                    >
                      <span
                        class="min-w-0 flex-1 truncate font-medium text-ink-800"
                      >
                        {{ assistant.name }}
                      </span>
                      <span class="shrink-0 text-xs text-ink-500">
                        {{ assistantCapabilityLabel(assistant.capability) }}
                      </span>
                    </button>
                  </div>
                  <p v-else class="px-3 py-3 text-sm text-ink-500">
                    {{ t('lens.chat.mentionAssistantEmpty') }}
                  </p>
                </div>
                <input
                  ref="fileInput"
                  type="file"
                  :accept="attachmentAccept"
                  multiple
                  class="composer-file-input"
                  @change="onFileInputChange"
                />
                <div v-if="attachments.length" class="composer-attachments">
                  <div
                    v-for="item in attachments"
                    :key="item.key"
                    class="composer-thumb"
                    :class="{ 'is-error': item.status === 'error' }"
                  >
                    <span class="composer-attachment-icon" aria-hidden="true">
                      <TriangleAlert
                        v-if="item.status === 'error'"
                        :size="15"
                      />
                      <LoaderCircle
                        v-else-if="item.status === 'uploading'"
                        class="animate-spin motion-reduce:animate-none"
                        :size="15"
                      />
                      <img
                        v-else-if="item.kind === 'image' && item.localUrl"
                        :src="item.localUrl"
                        alt=""
                      />
                      <FileText v-else :size="15" />
                    </span>
                    <span
                      class="composer-attachment-info"
                      :role="item.error ? 'alert' : undefined"
                    >
                      <span class="composer-document-name" :title="item.name">{{
                        item.name
                      }}</span>
                      <small>
                        <template v-if="item.error">
                          {{
                            t(`lens.chat.${item.error}`, {
                              max: MAX_ATTACHMENTS
                            })
                          }}
                        </template>
                        <template v-else>
                          {{ formatBytes(item.byte_size) || '0 B' }} ·
                          {{
                            t(
                              item.status === 'done'
                                ? 'lens.chat.attachmentUploaded'
                                : 'lens.chat.attachmentUploading'
                            )
                          }}
                        </template>
                      </small>
                    </span>
                    <button
                      type="button"
                      class="composer-thumb-remove"
                      :aria-label="
                        t('lens.chat.removeNamedAttachment', {
                          name: item.name
                        })
                      "
                      :title="t('lens.chat.removeAttachment')"
                      @click="removeAttachment(item)"
                    >
                      <X :size="13" aria-hidden="true" />
                    </button>
                  </div>
                </div>
                <div class="composer-content">
                  <button
                    v-for="assistant in mentionedAssistants"
                    :key="assistant.uuid"
                    type="button"
                    class="composer-mention-chip"
                    :aria-label="
                      t('lens.chat.removeAssistantMention', {
                        name: mentionDisplayName(assistant.name)
                      })
                    "
                    @click="removeAssistantMention(assistant.uuid)"
                  >
                    <span>@{{ mentionDisplayName(assistant.name) }}</span>
                    <span class="composer-mention-remove" aria-hidden="true">
                      ×
                    </span>
                  </button>
                  <textarea
                    ref="composerRef"
                    v-model="question"
                    class="composer-input"
                    rows="1"
                    :disabled="isOffline"
                    :aria-label="t('lens.chat.questionPlaceholder')"
                    :placeholder="
                      t(
                        isOffline
                          ? 'lens.chat.offlinePlaceholder'
                          : 'lens.chat.questionPlaceholder'
                      )
                    "
                    @keydown="handleComposerKeydown"
                    @paste="onComposerPaste"
                    @input="handleComposerInput"
                  />
                </div>
                <div class="composer-inline-toolbar">
                  <button
                    v-if="acceptsAttachments"
                    class="composer-attach-btn"
                    type="button"
                    :disabled="
                      isOffline ||
                      sessionCreationInProgress ||
                      attachmentCount >= MAX_ATTACHMENTS
                    "
                    :aria-label="t('lens.chat.attachFile')"
                    :title="t('lens.chat.attachFile')"
                    @click="triggerFilePick"
                  >
                    <svg
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      stroke-width="2.2"
                      aria-hidden="true"
                    >
                      <path d="M12 5v14M5 12h14" stroke-linecap="round" />
                    </svg>
                  </button>
                  <CitationToggle
                    v-if="assistantAllowsCitations"
                    v-model="citationPreference"
                  />
                  <BaseSelect
                    v-if="showConversationModelSelector"
                    :model-value="conversationModelRef"
                    class="conversation-model-select"
                    :full-width="false"
                    :aria-label="t('lens.chat.conversationModel')"
                    :disabled="conversationModelSaving || isRunActive"
                    @update:model-value="changeConversationModel"
                  >
                    <option value="">{{ t('lens.chat.followRuntimeModel') }}</option>
                    <option
                      v-for="model in conversationModelOptions"
                      :key="model.id"
                      :value="model.id"
                    >
                      {{ model.provider ? `${model.provider} · ` : '' }}{{ model.name }}
                    </option>
                  </BaseSelect>
                  <DeepThinkingToggle
                    v-if="supportsDeepThinking"
                    v-model="effectiveDeepThinking"
                  />
                </div>
                <button
                  class="composer-action-btn"
                  :class="canStopFromComposer ? 'composer-action-btn-stop' : ''"
                  type="button"
                  :disabled="
                    isOffline ||
                    isRunQueued ||
                    (!canSubmit && !canStopFromComposer)
                  "
                  :aria-label="
                    canStopFromComposer
                      ? t('lens.chat.stopGeneration')
                      : t('common.submit')
                  "
                  @click="handlePrimaryAction"
                >
                  <svg
                    v-if="!canStopFromComposer"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="1.7"
                    aria-hidden="true"
                  >
                    <path
                      d="M5 12 20 4l-4 16-4-7z"
                      stroke-linecap="round"
                      stroke-linejoin="round"
                    />
                  </svg>
                  <svg
                    v-else
                    viewBox="0 0 24 24"
                    fill="none"
                    aria-hidden="true"
                  >
                    <rect
                      x="5"
                      y="5"
                      width="14"
                      height="14"
                      rx="2"
                      stroke="currentColor"
                      stroke-width="1.6"
                    />
                  </svg>
                </button>
              </div>
            </div>

            <p class="disclaimer">
              {{
                t('lens.chat.disclaimer') ||
                '回答由 AI 生成，请自行核实关键信息。'
              }}
            </p>
            <div
              v-if="isEmptyConversation && promptSuggestions.length"
              class="prompt-suggestions"
              :aria-label="t('lens.chat.suggestions.label')"
            >
              <button
                v-for="suggestion in promptSuggestions"
                :key="suggestion"
                type="button"
                class="prompt-suggestion"
                @click="applyPromptSuggestion(suggestion)"
              >
                {{ suggestion }}
              </button>
            </div>
          </div>
        </div>
      </template>
    </main>

    <LoginModal
      v-if="chatRouteActive"
      :show="showLoginModal"
      @close="showLoginModal = false"
      @success="onLoginSuccess"
    />

    <QaShareModal
      v-if="chatRouteActive"
      :open="shareOpen"
      :run-uuid="shareRunUuid"
      :existing-share="shareExisting"
      :assistant-name="assistantName"
      :assistant-uuid="shareAssistantUuid"
      :assistant-slug="shareAssistantSlug"
      :question="shareQuestion"
      :answer-preview="shareAnswer"
      @close="shareOpen = false"
      @shared="handleShareUpdated"
      @unshared="handleShareRemoved"
    />

    <ConfirmDeleteModal
      v-if="chatRouteActive"
      :show="Boolean(deleteSessionTarget)"
      :title="t('lens.chat.deleteSessionTitle')"
      :message="
        t('lens.chat.deleteSessionConfirm', {
          title: deleteSessionTarget?.title || t('lens.chat.untitledSession')
        })
      "
      :loading="deletingSession"
      @confirm="doDeleteSession"
      @cancel="closeDeleteSession"
    />

    <FilePreviewModal
      v-if="chatRouteActive"
      :file="previewFile"
      @close="closePreview"
      @download="downloadOutputFile"
    />

    <CodeCitationDrawer
      v-if="chatRouteActive"
      :show="citationDrawerOpen"
      :citation="citationSource"
      :loading="citationSourceLoading"
      :error="citationSourceError"
      @close="closeCodeCitation"
      @retry="loadCodeCitation"
    />
  </div>
</template>

<script setup>
import {
  computed,
  nextTick,
  onActivated,
  onBeforeUnmount,
  onDeactivated,
  onMounted,
  provide,
  ref,
  shallowReactive,
  watch
} from 'vue'
import {
  Archive,
  ArchiveRestore,
  ArrowLeft,
  Bot,
  Check,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  MessagesSquare,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Download,
  Eye,
  FileText,
  History,
  Info,
  LoaderCircle,
  Menu,
  MessageSquare,
  Pencil,
  Pin,
  PinOff,
  RotateCw,
  Share2,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  TriangleAlert,
  WifiOff,
  X
} from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { routeLocationKey, useRouter } from 'vue-router'

import MarkdownRenderer from '@/components/ui/MarkdownRenderer.vue'
import AuthImage from '@/components/ui/AuthImage.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import ErrorPage from '@/components/ui/ErrorPage.vue'
import DeepThinkingToggle from './components/DeepThinkingToggle.vue'
import CitationToggle from './components/CitationToggle.vue'
import AnswerReviewStatus from '@/components/lens/AnswerReviewStatus.vue'
import ConfirmDeleteModal from '@/components/ui/ConfirmDeleteModal.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import WorkspaceMode from '@/components/lens/WorkspaceMode.vue'
import WorkspaceSidebarSearch from '@/components/lens/WorkspaceSidebarSearch.vue'
import BrandLogo from '@/components/layout/BrandLogo.vue'
import AssistantSwitcher from '@/components/lens/AssistantSwitcher.vue'
import AssistantEmptyState from '@/components/lens/AssistantEmptyState.vue'
import ModelSetupNotice from '@/components/lens/ModelSetupNotice.vue'
import UserDock from '@/components/lens/UserDock.vue'
import MySharesPanel from '@/components/lens/MySharesPanel.vue'
import SessionHistoryPanel from '@/components/lens/SessionHistoryPanel.vue'
import ChatEmptyState from '@/components/lens/ChatEmptyState.vue'
import LoginModal from '@/components/auth/LoginModal.vue'
import QaShareModal from '@/components/lens/QaShareModal.vue'
import FilePreviewModal from '@/components/lens/FilePreviewModal.vue'
import CodeCitationDrawer from '@/pages/lens/components/CodeCitationDrawer.vue'
import AssistantActivityGroups from '@/pages/lens/components/AssistantActivityGroups.vue'
import ParticipatingAssistantsPicker from '@/pages/lens/components/ParticipatingAssistantsPicker.vue'
import {
  extensionOf,
  fetchDeliverableBlob,
  isPreviewable
} from '@/utils/filePreview'
import { downloadQaPdf } from '@/utils/qaPdf'
import { readApiErrorDetail } from '@/utils/api'
import { modelSetupErrorKey } from '@/utils/modelSetup'
import { copyToClipboard } from '@/utils/clipboard'
import { stripSourceMarkers } from '@/utils/inlineReferences'
import {
  chatSubmitFailureMessage,
  runFailureMessage
} from '@/utils/runFailureMessages'
import { qaShareUrl } from '@/utils/lens'
import { calendarDateInTimeZone } from '@/utils/timezone'
import { shareWithNative, supportsNativeShare } from '@/utils/nativeShare'
import { useToast } from '@/composables/useToast'
import { useSessionActivity } from '@/composables/useSessionActivity'
import { useIsMobile } from '@/composables/useIsMobile'
import { useWorkspaceSidebar } from '@/composables/useWorkspaceSidebar'
import { useTenantLogo } from '@/composables/useTenantLogo'
import apiConfig from '@/config/api'
import { useLensStore } from '@/store/lens'
import { usePreferencesStore } from '@/store/preferences'
import { useUserStore } from '@/store/user'
import {
  answerSummary,
  clearUnreadSession,
  handleTerminalRun,
  readUnreadSessions,
  shouldReviewUnreadSession,
  UNREAD_STORAGE_KEY
} from '@/utils/answerCompletionNotifications'
import { startRunCompletionTracking } from '@/utils/runCompletionTracking'
import {
  precedingUserMessage,
  retryRunUuid,
  retryableUserMessage
} from '@/pages/lens/chatMessageContext'
import {
  isComposingKeyboardEvent,
  resolveComposerEnterAction
} from '@/pages/lens/chatComposerKeyboard'
import {
  filterRoutingCandidates,
  toggleRoutingScopeSelection
} from '@/pages/lens/chatRoutingScope'
import {
  messageMentionSegments,
  parseAssistantMentionToken,
  prependAssistantMentions,
  removeAssistantMentionToken
} from '@/pages/lens/assistantMentions'
import {
  prepareRunSubmission,
  updateSessionSubmissionSet
} from '@/pages/lens/chatSubmission'
import {
  assistantCapability,
  promptSuggestionKeys
} from '@/pages/lens/chatPromptSuggestions'
import { buildFollowUpSuggestions } from '@/pages/lens/chatFollowUps'
import {
  chatDraftKey,
  chatDraftOwner,
  clearSentChatDraft,
  readChatDraft,
  writeChatDraft
} from '@/pages/lens/chatDraft'
import { resolveChatViewport } from '@/pages/lens/chatViewport'
import { createStreamTextBuffer } from '@/pages/lens/streamBuffer'
import { recoverRunStream } from '@/pages/lens/chatRunStream'
import { isRunAccessDenied, runStreamHeaders } from '@/utils/runAccess'
import { compactFilename } from '@/pages/lens/filenameDisplay'
import {
  DOCUMENT_EXTENSIONS,
  IMAGE_MIME,
  attachmentUploadError,
  createOversizedTextFile,
  hasAttachmentErrorCode,
  MAX_ATTACHMENTS,
  MAX_DIRECT_MESSAGE_CHARS,
  readImageDimensions,
  validateImageDimensions,
  validateAttachment
} from '@/pages/lens/chatAttachments'
import {
  resolveRunStatus,
  shouldShowRetryHint
} from '@/pages/lens/chatRetryHint'
import {
  activitiesForNode,
  applyRuntimeEvent,
  buildAssistantActivityGroups,
  calculateRunElapsedSeconds,
  createConversationAutoScroller,
  createRuntimeState,
  formatActivityProgressText,
  formatDocumentProgressText,
  formatDuration,
  formatPlanDuration,
  formatToolProgressText,
  getMessageTimestamp,
  isActiveProgressAncestor,
  planStepDisplayStatus,
  scrollConversationToBottomAfterRender,
  selectLiveProgressText,
  selectStructuredProgress,
  summarizePlanProgress,
  summarizeStageProgress,
  terminalSyncEvent,
  runtimeOutcomeNotice,
  runtimeStateFor,
  workflowProgressSource
} from '@/pages/lens/runtimeEvents'
import {
  archiveSession,
  answerRunClarification,
  cancelRun,
  createRun,
  createSession,
  deleteAttachment,
  deleteSession,
  getArchivedAssistantLink,
  getPublicAssistant,
  getRun,
  getRunCitationSource,
  getRunPdf,
  getSession,
  getSessionModelOptions,
  listWorkspaceAssistants,
  listMessages,
  listSessions,
  pinSession,
  restoreSession,
  unpinSession,
  updateSession,
  updateRunFeedback,
  uploadAttachment
} from '@/api/lens'
import BaseSelect from '@/components/ui/BaseSelect.vue'

import {
  isWorkspaceSession,
  readRecentChat,
  saveRecentChat,
  workspaceSessionUuid
} from '@/utils/recentChat'

const router = useRouter()
const route = shallowReactive({ ...router.currentRoute.value })
const chatRouteActive = computed(
  () => router.currentRoute.value.meta.workspaceView === 'chat'
)
provide(routeLocationKey, route)
let pendingChatLocation
const { t } = useI18n()
const { showError, showSuccess, showWarning } = useToast()
const userStore = useUserStore()
const tenantLogo = useTenantLogo()
const lensStore = useLensStore()
const preferencesStore = usePreferencesStore()
const sessionActivity = useSessionActivity()

const assistants = ref([])
const sessions = ref([])
const sidebarSessionGroups = computed(() => {
  if (!sessions.value.length) return []
  const timeZone = preferencesStore.timezone
  const today = Date.parse(calendarDateInTimeZone(Date.now(), timeZone))
  const groups = { pinned: [], today: [], week: [], older: [] }
  for (const session of sessions.value) {
    if (session.pinned_at) {
      groups.pinned.push(session)
      continue
    }
    const timestamp = Date.parse(session.created_at)
    if (!Number.isFinite(timestamp)) {
      groups.older.push(session)
      continue
    }
    const date = Date.parse(calendarDateInTimeZone(timestamp, timeZone))
    const days = (today - date) / 86400000
    groups[days <= 0 ? 'today' : days < 7 ? 'week' : 'older'].push(session)
  }
  return Object.entries(groups)
    .filter(([, entries]) => entries.length > 0)
    .map(([key, entries]) => ({ key, sessions: entries }))
})
const messages = ref([])
const sessionsLoading = ref(false)
const sessionsError = ref(false)
const sessionRetryButton = ref(null)
const sessionListRef = ref(null)
const newChatButton = ref(null)
const sidebarElement = ref(null)
const mobileTopbar = ref(null)
const desktopHeader = ref(null)
const headerAssistantSwitcher = ref(null)
const mobileSidebarToggle = ref(null)
const mobilePanelBack = ref(null)
const mobileSidebarClose = ref(null)
const desktopSidebarToggle = ref(null)
const messageLoading = ref(false)
const messageError = ref(false)
const feedbackUpdatingRuns = ref(new Set())
const selectedAssistantUuid = ref('')
const selectedSessionUuid = ref('')
const draftOwner = computed(() =>
  userStore.isAuthenticated
    ? chatDraftOwner(userStore.user, userStore.delegation)
    : null
)
const composerText = ref('')
let activeDraftKey = null
const question = computed({
  get: () => composerText.value,
  set: (text) => {
    composerText.value = text
    writeChatDraft(activeDraftKey, text)
  }
})
const deepThinking = ref(null)
const attachments = ref([])
const fileInput = ref(null)
const partialAnswer = ref('')
const citationDrawerOpen = ref(false)
const activeCitation = ref(null)
const citationSource = ref(null)
const citationSourceLoading = ref(false)
const citationSourceError = ref('')
let citationRequestId = 0
const NO_MESSAGE_REFERENCES = []
const messageReferenceCache = new WeakMap()

const RUN_POLL_INTERVAL_MS = 3000
const RUN_POLL_MAX_ATTEMPTS = 160
const COMPOSER_MAX_HEIGHT = 200
const TITLE_POLL_INTERVAL_MS = 2000
const TITLE_POLL_MAX_ATTEMPTS = 15
const streamFailure = ref(null)
const isOffline = ref(!navigator.onLine)
const streamRetryAttempt = ref(0)
const failedRunError = ref(null)
const queuePosition = ref(null)
const currentRun = ref(null)
const liveProgressExpanded = ref(true)
watch(
  () => currentRun.value?.uuid,
  () => {
    liveProgressExpanded.value = true
  }
)
const pendingRunSubmission = ref(null)
const retryDraft = ref(null)
const runStatusResolvingSessionUuid = ref('')
const submittingSessionUuids = ref(new Set())
const sessionCreationInProgress = ref(false)

const streamController = ref(null)
const sidebarOpen = ref(false)
const { sidebarCollapsed } = useWorkspaceSidebar()
const sessionHistoryCollapsed = ref(false)
const showArchivedSessions = ref(false)
const sessionSearchQuery = ref('')
const sessionSearchInput = ref(null)
const sessionSearchResults = ref([])
const sessionSearchStatus = ref('loading')
let sessionSearchGeneration = 0
const sessionSearchTerm = computed(() =>
  sessionSearchQuery.value.trim().toLocaleLowerCase()
)
const sessionSearchActive = computed(() => Boolean(sessionSearchTerm.value))
const searchedSessions = computed(() =>
  sessionSearchResults.value.filter((session) =>
    (session.title || '').toLocaleLowerCase().includes(sessionSearchTerm.value)
  )
)
watch(
  sessionSearchActive,
  (active) => {
    if (active) void loadSessionSearch()
    else sessionSearchGeneration += 1
  },
  { flush: 'sync' }
)
const deleteSessionTarget = ref(null)
const deletingSession = ref(false)
const renamingSessionUuid = ref('')
const renameDraft = ref('')
const composerRef = ref(null)
watch(composerRef, autoResizeTextarea, { flush: 'post' })
const scrollRef = ref(null)
let savedThreadScroll
const composerWrapRef = ref(null)
const mobileViewportStyle = ref({})
const visualViewportConstrained = ref(false)
const seenStepEventCounts = new Map()
let sessionLoadGeneration = 0
let sessionListGeneration = 0
const runtimeState = ref(createRuntimeState())
const clarificationAnswers = ref({})
const clarificationSubmitting = ref(new Set())
const clarificationErrors = ref({})
const liveActivityScrollRef = ref(null)
const elapsedSeconds = ref(0)
let elapsedTimer = null
let reviewingUnreadSession = false
const answerAutoScroller = createConversationAutoScroller({
  getElement: () => (chatRouteActive.value ? scrollRef.value : null),
  waitForRender: nextTick,
  schedule: (callback) => window.setTimeout(callback, 100),
  cancel: (timerId) => window.clearTimeout(timerId)
})
// Live-answer rendering is decoupled from token arrival: deltas are buffered
// and revealed at a steady cadence, so backend batches look like continuous
// typing and the full markdown render is not re-run on every animation frame.
// Highlighting is skipped while streaming (see MarkdownRenderer), which keeps
// each reveal cheap even on long answers.
const STREAM_RENDER_INTERVAL_MS = 33
const STREAM_REVEAL_CHARS_PER_TICK = 8
const streamTextBuffer = createStreamTextBuffer({
  onFlush: (chunk) => {
    partialAnswer.value += chunk
    answerAutoScroller.request()
  },
  schedule: (callback) =>
    window.setTimeout(callback, STREAM_RENDER_INTERVAL_MS),
  cancel: (timerId) => window.clearTimeout(timerId),
  revealPerTick: STREAM_REVEAL_CHARS_PER_TICK
})

const publicAssistant = ref(null)
const archivedAssistantName = ref(null)
const assistantError = ref('')
const assistantLoadRetrying = ref(false)
const assistantLoadStatus = ref(null)
let bootstrapGeneration = 0
const showLoginModal = ref(false)
const shareOpen = ref(false)
const shareRunUuid = ref('')
const shareAnswer = ref('')
const shareQuestion = ref('')
const shareExisting = ref(null)
const sharesByRun = ref({})
const shareRevision = ref(0)
const mySharesOpen = ref(false)
const sharesFromRoute = computed(
  () =>
    route.name === 'LensSmartChat' &&
    route.query.panel === 'shares' &&
    userStore.isAuthenticated
)
const showMyShares = computed(() => mySharesOpen.value || sharesFromRoute.value)
const historyOpen = computed(() => route.name === 'LensAssistantHistory')
// False until the current bootstrap settles, so the view can distinguish
// "still loading" from "loaded, but no assistant to show".
const booted = ref(false)
const routingScopeOpen = ref(false)
const routingScopeDraft = ref([])
const routingScopeSnapshot = ref([])
const routingScopeQuery = ref('')
const mentionedAssistantUuids = ref([])
const mentionActiveIndex = ref(0)
const mentionListRef = ref(null)
const isSmartCollaborationRoute = computed(() => route.name === 'LensSmartChat')
const isFixedSmartAssistant = computed(
  () =>
    !isSmartCollaborationRoute.value &&
    (selectedAssistant.value?.mode || selectedAssistant.value?.routing_mode) ===
      'smart'
)
const isSmartCollaborationConversation = computed(
  () => isSmartCollaborationRoute.value || isFixedSmartAssistant.value
)

const selectedAssistant = computed(
  () =>
    assistants.value.find(
      (item) => item.uuid === selectedAssistantUuid.value
    ) || null
)

const supportsDeepThinking = computed(
  () => selectedAssistant.value?.supports_deep_thinking !== false
)
const effectiveDeepThinking = computed({
  get: () => deepThinking.value ?? false,
  set: (value) => {
    deepThinking.value = value
  }
})
watch(selectedAssistantUuid, () => {
  deepThinking.value = null
})

const assistantAllowsCitations = computed(
  () => selectedAssistant.value?.show_citations !== false
)
const citationPreference = computed({
  get: () => preferencesStore.showCitations,
  set: (value) => preferencesStore.setShowCitations(value)
})
const citationsEnabled = computed(
  () => assistantAllowsCitations.value && citationPreference.value
)
watch(citationsEnabled, (enabled) => {
  if (!enabled && citationDrawerOpen.value) closeCodeCitation()
})

const selectedSession = computed(
  () =>
    sessions.value.find((item) => item.uuid === selectedSessionUuid.value) ||
    null
)

const conversationModelOptions = ref([])
const conversationModelSource = ref('')
const conversationModelRef = ref('')
const conversationModelSaving = ref(false)
let conversationModelRequest = 0
const showConversationModelSelector = computed(
  () =>
    !isAnonymous.value &&
    Boolean(selectedSessionUuid.value) &&
    ['platform', 'subscription'].includes(conversationModelSource.value) &&
    conversationModelOptions.value.length > 1
)

async function loadConversationModelOptions(sessionUuid) {
  const request = ++conversationModelRequest
  conversationModelOptions.value = []
  conversationModelSource.value = ''
  conversationModelRef.value = ''
  if (!sessionUuid || isAnonymous.value) return
  try {
    const result = await getSessionModelOptions(sessionUuid)
    if (request !== conversationModelRequest || selectedSessionUuid.value !== sessionUuid) return
    conversationModelSource.value = result?.source || ''
    conversationModelOptions.value = Array.isArray(result?.options) ? result.options : []
    conversationModelRef.value =
      result?.source === 'subscription'
        ? selectedSession.value?.subscription_model_id || ''
        : selectedSession.value?.model_ref || ''
  } catch {
    if (request === conversationModelRequest) conversationModelOptions.value = []
  }
}

async function changeConversationModel(value) {
  const session = selectedSession.value
  if (!session || conversationModelSaving.value || isRunActive.value) return
  const next = value || ''
  const field = conversationModelSource.value === 'subscription'
    ? 'subscription_model_id'
    : 'model_ref'
  const previous = session[field] || ''
  if (next === previous) return
  conversationModelRef.value = next
  conversationModelSaving.value = true
  try {
    const updated = await updateSession(session.uuid, {
      [field]: next || (field === 'model_ref' ? null : '')
    })
    sessions.value = sessions.value.map((item) =>
      item.uuid === updated.uuid ? updated : item
    )
    conversationModelRef.value = updated[field] || ''
    showSuccess(t('lens.chat.conversationModelUpdated'))
  } catch {
    conversationModelRef.value = previous
    showError(t('lens.chat.conversationModelUpdateFailed'))
  } finally {
    conversationModelSaving.value = false
  }
}

const selectedSessionArchived = computed(
  () => selectedSession.value?.status === 'archived'
)

function rememberChat(sessionUuid = '') {
  if (isSmartCollaborationRoute.value || isAnonymous.value) return
  saveRecentChat(userStore.user, selectedAssistant.value?.slug, sessionUuid)
}

function draftKeyForSession(sessionUuid) {
  const assistant = isSmartCollaborationRoute.value
    ? 'smart'
    : selectedAssistantUuid.value
  return chatDraftKey(draftOwner.value, assistant, sessionUuid)
}

function activateDraft(key) {
  if (activeDraftKey === key && key) return
  activeDraftKey = key
  composerText.value = readChatDraft(key)
  nextTick(() => autoResizeTextarea(composerRef.value))
}

const routingCandidates = computed(() => {
  const candidates = assistants.value.filter(
    (assistant) =>
      assistant.status === 'active' &&
      assistant.is_enabled !== false &&
      (assistant.mode || assistant.routing_mode || 'direct') === 'direct'
  )

  if (!isFixedSmartAssistant.value) return candidates

  const configured = new Set(
    (selectedAssistant.value?.collaboration_members || []).map(
      (member) => member.uuid
    )
  )
  return candidates.filter((assistant) => configured.has(assistant.uuid))
})

const filteredRoutingCandidates = computed(() =>
  filterRoutingCandidates(routingCandidates.value, routingScopeQuery.value)
)

const routingAllSelected = computed(() => {
  if (!routingCandidates.value.length) return false
  const selected = new Set(routingScopeDraft.value)
  return routingCandidates.value.every((assistant) =>
    selected.has(assistant.uuid)
  )
})

const routingScopeAssistantUuids = computed(() =>
  selectedSession.value
    ? selectedSession.value.allowed_assistant_uuids || []
    : isFixedSmartAssistant.value
      ? (selectedAssistant.value?.collaboration_members || []).map(
          (member) => member.uuid
        )
      : routingScopeDraft.value
)

const mentionToken = computed(() => {
  if (!isSmartCollaborationConversation.value) return null
  return parseAssistantMentionToken(question.value)
})

const mentionCandidates = computed(() => {
  const allowed = new Set(routingScopeAssistantUuids.value)
  const selected = new Set(mentionedAssistantUuids.value)
  const query = (mentionToken.value?.query || '').toLocaleLowerCase()
  return routingCandidates.value.filter(
    (assistant) =>
      allowed.has(assistant.uuid) &&
      !selected.has(assistant.uuid) &&
      assistant.name.toLocaleLowerCase().includes(query)
  )
})

const mentionedAssistants = computed(() =>
  mentionedAssistantUuids.value
    .map((uuid) =>
      routingCandidates.value.find((assistant) => assistant.uuid === uuid)
    )
    .filter(Boolean)
)

const showMentionPicker = computed(() => !!mentionToken.value)

watch(mentionCandidates, (candidates) => {
  if (!candidates.length) {
    mentionActiveIndex.value = 0
    return
  }
  mentionActiveIndex.value = Math.min(
    mentionActiveIndex.value,
    candidates.length - 1
  )
})

const isAnonymous = computed(() => !userStore.isAuthenticated)

// Image upload requires both a multimodal-capable assistant and login (the
// upload endpoint is authenticated), so anonymous visitors never see it.
const acceptsImages = computed(
  () =>
    canCompose.value &&
    !isAnonymous.value &&
    selectedAssistant.value?.can_process_images === true
)

const acceptsDocuments = computed(() => {
  if (!canCompose.value || isAnonymous.value) return false
  if (isSmartCollaborationConversation.value) {
    const allowed = new Set(routingScopeAssistantUuids.value)
    const participants = assistants.value.filter((assistant) =>
      allowed.has(assistant.uuid)
    )
    return (
      participants.length > 0 &&
      participants.every(
        (assistant) => assistant.supports_document_attachments === true
      )
    )
  }
  return selectedAssistant.value?.supports_document_attachments === true
})

const acceptsAttachments = computed(
  () => acceptsImages.value || acceptsDocuments.value
)

const attachmentAccept = computed(() => {
  const values = []
  if (acceptsImages.value) values.push(...IMAGE_MIME)
  if (acceptsDocuments.value) values.push(...DOCUMENT_EXTENSIONS)
  return values.join(',')
})

const attachmentCount = computed(
  () => attachments.value.filter((item) => item.status !== 'error').length
)

const hasUploadingAttachment = computed(() =>
  attachments.value.some((item) => item.status === 'uploading')
)

const canSubmit = computed(() => {
  if (!canCompose.value || isOffline.value) {
    return false
  }
  if (
    sessionCreationInProgress.value ||
    submittingSessionUuids.value.has(selectedSessionUuid.value)
  ) {
    return false
  }
  if (hasUploadingAttachment.value) {
    return false
  }
  const hasReadyAttachment = attachments.value.some(
    (item) => item.status === 'done'
  )
  return !!question.value.trim() || hasReadyAttachment
})

function setSessionSubmitting(sessionUuid, submitting) {
  submittingSessionUuids.value = updateSessionSubmissionSet(
    submittingSessionUuids.value,
    sessionUuid,
    submitting
  )
}

const noAvailableAssistant = computed(
  () =>
    isSmartCollaborationRoute.value &&
    !assistants.value.some(
      (assistant) =>
        assistant.status === 'active' && assistant.is_enabled !== false
    ) &&
    !sessions.value.length &&
    !sessionsError.value &&
    !selectedSessionUuid.value
)

const hasAssistant = computed(() =>
  isAnonymous.value
    ? !!publicAssistant.value
    : (isSmartCollaborationConversation.value && !noAvailableAssistant.value) ||
      !!selectedAssistant.value
)

const canCompose = computed(
  () =>
    booted.value &&
    !messageLoading.value &&
    !messageError.value &&
    (!selectedSessionUuid.value ||
      runStatusResolvingSessionUuid.value !== selectedSessionUuid.value) &&
    !isAnonymous.value &&
    !assistantError.value &&
    hasAssistant.value &&
    selectedAssistant.value?.is_enabled !== false &&
    (selectedSession.value?.status === 'active' ||
      (!selectedSessionUuid.value && !showArchivedSessions.value))
)

const canCreateAssistant = computed(() =>
  userStore.userHasFeature('admin_console')
)

const shareAssistantUuid = computed(() => selectedAssistant.value?.uuid || '')
const shareAssistantSlug = computed(
  () => selectedAssistant.value?.slug || publicAssistant.value?.slug || ''
)
const assistantName = computed(() =>
  noAvailableAssistant.value
    ? 'SourceLens'
    : isSmartCollaborationRoute.value
      ? t('lens.chat.smartCollaboration')
      : selectedAssistant.value?.name || publicAssistant.value?.name || ''
)

const historyPanelTitle = computed(() =>
  [assistantName.value, t('lens.history.title')].filter(Boolean).join(' / ')
)

const assistantDescription = computed(
  () =>
    (noAvailableAssistant.value
      ? ''
      : isSmartCollaborationRoute.value
        ? t('lens.chat.smartCollaborationDescription')
        : '') ||
    selectedAssistant.value?.description?.trim() ||
    publicAssistant.value?.description?.trim() ||
    ''
)

const promptSuggestions = computed(() => {
  const task = assistantCapability(
    selectedAssistant.value || publicAssistant.value
  )
  return promptSuggestionKeys(task).map((key) => t(key))
})

const isGeneralChatAssistant = computed(
  () =>
    assistantCapability(selectedAssistant.value || publicAssistant.value) ===
    'general_chat'
)

// The top header turns the assistant name into a switcher only when an
// authenticated user has more than one assistant to choose from. Mirror the
// switcher's own visibility rule (active assistants only) so the header never
// renders an empty switcher in place of the name.
const switchable = computed(
  () =>
    !isAnonymous.value &&
    assistants.value.filter(
      (item) => item.status === 'active' && item.is_enabled !== false
    ).length > 0
)

// Slug of the assistant in view — drives the public Q&A list entry in the
// header for both authenticated and anonymous visitors.
const assistantSlug = computed(() => route.params.slug || '')

const sidebarCollapsedActive = computed(
  () => sidebarCollapsed.value && !isMobile.value
)
const sidebarToggleInHeader = computed(
  () =>
    !isMobile.value &&
    !showMyShares.value &&
    !historyOpen.value &&
    Boolean(assistantName.value)
)

function handleSidebarLogoClick() {
  if (sidebarCollapsedActive.value) {
    sidebarCollapsed.value = false
    return
  }
  if (isMobile.value) {
    sidebarOpen.value = false
  }
  router.push('/dashboard')
}

function assistantCapabilityLabel(capability) {
  const labels = {
    code_analysis: 'codeAnalysis',
    general_chat: 'generalChat',
    knowledge_qa: 'knowledgeQa'
  }
  return t(`lens.chat.assistantTypes.${labels[capability] || 'generalChat'}`)
}

function openRoutingScope() {
  routingScopeDraft.value = selectedSession.value
    ? [...(selectedSession.value.allowed_assistant_uuids || [])]
    : [...routingScopeDraft.value]
  routingScopeSnapshot.value = [...routingScopeDraft.value]
  routingScopeQuery.value = ''
  routingScopeOpen.value = true
}

function cancelRoutingScope() {
  routingScopeDraft.value = [...routingScopeSnapshot.value]
  routingScopeOpen.value = false
}

function toggleAllRoutingAssistants() {
  routingScopeDraft.value = toggleRoutingScopeSelection(
    routingScopeDraft.value,
    routingCandidates.value
  )
}

function selectAssistantMention(assistant) {
  question.value = removeAssistantMentionToken(question.value)
  if (!mentionedAssistantUuids.value.includes(assistant.uuid)) {
    mentionedAssistantUuids.value = [
      ...mentionedAssistantUuids.value,
      assistant.uuid
    ]
  }
  nextTick(() => composerRef.value?.focus())
}

function mentionDisplayName(name) {
  return String(name || '')
    .trim()
    .replace(/^@+/, '')
}

function removeAssistantMention(uuid) {
  mentionedAssistantUuids.value = mentionedAssistantUuids.value.filter(
    (value) => value !== uuid
  )
  nextTick(() => composerRef.value?.focus())
}

function handleComposerInput(event) {
  if (mentionToken.value) {
    mentionActiveIndex.value = 0
    if (mentionListRef.value) mentionListRef.value.scrollTop = 0
  }
  autoResizeTextarea(event)
}

function moveMentionSelection(direction) {
  if (!showMentionPicker.value || !mentionCandidates.value.length) return
  const count = mentionCandidates.value.length
  mentionActiveIndex.value =
    (mentionActiveIndex.value + direction + count) % count
  const list = mentionListRef.value
  const active = list?.children[mentionActiveIndex.value]
  if (!active) return

  const listBox = list.getBoundingClientRect()
  const itemBox = active.getBoundingClientRect()
  list.scrollTop +=
    Math.min(0, itemBox.top - listBox.top) +
    Math.max(0, itemBox.bottom - listBox.bottom)
}

async function handleComposerKeydown(event) {
  if (isComposingKeyboardEvent(event)) return
  if (event.ctrlKey || event.metaKey) return
  if (
    event.key === 'Backspace' &&
    composerRef.value?.selectionStart === 0 &&
    composerRef.value?.selectionEnd === 0 &&
    mentionedAssistantUuids.value.length
  ) {
    event.preventDefault()
    removeAssistantMention(mentionedAssistantUuids.value.at(-1))
    return
  }
  if (showMentionPicker.value && mentionCandidates.value.length) {
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      moveMentionSelection(1)
      return
    }
    if (event.key === 'ArrowUp') {
      event.preventDefault()
      moveMentionSelection(-1)
      return
    }
  }
  if (event.key === 'Enter') {
    const action = resolveComposerEnterAction(event)
    if (!action) return
    event.preventDefault()
    if (action === 'newline') {
      insertNewline()
      return
    }
    await handlePrimaryAction()
  }
}

async function saveRoutingScope() {
  if (isFixedSmartAssistant.value) {
    routingScopeOpen.value = false
    return
  }
  if (!selectedSession.value) {
    routingScopeOpen.value = false
    return
  }
  try {
    const updated = await updateSession(selectedSession.value.uuid, {
      allowed_assistant_uuids: routingScopeDraft.value
    })
    sessions.value = sessions.value.map((session) =>
      session.uuid === updated.uuid ? updated : session
    )
    const allowed = new Set(updated.allowed_assistant_uuids || [])
    mentionedAssistantUuids.value = mentionedAssistantUuids.value.filter(
      (uuid) => allowed.has(uuid)
    )
    routingScopeOpen.value = false
  } catch {
    showError(t('lens.chat.participatingAssistantsSaveFailed'))
  }
}

const isRunActive = computed(() =>
  ['queued', 'running', 'streaming'].includes(currentRun.value?.status)
)

const isRunQueued = computed(() => currentRun.value?.status === 'queued')
const canStopFromComposer = computed(
  () => isRunActive.value && !isRunQueued.value
)

const streamError = computed(() => {
  if (streamFailure.value === null) return ''
  return streamFailure.value
    ? mapRunError(streamFailure.value)
    : t('lens.chat.events.error')
})

const showLiveAnswer = computed(
  () => isRunActive.value || partialAnswer.value || streamError.value
)

const showCursor = computed(
  () => isRunActive.value && !streamError.value && partialAnswer.value
)

const liveStatusText = computed(() => {
  if (currentRun.value?.resume_by) {
    return t('lens.chat.awaitingResume')
  }
  if (currentRun.value?.status === 'streaming') {
    return t('lens.chat.generating')
  }
  if (currentRun.value?.status === 'running') {
    return t('lens.chat.running')
  }
  if (currentRun.value?.status === 'queued') {
    if (currentRun.value.node_waiting)
      return t('lens.chat.queuedNodeUnavailable')
    if (queuePosition.value === null) return t('lens.chat.queued')
    if (queuePosition.value === 0) return t('lens.chat.queuedNext')
    return t('lens.chat.queuedPosition', { position: queuePosition.value })
  }
  return t('lens.chat.waiting')
})

const runtimePhaseText = computed(() => {
  const phase = runtimeState.value.phase
  if (!phase) return null
  const known = new Set([
    'analyzing',
    'planning',
    'executing',
    'answering',
    'completed'
  ])
  return known.has(phase) ? t(`lens.chat.runtime.phase.${phase}`) : null
})

const elapsedText = computed(() => {
  if (elapsedSeconds.value === 0) return null
  return formatDuration(elapsedSeconds.value)
})

function planProgressText(plan, durationSeconds = null, terminal = false) {
  const progress = summarizePlanProgress(plan, { terminal })
  if (!progress) return ''
  let text
  if (progress.isComplete) {
    text = t('lens.chat.runtime.planCompleted', progress)
  } else if (progress.isTerminal) {
    text = t('lens.chat.runtime.planEnded', progress)
  } else if (progress.currentTitle) {
    text = t('lens.chat.runtime.planProgressCurrent', progress)
  } else {
    text = t('lens.chat.runtime.planProgress', progress)
  }
  if (durationSeconds != null) {
    text += ` · ${formatDuration(durationSeconds)}`
  }
  return text
}

function stageProgressText(stages, durationSeconds = null, terminal = false) {
  const progress = summarizeStageProgress(stages, { terminal })
  if (!progress) return ''
  let text
  if (progress.isComplete) {
    text = t('lens.chat.runtime.stageCompleted', progress)
  } else if (progress.isTerminal) {
    text = t('lens.chat.runtime.stageEnded', progress)
  } else if (progress.currentTitle) {
    text = t('lens.chat.runtime.stageProgressCurrent', progress)
  } else {
    text = t('lens.chat.runtime.stageProgress', progress)
  }
  if (durationSeconds != null) {
    text += ` · ${formatDuration(durationSeconds)}`
  }
  return text
}

function structuredProgress(state) {
  return selectStructuredProgress({
    route: state?.route,
    plan: state?.plan,
    stages: state?.stages,
    activities: state?.activities,
    delegations: state?.delegations,
    standaloneActivities: !isGeneralChatAssistant.value
  })
}

function structuredProgressText(
  state,
  durationSeconds = null,
  terminal = false
) {
  const progress = structuredProgress(state)
  if (progress.kind === 'plan') {
    return planProgressText(progress.items, durationSeconds, terminal)
  }
  if (progress.kind === 'stage') {
    return stageProgressText(progress.items, durationSeconds, terminal)
  }
  if (progress.kind === 'workflow') {
    const source = workflowProgressSource(progress.tasks, progress.hasPlan)
    if (source.kind === 'plan') {
      return planProgressText(source.items, durationSeconds, terminal)
    }
    return stageProgressText(source.items, durationSeconds, terminal)
  }
  if (progress.kind === 'activity') {
    return formatActivityProgressText(progress.items, {
      durationSeconds,
      terminal,
      translate: t
    })
  }
  return ''
}

// Per-message expansion state for the collapsed run summary. The default
// keeps a finished run collapsed and a running run expanded; an explicit
// user toggle always wins.
const progressExpandedOverrides = ref({})

// Keep live timings for runs delivered by a server without plan timestamps.
const runPlanTimings = new Map()

function progressMessageKey(message) {
  return message?.uuid || message?.run || ''
}

function isProgressExpanded(message) {
  const key = progressMessageKey(message)
  if (!key) return false
  const override = progressExpandedOverrides.value[key]
  if (typeof override === 'boolean') return override
  return !isTerminalRunStatus(message?.thinking?.status)
}

function handleProgressToggle(message, event) {
  const key = progressMessageKey(message)
  if (!key) return
  progressExpandedOverrides.value = {
    ...progressExpandedOverrides.value,
    [key]: Boolean(event?.target?.open)
  }
}

function progressItems(message) {
  const progress = structuredProgress(message?._runtimeState)
  return Array.isArray(progress.items) ? progress.items : []
}

// Reading the elapsed counter keeps the running step's duration ticking; the
// counter is driven by the run clock while a run is active.
const planClockMs = computed(() => {
  void elapsedSeconds.value
  return Date.now()
})

function progressStepIndex(index) {
  return String(index + 1).padStart(2, '0')
}

function progressStepDuration(state, item, status) {
  if (state?.activeTools) return ''
  const timing = state?.planTimings?.[item?.id]
  if (!timing?.startedAt) return ''
  let finishedAt = timing.endedAt || 0
  if (!finishedAt && status === 'in_progress') {
    finishedAt = planClockMs.value
  }
  if (!finishedAt || finishedAt < timing.startedAt) return ''
  return formatPlanDuration((finishedAt - timing.startedAt) / 1000)
}

function progressBadgeClass(message) {
  const items = progressItems(message)
  const failed =
    isFailedRunStatus(message?.thinking?.status) ||
    items.some((item) => item.status === 'failed')
  if (failed) return 'is-failed'
  if (items.some((item) => item.status === 'in_progress')) return 'is-running'
  return 'is-done'
}

function progressSummaryTitle(message) {
  const progress = structuredProgress(message?._runtimeState)
  const items = Array.isArray(progress.items) ? progress.items : []
  const terminal = isTerminalRunStatus(message?.thinking?.status)
  if (progress.kind === 'activity') {
    return formatActivityProgressText(items, {
      terminal: terminal && !isFailedRunStatus(message?.thinking?.status),
      translate: t
    })
  }
  const total = items.length
  const done = items.filter((item) => item.status === 'completed').length
  if (progress.kind === 'plan') {
    if (!terminal) return t('lens.chat.progress.planRunning')
    const incomplete =
      done < total ||
      message?.thinking?.outcome === 'partial' ||
      isFailedRunStatus(message?.thinking?.status)
    return t(
      incomplete ? 'lens.chat.progress.planPartial' : 'lens.chat.progress.plan'
    )
  }
  if (!terminal) {
    return t('lens.chat.progress.runningSteps', { done, total })
  }
  if (done >= total) {
    return t('lens.chat.progress.completedSteps', { count: done })
  }
  return t('lens.chat.progress.finishedSteps', { done, total })
}

function progressSummaryMeta(message) {
  const parts = []
  const progress = structuredProgress(message?._runtimeState)
  const isPlan = progress.kind === 'plan'
  if (isPlan) {
    const terminal = isTerminalRunStatus(message?.thinking?.status)
    parts.push(
      t(
        terminal
          ? 'lens.chat.progress.planFinished'
          : 'lens.chat.progress.runningSteps',
        {
          done: progress.items.filter((item) => item.status === 'completed')
            .length,
          total: progress.items.length
        }
      )
    )
  }
  const duration = Number(message?.thinking?.duration_seconds || 0)
  if (duration > 0) {
    parts.push(
      t('lens.chat.progress.duration', {
        duration: isPlan
          ? formatPlanDuration(duration)
          : formatDuration(duration)
      })
    )
  }
  const current = progressItems(message).find(
    (item) => item.status === 'in_progress'
  )
  if (current) {
    parts.push(current.title || current.summary || '')
  }
  return parts.filter(Boolean).join(' · ')
}

const PATH_KINDS = new Set([
  'query_orders',
  'get_order_detail',
  'reading_order_commands',
  'checking_capability',
  'checking_tool',
  'checking_authentication',
  'authenticating',
  'querying_data',
  'count_results',
  'group_results',
  'analyzing_results',
  'summarizing_results'
])
function safePathKind(item) {
  let kind = PATH_KINDS.has(item?.kind) ? item.kind : 'querying_data'
  if (
    kind === 'query_orders' &&
    (!item.startDate || !item.endDate) &&
    !item.orderRef
  ) {
    kind = 'querying_data'
  }
  return kind
}

function workflowTaskTitle(task) {
  if (task.title) return task.title
  if (task.kind === 'get_order_detail') {
    return t(
      `lens.chat.runtime.workflow.task.${
        task.orderRef ? 'get_order_detail_ref' : 'get_order_detail'
      }`,
      { orderRef: task.orderRef }
    )
  }
  if (task.kind === 'query_orders') {
    return t(
      `lens.chat.runtime.workflow.task.${
        task.orderRef ? 'query_orders_ref' : 'query_orders'
      }`,
      { orderRef: task.orderRef }
    )
  }
  if (task.kind === 'analyze_results') {
    return t('lens.chat.runtime.workflow.task.analyze_results')
  }
  return t('lens.chat.runtime.workflow.task.query_data')
}

function workflowStageTitle(kind) {
  const known = new Set([
    'preparation',
    'order_query',
    'data_query',
    'result_analysis'
  ])
  const safeKind = known.has(kind) ? kind : 'data_query'
  return t(`lens.chat.runtime.workflow.stage.${safeKind}`)
}

function workflowStepTitle(item) {
  let kind = safePathKind(item)
  if (kind === 'get_order_detail' && item?.orderRef) {
    kind = 'get_order_detail_ref'
  } else if (kind === 'query_orders' && item?.orderRef) {
    kind = 'query_orders_ref'
  } else if (kind === 'summarizing_results' && item?.orderRef) {
    kind = 'summarizing_order'
  }
  return t(`lens.chat.runtime.pathStep.${kind}`, {
    startDate: item?.startDate,
    endDate: item?.endDate,
    orderRef: item?.orderRef
  })
}

function progressStatusIcon(status) {
  return {
    completed: '✓',
    in_progress: '●',
    pending: '○',
    failed: '×',
    skipped: '–'
  }[status]
}

const liveStructuredProgress = computed(() =>
  structuredProgress(runtimeState.value)
)

function livePlanStatus(item, items) {
  return planStepDisplayStatus(item, items, {
    active: isRunActive.value,
    observedTools: Boolean(runtimeState.value.activeTools)
  })
}

function nodeActivities(state, nodeId) {
  return activitiesForNode(state, nodeId)
}

function activityLabel(kind) {
  const known = new Set([
    'analyzingResults',
    'findingCapability',
    'preparingOutput',
    'queryingData',
    'readingContext',
    'readingSources',
    'searchingSources',
    'usingCapability'
  ])
  const safeKind = known.has(kind) ? kind : 'usingCapability'
  return t(`lens.chat.runtime.activity.${safeKind}`)
}

function assistantNamesLabel(state) {
  const names = []
  for (const activity of [...(state?.activities || [])].reverse()) {
    const name = String(activity?.assistantName || '').trim()
    if (name && !names.includes(name)) names.push(name)
  }
  return names.join(', ')
}

function assistantActivityGroups(state, activities) {
  return buildAssistantActivityGroups({
    delegations: state?.delegations,
    activities,
    fallbackAssistantName: isSmartCollaborationConversation.value
      ? t('lens.chat.smartCollaboration')
      : ''
  })
}

function delegatedTaskGroups(state) {
  return assistantActivityGroups(state, []).filter(
    (group) => group.tasks.length > 0
  )
}

function isCurrentActivity(activity, item) {
  const latest = runtimeState.value.activities.at(-1)
  const items = liveStructuredProgress.value.items
  return (
    livePlanStatus(item, items) === 'in_progress' && latest?.id === activity.id
  )
}

watch(
  () => runtimeState.value.activities.length,
  async () => {
    await nextTick()
    const refs = liveActivityScrollRef.value
    const target = Array.isArray(refs) ? refs.at(-1) : refs
    if (target) target.scrollTop = target.scrollHeight
  }
)

const livePlanProgress = computed(() =>
  summarizePlanProgress(runtimeState.value.plan)
)

const livePlanProgressText = computed(() =>
  planProgressText(runtimeState.value.plan)
)

const liveFinalAnswerProgressText = computed(() => {
  const progress = livePlanProgress.value
  if (
    !isRunActive.value ||
    !progress?.isComplete ||
    runtimeState.value.phase !== 'answering'
  ) {
    return ''
  }
  return t('lens.chat.runtime.planCompletedAnswering', progress)
})

const liveDocumentProgressText = computed(() =>
  formatDocumentProgressText(runtimeState.value.documentProgress, t)
)

const liveStageProgressText = computed(() =>
  stageProgressText(runtimeState.value.stages)
)

const liveStructuredProgressText = computed(() =>
  ['workflow', 'activity'].includes(liveStructuredProgress.value.kind)
    ? structuredProgressText(runtimeState.value)
    : ''
)

const liveProgressText = computed(() => {
  if (currentRun.value?.resume_by) {
    // The node owning this run is disconnected; its progress is frozen
    // (and the run may resume on a reconnect), so surface that state
    // instead of the stale plan/stage text.
    return t('lens.chat.awaitingResume')
  }
  return selectLiveProgressText({
    finalAnswerProgressText: liveFinalAnswerProgressText.value,
    documentProgressText: liveDocumentProgressText.value,
    toolProgressText: formatToolProgressText(runtimeState.value, t),
    structuredProgressText: liveStructuredProgressText.value,
    planProgressText: livePlanProgressText.value,
    stageProgressText: runtimeState.value.route
      ? ''
      : liveStageProgressText.value,
    phaseText: runtimePhaseText.value,
    fallbackText: liveStatusText.value
  })
})

function clarificationRequestFor(message) {
  const request = message?._runtimeState?.clarificationRequest
  return request?.answer_type === 'text' ? request : null
}

function clarificationAnswerFor(message) {
  return clarificationAnswers.value[message?.run] || ''
}

function setClarificationAnswer(message, event) {
  clarificationAnswers.value = {
    ...clarificationAnswers.value,
    [message.run]: event.target.value
  }
  const errors = { ...clarificationErrors.value }
  delete errors[message.run]
  clarificationErrors.value = errors
}

function isClarificationAnswered(message) {
  return Boolean(message?._runtimeState?.clarificationAnsweredAt)
}

function isClarificationSubmitting(message) {
  return clarificationSubmitting.value.has(message?.run)
}

function clarificationErrorFor(message) {
  return clarificationErrors.value[message?.run] || ''
}

function capabilityRecovery(block) {
  const known = new Set([
    'capability',
    'configuration',
    'policy',
    'transient',
    'request',
    'tool',
    'verification'
  ])
  const errorType = known.has(block?.error_type) ? block.error_type : 'tool'
  return t(`lens.chat.runtime.recovery.${errorType}`)
}

function executionFailureRecovery(state) {
  return capabilityRecovery(state?.executionFailure)
}

function verificationFailureRecovery(state) {
  return capabilityRecovery(state?.verificationFailure)
}

const decoratedMessages = computed(() =>
  messages.value
    .filter(
      (m) =>
        !(
          m.role === 'assistant' &&
          !(m.content || '').trim() &&
          !m.thinking?.steps?.length
        )
    )
    .map((message) => {
      if (message.role === 'assistant' && message.thinking) {
        const runtime = runtimeStateFor(message.thinking)
        const observed = message.run ? runPlanTimings.get(message.run) : null
        if (observed) {
          runtime.planTimings = { ...observed, ...runtime.planTimings }
        }
        return { ...message, _runtimeState: runtime }
      }
      return message
    })
)

const lastFollowUpMessage = computed(() => {
  if (isRunActive.value || showLiveAnswer.value) return null
  const messages = decoratedMessages.value
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    const message = messages[index]
    if (message.role !== 'assistant') continue
    if (!(message.content || '').trim()) return null
    const status = message.thinking?.status
    return isTerminalRunStatus(status) && status !== 'awaiting_user_input'
      ? message
      : null
  }
  return null
})

const followUpSuggestions = computed(() => {
  const message = lastFollowUpMessage.value
  if (!message) return []
  return buildFollowUpSuggestions({
    content: message.content,
    citations: citationsEnabled.value ? message.citations : [],
    task: assistantCapability(selectedAssistant.value || publicAssistant.value),
    askedQuestions: decoratedMessages.value
      .filter((item) => item.role === 'user')
      .map((item) => item.content || ''),
    translate: t
  })
})

const isEmptyConversation = computed(
  () =>
    canCompose.value && !decoratedMessages.value.length && !showLiveAnswer.value
)

function applyPromptSuggestion(suggestion) {
  followUpsExpanded.value = false
  question.value = suggestion
  nextTick(() => {
    autoResizeTextarea()
    composerRef.value?.focus()
  })
}

// A finished turn that produced no answer text — show a transient,
// retry-oriented hint (framed as a temporary hiccup, not a product fault)
// instead of an empty bubble.
const showRetryHint = computed(() => {
  return shouldShowRetryHint({
    isRunActive: isRunActive.value,
    messages: messages.value,
    runStatusResolving:
      runStatusResolvingSessionUuid.value === selectedSessionUuid.value
  })
})

function mapRunError(code) {
  const modelKey = modelSetupErrorKey(
    code,
    userStore.userInfo,
    userStore.delegation
  )
  if (modelKey) return t(modelKey)
  return runFailureMessage(code, t)
}

function isTerminalRunStatus(status) {
  return ['awaiting_user_input', 'done', 'failed', 'cancelled'].includes(status)
}

function isFailedRunStatus(status) {
  return ['failed', 'cancelled'].includes(status)
}

const runFailureNotice = computed(() => {
  if (isRunActive.value || currentRun.value?.status !== 'failed') return ''
  return mapRunError(failedRunError.value)
})

watch(isRunActive, (active) => {
  if (active) {
    const updateElapsedSeconds = () => {
      elapsedSeconds.value = calculateRunElapsedSeconds(currentRun.value)
    }
    updateElapsedSeconds()
    elapsedTimer = setInterval(() => {
      updateElapsedSeconds()
    }, 1000)
  } else {
    clearInterval(elapsedTimer)
    elapsedTimer = null
  }
})

const { isMobile } = useIsMobile(821)
const { isMobile: compactFollowUps } = useIsMobile(640)
const followUpsExpanded = ref(false)
const visibleFollowUpSuggestions = computed(() =>
  compactFollowUps.value && !followUpsExpanded.value
    ? followUpSuggestions.value.slice(0, 1)
    : followUpSuggestions.value
)
watch(
  [selectedSessionUuid, () => lastFollowUpMessage.value?.uuid, compactFollowUps],
  () => {
    followUpsExpanded.value = false
  }
)

function updateComposerClearance(scroll, composer) {
  if (!scroll) return
  if (!composer) {
    scroll.style.removeProperty('--composer-clearance')
    return
  }
  const clearance = Math.max(
    0,
    scroll.getBoundingClientRect().bottom - composer.getBoundingClientRect().top
  )
  scroll.style.setProperty(
    '--composer-clearance',
    `${Math.ceil(clearance + 24)}px`
  )
}

watch(
  [scrollRef, composerWrapRef],
  ([scroll, composer], _old, onCleanup) => {
    updateComposerClearance(scroll, composer)
    if (!scroll || !composer || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(() =>
      updateComposerClearance(scroll, composer)
    )
    observer.observe(scroll)
    observer.observe(composer)
    onCleanup(() => observer.disconnect())
  },
  { flush: 'post', immediate: true }
)

async function handleChatViewportChange(mobile) {
  const previousFocus = document.activeElement
  const needsFocus =
    sidebarElement.value?.contains(previousFocus) ||
    (mobile
      ? desktopHeader.value?.contains(previousFocus)
      : mobileTopbar.value?.contains(previousFocus))
  sidebarOpen.value = false
  if (!needsFocus) return
  await nextTick()
  if (
    ![document.body, document.documentElement, previousFocus].includes(
      document.activeElement
    )
  )
    return
  const target = mobile
    ? mobileSidebarToggle.value || mobileTopbar.value?.querySelector('button')
    : desktopSidebarToggle.value
  target?.focus()
}

watch(isMobile, handleChatViewportChange)

async function openMobileSidebar() {
  sidebarOpen.value = true
  await nextTick()
  mobileSidebarClose.value?.focus()
}

function handleSessionNavigationKey(event) {
  if (!chatRouteActive.value || event.defaultPrevented || event.isComposing) {
    return
  }
  if (
    event.key === 'Escape' &&
    isMobile.value &&
    sidebarOpen.value &&
    !event.target?.closest?.('[role="dialog"][aria-modal="true"]')
  ) {
    event.preventDefault()
    void closeMobileSidebar()
    return
  }
  if (
    event.key !== '/' ||
    event.altKey ||
    event.ctrlKey ||
    event.metaKey ||
    isMobile.value ||
    sidebarCollapsedActive.value ||
    !booted.value ||
    !hasAssistant.value ||
    !userStore.isAuthenticated ||
    event.target?.isContentEditable ||
    event.target?.closest?.('input, textarea, select, [role="dialog"]')
  )
    return

  event.preventDefault()
  sessionSearchInput.value?.focus()
}

function clearSessionSearchOnEscape(event) {
  if (event.isComposing || !sessionSearchQuery.value) return
  event.preventDefault()
  event.stopPropagation()
  sessionSearchQuery.value = ''
}

async function closeMobileSidebar() {
  sidebarOpen.value = false
  await nextTick()
  mobileSidebarToggle.value?.focus()
}

async function selectSidebarSession(session) {
  if (isMobile.value) await closeMobileSidebar()
  await selectSession(session)
}

async function startSidebarConversation() {
  const session = await createNewSession()
  if (session && isMobile.value) await closeMobileSidebar()
}

function resetStreamState() {
  streamController.value?.abort()
  streamController.value = null
  streamTextBuffer.clear()
  partialAnswer.value = ''
  streamFailure.value = null
  streamRetryAttempt.value = 0
  failedRunError.value = null
  queuePosition.value = null
  runtimeState.value = createRuntimeState()
  elapsedSeconds.value = 0
  seenStepEventCounts.clear()
}

function markRunUnavailable() {
  resetStreamState()
  currentRun.value = null
  messages.value = []
  runStatusResolvingSessionUuid.value = ''
  messageError.value = true
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function refreshUnreadSessions() {
  sessionActivity.setUnreadSessions(readUnreadSessions(window.localStorage))
}

function sessionHasUnreadAnswer(sessionUuid) {
  return (
    preferencesStore.answerCompletionIndicator &&
    selectedSessionUuid.value !== sessionUuid &&
    Boolean(sessionActivity.state.unreadSessions[sessionUuid])
  )
}

function handleCompletionStorage(event) {
  if (event.key === UNREAD_STORAGE_KEY) {
    refreshUnreadSessions()
  }
  if (event.key === 'answerCompletionIndicator') {
    preferencesStore.answerCompletionIndicator = event.newValue !== 'false'
    refreshUnreadSessions()
  }
  if (event.key === 'nativeBrowserNotifications') {
    preferencesStore.nativeBrowserNotifications = event.newValue === 'true'
  }
}

function handleCompletionVisibility() {
  const sessionUuid = selectedSessionUuid.value
  if (
    !chatRouteActive.value ||
    reviewingUnreadSession ||
    !shouldReviewUnreadSession({
      documentRef: document,
      selectedSessionUuid: sessionUuid,
      unreadSessions: sessionActivity.state.unreadSessions
    })
  ) {
    return
  }
  reviewingUnreadSession = true
  void selectSession({ uuid: sessionUuid }, false).finally(() => {
    reviewingUnreadSession = false
  })
}

function startCompletionTracking(run, sessionUuid) {
  const session = sessions.value.find((item) => item.uuid === sessionUuid)
  const assistantSlug =
    session?.assistant_slug || selectedAssistant.value?.slug || ''
  const navigationTarget = {
    name: 'LensAssistantChat',
    params: { slug: assistantSlug },
    query: { session: sessionUuid }
  }
  startRunCompletionTracking({
    getRun,
    maxAttempts: RUN_POLL_MAX_ATTEMPTS,
    run,
    sessionUuid,
    sleep: () => sleep(RUN_POLL_INTERVAL_MS),
    onTerminal: async (terminalRun) => {
      if (terminalRun.status === 'done') {
        void refreshSessionTitleUntilSettled(sessionUuid)
      }
      const visibleSessionUuid =
        route.name === 'LensAssistantChat' &&
        route.params.slug === assistantSlug
          ? selectedSessionUuid.value
          : ''
      const result = handleTerminalRun({
        documentRef: document,
        indicatorEnabled: preferencesStore.answerCompletionIndicator,
        nativeNotification: {
          body: t('settings.modal.nativeAnswerCompletedBody'),
          enabled: preferencesStore.nativeBrowserNotifications,
          NotificationRef: window.Notification,
          onOpenConversation: () => router.push(navigationTarget),
          title: t('settings.modal.nativeAnswerCompletedTitle'),
          windowRef: window
        },
        run: terminalRun,
        selectedSessionUuid: visibleSessionUuid,
        sessionUuid,
        storage: window.localStorage
      })
      if (result.unreadChanged) {
        refreshUnreadSessions()
      }
      if (!result.inAppNotificationRequested) {
        return
      }
      let summary = ''
      try {
        const completedMessages = await listMessages(sessionUuid)
        const answer = [...completedMessages].reverse().find((message) => {
          return (
            message.role === 'assistant' && message.run === terminalRun.uuid
          )
        })
        summary = answerSummary(answer?.content)
      } catch {
        summary = ''
      }
      if (
        document.visibilityState !== 'visible' ||
        document.hasFocus() === false
      ) {
        return
      }
      sessionActivity.notify({
        duration: 5000,
        message: summary || t('lens.chat.answerReady'),
        title: session?.title?.trim() || t('lens.chat.untitledSession'),
        to: navigationTarget,
        type: 'success'
      })
    }
  })
}

async function waitForRunTerminal(runUuid) {
  let run = await getRun(runUuid)
  for (let attempt = 0; attempt < RUN_POLL_MAX_ATTEMPTS; attempt += 1) {
    if (isTerminalRunStatus(run?.status)) {
      return run
    }
    await sleep(RUN_POLL_INTERVAL_MS)
    run = await getRun(runUuid)
  }
  return run
}

async function finishSubmittedRun(runUuid, sessionUuid, isCurrentView) {
  let run
  let loadedMessages
  while (isCurrentView()) {
    try {
      const result = await Promise.all([
        getRun(runUuid),
        listMessages(sessionUuid)
      ])
      run = result[0]
      loadedMessages = result[1]
      break
    } catch (error) {
      if (!isCurrentView()) return
      if (isRunAccessDenied(error)) {
        markRunUnavailable()
        throw error
      }
      await sleep(RUN_POLL_INTERVAL_MS)
    }
  }
  if (!isCurrentView()) return
  currentRun.value = run
  messages.value = loadedMessages
  resetStreamState()

  if (currentRun.value?.status === 'failed') {
    failedRunError.value = run.error || 'RUN_FAILED'
  }
  answerAutoScroller.request()
}

function pushAgentActivity(item, observedAt = null) {
  runtimeState.value = applyRuntimeEvent(runtimeState.value, item, observedAt)
  rememberPlanTimings()
}

// Keep the timings observed for the active run so the finished message keeps
// its per-step durations after the message list reloads from the server.
function rememberPlanTimings() {
  const runUuid = currentRun.value?.uuid
  const timings = runtimeState.value?.planTimings
  if (!runUuid || !timings) return
  if (!Object.keys(timings).length) return
  runPlanTimings.set(runUuid, {
    ...(runPlanTimings.get(runUuid) || {}),
    ...timings
  })
}

function appendAnswerDelta(content) {
  streamTextBuffer.push(content)
}

function handleThreadScroll() {
  answerAutoScroller.handleScroll()
}

function scrollToBottom() {
  const el = scrollRef.value
  if (!el) return
  el.scrollTop = el.scrollHeight
  answerAutoScroller.handleScroll()
}

function syncMobileViewport() {
  const viewport = window.visualViewport
  const resolved = resolveChatViewport({
    layoutHeight: window.innerHeight,
    viewportHeight: viewport?.height,
    viewportOffsetTop: viewport?.offsetTop,
    viewportScale: viewport?.scale
  })
  visualViewportConstrained.value = resolved.constrained
  if (!viewport) {
    mobileViewportStyle.value = {}
    return
  }
  mobileViewportStyle.value = {
    '--chat-viewport-height': `${resolved.height}px`,
    '--chat-viewport-offset-top': `${resolved.offsetTop}px`
  }
}

async function bootstrap({ retry = false, focusComposer = !retry } = {}) {
  const generation = ++bootstrapGeneration
  if (!retry) {
    archivedAssistantName.value = null
    assistantLoadRetrying.value = false
    assistantLoadStatus.value = null
  }
  sessionListGeneration += 1
  sessionLoadGeneration += 1
  sessionSearchQuery.value = ''
  // Reset transient chat state up front so the previous assistant's draft,
  // active-run/stream state, or messages cannot leak across an assistant
  // switch (this runs on every slug change, before the async session load
  // below). selectedSessionUuid is intentionally NOT cleared here: if the
  // session load below throws, an empty uuid would leave the composer
  // permanently disabled. A stale submit during the brief load window is
  // instead guarded inside submit() by binding to the session it started in.
  activateDraft(null)
  mentionedAssistantUuids.value = []
  currentRun.value = null
  runStatusResolvingSessionUuid.value = ''
  messages.value = []
  clearAttachments()
  clarificationAnswers.value = {}
  clarificationSubmitting.value = new Set()
  clarificationErrors.value = {}
  mySharesOpen.value = false
  sharesByRun.value = {}
  showArchivedSessions.value =
    route.query.archived === 'true' && !historyOpen.value
  resetStreamState()
  booted.value = false
  assistantError.value = ''
  publicAssistant.value = null
  selectedAssistantUuid.value = ''
  sessionsLoading.value = false
  sessionsError.value = false
  messageLoading.value = false
  messageError.value = false

  // Anonymous visitors can browse the shared chat page and see the
  // assistant name, but only authenticated users load private sessions.
  if (isAnonymous.value) {
    try {
      const assistant = await getPublicAssistant(route.params.slug)
      if (generation !== bootstrapGeneration) return
      publicAssistant.value = assistant
    } catch (error) {
      if (generation !== bootstrapGeneration) return
      assistantError.value =
        error?.response?.status === 404
          ? 'lens.chat.assistantNotFound'
          : 'lens.chat.loadFailed'
    }
    booted.value = true
    return
  }

  try {
    const stagedAssistants =
      !retry &&
      lensStore.takeWorkspaceEntry(
        userStore.user,
        userStore.delegation,
        route.params.slug
      )
    const loadedAssistants = await (stagedAssistants ||
      listWorkspaceAssistants())
    if (generation !== bootstrapGeneration) return
    assistants.value = loadedAssistants
    assistantLoadStatus.value = null
    // Share the loaded list with the store so the header AssistantSwitcher
    // renders immediately (no flash) and skips its own redundant fetch.
    lensStore.assistants = assistants.value

    if (isSmartCollaborationRoute.value) {
      selectedAssistantUuid.value = ''
      routingScopeDraft.value = []
      await loadSessions('', { focusComposer })
      if (generation !== bootstrapGeneration) return
      booted.value = true
      return
    }

    const current = assistants.value.find(
      (item) => item.slug === route.params.slug
    )

    if (!current) {
      const archived = await getArchivedAssistantLink(route.params.slug)
      if (generation !== bootstrapGeneration) return
      if (!archived) {
        replaceChatLocation({ name: 'Home' })
        return
      }
      archivedAssistantName.value = archived.name
      booted.value = true
      return
    }

    selectedAssistantUuid.value = current.uuid
    routingScopeDraft.value =
      (current.mode || current.routing_mode) === 'smart'
        ? (current.collaboration_members || []).map((member) => member.uuid)
        : []
    await loadSessions('', { focusComposer })
    if (generation !== bootstrapGeneration) return
    archivedAssistantName.value = null
    booted.value = true
    const getScrollContainer = () => scrollRef.value
    await scrollConversationToBottomAfterRender(getScrollContainer, nextTick)
  } catch (error) {
    if (generation !== bootstrapGeneration) return
    archivedAssistantName.value = null
    const status = error?.response?.status
    assistantLoadStatus.value =
      Number.isInteger(status) && status >= 400 && status <= 599 ? status : null
    assistantError.value = 'lens.chat.loadFailed'
    booted.value = true
  }
}

function retryAssistantLoad() {
  if (assistantLoadRetrying.value) return
  assistantLoadRetrying.value = true
  void bootstrap({ retry: true })
}

watch(booted, async (ready) => {
  if (!ready || !assistantLoadRetrying.value) return
  const generation = bootstrapGeneration
  const focusedRetry = document.activeElement?.matches('.error-retry')
  assistantLoadRetrying.value = false
  await nextTick()
  if (
    generation === bootstrapGeneration &&
    focusedRetry &&
    document.activeElement === document.body
  ) {
    scrollRef.value?.focus()
  }
})

function requireLogin() {
  showLoginModal.value = true
}

async function openMyShares() {
  mySharesOpen.value = true
  if (isMobile.value) {
    sidebarOpen.value = false
    await nextTick()
    mobilePanelBack.value?.focus()
  }
}

function closeMyShares() {
  mySharesOpen.value = false
  if (sharesFromRoute.value) {
    return router.replace({
      name: 'LensSmartChat',
      query: selectedSessionUuid.value
        ? {
            session: selectedSessionUuid.value,
            ...(showArchivedSessions.value ? { archived: 'true' } : {})
          }
        : {}
    })
  }
}

async function closePanel() {
  if (showMyShares.value) {
    await closeMyShares()
  } else if (historyOpen.value) {
    await router.push({
      name: 'LensAssistantChat',
      params: { slug: assistantSlug.value },
      query: selectedSessionUuid.value
        ? { session: selectedSessionUuid.value }
        : {}
    })
  }
  if (isMobile.value) {
    await nextTick()
    mobileSidebarToggle.value?.focus()
  }
}

function openHistorySession(session) {
  router.push({
    name: 'LensAssistantChat',
    params: { slug: assistantSlug.value },
    query: {
      session: session.uuid,
      ...(showArchivedSessions.value ? { archived: 'true' } : {})
    }
  })
}

function historyDeleted(uuids) {
  sessions.value = sessions.value.filter(
    (session) => !uuids.includes(session.uuid)
  )
  if (uuids.includes(selectedSessionUuid.value)) selectedSessionUuid.value = ''
}

function onLoginSuccess() {
  showLoginModal.value = false
}

async function loadSessions(
  selectUuid = '',
  { useRouteSession = true, focusComposer = true } = {}
) {
  if (!selectedAssistant.value && !isSmartCollaborationConversation.value) {
    return
  }

  const loadGeneration = ++sessionListGeneration
  const selectionGeneration = sessionLoadGeneration
  const archived = showArchivedSessions.value
  sessionsLoading.value = true
  sessionsError.value = false
  let loadedSessions
  try {
    loadedSessions = await listSessions(selectedAssistant.value?.slug || '', {
      routingMode: isSmartCollaborationConversation.value ? 'smart' : '',
      archived
    })
  } catch {
    if (loadGeneration === sessionListGeneration) {
      sessionsLoading.value = false
      if (archived !== showArchivedSessions.value) return
      sessionsError.value = true
      sessions.value = []
    }
    return
  }
  if (loadGeneration !== sessionListGeneration) return

  sessionsLoading.value = false
  if (archived !== showArchivedSessions.value) return
  sessions.value = loadedSessions
  if (selectionGeneration !== sessionLoadGeneration) return
  if (historyOpen.value) return
  if (route.query.new === '1') {
    await createNewSession(false)
    return
  }

  const requestedUuid =
    selectUuid || (useRouteSession ? route.query.session || '' : '')
  const recent =
    useRouteSession && !isSmartCollaborationRoute.value
      ? readRecentChat(userStore.user)
      : null
  const targetUuid = workspaceSessionUuid(
    sessions.value,
    requestedUuid,
    recent,
    selectedAssistant.value?.slug
  )
  if (
    requestedUuid &&
    !sessions.value.some((session) => session.uuid === requestedUuid)
  ) {
    try {
      const requested = await getSession(requestedUuid)
      if (
        loadGeneration !== sessionListGeneration ||
        selectionGeneration !== sessionLoadGeneration
      )
        return
      if (
        isWorkspaceSession(requested, {
          archived,
          smart: isSmartCollaborationRoute.value,
          slug: selectedAssistant.value?.slug
        })
      ) {
        sessions.value = [requested, ...sessions.value]
      } else {
        sessionsError.value = true
        return
      }
    } catch {
      if (
        loadGeneration !== sessionListGeneration ||
        selectionGeneration !== sessionLoadGeneration
      )
        return
      sessionsError.value = true
      return
    }
  }
  const updateRoute =
    route.name !== 'LensSmartChat' || route.query.panel !== 'shares'
  if (targetUuid) {
    await selectSession({ uuid: targetUuid }, updateRoute)
  } else {
    clearSessionSelection(updateRoute)
  }
  if (focusComposer && chatRouteActive.value && !isMobile.value) {
    await nextTick(() => composerRef.value?.focus())
  }
}

async function loadSessionSearch() {
  const generation = ++sessionSearchGeneration
  sessionSearchStatus.value = 'loading'
  const slug = selectedAssistant.value?.slug || ''
  try {
    const routingMode = isSmartCollaborationConversation.value ? 'smart' : ''
    const [recent, archived] = await Promise.all([
      listSessions(slug, { routingMode }),
      listSessions(slug, { archived: true, routingMode })
    ])
    if (generation !== sessionSearchGeneration) return
    sessionSearchResults.value = [
      ...recent.map((session) => ({ ...session, archived: false })),
      ...archived.map((session) => ({ ...session, archived: true }))
    ]
    sessionSearchStatus.value = 'ready'
  } catch {
    if (generation === sessionSearchGeneration) {
      sessionSearchStatus.value = 'error'
    }
  }
}

function retrySessionSearch() {
  sessionSearchInput.value?.focus()
  void loadSessionSearch()
}

async function selectSearchedSession(session) {
  if (showArchivedSessions.value !== session.archived) {
    showArchivedSessions.value = session.archived
    sessions.value = sessionSearchResults.value.filter(
      (item) => item.archived === session.archived
    )
  }
  sessionSearchQuery.value = ''
  await selectSidebarSession(session)
}

function sessionCreateErrorMessage(error) {
  const message = readApiErrorDetail(error)
  const modelKey = modelSetupErrorKey(
    message,
    userStore.userInfo,
    userStore.delegation
  )
  if (modelKey) return t(modelKey)
  return t('lens.chat.sessionCreateFailed')
}

async function createNewSession(
  notify = true,
  allowedAssistantUuids = [],
  { preserveDraft = false } = {}
) {
  if (noAvailableAssistant.value) return null
  if (historyOpen.value) {
    router.push({
      name: 'LensAssistantChat',
      params: { slug: assistantSlug.value },
      query: { new: '1' }
    })
    return null
  }
  if (selectedAssistant.value?.is_enabled === false) return null
  if (!selectedAssistant.value && !isSmartCollaborationConversation.value) {
    return null
  }
  mySharesOpen.value = false
  const leavingArchivedView = showArchivedSessions.value
  showArchivedSessions.value = false
  if (leavingArchivedView) {
    sessions.value = []
  }

  const loadGeneration = sessionLoadGeneration
  const path = route.path
  let session
  try {
    session = await createSession(
      isSmartCollaborationRoute.value
        ? {
            routing_mode: 'smart',
            title: '',
            allowed_assistant_uuids: allowedAssistantUuids
          }
        : { assistant_uuid: selectedAssistant.value.uuid, title: '' }
    )
  } catch (error) {
    showError(() => sessionCreateErrorMessage(error))
    return null
  }

  if (loadGeneration !== sessionLoadGeneration || path !== route.path) {
    return null
  }

  const existingIndex = sessions.value.findIndex(
    (item) => item.uuid === session.uuid
  )
  if (existingIndex >= 0) {
    sessions.value = sessions.value.map((item) =>
      item.uuid === session.uuid ? session : item
    )
  } else {
    sessions.value = [session, ...sessions.value]
  }
  sortManagedSessions()
  const previousDraftKey = activeDraftKey
  const previousText = question.value
  selectedSessionUuid.value = session.uuid
  conversationModelRef.value = session.model_ref || ''
  void loadConversationModelOptions(session.uuid)
  activateDraft(draftKeyForSession(session.uuid))
  if (preserveDraft) {
    question.value = previousText
    writeChatDraft(previousDraftKey, '')
  }
  rememberChat(session.uuid)
  if (isSmartCollaborationConversation.value) {
    routingScopeDraft.value = [...(session.allowed_assistant_uuids || [])]
  }
  if (!preserveDraft) {
    mentionedAssistantUuids.value = []
    clearAttachments()
  }
  retryDraft.value = null
  clarificationAnswers.value = {}
  clarificationErrors.value = {}
  messages.value = []
  currentRun.value = null
  resetStreamState()
  replaceChatLocation({
    path: route.path,
    query: { session: session.uuid }
  })

  if (notify && existingIndex < 0) {
    showSuccess(t('lens.chat.sessionCreated'))
  }

  return session
}

function setSessionTitle(uuid, title) {
  const session = sessions.value.find((item) => item.uuid === uuid)
  if (session) {
    session.title = title
  }
}

function clearSessionSelection(updateRoute = true) {
  sessionLoadGeneration += 1
  clearAttachments()
  selectedSessionUuid.value = ''
  rememberChat()
  messages.value = []
  currentRun.value = null
  activateDraft(draftKeyForSession(''))
  mentionedAssistantUuids.value = []
  retryDraft.value = null
  clarificationAnswers.value = {}
  clarificationErrors.value = {}
  resetStreamState()
  if (updateRoute) replaceChatLocation({ path: route.path })
}

async function switchSessionView(archived) {
  if (showArchivedSessions.value === archived) return
  sessionLoadGeneration += 1
  showArchivedSessions.value = archived
  cancelRename()
  closeDeleteSession()
  await loadSessions('', {
    useRouteSession: false
  })
}

function sortManagedSessions() {
  sessions.value = [...sessions.value].sort((left, right) => {
    const leftPinned = left.pinned_at ? Date.parse(left.pinned_at) : 0
    const rightPinned = right.pinned_at ? Date.parse(right.pinned_at) : 0
    if (leftPinned !== rightPinned) return rightPinned - leftPinned
    return Date.parse(right.created_at || 0) - Date.parse(left.created_at || 0)
  })
}

function hasShareableSessionAnswer(session) {
  if (session.has_shareable_answer) return true
  if (session.uuid !== selectedSessionUuid.value) return false
  return messages.value.some(
    (message) =>
      message.role === 'assistant' &&
      message.run &&
      Boolean((message.content || '').trim())
  )
}

function isSessionShareDisabled(session) {
  return (
    (session.uuid === selectedSessionUuid.value &&
      (messageLoading.value || messageError.value)) ||
    !hasShareableSessionAnswer(session)
  )
}

function sessionActions(session) {
  const archived = session.status === 'archived'
  const shareDisabled = isSessionShareDisabled(session)
  const actions = [
    {
      key: 'share',
      label: t('common.share'),
      icon: Share2,
      disabled: shareDisabled,
      disabledReason: shareDisabled ? t('lens.chat.shareUnavailable') : ''
    },
    {
      key: 'rename',
      label: t('lens.chat.renameSession'),
      icon: Pencil
    }
  ]
  if (archived) {
    actions.push({
      key: 'restore',
      label: t('lens.chat.restoreSession'),
      icon: ArchiveRestore
    })
  } else {
    actions.push({
      key: session.pinned_at ? 'unpin' : 'pin',
      label: session.pinned_at
        ? t('lens.chat.unpinSession')
        : t('lens.chat.pinSession'),
      icon: session.pinned_at ? PinOff : Pin
    })
    actions.push({
      key: 'archive',
      label: t('lens.chat.archiveSession'),
      icon: Archive
    })
  }
  actions.push({
    key: 'delete',
    label: t('lens.chat.deleteSession'),
    icon: Trash2,
    divider: true,
    variant: 'danger'
  })
  return actions
}

async function handleSessionAction(session, action) {
  if (action === 'share') await openSessionShare(session)
  else if (action === 'rename') startRename(session)
  else if (action === 'pin') await setSessionPinned(session, true)
  else if (action === 'unpin') await setSessionPinned(session, false)
  else if (action === 'archive') await archiveManagedSession(session)
  else if (action === 'restore') await restoreManagedSession(session)
  else if (action === 'delete' && !deletingSession.value) {
    deleteSessionTarget.value = session
  }
}

async function setSessionPinned(session, pinned) {
  try {
    const updated = pinned
      ? await pinSession(session.uuid)
      : await unpinSession(session.uuid)
    Object.assign(session, updated)
    sortManagedSessions()
    showSuccess(
      pinned ? t('lens.chat.sessionPinned') : t('lens.chat.sessionUnpinned')
    )
  } catch {
    showError(t('lens.chat.sessionActionFailed'))
  }
}

async function archiveManagedSession(session) {
  const assistant = selectedAssistant.value
  const archived = showArchivedSessions.value
  try {
    await archiveSession(session.uuid)
    if (
      selectedAssistant.value !== assistant ||
      showArchivedSessions.value !== archived
    )
      return
    sessions.value = sessions.value.filter((item) => item.uuid !== session.uuid)
    if (selectedSessionUuid.value === session.uuid) {
      const next = sessions.value[0]
      if (next) await selectSession(next)
      else clearSessionSelection()
    }
    showSuccess(t('lens.chat.sessionArchived'))
  } catch {
    showError(t('lens.chat.sessionActionFailed'))
  }
}

async function restoreManagedSession(session) {
  if (!session) return
  const assistant = selectedAssistant.value
  const archived = showArchivedSessions.value
  try {
    await restoreSession(session.uuid)
    if (
      selectedAssistant.value !== assistant ||
      showArchivedSessions.value !== archived
    )
      return
    sessions.value = sessions.value.filter((item) => item.uuid !== session.uuid)
    if (selectedSessionUuid.value === session.uuid) {
      const next = sessions.value[0]
      if (next) await selectSession(next)
      else clearSessionSelection()
    }
    showSuccess(t('lens.chat.sessionRestored'))
  } catch {
    showError(t('lens.chat.sessionActionFailed'))
  }
}

async function refreshSessionTitleUntilSettled(sessionUuid) {
  const localSession = sessions.value.find((item) => item.uuid === sessionUuid)
  const assistantSlug = localSession?.assistant_slug
  if (
    !assistantSlug ||
    !['pending', 'generating'].includes(localSession?.title_generation_status)
  ) {
    return
  }

  for (let attempt = 0; attempt < TITLE_POLL_MAX_ATTEMPTS; attempt += 1) {
    try {
      const latestSessions = await listSessions(assistantSlug)
      const latest = latestSessions.find((item) => item.uuid === sessionUuid)
      const current = sessions.value.find((item) => item.uuid === sessionUuid)
      if (!latest || !current) return
      Object.assign(current, latest)
      if (!['pending', 'generating'].includes(latest.title_generation_status)) {
        return
      }
    } catch {
      // Keep the completed answer visible while title refresh retries.
    }
    await sleep(TITLE_POLL_INTERVAL_MS)
  }
}

function deriveSessionTitle(text) {
  const clean = (text || '').replace(/\s+/g, ' ').trim()
  return clean.length > 24 ? `${clean.slice(0, 24)}…` : clean
}

function startRename(session) {
  renamingSessionUuid.value = session.uuid
  renameDraft.value = session.title || ''
  nextTick(() => {
    const el = document.querySelector('.session-rename-input')
    if (el) {
      el.focus()
      el.select()
    }
  })
}

function cancelRename() {
  renamingSessionUuid.value = ''
  renameDraft.value = ''
}

async function saveRename(session) {
  // Enter and blur can both fire; the guard makes the save idempotent.
  if (renamingSessionUuid.value !== session.uuid) {
    return
  }
  const title = renameDraft.value.trim()
  if (!title) {
    showError(t('lens.chat.titleRequired'))
    nextTick(() => document.querySelector('.session-rename-input')?.focus())
    return
  }
  renamingSessionUuid.value = ''
  renameDraft.value = ''
  if (title === (session.title || '')) {
    return
  }
  const previous = session.title || ''
  setSessionTitle(session.uuid, title)
  try {
    const updated = await updateSession(session.uuid, { title })
    Object.assign(session, updated)
  } catch {
    setSessionTitle(session.uuid, previous)
    showError(t('lens.chat.renameFailed'))
  }
}

function triggerFilePick() {
  fileInput.value?.click()
}

async function onFileInputChange(event) {
  const files = Array.from(event.target.files || [])
  event.target.value = ''
  const loadGeneration = sessionLoadGeneration
  for (const file of files) {
    if (loadGeneration !== sessionLoadGeneration) return
    await addAttachment(file)
  }
}

async function onComposerPaste(event) {
  if (!acceptsImages.value) return
  const items = Array.from(event.clipboardData?.items || [])
  const images = items.filter(
    (item) => item.kind === 'file' && item.type.startsWith('image/')
  )
  if (!images.length) return
  // Only swallow the paste when it actually carries an image, so pasting
  // text into the composer keeps working normally.
  event.preventDefault()
  const loadGeneration = sessionLoadGeneration
  for (const item of images) {
    if (loadGeneration !== sessionLoadGeneration) return
    const file = item.getAsFile()
    if (file) await addAttachment(file)
  }
}

async function addAttachment(file) {
  if (isOffline.value || sessionCreationInProgress.value) return null
  const validation = validateAttachment(file, {
    acceptsImages: acceptsImages.value,
    acceptsDocuments: acceptsDocuments.value,
    currentCount: attachmentCount.value
  })
  const item = {
    key: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
    uuid: '',
    kind: validation.kind,
    name: file.name || validation.kind,
    byte_size: file.size,
    localUrl: '',
    status: 'uploading'
  }
  if (validation.error) {
    showAttachmentError(item, validation.error)
    return null
  }

  let sessionUuid = selectedSessionUuid.value
  if (!sessionUuid) {
    sessionCreationInProgress.value = true
    try {
      const session = await createNewSession(
        false,
        routingScopeAssistantUuids.value,
        {
          preserveDraft: true
        }
      )
      if (!session) return null
      sessionUuid = session.uuid
    } finally {
      sessionCreationInProgress.value = false
    }
  }

  attachments.value = [...attachments.value, item]
  try {
    if (item.kind === 'image') {
      const { width, height } = await readImageDimensions(file)
      if (!attachments.value.includes(item)) return null
      const dimensionError = validateImageDimensions(width, height)
      if (dimensionError) {
        showAttachmentError(item, dimensionError)
        return null
      }
      item.localUrl = URL.createObjectURL(file)
    }
    const result = await uploadAttachment(sessionUuid, file)
    item.uuid = result.uuid
    item.kind = result.kind || validation.kind
    item.name = result.original_name || item.name
    item.url = result.url || ''
    item.byte_size = result.byte_size ?? file.size
    item.mime_type = result.mime_type || ''
    if (
      selectedSessionUuid.value !== sessionUuid ||
      !attachments.value.includes(item)
    ) {
      removeAttachment(item)
      return null
    }
    item.status = 'done'
    attachments.value = [...attachments.value]
    return item
  } catch (error) {
    if (
      selectedSessionUuid.value === sessionUuid &&
      attachments.value.includes(item)
    ) {
      showAttachmentError(item, attachmentUploadError(error))
    }
    return null
  }
}

function showAttachmentError(item, error) {
  if (item.localUrl) URL.revokeObjectURL(item.localUrl)
  const entries = attachments.value.filter((entry) => entry.key !== item.key)
  const failed = entries.filter((entry) => entry.status === 'error')
  const oldestError = failed.length >= MAX_ATTACHMENTS ? failed[0] : null
  attachments.value = [
    ...entries.filter((entry) => entry !== oldestError),
    { ...item, localUrl: '', status: 'error', error }
  ]
}

function removeAttachment(item) {
  if (item.localUrl) URL.revokeObjectURL(item.localUrl)
  attachments.value = attachments.value.filter(
    (entry) => entry.key !== item.key
  )
  if (item.kind === 'document' && item.uuid) {
    deleteAttachment(item.uuid).catch(() => {
      showWarning(t('lens.chat.attachmentDeleteFailed'))
    })
  }
}

function clearAttachments() {
  attachments.value.forEach((item) => {
    if (item.kind === 'document' && item.uuid) {
      deleteAttachment(item.uuid).catch(() => {})
    }
  })
  attachments.value.forEach(
    (item) => item.localUrl && URL.revokeObjectURL(item.localUrl)
  )
  attachments.value = []
}

function insertNewline() {
  const el = composerRef.value
  if (!el) return
  const start = el.selectionStart
  const end = el.selectionEnd
  question.value =
    question.value.slice(0, start) + '\n' + question.value.slice(end)
  nextTick(() => {
    el.selectionStart = el.selectionEnd = start + 1
    autoResizeTextarea(el)
  })
}

function autoResizeTextarea(el) {
  const target = el?.target ?? el
  if (!target) return
  target.style.height = 'auto'
  target.style.height =
    Math.min(target.scrollHeight, COMPOSER_MAX_HEIGHT) + 'px'
}

async function handlePrimaryAction() {
  if (showMentionPicker.value && mentionCandidates.value.length) {
    selectAssistantMention(mentionCandidates.value[mentionActiveIndex.value])
    return
  }
  if (isOffline.value || isRunQueued.value) return
  if (canStopFromComposer.value) {
    await cancel()
    return
  }
  await submit()
}

async function selectSession(session, updateRoute = true) {
  if (historyOpen.value) {
    openHistorySession(session)
    return
  }
  const loadGeneration = ++sessionLoadGeneration
  const isCurrentLoad = () =>
    loadGeneration === sessionLoadGeneration &&
    selectedSessionUuid.value === session.uuid
  const finishRunStatusResolution = () => {
    if (isCurrentLoad()) {
      runStatusResolvingSessionUuid.value = ''
    }
  }
  const sessionChanged = selectedSessionUuid.value !== session.uuid
  mySharesOpen.value = false
  clearAttachments()
  selectedSessionUuid.value = session.uuid
  conversationModelRef.value = session.model_ref || ''
  void loadConversationModelOptions(session.uuid)
  currentRun.value = null
  resetStreamState()
  runStatusResolvingSessionUuid.value = session.uuid
  messageLoading.value = true
  messageError.value = false
  if (sessionChanged) {
    messages.value = []
    activateDraft(null)
    mentionedAssistantUuids.value = []
    retryDraft.value = null
  }
  let loadedMessages
  try {
    loadedMessages = await listMessages(session.uuid)
  } catch (error) {
    if (!isCurrentLoad()) return
    finishRunStatusResolution()
    if ([403, 404].includes(error?.response?.status)) {
      rememberChat()
      showError(t('lens.chat.sessionAccessDenied'))
      messageError.value = true
      messageLoading.value = false
      return
    }
    messageError.value = true
    messageLoading.value = false
    booted.value = true
    return
  }
  if (!isCurrentLoad()) return
  rememberChat(session.uuid)
  messages.value = loadedMessages
  messageLoading.value = false
  // Session history is ready for display. An active run's SSE can stay open
  // for minutes, so it must not keep the whole chat behind the page loader.
  booted.value = true
  activateDraft(draftKeyForSession(session.uuid))
  if (updateRoute) {
    replaceChatLocation({
      path: route.path,
      query: {
        session: session.uuid,
        ...(showArchivedSessions.value ? { archived: 'true' } : {})
      }
    })
  }
  await nextTick(scrollToBottom)
  if (!isCurrentLoad()) return
  clearUnreadSession(window.localStorage, session.uuid)
  refreshUnreadSessions()
  await maybeResumeActiveRun(session.uuid, isCurrentLoad)
}

async function retrySessions(event) {
  const restoreFocus = document.activeElement === event?.currentTarget
  const archived = showArchivedSessions.value
  const generation = sessionListGeneration + 1
  await loadSessions('', { useRouteSession: true, focusComposer: false })
  await nextTick()
  if (
    !restoreFocus ||
    generation !== sessionListGeneration ||
    archived !== showArchivedSessions.value ||
    (isMobile.value && !sidebarOpen.value) ||
    ![document.body, document.documentElement].includes(document.activeElement)
  )
    return
  const target = sessionsError.value
    ? sessionRetryButton.value
    : sessionListRef.value?.querySelector('.session-item-active > button') ||
      sessionListRef.value?.querySelector('.session-item > button') ||
      newChatButton.value
  target?.focus()
}

function retrySelectedSession() {
  if (!selectedSessionUuid.value) return Promise.resolve()
  return selectSession({ uuid: selectedSessionUuid.value }, false)
}

// If the session has a run still in progress (e.g. the user navigated away
// mid-answer), re-attach the SSE stream so the live thinking panel and
// streamed answer resume, then finalize like a normal run.
async function maybeResumeActiveRun(sessionUuid, isCurrentLoad) {
  const withRun = [...messages.value].reverse().find((message) => message.run)
  // Only a successful answer in this exact history snapshot can skip
  // reconciliation. A newer turn or an older server must still resolve its run.
  if (
    !withRun ||
    (withRun.role === 'assistant' && withRun.run_status === 'done')
  ) {
    runStatusResolvingSessionUuid.value = ''
    return
  }
  let resolution = await resolveRunStatus(getRun, withRun.run)
  while (!resolution.resolved && isCurrentLoad()) {
    if (resolution.accessDenied) {
      markRunUnavailable()
      return
    }
    await sleep(RUN_POLL_INTERVAL_MS)
    if (!isCurrentLoad()) return
    resolution = await resolveRunStatus(getRun, withRun.run)
  }
  if (!isCurrentLoad()) return
  const run = resolution.run
  runStatusResolvingSessionUuid.value = ''
  if (!['queued', 'running', 'streaming'].includes(run?.status)) {
    await finishSubmittedRun(run.uuid, sessionUuid, isCurrentLoad)
    return
  }
  startCompletionTracking(run, sessionUuid)
  // hand the trailing in-progress assistant placeholder to the live row to
  // avoid showing it twice. Preserve the snapshot until SSE sync arrives.
  const last = messages.value[messages.value.length - 1]
  if (last?.role === 'assistant' && (!last.run || last.run === run.uuid)) {
    partialAnswer.value = last.content || ''
    runtimeState.value = runtimeStateFor({
      ...last.thinking,
      status: run.status
    })
    messages.value = messages.value.slice(0, -1)
  }
  currentRun.value = run
  try {
    await readSse(run.uuid, isCurrentLoad)
    if (!isCurrentLoad()) return
    await finishSubmittedRun(run.uuid, sessionUuid, isCurrentLoad)
  } catch (error) {
    if (isRunAccessDenied(error) && isCurrentLoad()) markRunUnavailable()
    // A superseded subscription must leave the current view untouched.
  }
}

async function readSse(runUuid, isCurrentView) {
  streamController.value?.abort()
  streamRetryAttempt.value = 0
  const controller = new AbortController()
  streamController.value = controller
  const isCurrent = () =>
    isCurrentView() && streamController.value === controller
  let run
  try {
    run = await recoverRunStream({
      runUuid,
      signal: controller.signal,
      isCurrent,
      openStream: (signal) =>
        fetch(`${apiConfig.apiBaseUrl}/lens/runs/${runUuid}/stream/`, {
          headers: runStreamHeaders(),
          credentials: 'include',
          signal
        }),
      getRun,
      onEvent: handleEvent,
      onConnectionChange: (attempt) => {
        if (isCurrent()) streamRetryAttempt.value = attempt
      },
      onRun: (restoredRun) => {
        currentRun.value = restoredRun
      }
    })
  } catch (error) {
    if (isRunAccessDenied(error) && isCurrent()) markRunUnavailable()
    throw error
  } finally {
    if (isCurrent()) streamRetryAttempt.value = 0
  }
  if (!isCurrent()) {
    throw new DOMException('Stream superseded', 'AbortError')
  }
  currentRun.value = run
  streamTextBuffer.flush()
}

function handleEvent(event) {
  if (event.type === 'sync') {
    streamTextBuffer.clear()
    partialAnswer.value = event.content || ''
    runtimeState.value = createRuntimeState()
    seenStepEventCounts.clear()
  }
  runtimeState.value = applyRuntimeEvent(runtimeState.value, event)
  if (
    event.type === 'sync' ||
    event.type === 'status' ||
    event.type === 'awaiting_user_input'
  ) {
    currentRun.value = {
      ...currentRun.value,
      status: event.status,
      resume_by: event.resume_by ?? null
    }
    if (event.status !== 'queued') queuePosition.value = null
    if (event.type === 'sync') {
      event.steps?.forEach(handleStepEvent)
    }
    const terminalEvent = terminalSyncEvent(event)
    if (terminalEvent) {
      runtimeState.value = applyRuntimeEvent(runtimeState.value, terminalEvent)
    }
  }
  if (event.type === 'queue_position') {
    queuePosition.value = event.position
    if (currentRun.value) {
      currentRun.value.datasource_waiting = !!event.datasource_waiting
      currentRun.value.node_waiting = !!event.node_waiting
    }
  }
  if (event.type === 'step') {
    handleStepEvent(event)
  }
  if (event.type === 'token_reset') {
    streamTextBuffer.clear()
    partialAnswer.value = ''
  }
  if (event.type === 'token') {
    appendAnswerDelta(event.content)
  }
  if (event.type === 'error') {
    const error = event.error
    const code = error?.code || error?.message || error
    streamFailure.value = typeof code === 'string' ? code.trim() : ''
  }

  // Runtime activity and progress cards can grow without producing answer
  // tokens. Keep the conversation viewport following those updates too.
  // The auto-scroller stops when the user intentionally scrolls upward.
  answerAutoScroller.request()
}

function handleStepEvent(event) {
  const events = event.detail?.events || []
  const stepKey = event.sequence || event.step || 'step'
  const seenCount = seenStepEventCounts.get(stepKey) || 0
  const newEvents = events.slice(seenCount)
  seenStepEventCounts.set(stepKey, events.length)
  // For older servers, use arrival time only for a single live event.
  const observedAt =
    event.type === 'step' && newEvents.length === 1 ? event.ts : null

  newEvents.forEach((item) => {
    if (!event.assistant_name && !event.delegated_task) {
      pushAgentActivity(item, observedAt)
      return
    }
    pushAgentActivity(
      {
        ...item,
        assistant_name: item.assistant_name || event.assistant_name,
        delegated_task: item.delegated_task || event.delegated_task,
        payload: item.payload
          ? {
              ...item.payload,
              assistant_name:
                item.payload.assistant_name || event.assistant_name,
              delegated_task:
                item.payload.delegated_task || event.delegated_task
            }
          : item.payload
      },
      observedAt
    )
  })
}

async function submitClarification(message) {
  const request = clarificationRequestFor(message)
  const runUuid = message?.run
  if (
    !request ||
    !runUuid ||
    isClarificationAnswered(message) ||
    isClarificationSubmitting(message)
  ) {
    return
  }
  const answer = clarificationAnswerFor(message).trim()
  if (!answer) {
    clarificationErrors.value = {
      ...clarificationErrors.value,
      [runUuid]: t('lens.chat.runtime.clarificationRequired')
    }
    return
  }

  clarificationSubmitting.value = new Set([
    ...clarificationSubmitting.value,
    runUuid
  ])
  const sessionAtSubmit = selectedSessionUuid.value
  const viewGeneration = ++sessionLoadGeneration
  const isCurrentView = () =>
    viewGeneration === sessionLoadGeneration &&
    selectedSessionUuid.value === sessionAtSubmit
  setSessionSubmitting(sessionAtSubmit, true)
  try {
    const continuation = await answerRunClarification(
      runUuid,
      request.request_id,
      answer
    )
    if (!isCurrentView()) return
    clarificationAnswers.value = {
      ...clarificationAnswers.value,
      [runUuid]: answer
    }
    const errors = { ...clarificationErrors.value }
    delete errors[runUuid]
    clarificationErrors.value = errors
    resetStreamState()
    currentRun.value = continuation
    startCompletionTracking(continuation, sessionAtSubmit)
    const loadedMessages = await listMessages(sessionAtSubmit)
    if (!isCurrentView()) return
    messages.value = loadedMessages
    await nextTick(scrollToBottom)
    if (!isCurrentView()) return
    await readSse(continuation.uuid, isCurrentView)
    if (!isCurrentView()) return
    await finishSubmittedRun(continuation.uuid, sessionAtSubmit, isCurrentView)
  } catch (error) {
    if (error?.name !== 'AbortError' && isCurrentView()) {
      clarificationErrors.value = {
        ...clarificationErrors.value,
        [runUuid]: t('lens.chat.runtime.clarificationFailed')
      }
    }
  } finally {
    const submitting = new Set(clarificationSubmitting.value)
    submitting.delete(runUuid)
    clarificationSubmitting.value = submitting
    setSessionSubmitting(sessionAtSubmit, false)
  }
}

async function submit() {
  // Unauthenticated visitors must log in before sending a message.
  if (isAnonymous.value) {
    requireLogin()
    return
  }
  if (
    sessionCreationInProgress.value ||
    submittingSessionUuids.value.has(selectedSessionUuid.value)
  ) {
    return
  }
  if (!canSubmit.value) {
    return
  }
  if (
    isSmartCollaborationConversation.value &&
    !routingScopeAssistantUuids.value.length
  ) {
    showWarning(t('lens.chat.participatingAssistantsRequired'))
    return
  }
  const deepThinkingAtSubmit = supportsDeepThinking.value
    ? effectiveDeepThinking.value
    : null
  const draftTextAtSubmit = question.value
  const mentionUuidsAtSubmit = [...mentionedAssistantUuids.value]
  const mentionAssistantsAtSubmit = [...mentionedAssistants.value]
  const trimmedDraft = draftTextAtSubmit.replace(/^\s*\n+|\n+\s*$/g, '')
  const oversizedFile = createOversizedTextFile(trimmedDraft)
  if (oversizedFile && !acceptsDocuments.value) {
    showError(
      t('lens.chat.oversizedTextUnavailable', {
        max: MAX_DIRECT_MESSAGE_CHARS
      })
    )
    return
  }
  if (oversizedFile && attachmentCount.value >= MAX_ATTACHMENTS) {
    showError(t('lens.chat.attachmentTooMany', { max: MAX_ATTACHMENTS }))
    return
  }
  if (!selectedSessionUuid.value) {
    sessionCreationInProgress.value = true
    try {
      const session = await createNewSession(
        false,
        routingScopeAssistantUuids.value,
        { preserveDraft: true }
      )
      if (!session) return
    } finally {
      sessionCreationInProgress.value = false
    }
  }
  // Bind this submit to the session it started in. If the user switches
  // assistant/session mid-flight, the stream is aborted on purpose — that is
  // not a failure, so we must not restore the draft, alarm the user, or write
  // into the now-current assistant's state.
  const sessionAtSubmit = selectedSessionUuid.value
  const draftKeyAtSubmit = activeDraftKey
  const viewGeneration = ++sessionLoadGeneration
  const isCurrentView = () =>
    viewGeneration === sessionLoadGeneration &&
    selectedSessionUuid.value === sessionAtSubmit
  setSessionSubmitting(sessionAtSubmit, true)
  if (isSmartCollaborationConversation.value && mentionToken.value) {
    showWarning(t('lens.chat.mentionAssistantRequired'))
    setSessionSubmitting(sessionAtSubmit, false)
    return
  }
  let submissionText = trimmedDraft
  let oversizedAttachment = null
  if (oversizedFile) {
    const uploaded = await addAttachment(oversizedFile)
    if (!uploaded || !isCurrentView()) {
      setSessionSubmitting(sessionAtSubmit, false)
      return
    }
    oversizedAttachment = uploaded
    submissionText = t('lens.chat.oversizedTextAttached', {
      name: uploaded.name
    })
  }
  const isFirstMessage = messages.value.length === 0
  resetStreamState()
  const optimisticText = prependAssistantMentions(
    submissionText,
    mentionAssistantsAtSubmit
  )
  if (question.value === draftTextAtSubmit) composerText.value = ''
  mentionedAssistantUuids.value = []
  // Snapshot ready attachments, clear the composer strip, and keep the object
  // URLs alive for the optimistic bubble until the server reload replaces it.
  const pendingAttachments = attachments.value.filter(
    (item) => item.status === 'done'
  )
  const attachmentUuids = pendingAttachments.map((item) => item.uuid)
  const retryDraftAtSubmit = retryDraft.value
  const preparedSubmission = prepareRunSubmission({
    sessionUuid: sessionAtSubmit,
    question: optimisticText,
    attachmentUuids,
    routingAssistantUuids: mentionUuidsAtSubmit,
    deepThinking: deepThinkingAtSubmit,
    retryDraft: retryDraftAtSubmit,
    pendingSubmission: pendingRunSubmission.value
  })
  pendingRunSubmission.value = preparedSubmission.submission
  attachments.value = []
  // Revoke the optimistic object URLs on every exit path, unless they are
  // restored to the composer for a retry (set below on real failures).
  let keepAttachments = false
  let submittedRunUuid = ''
  if (composerRef.value) composerRef.value.style.height = 'auto'
  messages.value = [
    ...messages.value,
    {
      role: 'user',
      content: optimisticText,
      uuid: '__optimistic__',
      created_at: new Date().toISOString(),
      attachments: pendingAttachments.map((item) => ({
        uuid: item.uuid,
        kind: item.kind,
        localUrl: item.localUrl,
        url: item.url,
        original_name: item.name,
        byte_size: item.byte_size,
        mime_type: item.mime_type
      }))
    }
  ]
  await nextTick(scrollToBottom)
  if (!isCurrentView()) {
    setSessionSubmitting(sessionAtSubmit, false)
    pendingAttachments.forEach(
      (item) => item.localUrl && URL.revokeObjectURL(item.localUrl)
    )
    return
  }

  // Show the backend's first-question fallback immediately. The run creation
  // request persists the same value without treating it as a manual rename.
  const sessionAtSubmitObj = sessions.value.find(
    (item) => item.uuid === sessionAtSubmit
  )
  if (
    isFirstMessage &&
    trimmedDraft &&
    !(sessionAtSubmitObj?.title || '').trim()
  ) {
    const autoTitle = deriveSessionTitle(trimmedDraft)
    if (autoTitle) {
      setSessionTitle(sessionAtSubmit, autoTitle)
    }
  }
  currentRun.value = null
  try {
    const run = await createRun(sessionAtSubmit, preparedSubmission.payload)
    submittedRunUuid = run.uuid
    if (
      clearSentChatDraft(draftKeyAtSubmit, draftTextAtSubmit) &&
      activeDraftKey === draftKeyAtSubmit &&
      question.value === draftTextAtSubmit
    ) {
      composerText.value = ''
      nextTick(() => autoResizeTextarea(composerRef.value))
    }
    if (
      pendingRunSubmission.value?.idempotencyKey ===
      preparedSubmission.submission.idempotencyKey
    ) {
      pendingRunSubmission.value = null
    }
    startCompletionTracking(run, sessionAtSubmit)
    // switched away between createRun and here — don't bind this run's live
    // state onto the now-current assistant
    if (!isCurrentView()) return
    retryDraft.value = null
    currentRun.value = run
    await readSse(run.uuid, isCurrentView)
    // switched away while streaming — leave the new assistant untouched
    if (!isCurrentView()) return
    await finishSubmittedRun(run.uuid, sessionAtSubmit, isCurrentView)
    if (!isCurrentView()) return
    if (
      pendingRunSubmission.value?.idempotencyKey ===
      preparedSubmission.submission.idempotencyKey
    ) {
      pendingRunSubmission.value = null
    }
    retryDraft.value = null
  } catch (err) {
    // a deliberate stream abort (switch/navigate) or a switch away is not a
    // submit failure — bail silently without touching the current state
    if (err?.name === 'AbortError' || !isCurrentView()) {
      return
    }
    const runUuid = submittedRunUuid
    if (runUuid && !isRunAccessDenied(err)) {
      try {
        const run = await waitForRunTerminal(runUuid)
        if (!isCurrentView()) return
        currentRun.value = run
        await finishSubmittedRun(runUuid, sessionAtSubmit, isCurrentView)
        if (!isCurrentView()) return
        if (
          pendingRunSubmission.value?.idempotencyKey ===
          preparedSubmission.submission.idempotencyKey
        ) {
          pendingRunSubmission.value = null
        }
        retryDraft.value = null
        return
      } catch {
        // Fall through to the true submit-failure recovery path.
      }
    }
    if (!isCurrentView()) return
    messages.value = messages.value.filter((m) => m.uuid !== '__optimistic__')
    if (!question.value) {
      question.value = draftTextAtSubmit
      deepThinking.value = deepThinkingAtSubmit
      mentionedAssistantUuids.value = mentionUuidsAtSubmit
      retryDraft.value = retryDraftAtSubmit
      nextTick(() => autoResizeTextarea(composerRef.value))
    }
    // Only a 4xx response proves that the Run transaction rejected the
    // request. Network and server failures are ambiguous: the attachments may
    // already be bound to a committed Run and cannot be reused by a retry.
    const requestRejected =
      !runUuid && err?.response?.status >= 400 && err.response.status < 500
    const attachmentMissing = hasAttachmentErrorCode(
      err,
      'ATTACHMENT_NOT_FOUND'
    )
    const retryableAttachments = pendingAttachments.filter(
      (item) => item !== oversizedAttachment
    )
    if (retryableAttachments.length && requestRejected && !attachmentMissing) {
      attachments.value = [...attachments.value, ...retryableAttachments]
      keepAttachments = true
    }
    if (oversizedAttachment && requestRejected && !attachmentMissing) {
      deleteAttachment(oversizedAttachment.uuid).catch(() => {})
    }
    const modelKey = modelSetupErrorKey(
      readApiErrorDetail(err),
      userStore.userInfo,
      userStore.delegation
    )
    if (modelKey) showError(() => t(modelKey))
    else showError(() => chatSubmitFailureMessage(err, t))
  } finally {
    if (!keepAttachments) {
      pendingAttachments.forEach(
        (item) => item.localUrl && URL.revokeObjectURL(item.localUrl)
      )
    }
    setSessionSubmitting(sessionAtSubmit, false)
  }
}

async function cancel() {
  if (!currentRun.value) {
    return
  }
  const runUuid = currentRun.value.uuid
  const sessionUuid = selectedSessionUuid.value
  const viewGeneration = sessionLoadGeneration
  const isCurrentView = () =>
    viewGeneration === sessionLoadGeneration &&
    selectedSessionUuid.value === sessionUuid &&
    currentRun.value?.uuid === runUuid
  const run = await cancelRun(runUuid)
  if (!isCurrentView()) return
  streamController.value?.abort()
  currentRun.value = run
  await finishSubmittedRun(runUuid, sessionUuid, isCurrentView)
  if (!isCurrentView()) return
  showWarning(t('lens.chat.runStopped'))
}

async function copyMessage(message) {
  const copied = await copyToClipboard(
    stripSourceMarkers(message.content || '')
  )
  if (copied) {
    showSuccess(t('lens.chat.messageCopied'))
  } else {
    showWarning(t('lens.chat.copyFailed'))
  }
}

function isFeedbackUpdating(runUuid) {
  return feedbackUpdatingRuns.value.has(runUuid)
}

async function setFeedback(message, feedback) {
  const runUuid = message?.run
  if (!runUuid || isFeedbackUpdating(runUuid)) return
  const nextFeedback = message.feedback === feedback ? '' : feedback
  feedbackUpdatingRuns.value = new Set([...feedbackUpdatingRuns.value, runUuid])
  try {
    const result = await updateRunFeedback(runUuid, nextFeedback)
    messages.value = messages.value.map((item) =>
      item.uuid === message.uuid
        ? {
            ...item,
            feedback: result.feedback,
            feedback_updated_at: result.feedback_updated_at
          }
        : item
    )
  } catch {
    showError(t('lens.chat.feedbackFailed'))
  } finally {
    const updating = new Set(feedbackUpdatingRuns.value)
    updating.delete(runUuid)
    feedbackUpdatingRuns.value = updating
  }
}

const previewFile = ref(null)

function openPreview(file) {
  previewFile.value = file
}

function messageContentForDisplay(message) {
  const content = message?.content || ''
  if (!hasHtmlDeliverable(message)) {
    return content
  }
  return content.replace(/```(?:html?|HTML?)\s*[\s\S]*?```/g, '').trim()
}

function hasHtmlDeliverable(message) {
  return (message?.output_files || []).some((file) => {
    const extension = extensionOf(file.filename)
    const contentType = (file.content_type || '').toLowerCase()
    return (
      extension === 'html' || extension === 'htm' || contentType === 'text/html'
    )
  })
}

function closePreview() {
  previewFile.value = null
}

function messageReferences(message) {
  if (
    isAnonymous.value ||
    !citationsEnabled.value ||
    !message?.citations?.length
  ) {
    return NO_MESSAGE_REFERENCES
  }
  const cached = messageReferenceCache.get(message)
  if (cached) return cached
  const references = message.citations
    .filter((citation) => citation?.id && citation?.path)
    .map((citation) => ({
      id: citation.id,
      path: citation.path,
      startLine: citation.start_line,
      endLine: citation.end_line
    }))
  messageReferenceCache.set(message, references)
  return references
}

function openInlineCitation(message, citationId) {
  if (isAnonymous.value || !citationsEnabled.value) return
  const citation = (message?.citations || []).find(
    (item) => item.id === citationId
  )
  if (citation) openCodeCitation(message, citation)
}

function openCodeCitation(message, citation) {
  if (!message?.run || !citation?.id) return
  activeCitation.value = { runUuid: message.run, citation }
  citationDrawerOpen.value = true
  loadCodeCitation()
}

async function loadCodeCitation() {
  const active = activeCitation.value
  if (!active) return
  const requestId = ++citationRequestId
  citationSourceLoading.value = true
  citationSourceError.value = ''
  citationSource.value = null
  try {
    const source = await getRunCitationSource(
      active.runUuid,
      active.citation.id
    )
    if (requestId === citationRequestId) citationSource.value = source
  } catch {
    if (requestId === citationRequestId) {
      citationSourceError.value = t('lens.chat.citations.unavailable')
    }
  } finally {
    if (requestId === citationRequestId) citationSourceLoading.value = false
  }
}

function closeCodeCitation() {
  citationRequestId += 1
  citationDrawerOpen.value = false
  activeCitation.value = null
  citationSource.value = null
  citationSourceLoading.value = false
  citationSourceError.value = ''
}

function answerMoreActions(message) {
  const actions = [
    { key: 'pdf', label: t('lens.qa.exportPdf'), icon: Download }
  ]
  if (!isAnonymous.value && message.run) {
    for (const [key, label, icon] of [
      ['positive', 'feedbackHelpful', ThumbsUp],
      ['negative', 'feedbackUnhelpful', ThumbsDown]
    ]) {
      actions.push({
        key,
        label: t(`lens.chat.${label}`),
        icon: message.feedback === key ? Check : icon,
        disabled: isFeedbackUpdating(message.run)
      })
    }
  }
  return actions
}

function handleAnswerMoreAction(message, action) {
  if (action === 'pdf') void exportQa(message)
  if (action === 'positive' || action === 'negative') {
    void setFeedback(message, action)
  }
}

async function downloadOutputFile(file) {
  if (!file?.url) {
    return
  }
  try {
    const blob = await fetchDeliverableBlob(file)
    const objectUrl = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = objectUrl
    link.download = file.filename || 'download'
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(objectUrl)
  } catch {
    showWarning(t('lens.chat.downloadFailed'))
  }
}

function downloadAttachmentFile(file) {
  return downloadOutputFile({
    ...file,
    filename: file.original_name || 'document'
  })
}

function formatBytes(size) {
  if (!size) {
    return ''
  }
  if (size < 1024) {
    return `${size} B`
  }
  if (size < 1024 * 1024) {
    return `${(size / 1024).toFixed(1)} KB`
  }
  return `${(size / (1024 * 1024)).toFixed(1)} MB`
}

function fileTypeLabel(file) {
  const ext = extensionOf(file.filename).toUpperCase()
  const size = formatBytes(file.byte_size)
  return [ext, size].filter(Boolean).join(' · ')
}

function nativeSharePayload(share) {
  const title = share.title || shareQuestion.value
  return {
    title,
    text: t('lens.qa.nativeShareText', {
      name: assistantName.value || t('lens.qa.genericAgent'),
      title
    }),
    url: qaShareUrl(share.token)
  }
}

async function openShare(message, sourceMessages = messages.value) {
  const runUuid = message.run || ''
  const knownShare = shareForMessage(message)
  shareRunUuid.value = runUuid
  shareExisting.value = knownShare
  shareAnswer.value = message.content || ''
  shareQuestion.value =
    precedingUserMessage(sourceMessages, message)?.content || ''

  // Native share requires the user activation from the original click.
  if (
    knownShare &&
    isMobile.value &&
    shareExisting.value &&
    supportsNativeShare()
  ) {
    const result = await shareWithNative(
      nativeSharePayload(shareExisting.value)
    )
    if (result.status === 'shared') return
    if (result.status === 'cancelled') return
    if (result.status === 'failed') {
      showError(t('lens.qa.nativeShareFailed'))
    }
  }
  shareOpen.value = true
}

async function openSessionShare(session) {
  if (isSessionShareDisabled(session)) return
  try {
    const sourceMessages =
      session.uuid === selectedSessionUuid.value
        ? messages.value
        : await listMessages(session.uuid)
    const answer = [...sourceMessages]
      .reverse()
      .find(
        (message) =>
          message.role === 'assistant' &&
          message.run &&
          Boolean((message.content || '').trim())
      )
    if (!answer) {
      session.has_shareable_answer = false
      showWarning(t('lens.chat.shareUnavailable'))
      return
    }
    session.has_shareable_answer = true
    openShare(answer, sourceMessages)
  } catch {
    showError(t('lens.qa.shareFailed'))
  }
}

async function exportQa(message) {
  const sourceQuestion = userMessageForMessage(message)
  const questionText = sourceQuestion?.content || ''
  const session = sessions.value.find(
    (session) => session.uuid === selectedSessionUuid.value
  )
  const sessionSummary =
    session?.title?.trim() || t('lens.chat.untitledSession')
  const sessionUuid = selectedSessionUuid.value
  const activityId = sessionActivity.createActivityId('pdf')
  const sourceRoute = {
    name: 'LensAssistantChat',
    params: { slug: session?.assistant_slug || selectedAssistant.value?.slug },
    query: { session: sessionUuid }
  }
  sessionActivity.beginActivity(sessionUuid, activityId)
  try {
    const response = await getRunPdf(message.run)
    downloadQaPdf(response, {
      summary: sessionSummary,
      question: questionText
    })
    sessionActivity.notify({
      duration: 5000,
      message: t('lens.chat.pdfGenerated', { title: sessionSummary }),
      to: sourceRoute,
      type: 'success'
    })
  } catch {
    sessionActivity.notify({
      duration: 8000,
      message: t('lens.chat.pdfGenerationFailed'),
      to: sourceRoute,
      type: 'error'
    })
  } finally {
    sessionActivity.endActivity(sessionUuid, activityId)
  }
}

function shareForMessage(message) {
  if (Object.hasOwn(sharesByRun.value, message.run)) {
    return sharesByRun.value[message.run]
  }
  return message.share || null
}

function isMessageShared(message) {
  return Boolean(shareForMessage(message))
}

function handleShareUpdated(share) {
  if (!share?.run_uuid) {
    return
  }
  sharesByRun.value = {
    ...sharesByRun.value,
    [share.run_uuid]: share
  }
  shareExisting.value = share
  shareRevision.value += 1
}

function handleShareRemoved(share) {
  if (!share?.run_uuid) {
    return
  }
  sharesByRun.value = { ...sharesByRun.value, [share.run_uuid]: null }
  shareExisting.value = null
  shareRevision.value += 1
}

function userMessageForMessage(message) {
  return precedingUserMessage(messages.value, message)
}

function retryLastQuestion(message = null) {
  const userMessage = retryableUserMessage(messages.value, message)
  if (!userMessage) {
    return
  }
  question.value = userMessage.content || ''
  const runUuid = retryRunUuid(messages.value, message)
  retryDraft.value = runUuid ? { question: question.value, runUuid } : null
  nextTick(() => {
    composerRef.value?.focus()
  })
}

function canRetryLastQuestion(message = null) {
  return retryableUserMessage(messages.value, message) !== null
}

function formatTime(isoString) {
  if (!isoString) return ''
  return new Date(isoString).toLocaleTimeString('zh-CN', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  })
}

function closeDeleteSession() {
  if (!deletingSession.value) {
    deleteSessionTarget.value = null
  }
}

async function doDeleteSession() {
  const session = deleteSessionTarget.value
  if (!session || deletingSession.value) return
  const deletedDraftKey = draftKeyForSession(session.uuid)
  deletingSession.value = true
  try {
    await deleteSession(session.uuid)
    writeChatDraft(deletedDraftKey, '')
    sessions.value = sessions.value.filter((s) => s.uuid !== session.uuid)
    if (clearUnreadSession(window.localStorage, session.uuid)) {
      refreshUnreadSessions()
    }
    deleteSessionTarget.value = null
    showSuccess(t('lens.chat.sessionDeleted'))
    if (selectedSessionUuid.value === session.uuid) {
      const next = sessions.value[0]
      if (next) {
        await selectSession(next)
      } else {
        clearSessionSelection()
      }
    }
  } catch (error) {
    const pendingExecution =
      error?.response?.data?.code === 'SESSION_PENDING_EXECUTION' ||
      error?.response?.data?.detail?.code === 'SESSION_PENDING_EXECUTION'
    showError(
      t(
        pendingExecution
          ? 'lens.chat.deletePendingExecution'
          : 'lens.chat.deleteFailed'
      )
    )
  } finally {
    deletingSession.value = false
  }
}

function replaceChatLocation(location) {
  if (chatRouteActive.value) {
    void router.replace(location)
  } else {
    pendingChatLocation = { from: route.fullPath, location }
  }
}

watch(
  router.currentRoute,
  (next, previous) => {
    if (next.meta.workspaceView !== 'chat') {
      const thread = scrollRef.value
      if (next.meta.workspaceView === 'reports' && thread) {
        const { scrollTop, scrollHeight, clientHeight } = thread
        savedThreadScroll = {
          generation: sessionLoadGeneration,
          top: scrollHeight - clientHeight - scrollTop <= 1 ? null : scrollTop
        }
      }
      return
    }
    // A hidden conversation keeps its own route while the report is active.
    const changedSession =
      previous.meta.workspaceView === 'reports' &&
      next.path === route.path &&
      ['session', 'archived', 'new'].some(
        (key) => next.query[key] !== route.query[key]
      )
    Object.assign(route, next)
    if (changedSession) void bootstrap({ focusComposer: false })
  },
  { flush: 'sync' }
)

watch(
  () => route.query.session,
  (sessionUuid) => {
    if (
      !booted.value ||
      !['LensAssistantChat', 'LensSmartChat'].includes(route.name) ||
      (!isSmartCollaborationRoute.value &&
        route.params.slug !== selectedAssistant.value?.slug) ||
      !sessionUuid ||
      sessionUuid === selectedSessionUuid.value
    ) {
      return
    }
    const session = sessions.value.find((item) => item.uuid === sessionUuid)
    if (session) {
      void selectSession(session, false)
    }
  }
)

watch(
  [() => route.name, () => route.params.slug],
  () => {
    // On a hard load with a stored token, defer the first bootstrap to
    // onMounted so it runs after the user is hydrated — avoids a flash of
    // the anonymous view and a redundant public fetch.
    if (!userStore.user && localStorage.getItem('access_token')) {
      return
    }
    bootstrap()
  },
  { immediate: true }
)

watch([() => userStore.isAuthenticated, draftOwner], () => bootstrap())

onActivated(() => {
  const thread = scrollRef.value
  if (thread && savedThreadScroll?.generation === sessionLoadGeneration) {
    thread.scrollTop = savedThreadScroll.top ?? thread.scrollHeight
    answerAutoScroller.handleScroll()
  }
  savedThreadScroll = undefined
  if (pendingChatLocation?.from === route.fullPath) {
    void router.replace(pendingChatLocation.location)
  }
  pendingChatLocation = undefined
})

onDeactivated(() => {
  sidebarOpen.value = false
})

function syncOnlineStatus() {
  isOffline.value = !navigator.onLine
}

onMounted(async () => {
  window.addEventListener('storage', handleCompletionStorage)
  window.addEventListener('keydown', handleSessionNavigationKey)
  window.addEventListener('focus', handleCompletionVisibility)
  window.addEventListener('online', syncOnlineStatus)
  window.addEventListener('offline', syncOnlineStatus)
  window.visualViewport?.addEventListener('resize', syncMobileViewport)
  window.visualViewport?.addEventListener('scroll', syncMobileViewport)
  document.addEventListener('visibilitychange', handleCompletionVisibility)
  syncMobileViewport()
  syncOnlineStatus()
  refreshUnreadSessions()
  if (isMobile.value) {
    sidebarOpen.value = false
  }
  // Hydration changes isAuthenticated, which triggers the authentication
  // watcher and bootstraps the page once the user state is ready.
  if (!userStore.user && localStorage.getItem('access_token')) {
    // Use the same in-flight session check as the app shell.
    const authenticated = await userStore.checkAuth().catch(() => null)
    if (authenticated === false && scrollRef.value) void bootstrap()
  }
})

onBeforeUnmount(() => {
  bootstrapGeneration += 1
  sessionLoadGeneration += 1
  sessionListGeneration += 1
  sessionSearchGeneration += 1
  window.removeEventListener('storage', handleCompletionStorage)
  window.removeEventListener('keydown', handleSessionNavigationKey)
  window.removeEventListener('focus', handleCompletionVisibility)
  window.removeEventListener('online', syncOnlineStatus)
  window.removeEventListener('offline', syncOnlineStatus)
  window.visualViewport?.removeEventListener('resize', syncMobileViewport)
  window.visualViewport?.removeEventListener('scroll', syncMobileViewport)
  document.removeEventListener('visibilitychange', handleCompletionVisibility)
  streamController.value?.abort()
  streamTextBuffer.clear()
  answerAutoScroller.dispose()
  clearInterval(elapsedTimer)
})
</script>

<style scoped>
.lens-chat-page {
  @apply flex h-screen w-full overflow-hidden;
  --chat-heading-ink: #17181c;
  --chat-muted-ink: #6b6e77;
  --chat-header-ink: #43454c;
  --chat-header-edge: #dcdce1;
  --chat-header-hover: #f1f1f4;
  --chat-sidebar-surface: #f3f3f5;
  --chat-sidebar-shortcut-surface: #ececf0;
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
}

.mobile-topbar,
.chat-header,
.chat-welcome,
.thread-empty-state {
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
}

.lens-chat-page.visual-viewport-constrained {
  position: fixed;
  top: var(--chat-viewport-offset-top, 0px);
  right: 0;
  bottom: auto;
  left: 0;
  width: 100%;
  height: var(--chat-viewport-height, 100dvh);
  overflow: hidden;
  overscroll-behavior: none;
}

.sidebar {
  @apply flex h-full flex-shrink-0 flex-col border-r transition-[width] duration-300 ease-in-out;
  container: chat-sidebar / size;
  will-change: width;
  background: var(--sl-bg-surface);
  border-color: var(--sl-border-default);
}

.sidebar-expanded {
  @apply w-[282px];
  background: var(--chat-sidebar-surface);
  border-right: 0;
}

.sidebar-collapsed {
  @apply w-[64px];
}

.sidebar-navigation {
  @apply flex min-h-0 flex-1 flex-col;
}

.side-head {
  @apply px-3 pt-4 pb-3;
}

.sidebar-brand {
  @apply relative block px-1 pb-4;
  height: 48px;
  transition: height 300ms ease-in-out;
}

.sidebar-brand-collapsed:has(.sidebar-collapse-btn) + .workspace-mode {
  margin-bottom: 3rem;
}

.sidebar-brand-link {
  @apply absolute left-0 top-0 flex h-12 items-center;
  width: calc(100% - 48px);
  transition:
    width 300ms ease-in-out,
    transform 300ms ease-in-out;
}

.sidebar-brand-collapsed .sidebar-brand-link {
  @apply left-1/2;
  width: 100%;
  transform: translateX(-50%);
}

.sidebar-logo-stage {
  @apply relative block h-12 w-[190px] overflow-hidden;
  contain: layout paint;
  will-change: width;
  transition: width 300ms ease-in-out;
}

.sidebar-logo-stage-collapsed {
  @apply w-10;
}

.sidebar-logo-layer {
  @apply absolute inset-0 flex h-12 items-center;
  will-change: opacity, transform;
  transition:
    opacity 200ms ease-in-out,
    transform 300ms ease-in-out;
}
.tenant-sidebar-logo {
  width: 32px;
  height: 32px;
  flex: none;
  margin-right: 8px;
  border-radius: 6px;
  object-fit: cover;
}
.sidebar-mark-layer .tenant-sidebar-logo {
  margin-right: 0;
}
.sidebar-wordmark-layer:has(.tenant-sidebar-logo)
  :deep(img:not(.tenant-sidebar-logo)) {
  width: 130px;
}

.sidebar-wordmark-layer {
  @apply origin-left opacity-100;
}

.sidebar-mark-layer {
  @apply justify-center origin-center opacity-0 scale-[0.72];
}

.sidebar-logo-stage-collapsed .sidebar-wordmark-layer {
  @apply pointer-events-none opacity-0 -translate-x-2;
}

.sidebar-logo-stage-collapsed .sidebar-mark-layer {
  @apply opacity-100 translate-x-0;
}

.sidebar-collapse-btn {
  @apply absolute right-0 top-1 flex h-10 w-10 shrink-0 items-center
    justify-center rounded-md transition-all duration-300 ease-in-out;
  color: var(--sl-text-secondary);
}

.sidebar-brand-collapsed .sidebar-collapse-btn {
  @apply left-1/2 right-auto;
  top: calc(3rem + 4.375rem + 0.25rem);
  transform: translateX(-50%);
}

.sidebar-collapse-btn:hover {
  background: var(--sl-bg-hover);
}

.sidebar-collapse-btn svg {
  @apply h-5 w-5;
}

.new-chat-btn {
  @apply flex h-10 w-full items-center gap-2.5 rounded-xl px-3 text-left text-sm font-semibold transition-colors;
  background: #e9eefe;
  color: #4a68d8;
}

.new-chat-btn:hover {
  filter: brightness(0.97);
}

.new-chat-btn svg {
  @apply h-4 w-4 shrink-0;
}

.new-chat-btn-collapsed {
  @apply justify-center px-0;
}

.sidebar-search {
  margin-top: 5px;
  margin-bottom: 14px;
}

.sidebar-search kbd {
  border-radius: 6px;
  padding: 3px 6px;
  background: var(--chat-sidebar-shortcut-surface);
  font:
    500 11px/1 'JetBrains Mono',
    ui-monospace,
    monospace;
}

.side-scroll {
  @apply flex-1 overflow-y-auto px-2 pb-4 pt-3;
}

@container chat-sidebar (max-height: 420px) {
  .sidebar-navigation {
    @apply block overflow-y-auto overscroll-contain;
  }

  .side-scroll {
    overflow: visible;
  }
}

.side-scroll::-webkit-scrollbar {
  width: 8px;
}

.side-scroll::-webkit-scrollbar-thumb {
  border-radius: 4px;
  background: var(--sl-border-strong);
}

.sidebar-session-group {
  padding: 14px 8px 5px;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
}

.sessions-head {
  @apply px-1 pb-2;
}

.session-filters {
  @apply flex w-full items-center gap-1;
}

.session-filters button {
  @apply rounded-md px-2 py-1 text-[11px] font-semibold tracking-wide text-theme-muted transition-colors;
}

.session-filters button:hover,
.session-filter-active {
  @apply bg-surface-hover text-theme;
}

.session-search-result {
  @apply flex min-h-11 w-full items-center justify-between gap-3 rounded-lg px-3 py-2
    text-left text-sm text-theme transition-colors;
}

.session-search-result:hover,
.session-search-result:focus-visible {
  @apply bg-surface-hover;
  outline: none;
}

.session-search-result-state {
  @apply shrink-0 text-xs text-theme-subtle;
}

.sessions-collapse-toggle {
  @apply ml-auto flex h-7 w-7 shrink-0 items-center justify-center rounded-md
    text-theme-muted transition-colors;
}

.sessions-collapse-toggle:hover,
.sessions-collapse-toggle:focus-visible {
  @apply bg-surface-hover text-theme;
  outline: none;
}

.sessions-list {
  @apply flex flex-col gap-px;
}

.session-item {
  @apply flex min-h-10 w-full items-center gap-2 rounded-xl px-2 text-left transition-colors duration-150;
}

.session-select {
  @apply min-h-10 min-w-0 flex-1 text-left;
}

.session-item:hover {
  background: var(--sl-bg-hover);
}

.session-item-active {
  background: #e9eefe;
  color: #4a68d8;
}

.session-title-row {
  @apply flex min-w-0 items-center gap-2;
}

.session-title {
  @apply min-w-0 flex-1 truncate text-sm font-medium;
  color: inherit;
}

.session-icon {
  @apply shrink-0;
}

.session-activity-indicator {
  @apply flex h-6 w-6 shrink-0 items-center justify-center text-primary-600;
}

.session-activity-indicator svg {
  animation: spin 0.75s linear infinite;
}

.session-pinned-icon {
  @apply shrink-0 text-primary-600;
}

.session-list-empty {
  @apply px-3 py-4 text-center text-xs text-theme-subtle;
}

.session-list-error {
  @apply flex flex-col items-start gap-1 px-3 py-2 text-sm text-theme-muted;
}

.session-list-error button {
  @apply inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg px-3 font-medium;
  color: #4a68d8;
}

.session-list-error button:hover,
.session-list-error button:focus-visible {
  background: var(--sl-bg-hover);
}

.session-list-error button:focus-visible {
  outline: 2px solid currentColor;
  outline-offset: 2px;
}

:global(:root[data-theme='dark'] .session-list-error button) {
  color: #a5b8ff;
}

.session-unread-indicator {
  @apply h-2.5 w-2.5 shrink-0 rounded-full bg-primary-600;
}

.session-overflow {
  @apply opacity-0;
  transition: opacity 150ms ease;
}

.session-item:hover .session-overflow,
.session-item:focus-within .session-overflow,
.session-item-active .session-overflow,
.session-overflow.row-action-menu-open {
  @apply opacity-100;
}

.sessions-collapsed {
  @apply flex items-center gap-1 px-1;
}

.sessions-collapsed-trigger {
  @apply flex min-w-0 flex-1 items-center gap-1 rounded-md px-1 py-2
    text-left text-sm font-semibold text-theme-muted transition-colors;
}

.sessions-collapsed-trigger:hover,
.sessions-collapsed-trigger:focus-visible,
.sessions-collapsed-action:hover,
.sessions-collapsed-action:focus-visible {
  @apply bg-surface-hover text-theme;
  outline: none;
}

.sessions-collapsed-trigger span {
  @apply truncate;
}

.sessions-collapsed-action {
  @apply flex h-8 w-8 shrink-0 items-center justify-center rounded-md
    text-theme-muted transition-colors;
}

.session-rename-input {
  @apply w-full rounded-md border px-2 py-1 text-sm font-medium outline-none;
  border-color: #c7d2fe;
  color: var(--sl-text-primary);
}

.main-shell {
  @apply relative flex min-w-0 flex-1 flex-col overflow-hidden;
  background: var(--sl-bg-surface);
}

.mobile-topbar {
  @apply flex flex-shrink-0 items-center gap-1 border-b px-2 py-1.5;
  border-color: var(--sl-border-default);
}

.mobile-topbar-title {
  @apply flex min-w-0 flex-1;
}

.mobile-topbar-title-text {
  @apply min-w-0 truncate;
}

.mobile-topbar-title-text,
.chat-header-title,
:deep(.assistant-switcher-header-name) {
  color: var(--chat-heading-ink);
  font-size: 14px;
  font-weight: 700;
  line-height: 1.3;
}

.mobile-topbar-title-text,
.chat-header-title {
  letter-spacing: 0.07px;
}

.chat-header {
  @apply flex flex-shrink-0 items-center gap-2.5 border-b px-5 py-3;
  border-color: transparent;
}

.chat-header-list {
  @apply gap-3;
  border-color: var(--sl-border-default);
}

.main-shell-guest {
  background: var(--chat-pane-surface, var(--sl-bg-surface));
}

.chat-guest-header {
  min-height: 56px;
  padding: 0 16px;
}

.chat-guest-brand {
  @apply grid h-[30px] w-[30px] shrink-0 place-items-center;
}

.chat-guest-brand :deep(svg),
.chat-guest-brand :deep(img) {
  @apply h-[18px] w-[18px];
}

.chat-guest-identity {
  @apply flex min-w-0 flex-1 flex-col gap-[3px];
}

.chat-guest-meta {
  @apply truncate;
  color: var(--chat-muted-ink);
  font:
    400 11px/1.2 'JetBrains Mono',
    ui-monospace,
    monospace;
}

.chat-guest-login {
  @apply inline-flex h-[30px] shrink-0 items-center justify-center rounded-full px-[13px] text-xs font-semibold
    transition-colors;
  background: var(--sl-accent);
  color: var(--sl-on-accent);
}

.chat-guest-login:hover {
  background: var(--sl-brand-strong);
}

.chat-guest-overview {
  @apply flex min-h-full flex-col;
}

.chat-guest-about {
  @apply mx-auto my-auto w-full max-w-[640px] px-5 py-8 text-center;
  overflow-wrap: anywhere;
}

.chat-guest-public-link {
  margin-top: 16px;
}

@media (max-width: 820px), (pointer: coarse) {
  .chat-guest-login,
  .chat-guest-public-link {
    min-height: 44px;
    min-width: 44px;
  }
}

@media (max-width: 820px) {
  .chat-guest-header {
    padding-inline: 8px;
  }
}

.chat-header-title {
  @apply min-w-0 truncate;
}

.chat-header-leading {
  @apply flex min-w-0 flex-1 items-center gap-0.5;
}

.chat-header-sidebar-toggle {
  @apply static h-[30px] w-[30px] rounded-lg transition-colors;
  color: var(--chat-muted-ink);
}

.chat-header-assistant {
  @apply min-w-0 flex-1;
}

.chat-header-assistant > .chat-header-title,
.chat-header-description {
  padding-inline-start: 8px;
}

.chat-header-description {
  @apply mt-0.5 max-w-2xl truncate text-xs leading-5 text-ink-500;
}

.chat-header-back {
  @apply flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-ink-500 transition-colors;
}

.chat-header-back:hover {
  background: var(--sl-bg-hover);
  color: var(--sl-text-secondary);
}

.chat-header-link {
  @apply inline-flex h-[30px] shrink-0 items-center justify-center gap-1.5 rounded-full border px-[13px] text-xs
    font-medium no-underline transition-colors;
  border-color: var(--chat-header-edge);
  color: var(--chat-header-ink);
}

.chat-header-link-history {
  @apply w-[30px] rounded-lg border-0 p-0;
  color: var(--chat-muted-ink);
}

.chat-header-link:hover:not(:disabled) {
  background: var(--chat-header-hover);
  color: var(--chat-heading-ink);
}

.chat-header-link:disabled,
.sidebar-collapse-btn:disabled {
  cursor: not-allowed;
  opacity: 0.45;
}

.retry-hint {
  @apply flex flex-wrap items-center gap-3 rounded-lg border px-3 py-2.5 text-sm;
  border-color: #fde68a;
  background: #fffbeb;
  color: #92400e;
}

.retry-hint-text {
  @apply min-w-0 flex-1;
}

.retry-hint-btn {
  @apply shrink-0 rounded-md px-3 py-1 text-sm font-medium text-white transition-colors;
  background: #d97706;
}

.retry-hint-btn:hover {
  background: #b45309;
}

.chat-run-failure {
  --model-failure-bg: #fdeceb;
  --model-failure-text: #a53b2b;
  --model-failure-border: #d4503f;
}

:global(:root[data-theme='dark'] .chat-run-failure) {
  --model-failure-bg: rgb(242 128 111 / 14%);
  --model-failure-text: #f2806f;
  --model-failure-border: #f2806f;
}

.chat-run-failure-label {
  display: flex;
  width: fit-content;
  max-width: 100%;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 7px;
  margin-bottom: 8px;
  border-radius: 8px;
  padding: 6px 10px;
  background: var(--model-failure-bg);
  color: var(--model-failure-text);
  font-size: 11.5px;
  font-weight: 500;
  line-height: 1.3;
}

.chat-run-failure-body {
  border: 1px solid var(--model-failure-border);
  border-radius: 10px;
  padding: 2px 4px;
  color: var(--sl-text-secondary);
  font-size: 15px;
  line-height: 1.9;
  overflow-wrap: anywhere;
}

.chat-run-retry {
  @apply mt-2.5 flex w-fit items-center gap-1.5 rounded-full px-3 text-xs font-medium;
  min-height: 30px;
  background: var(--chat-stream-accent, #6384f4);
  color: var(--chat-stream-on-accent, #fff);
}

.chat-run-retry:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

@media (max-width: 820px) {
  .chat-run-retry {
    min-height: 44px;
  }
}

.chat-connection-banner,
.chat-assistant-disabled,
.chat-guest-banner {
  @apply mx-5 mt-2.5 flex shrink-0 items-center gap-2.5 border px-3.5 py-2.5;
  border-radius: 14px;
  font-size: 12.5px;
  line-height: 1.55;
}

.chat-model-setup {
  flex-shrink: 0;
  width: calc(100% - 40px);
  margin: 10px auto 0;
}

.chat-guest-banner {
  background: #e8f0fd;
  border-color: rgb(59 120 216 / 22%);
  color: #255aa2;
}

:global(:root[data-theme='dark'] .chat-guest-banner) {
  background: rgb(127 176 245 / 14%);
  border-color: rgb(127 176 245 / 22%);
  color: #a4caff;
}

.chat-connection-banner {
  background: #fdeceb;
  color: #a53b2b;
  border-color: rgb(212 80 63 / 22%);
}

.chat-connection-banner strong,
.chat-assistant-disabled strong {
  font-weight: 600;
}

.chat-connection-banner svg,
.chat-assistant-disabled svg,
.chat-guest-banner svg {
  flex: none;
}

:global(:root[data-theme='dark'] .chat-connection-banner) {
  background: rgb(242 128 111 / 14%);
  color: #f2806f;
  border-color: rgb(242 128 111 / 22%);
}

.chat-assistant-disabled {
  flex-wrap: wrap;
  background: #fff4de;
  color: #80510c;
  border-color: rgb(194 122 10 / 22%);
}

.chat-assistant-disabled-copy {
  flex: 1 1 8.5rem;
  min-width: 0;
}

.chat-assistant-disabled-action {
  @apply ml-auto flex flex-none items-center;
}

.chat-assistant-disabled-action button {
  @apply min-w-11 whitespace-nowrap rounded-full border px-[13px] font-semibold;
  background: #fff;
  border-color: #dcdce1;
  color: #43454c;
  font-size: 11.5px;
  line-height: 1;
}

.chat-assistant-disabled-action button:hover {
  background: var(--sl-bg-hover);
}

.chat-assistant-disabled-action button:focus-visible {
  outline: 2px solid currentColor;
  outline-offset: 2px;
}

:global(:root[data-theme='dark'] .chat-assistant-disabled) {
  background: rgb(239 176 76 / 14%);
  color: #efb04c;
  border-color: rgb(239 176 76 / 22%);
}

:global(:root[data-theme='dark'] .chat-assistant-disabled-action button) {
  color: #c6c8cf;
  background: #222328;
  border-color: #3a3c44;
}

.thread-scroll {
  @apply min-h-0 flex-1 overflow-y-auto;
  overflow-anchor: auto;
}

.thread-scroll::-webkit-scrollbar {
  width: 8px;
}

.thread-scroll::-webkit-scrollbar-thumb {
  border-radius: 4px;
  background: var(--sl-border-strong);
}

.thread-loading {
  @apply flex h-full items-center justify-center px-6;
}

.thread-empty-state {
  @apply h-auto min-h-full py-6;
  background: #f3f3f5;
}

:global(:root[data-theme='dark'] .thread-empty-state) {
  background: #1b1c20;
}

.thread {
  @apply mx-auto w-full max-w-[860px] px-5 py-7;
  padding-top: 22px;
  padding-bottom: max(220px, var(--composer-clearance, 0px));
}

.message-row {
  @apply flex items-start;
  gap: 11px;
  margin-bottom: 18px;
}

.message-avatar-assistant {
  display: grid;
  width: 28px;
  height: 28px;
  flex: none;
  place-items: center;
  border-radius: 7px;
  background: #6384f4;
  color: #ffffff;
}

:global(:root[data-theme='dark'] .message-avatar-assistant) {
  background: #849df7;
  color: #0f1530;
}

.message-row-user {
  @apply flex-row-reverse;
}

.message-body {
  @apply min-w-0 flex-1;
}

.message-row-user .message-body {
  @apply relative w-fit flex-none text-right;
  max-width: 80%;
}

.message-card {
  @apply min-w-0;
}

.message-card.user {
  @apply rounded-xl px-3.5 py-2.5 text-left;
  border: 1px solid transparent;
  border-radius: 20px 20px 6px 20px;
  background: #eff3ff;
  overflow-wrap: anywhere;
}

:global(:root[data-theme='dark'] .message-card.user) {
  background: rgba(132, 157, 247, 0.15);
}

.message-card.user .message-text {
  font-size: 13.5px;
  line-height: 1.8;
  letter-spacing: 0.005em;
}

.message-time {
  @apply mt-1 text-xs;
  color: var(--sl-text-subtle);
}

.message-time.user {
  @apply mt-1.5 text-right;
}

.message-markdown {
  --answer-text: #43454c;
  --answer-strong: #17181c;
  --answer-code-bg: #ececf0;
  --answer-citation-text: #686b74;
  --answer-citation-hover: #4a68d8;
  --answer-citation-hover-bg: #eff3ff;
  padding: 3px 5px;
}

:global(:root[data-theme='dark'] .message-markdown) {
  --answer-text: #c6c8cf;
  --answer-strong: #ececef;
  --answer-code-bg: #2c2e35;
  --answer-citation-text: #9c9fa9;
  --answer-citation-hover: #aebdfb;
  --answer-citation-hover-bg: rgb(132 157 247 / 15%);
}

.message-markdown :deep(.markdown-content) {
  @apply max-w-none break-words;
  color: var(--answer-text);
}

.message-markdown :deep(.markdown-content h1),
.message-markdown :deep(.markdown-content h2),
.message-markdown :deep(.markdown-content h3),
.message-markdown :deep(.markdown-content h4) {
  color: var(--sl-text-primary);
}

.message-markdown :deep(.markdown-content p) {
  margin: 0 0 8px;
  font-size: 15px;
  line-height: 1.9;
  color: var(--answer-text);
}

.message-markdown :deep(.markdown-content p:last-child) {
  margin-bottom: 0;
}

.message-markdown :deep(.markdown-content ul),
.message-markdown :deep(.markdown-content ol) {
  margin: 4px 0 8px;
  padding-left: 20px;
}

.message-markdown :deep(.markdown-content li) {
  margin: 0;
  font-size: 15px;
  line-height: 1.9;
  color: var(--answer-text);
}

.message-markdown :deep(.markdown-content li + li) {
  margin-top: 0;
}

.message-markdown :deep(.markdown-content strong) {
  color: var(--answer-strong);
}

.message-markdown :deep(.markdown-content :not(pre) > code) {
  border-radius: 3px;
  padding: 1px 5px;
  background: var(--answer-code-bg);
  color: var(--answer-text);
  font:
    12px 'JetBrains Mono',
    ui-monospace,
    monospace;
}

.message-markdown :deep(.markdown-content .inline-citation) {
  max-width: min(220px, 100%);
  min-height: 20px;
  margin: 0 2px;
  padding: 2px 7px;
  gap: 4px;
  border: 0;
  border-radius: 4px;
  background: var(--answer-code-bg);
  color: var(--answer-citation-text);
  font:
    500 10.5px / 1 'JetBrains Mono',
    ui-monospace,
    monospace;
  vertical-align: 1px;
}

.message-markdown :deep(.markdown-content .inline-citation:hover) {
  background: var(--answer-citation-hover-bg);
  color: var(--answer-citation-hover);
}

.message-markdown :deep(.markdown-content .inline-citation-icon) {
  width: 14px;
  height: 14px;
  color: currentColor;
}

.message-text {
  @apply whitespace-pre-wrap break-words text-[15px] leading-6;
  color: var(--sl-text-primary);
}

.message-actions {
  @apply mt-2 flex flex-wrap items-center gap-1;
}

.follow-up-suggestions {
  @apply pointer-events-auto mb-2 flex flex-wrap gap-1.5;
}

.follow-up-chip {
  @apply inline-flex h-[30px] items-center rounded-full border
    border-[#e4e4e7] bg-surface px-3 text-left text-[12.5px] text-[#3f3f46]
    transition-colors;
}

.follow-up-suggestions-compact {
  @apply grid grid-cols-[minmax(0,1fr)_auto];
}

.follow-up-suggestions-compact .follow-up-chip {
  @apply h-11 min-w-0;
}

.follow-up-suggestions-compact:not(.follow-up-suggestions-expanded)
  .follow-up-chip span {
  @apply truncate;
}

.follow-up-suggestions-expanded .follow-up-chip:not(.follow-up-toggle) {
  @apply h-auto min-h-11 py-2;
}

.follow-up-suggestions-expanded .follow-up-chip span {
  @apply min-w-0 break-words;
}

.follow-up-suggestions-compact .follow-up-chip-extra {
  @apply col-span-2;
}

.follow-up-toggle {
  @apply col-start-2 row-start-1 w-11 justify-center px-0;
}

.follow-up-chip:hover,
.follow-up-chip:focus-visible {
  @apply border-[#c9d7f6] bg-[#eef3fd] text-[#2f62d6];
}

.icon-btn {
  @apply flex h-[30px] w-[30px] items-center justify-center rounded-md transition-colors;
  color: var(--sl-text-subtle);
}

.icon-btn:hover {
  background: var(--sl-bg-hover);
  color: var(--sl-text-secondary);
}

.icon-btn:disabled {
  @apply cursor-wait opacity-60;
}

.icon-btn-feedback-positive {
  background: #dcfce7;
  color: #15803d;
}

.icon-btn-feedback-positive:hover {
  background: #bbf7d0;
  color: #166534;
}

.icon-btn-feedback-negative {
  background: #fee2e2;
  color: #b91c1c;
}

.icon-btn-feedback-negative:hover {
  background: #fecaca;
  color: #991b1b;
}

.icon-btn-shared {
  background: rgba(34, 197, 94, 0.1);
  color: #15803d;
}

.icon-btn-shared:hover {
  background: rgba(34, 197, 94, 0.16);
  color: #166534;
}

.icon-btn svg {
  @apply h-4 w-4;
}

.live-card,
.activity-card,
.timeline-card {
  @apply mb-9 max-w-[900px] rounded-lg border bg-surface px-4 py-3;
  border-color: var(--sl-border-default);
}

.card-head {
  @apply flex items-center justify-between gap-3;
}

.card-title,
.card-heading {
  @apply text-xs font-semibold uppercase tracking-wide;
  color: var(--sl-text-muted);
}

.card-state,
.card-caption {
  @apply text-xs;
  color: var(--sl-text-muted);
}

.live-progress-row {
  @apply mb-2;
}

.live-status-text {
  @apply min-w-0 truncate;
}

.thinking-elapsed {
  @apply shrink-0 text-xs tabular-nums;
  color: var(--sl-text-subtle);
}

.runtime-progress-card,
.runtime-block-card,
.runtime-artifact-card,
.runtime-outcome-card {
  margin-top: 0.5rem;
  border: 1px solid #e2e8f0;
  border-radius: 0.625rem;
  background: var(--sl-bg-raised);
  padding: 0.65rem 0.75rem;
  color: var(--sl-text-secondary);
  font-size: 0.78rem;
  line-height: 1.45;
}

.runtime-progress-card {
  --sl-plan-border: #ebebee;
  --sl-plan-surface: #fcfcfc;
  --sl-plan-surface-hover: #f7f7f8;
  --sl-plan-divider: #f2f2f4;
  --sl-plan-text: #3f3f46;
  --sl-plan-mono: #a1a1aa;
  --sl-plan-hint: #71717a;
  --sl-plan-danger: #b64949;
  margin-top: 0;
  margin-bottom: 0.5rem;
  overflow: hidden;
  border-color: var(--sl-plan-border);
  border-radius: 0.75rem;
  background: var(--sl-bg-raised);
  padding: 0;
}

:global(:root[data-theme='dark'] .runtime-progress-card) {
  --sl-plan-border: #3a3d3e;
  --sl-plan-surface: #26292a;
  --sl-plan-surface-hover: #2f3233;
  --sl-plan-divider: #3a3d3e;
  --sl-plan-text: #b4b4b4;
  --sl-plan-mono: #858585;
  --sl-plan-hint: #858585;
  --sl-plan-danger: #e08585;
}

.runtime-progress-live {
  border-color: var(--sl-plan-border);
}

.runtime-progress-summary {
  display: flex;
  align-items: center;
  gap: 0.625rem;
  padding: 0.625rem 0.875rem;
  background: var(--sl-plan-surface);
  cursor: pointer;
  list-style: none;
}

.runtime-progress-summary:hover {
  background: var(--sl-plan-surface-hover);
}

.runtime-progress-summary:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}

.runtime-progress-summary::-webkit-details-marker {
  display: none;
}

.runtime-progress-summary .runtime-card-title {
  margin-bottom: 0;
}

.runtime-progress-badge {
  display: inline-flex;
  width: 1.125rem;
  height: 1.125rem;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  border-radius: 9999px;
}

.runtime-progress-badge svg {
  width: 0.625rem;
  height: 0.625rem;
}

.runtime-progress-badge.is-done {
  background: #e5f4ec;
  color: #2e9e6a;
}

.runtime-progress-badge.is-running {
  background: #eef3fd;
  color: #2f62d6;
}

.runtime-progress-badge.is-failed {
  background: #fdeaea;
  color: #b64949;
}

.runtime-progress-badge-spinner {
  width: 0.6rem;
  height: 0.6rem;
  border: 2px solid #d6e1fa;
  border-top-color: #2f62d6;
  border-radius: 9999px;
  animation: runtime-progress-spin 0.75s linear infinite;
}

@keyframes runtime-progress-spin {
  to {
    transform: rotate(360deg);
  }
}

.runtime-progress-title {
  min-width: 0;
  flex: 0 1 auto;
  overflow: hidden;
  color: var(--sl-text-primary);
  font-size: 0.8125rem;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.runtime-progress-meta {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  color: var(--sl-plan-mono);
  font-size: 0.78125rem;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.runtime-progress-hint {
  flex: 0 0 auto;
  color: var(--sl-plan-hint);
  font-size: 0.75rem;
}

.runtime-progress-chevron {
  display: inline-flex;
  width: 0.75rem;
  height: 0.75rem;
  flex: 0 0 auto;
  color: var(--sl-plan-mono);
}

.runtime-progress-chevron svg {
  width: 0.75rem;
  height: 0.75rem;
  transition: transform 0.15s ease;
}

.runtime-progress-body,
.runtime-progress-content {
  display: flex;
  flex-direction: column;
  gap: 0.125rem;
  border-top: 1px solid var(--sl-plan-divider);
  padding: 0.375rem 0.875rem 0.75rem;
}

.runtime-progress-card[open] .runtime-progress-chevron svg {
  transform: rotate(180deg);
}

.runtime-card-title {
  margin-bottom: 0.35rem;
  color: var(--sl-text-secondary);
  font-weight: 600;
}

.runtime-plan-step {
  display: grid;
  grid-template-columns: 1.125rem minmax(0, 1fr) auto;
  align-items: start;
  column-gap: 0.625rem;
  padding: 0.375rem 0;
  color: var(--sl-plan-text);
  font-size: 0.8125rem;
  line-height: 1.1875rem;
}

.runtime-plan-index,
.runtime-plan-duration {
  color: var(--sl-plan-mono);
  font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.71875rem;
  line-height: 1.1875rem;
}

.runtime-plan-duration {
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.runtime-plan-step.is-active {
  color: var(--sl-text-primary);
  font-weight: 500;
}

.runtime-plan-step.is-failed {
  color: var(--sl-plan-danger);
}

.runtime-progress-card.is-flat-plan {
  --sl-plan-border: #e8e8ec;
  --sl-plan-surface: #ffffff;
  --sl-plan-divider: #f1f1f4;
  --sl-plan-text: #43454c;
  --sl-plan-mono: #8d9099;
  --sl-plan-step-chip: #ececf0;
  --sl-plan-step-chip-ink: #6b6e77;
  --sl-plan-step-ok: #1fa56f;
  --sl-plan-step-ok-bg: #e6f7ef;
  --sl-plan-step-accent: #4a68d8;
  --sl-plan-step-accent-bg: #eff3ff;
  border: 1px solid var(--sl-plan-border);
  border-radius: 1.125rem;
  background: var(--sl-plan-surface);
}

:global(:root[data-theme='dark'] .runtime-progress-card.is-flat-plan) {
  --sl-plan-border: #2e3036;
  --sl-plan-surface: #222328;
  --sl-plan-divider: #292b31;
  --sl-plan-text: #c6c8cf;
  --sl-plan-mono: #7c7f89;
  --sl-plan-step-chip: #2c2e35;
  --sl-plan-step-chip-ink: #9c9fa9;
  --sl-plan-step-ok: #49d39a;
  --sl-plan-step-ok-bg: rgb(73 211 154 / 14%);
  --sl-plan-step-accent: #aebdfb;
  --sl-plan-step-accent-bg: rgb(132 157 247 / 15%);
}

.is-flat-plan > .runtime-progress-summary {
  gap: 0.5625rem;
  padding: 0.5625rem 0.75rem;
}

.is-flat-plan .runtime-progress-title {
  color: var(--sl-plan-text);
  font-size: 0.78125rem;
  font-weight: 600;
  line-height: 1.3;
}

.is-flat-plan .runtime-progress-meta {
  text-align: end;
  font:
    400 0.6875rem/1 'JetBrains Mono',
    ui-monospace,
    monospace;
}

.is-flat-plan .runtime-progress-hint {
  @apply sr-only;
}

.is-flat-plan .runtime-progress-badge,
.is-flat-plan .runtime-progress-chevron {
  width: 0.875rem;
  height: 0.875rem;
}

.is-flat-plan .runtime-progress-badge.is-done {
  background: transparent;
  color: var(--sl-plan-step-ok);
}

.is-flat-plan .runtime-progress-badge svg {
  width: 100%;
  height: 100%;
}

.is-flat-plan > :is(.runtime-progress-body, .runtime-progress-content) {
  gap: 0;
  margin: 0;
  border: 0;
  border-top: 1px solid var(--sl-plan-divider);
  padding: 0.25rem 0.25rem 0.375rem;
}

.is-flat-plan .runtime-plan-node > .runtime-plan-step {
  grid-template-columns: 1.375rem minmax(0, 1fr) auto;
  align-items: center;
  column-gap: 0.5rem;
  padding: 0.375rem 0.5rem;
  font-size: 0.78125rem;
  font-weight: 400;
  line-height: 1.45;
}

.is-flat-plan .runtime-plan-step.is-pending:not(.is-active) {
  color: var(--sl-plan-mono);
}

@media (min-width: 821px) {
  .runtime-progress-live.is-flat-plan
    .runtime-plan-node
    > .runtime-plan-step.is-pending:not(.is-active) {
    grid-template-columns: 1.25rem minmax(0, 1fr) auto;
    column-gap: 0.75rem;
    padding: 0.625rem;
  }
}

.is-flat-plan .runtime-plan-index {
  display: inline-flex;
  width: 1.25rem;
  height: 1.25rem;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: var(--sl-plan-step-chip);
  color: var(--sl-plan-step-chip-ink);
  font:
    600 0.625rem/1 'JetBrains Mono',
    ui-monospace,
    monospace;
}

.is-flat-plan .runtime-plan-index:has(svg) {
  background: var(--sl-plan-step-ok-bg);
  color: var(--sl-plan-step-ok);
}

.is-flat-plan .runtime-plan-index svg {
  width: 0.6875rem;
  height: 0.6875rem;
}

.is-flat-plan .is-active .runtime-plan-index {
  background: var(--sl-plan-step-accent-bg);
  color: var(--sl-plan-step-accent);
}

.is-flat-plan .runtime-plan-index .runtime-progress-badge-spinner {
  width: 0.5625rem;
  height: 0.5625rem;
  border-width: 1.5px;
  border-color: transparent;
  border-top-color: currentColor;
}

.is-flat-plan .runtime-plan-duration {
  font:
    400 0.65625rem/1 'JetBrains Mono',
    ui-monospace,
    monospace;
}

.runtime-workflow-task + .runtime-workflow-task {
  margin-top: 0.3rem;
}

.runtime-task-row {
  color: var(--sl-text-secondary);
  font-weight: 600;
}

.runtime-workflow-stage {
  margin-left: 1.45rem;
  border-left: 1px solid #dbe3ec;
  padding-left: 0.65rem;
}

.runtime-workflow-task.is-direct .runtime-workflow-stage {
  margin-left: 0;
}

.runtime-stage-row {
  color: var(--sl-text-secondary);
  font-weight: 500;
}

.runtime-workflow-steps {
  max-height: 6.5rem;
  margin-left: 1.35rem;
  overflow-y: auto;
  color: var(--sl-text-muted);
  font-size: 0.72rem;
  scrollbar-width: thin;
}

.runtime-step-row {
  padding: 0.12rem 0;
}

.runtime-node-activities {
  max-height: 5.5rem;
  margin: 0.15rem 0 0.25rem 1.75rem;
  padding: 0.15rem 0.35rem;
  overflow-y: auto;
  border-left: 1px solid #e2e8f0;
  color: var(--sl-text-muted);
  font-size: 0.71rem;
  scrollbar-width: thin;
}

.runtime-activity-task-inline {
  min-width: 0;
  overflow-wrap: anywhere;
  color: var(--sl-text-muted);
  font-size: 0.68rem;
}

.runtime-node-activity {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  min-height: 1.3rem;
}

.runtime-assistant-names,
.runtime-activity-assistant {
  color: var(--sl-text-primary);
  font-weight: 600;
}

.runtime-assistant-names {
  font-size: 0.72rem;
}

.runtime-activity-indicator {
  display: inline-flex;
  width: 0.75rem;
  height: 0.75rem;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  color: #6b8b77;
  font-size: 0.62rem;
}

.runtime-activity-indicator.is-current {
  border: 1.5px solid #d8dce8;
  border-top-color: #6677a3;
  border-radius: 9999px;
  animation: spin 0.75s linear infinite;
}

.runtime-activity-count {
  flex: 0 0 auto;
  color: var(--sl-text-muted);
}

.runtime-plan-status {
  display: inline-flex;
  width: 1.125rem;
  height: 1.1875rem;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  color: var(--sl-text-muted);
  font-size: 0.75rem;
  font-weight: 700;
  line-height: 1;
}

.runtime-plan-status.is-in_progress {
  width: 0.875rem;
  height: 0.875rem;
  margin: 0.15625rem 0.125rem 0;
  border: 2px solid #d6e1fa;
  border-top-color: #2f62d6;
  border-radius: 9999px;
  color: transparent;
  font-size: 0;
  animation: spin 0.75s linear infinite;
}

.runtime-plan-step.is-active-ancestor {
  color: #2357c4;
  font-weight: 600;
}

.runtime-plan-status.is-in_progress.is-active-ancestor {
  border: 0;
  animation: none;
}

.runtime-plan-status.is-completed {
  color: #3f7a5c;
}

.runtime-plan-status.is-failed {
  color: #b64949;
}

.runtime-plan-status.is-skipped {
  color: var(--sl-text-subtle);
}

.runtime-step-content {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
}

.runtime-step-summary {
  margin-top: 0.125rem;
  color: #a1a1aa;
  font-size: 0.75rem;
}

.live-status-card {
  @apply mb-2 flex items-center gap-2.5 rounded-xl px-3.5 py-2.5 text-[13px];
  border: 1px solid #ebebee;
  background: #fcfcfc;
  color: var(--sl-text-secondary);
}

.chat-queue-card {
  padding: 3px 5px;
  border-radius: 10px;
  color: var(--sl-text-secondary);
}

.chat-queue-title {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 28px;
  color: var(--sl-text-primary);
  font-size: 15px;
}

.chat-queue-title svg {
  flex: none;
  color: var(--chat-stream-accent, #6384f4);
}

.chat-queue-title strong {
  font-weight: 600;
}

.chat-queue-card p {
  margin: 6px 0 8px;
  font-size: 13.5px;
  line-height: 1.4;
  overflow-wrap: anywhere;
}

.chat-queue-cancel {
  @apply rounded-full border px-3;
  min-height: 30px;
  background: var(--sl-bg-surface);
  border-color: var(--sl-border-default);
  color: var(--sl-text-primary);
  font-size: 12px;
}

.chat-queue-cancel:hover:not(:disabled) {
  background: var(--sl-bg-sunken);
}

.chat-queue-cancel:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

@media (max-width: 820px) {
  .chat-queue-cancel {
    min-width: 44px;
    min-height: 44px;
  }
}

.live-answer-skeleton {
  display: flex;
  flex-direction: column;
  gap: 0.6rem;
  padding: 0.25rem 0 0.15rem;
}

.live-answer-skeleton span {
  height: 0.6rem;
  border-radius: 9999px;
  background: linear-gradient(90deg, #f2f2f4 25%, #e9e9ec 37%, #f2f2f4 63%);
  background-size: 400% 100%;
  animation: live-skeleton-shimmer 1.4s ease infinite;
}

.live-answer-skeleton span:nth-child(2) {
  width: 92%;
}

.live-answer-skeleton span:nth-child(3) {
  width: 58%;
}

@keyframes live-skeleton-shimmer {
  0% {
    background-position: 100% 50%;
  }

  100% {
    background-position: 0 50%;
  }
}

.runtime-block-card {
  border-color: #e8c78f;
  background: #fff8e8;
  color: #74521e;
}

.runtime-outcome-card {
  border-color: #d5c8ae;
  background: #f7f1e4;
}

.clarification-card {
  @apply mt-2 rounded-lg border px-3 py-3;
  border-color: #b8c7ef;
  background: var(--sl-bg-raised);
}

.clarification-question {
  @apply mt-1 text-sm leading-5;
  color: var(--sl-text-primary);
}

.clarification-label {
  @apply mt-3 block text-xs font-medium;
  color: var(--sl-text-secondary);
}

.clarification-input {
  @apply mt-1 block w-full resize-y rounded-md border px-2.5 py-2 text-sm leading-5 outline-none;
  border-color: var(--sl-border-default);
  background: var(--sl-bg-canvas);
  color: var(--sl-text-primary);
}

.clarification-input:focus {
  border-color: #6b82db;
  box-shadow: 0 0 0 2px rgb(107 130 219 / 15%);
}

.clarification-input:disabled {
  cursor: not-allowed;
  opacity: 0.7;
}

.clarification-actions {
  @apply mt-2 flex flex-wrap items-center justify-end gap-2;
}

.clarification-submit {
  @apply rounded-md px-3 py-1.5 text-sm font-medium text-white transition-colors;
  background: #3152c9;
}

.clarification-submit:hover:not(:disabled) {
  background: #2744ab;
}

.clarification-submit:disabled {
  cursor: wait;
  opacity: 0.65;
}

.clarification-submitted {
  @apply mr-auto text-xs;
  color: var(--sl-text-muted);
}

.clarification-error {
  @apply mr-auto text-xs;
  color: #b42318;
}

.live-progress-dot {
  @apply h-1.5 w-1.5 shrink-0 rounded-full;
  background: #2f62d6;
  box-shadow: 0 0 0 0 rgb(47 98 214 / 35%);
  animation: live-dot-pulse 1.6s ease-out infinite;
}

@keyframes live-dot-pulse {
  0% {
    box-shadow: 0 0 0 0 rgb(47 98 214 / 35%);
    opacity: 1;
  }

  70% {
    box-shadow: 0 0 0 0.35rem rgb(47 98 214 / 0%);
    opacity: 0.65;
  }

  100% {
    box-shadow: 0 0 0 0 rgb(47 98 214 / 0%);
    opacity: 1;
  }
}

.live-text {
  @apply whitespace-pre-wrap text-[15px] leading-6;
  color: var(--sl-text-primary);
}

.live-thinking {
  @apply flex items-center gap-2 text-sm;
  color: var(--sl-text-secondary);
}

.live-markdown.is-streaming {
  animation: live-answer-in 0.2s ease-out;
}

.live-markdown.is-streaming :deep(.markdown-content > *:last-child)::after {
  content: '';
  display: inline-block;
  width: 7px;
  height: 14px;
  margin-left: 1px;
  vertical-align: -2px;
  background: var(--chat-stream-accent, #6384f4);
}

@media (prefers-reduced-motion: no-preference) {
  .live-markdown.is-streaming :deep(.markdown-content > *:last-child)::after {
    animation: cursor-blink 1s steps(2, start) infinite;
  }
}

@keyframes live-answer-in {
  from {
    opacity: 0.4;
  }

  to {
    opacity: 1;
  }
}

.activity-list {
  @apply mt-3 space-y-2;
}

.activity-item {
  @apply flex items-start justify-between gap-3 rounded-md px-3 py-2;
  background: var(--sl-bg-canvas);
}

.activity-title {
  @apply text-sm font-medium;
  color: var(--sl-text-primary);
}

.activity-detail {
  @apply mt-1 truncate text-xs;
  color: var(--sl-text-muted);
}

.activity-time,
.timeline-time {
  @apply shrink-0 text-xs;
  color: var(--sl-text-muted);
}

.timeline-toggle {
  @apply flex w-full items-center justify-between gap-3 text-left;
}

.timeline-list {
  @apply mt-3;
}

.timeline-list > * + * {
  border-top: 1px solid #f3f4f6;
}

.timeline-item {
  @apply py-3;
}

.timeline-line {
  @apply flex flex-wrap items-center gap-2;
}

.timeline-status {
  @apply rounded-full px-2 py-0.5 text-xs font-medium;
  background: #eef4fe;
  color: #0e278c;
}

.timeline-label {
  @apply text-xs;
  color: var(--sl-text-secondary);
}

.timeline-message {
  @apply mt-2 whitespace-pre-wrap text-xs leading-5;
  color: var(--sl-text-secondary);
}

.composer-wrap {
  @apply pointer-events-none absolute inset-x-0 bottom-0 z-20 px-5;
  padding-bottom: 18px;
  background: linear-gradient(
    to top,
    rgb(var(--sl-bg-surface-rgb) / 98%) 36%,
    rgb(var(--sl-bg-surface-rgb) / 78%) 72%,
    rgb(var(--sl-bg-surface-rgb) / 0%) 100%
  );
}

.archived-session-notice {
  @apply absolute inset-x-4 bottom-5 z-20 mx-auto flex max-w-[860px] items-center justify-center gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900 shadow-sm;
}

.archived-session-notice button {
  @apply rounded-md px-2 py-1 font-semibold text-primary-700 hover:bg-surface;
}

.composer-inner {
  @apply mx-auto w-full max-w-[820px];
}

.composer-shell {
  @apply pointer-events-auto;
}

.composer {
  @apply grid items-center gap-x-3 gap-y-1 rounded-xl border px-4 py-2.5;
  position: relative;
  grid-template-columns: minmax(0, 1fr) auto;
  --composer-max-height: 200px;
  background: var(--chat-pane-surface, var(--sl-bg-surface));
  border-color: var(--sl-border-default);
  box-shadow: 0 8px 24px rgba(15, 23, 42, 0.08);
}

@media (min-width: 821px) {
  .composer {
    min-height: 129px;
    padding: 20px 22px 16px;
    border-radius: 28px;
  }

  .composer-input {
    min-height: 44px;
    padding: 2px;
    font-size: 15px;
    line-height: 1.7;
  }
}

.composer-rounds-label {
  @apply pointer-events-auto flex items-center;
}

.composer-inline-toolbar {
  @apply pointer-events-auto flex flex-wrap items-center gap-1.5;
}

.composer-inline-toolbar :deep(.deep-thinking-toggle),
.composer-inline-toolbar :deep(.citation-toggle) {
  min-height: 2rem;
  padding-top: 0.25rem;
  padding-bottom: 0.25rem;
}
.composer-inline-toolbar :deep(.citation-toggle) {
  margin-inline-start: auto;
}

.conversation-model-select {
  width: min(18rem, 42vw);
  flex: none;
}

.conversation-model-select :deep(button) {
  min-height: 2rem;
  border-color: transparent;
  background: transparent;
  padding-inline: 8px 26px;
  color: var(--sl-text-muted);
  font-size: 12px;
}

.conversation-model-select :deep(button:hover:not(:disabled)) {
  border-color: var(--sl-border-default);
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
}

.composer:focus-within {
  @apply border-primary-300;
  box-shadow: 0 0 0 3px rgba(43, 78, 230, 0.08);
}

.composer-content {
  @apply flex min-w-0 flex-1 flex-wrap items-center gap-1.5;
  grid-column: 1 / -1;
}

.composer-mention-chip {
  @apply inline-flex h-7 max-w-full shrink-0 items-center gap-1 rounded-md
    bg-primary-50 px-2 text-xs font-semibold text-primary-700 transition-colors;
}

.composer-mention-chip:hover,
.composer-mention-chip:focus-visible {
  @apply bg-primary-100 outline-none ring-2 ring-primary-200;
}

.composer-mention-chip > span:first-child {
  @apply max-w-[15rem] truncate;
}

.composer-mention-remove {
  @apply text-base font-normal leading-none text-primary-500;
}

.composer-input {
  @apply min-w-[10rem] flex-1 border-0 bg-transparent py-2 px-0 text-[16px]
    leading-6 outline-none;
  color: var(--sl-text-primary);
  min-height: 2.5rem;
  max-height: var(--composer-max-height);
  resize: none;
  overflow-x: hidden;
  overflow-y: auto;
  align-self: flex-end;
}

.composer-input::placeholder {
  color: var(--sl-text-subtle);
}

.composer-action-btn {
  @apply flex h-[38px] w-[38px] shrink-0 items-center justify-center self-end rounded-full transition-colors;
  background: linear-gradient(#7c99f8 0%, #6384f4 100%);
  color: #fff;
}

.composer-action-btn:not(.composer-action-btn-stop, :disabled) {
  box-shadow: 0 1px 2px rgb(99 132 244 / 25%);
}

.composer-action-btn:hover:not(:disabled) {
  background: var(--sl-brand-strong);
}

.composer-action-btn-stop:not(:disabled) {
  background: var(--chat-stream-accent, #6384f4);
  color: var(--chat-stream-on-accent, #fff);
}

.composer-action-btn-stop:hover:not(:disabled) {
  background: var(--sl-brand-strong);
}

:global(:root[data-theme='dark'] .lens-chat-page) {
  --chat-heading-ink: #ececef;
  --chat-muted-ink: #9c9fa9;
  --chat-header-ink: #c6c8cf;
  --chat-header-edge: #3a3c44;
  --chat-header-hover: #26272c;
  --chat-sidebar-surface: #1b1c20;
  --chat-sidebar-shortcut-surface: #2c2e35;
  --chat-pane-surface: #222328;
  --chat-stream-accent: #849df7;
  --chat-stream-on-accent: #0f1530;
}

.composer.composer-offline {
  background: var(--sl-bg-sunken);
}

.composer-action-btn:disabled {
  background: #ebebee;
  color: #8d9099;
  cursor: not-allowed;
}

.composer-action-btn svg {
  @apply h-[15px] w-[15px];
}

:global(
  :root[data-theme='dark']
    .composer-action-btn:not(.composer-action-btn-stop, :disabled)
) {
  background: #849df7;
  color: #0f1530;
  box-shadow: none;
}

:global(
  :root[data-theme='dark']
    .composer-action-btn:not(.composer-action-btn-stop, :disabled):hover
) {
  background: var(--sl-brand-strong);
}

:global(:root[data-theme='dark'] .composer-action-btn:disabled) {
  background: #151619;
  color: #7c7f89;
}

.composer-file-input {
  display: none;
}

.composer-attach-btn {
  @apply flex h-8 w-8 shrink-0 items-center justify-center rounded-full
    border border-[#e4e4e7] bg-surface text-theme-muted transition-colors;
}

.composer-attach-btn:hover:not(:disabled) {
  @apply border-primary-300 text-primary-600;
}

.composer-attach-btn:disabled {
  @apply text-gray-300 cursor-not-allowed;
}

.composer-attach-btn svg {
  @apply h-[13px] w-[13px];
}

.composer-attachments {
  display: flex;
  grid-column: 1 / -1;
  max-height: min(8rem, 28dvh);
  flex-wrap: wrap;
  align-content: flex-start;
  align-items: flex-start;
  gap: 0.5rem;
  overflow: auto;
  overscroll-behavior: contain;
}

.composer-thumb {
  display: flex;
  min-width: 0;
  min-height: 40px;
  max-width: min(240px, 100%);
  align-items: center;
  gap: 8px;
  padding: 0 8px 0 6px;
  border: 1px solid var(--attachment-border, #e8e8ec);
  border-radius: 10px;
  background: var(--attachment-surface, #ececf0);
  color: var(--attachment-text, #43454c);
}

:global(:root[data-theme='dark'] .composer-thumb) {
  --attachment-border: #2e3036;
  --attachment-surface: #2c2e35;
  --attachment-text: #c6c8cf;
  --attachment-error: #f2806f;
  --attachment-error-bg: rgb(242 128 111 / 14%);
}

.composer-thumb.is-error {
  border-color: transparent;
  background: var(--attachment-error-bg, #fdeceb);
  color: var(--attachment-error, #b33e2e);
}

.composer-attachment-icon {
  display: grid;
  width: 26px;
  height: 26px;
  flex: none;
  place-items: center;
  overflow: hidden;
  border-radius: 8px;
}

.composer-attachment-icon img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.composer-attachment-info {
  min-width: 0;
  padding: 4px 0;
}

.composer-document-name {
  @apply block truncate text-xs font-medium;
  line-height: 1.2;
}

.composer-attachment-info small {
  display: block;
  color: var(--sl-text-muted);
  overflow-wrap: anywhere;
  font:
    400 10px/1.2 'JetBrains Mono',
    ui-monospace,
    monospace;
}

.composer-thumb-remove {
  @apply flex h-[22px] w-[22px] shrink-0 items-center justify-center rounded-lg;
}

.composer-thumb-remove:hover,
.composer-thumb-remove:focus-visible {
  background: var(--sl-bg-hover);
}

@media (max-width: 820px), (hover: none), (pointer: coarse) {
  .sidebar-collapse-btn,
  .composer-action-btn,
  .icon-btn,
  .composer-attach-btn,
  .composer-thumb-remove {
    @apply h-11 w-11;
  }

  .composer-thumb {
    min-height: 44px;
    padding-right: 0;
  }

  .composer-inline-toolbar :deep(.deep-thinking-toggle),
  .composer-inline-toolbar :deep(.citation-toggle) {
    min-height: 2.75rem;
    padding-top: 0.5rem;
    padding-bottom: 0.5rem;
  }

  .deliverable-action,
  .deliverable-action-btn,
  .retry-hint-btn {
    min-width: 44px;
    min-height: 44px;
  }

  .session-overflow {
    @apply opacity-100;
  }

  .composer-thumb-remove {
    top: 0;
    right: 0;
  }

  .message-actions {
    gap: 0.125rem;
    flex-wrap: nowrap;
  }

  .message-actions .icon-btn {
    @apply h-11 w-11;
  }
}

@media (max-width: 820px) {
  .lens-chat-page {
    position: fixed;
    top: var(--chat-viewport-offset-top, 0px);
    right: 0;
    bottom: auto;
    left: 0;
    width: 100%;
    height: var(--chat-viewport-height, 100dvh);
    overflow: hidden;
    overscroll-behavior: none;
  }

  .mobile-topbar {
    --chat-mobile-topbar-height: 56px;

    min-height: var(--chat-mobile-topbar-height);
    padding: 0.25rem 0.5rem;
    background: rgb(var(--sl-bg-surface-rgb) / 96%);
    border-color: var(--sl-border-soft);
  }

  .mobile-topbar .sidebar-collapse-btn {
    position: static;
    border-radius: 9999px;
    transform: none;
  }

  .mobile-topbar-panel {
    gap: 0;
    padding-inline-start: 0;
  }

  .mobile-topbar-panel .sidebar-collapse-btn svg {
    @apply h-4 w-4;
  }

  .mobile-topbar-panel .mobile-topbar-title {
    padding-inline-start: 4px;
  }

  .mobile-topbar-panel .mobile-topbar-title-text {
    font-size: 12.5px;
    font-weight: 600;
    letter-spacing: normal;
  }

  .mobile-topbar-title {
    align-items: center;
  }

  .mobile-topbar-title :deep(.assistant-switcher-header) {
    position: static;
    min-width: 0;
    max-width: 100%;
  }

  .mobile-topbar-title :deep(.assistant-switcher-panel-down) {
    inset: auto 0 0;
    width: auto;
    max-height: min(
      344px,
      calc(
        var(--chat-viewport-height, 100dvh) - env(safe-area-inset-top) -
          var(--chat-mobile-topbar-height)
      )
    );
    border-end-start-radius: 0;
    border-end-end-radius: 0;
    padding-bottom: env(safe-area-inset-bottom);
  }

  .mobile-topbar-title :deep(.assistant-switcher-header-trigger) {
    border-radius: 9999px;
  }

  .mobile-topbar-title :deep(.assistant-switcher-header-face),
  .mobile-topbar-title :deep(.assistant-switcher-header-detail) {
    padding-inline-start: 0;
  }

  .thread-scroll {
    scrollbar-gutter: auto;
    scrollbar-width: none;
  }

  .thread-scroll::-webkit-scrollbar {
    display: none;
  }

  .thread-scroll .thread {
    max-width: 844px;
    padding: 14px 12px max(9.5rem, var(--composer-clearance, 0px));
  }

  .message-avatar-assistant {
    width: 24px;
    height: 24px;
  }

  .message-body,
  .message-row-assistant .message-body {
    width: 100%;
  }

  .message-row-user .message-body {
    width: fit-content;
    max-width: 92%;
  }

  .message-card.user {
    padding: 9px 12px;
  }

  .message-card.user .message-text {
    font-size: 14px;
    line-height: 1.8;
  }

  .message-text,
  .live-text {
    font-size: 1rem;
    line-height: 1.625rem;
  }

  .message-time {
    display: none;
  }

  .message-actions {
    margin-top: 0.25rem;
    margin-left: -0.5rem;
  }

  .runtime-block-card,
  .runtime-artifact-card,
  .runtime-outcome-card {
    border-radius: 0.75rem;
    padding: 0.625rem 0.75rem;
    background: var(--sl-bg-canvas);
  }

  .runtime-progress-card {
    border: 0;
    border-radius: 0;
    background: transparent;
    padding: 0;
  }

  .runtime-progress-card > .runtime-progress-summary {
    min-height: 2.75rem;
    gap: 0.375rem;
    padding: 0;
    background: transparent;
  }

  .runtime-progress-live > .runtime-progress-summary {
    display: flex;
    min-height: 2.75rem;
  }

  .runtime-progress-summary .runtime-card-title,
  .runtime-progress-summary .runtime-progress-title {
    color: var(--sl-text-primary);
    font-size: 0.875rem;
    line-height: 1.25rem;
  }

  .runtime-progress-meta {
    font-size: 0.75rem;
    line-height: 1rem;
  }

  .runtime-progress-chevron {
    display: inline-flex;
    width: 2.75rem;
    height: 2.75rem;
    align-items: center;
    justify-content: center;
  }

  .runtime-progress-card[open] .runtime-progress-summary {
    margin-bottom: 0.25rem;
    padding-bottom: 0;
    border-bottom: 0;
  }

  .runtime-progress-body,
  .runtime-progress-content {
    margin-left: 0.5rem;
    border-top: 0;
    border-left: 1px solid var(--sl-border-default);
    padding: 0.125rem 0 0.25rem 0.75rem;
  }

  .runtime-progress-card.is-flat-plan > .runtime-progress-summary {
    margin-bottom: 0;
    gap: 0.5625rem;
    padding: 0.5625rem 0.75rem;
  }

  .is-flat-plan .runtime-progress-summary .runtime-progress-title {
    color: var(--sl-plan-text);
    font-size: 0.78125rem;
    line-height: 1.3;
  }

  .is-flat-plan .runtime-progress-summary .runtime-progress-meta {
    font-size: 0.6875rem;
    line-height: 1;
  }

  .live-status-card {
    padding: 0.25rem 0;
    border: 0;
    background: transparent;
  }

  .retry-hint {
    align-items: flex-start;
    flex-direction: column;
  }

  .message-attachments,
  .message-deliverables {
    width: 100%;
  }

  .message-document-card,
  .deliverable-card {
    max-width: 100%;
  }

  .main-shell .composer-wrap {
    position: absolute;
    top: auto;
    bottom: calc(10px + env(safe-area-inset-bottom));
    padding-right: 0.625rem;
    padding-bottom: 0;
    padding-left: 0.625rem;
    background: transparent;
    transform: none;
  }

  .composer-inner {
    max-width: 51.25rem;
  }

  .composer {
    gap: 0.375rem;
    min-height: 129px;
    padding: 16px 22px 12px;
    border-color: var(--sl-border-strong);
    border-radius: 1.75rem;
    box-shadow:
      0 10px 30px rgba(15, 23, 42, 0.12),
      0 2px 8px rgba(15, 23, 42, 0.06);
  }

  .composer:focus-within {
    @apply border-primary-400;
    box-shadow:
      0 0 0 3px rgba(43, 78, 230, 0.12),
      0 10px 30px rgba(15, 23, 42, 0.12),
      0 2px 8px rgba(15, 23, 42, 0.06);
  }

  .composer-input {
    min-height: 2.75rem;
    max-height: 8.75rem;
    padding: 0.625rem 0.25rem;
    line-height: 1.5rem;
  }

  .composer-mention-chip {
    min-height: 2rem;
  }

  .composer-attach-btn {
    border-color: transparent;
  }

  .composer-action-btn {
    height: 2.75rem;
    width: 2.75rem;
  }

  .archived-session-notice {
    bottom: calc(0.5rem + env(safe-area-inset-bottom));
    align-items: flex-start;
    flex-wrap: wrap;
    justify-content: flex-start;
    border-radius: 1rem;
  }

  .lens-chat-page .sidebar {
    width: min(86vw, 18rem);
    border-radius: 0;
  }

  .sidebar .side-scroll {
    padding-right: 0.5rem;
    padding-left: 0.5rem;
  }

  .sessions-list .session-item {
    border-radius: 0.625rem;
  }
}

.main-shell-empty,
.main-shell-empty .mobile-topbar {
  background: var(--chat-pane-surface, var(--sl-bg-surface));
}

.main-shell-empty::after {
  flex: 0 0 min(6dvh, 54px);
  content: '';
}

.main-shell-empty .thread-scroll {
  flex: 0 1 auto;
  margin-block-start: auto;
  scrollbar-gutter: auto;
}

.main-shell-empty .thread-scroll .thread {
  max-width: none;
  padding-bottom: 0;
}

@media (max-width: 480px) {
  .runtime-progress-card.is-flat-plan > .runtime-progress-summary {
    display: grid;
    grid-template-columns: 0.875rem minmax(0, 1fr) 0.875rem;
    row-gap: 0.1875rem;
    padding-block: 0.375rem;
  }

  .is-flat-plan .runtime-progress-meta {
    grid-column: 2;
    text-align: start;
    white-space: normal;
    overflow-wrap: anywhere;
  }

  .is-flat-plan .runtime-progress-chevron {
    grid-area: 1 / 3 / 3;
  }
}

.chat-welcome {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  justify-items: center;
  gap: 14px;
  padding: 26px 20px 38px;
  text-align: center;
  overflow-wrap: anywhere;
}

.chat-welcome-title {
  color: var(--chat-heading-ink);
  font-size: var(--empty-chat-title-size, 34px);
  font-weight: 600;
  line-height: 1.3;
}

.chat-welcome-description {
  display: var(--empty-chat-description-display, block);
  max-width: min(100%, 52ch);
  color: var(--chat-muted-ink);
  font-size: 14px;
  line-height: 1.7;
  letter-spacing: 0.07px;
}

.chat-welcome-assistant {
  display: inline-block;
  max-width: min(100%, 22ch);
  overflow: hidden;
  text-overflow: ellipsis;
  vertical-align: bottom;
  white-space: nowrap;
}

.main-shell-empty .composer-wrap.composer-wrap-empty {
  position: relative;
  inset: auto;
  flex: none;
  margin-block-end: auto;
  padding: 0 20px max(18px, env(safe-area-inset-bottom));
  background: transparent;
}

.composer-wrap-empty .composer-inner {
  max-width: 780px;
}

.composer-wrap-empty .composer {
  min-height: 149px;
  padding: 20px 22px 16px;
}

.composer-wrap-empty .composer-input {
  min-height: 64px;
  max-height: clamp(
    64px,
    calc(var(--chat-viewport-height, 100dvh) - 246px),
    var(--composer-max-height)
  );
  padding: 2px;
  font-size: 15px;
}

.composer-wrap-empty .disclaimer {
  margin-top: 14px;
}

.prompt-suggestions {
  position: absolute;
  inset: 100% 10px auto;
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
  pointer-events: auto;
}

.prompt-suggestion {
  min-height: 36px;
  max-width: 100%;
  padding: 6px 14px;
  border: 1px solid var(--sl-border-default);
  border-radius: 9999px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-secondary);
  font-size: 13px;
  line-height: 18px;
  overflow-wrap: anywhere;
}

.prompt-suggestion:hover,
.prompt-suggestion:focus-visible {
  border-color: var(--sl-border-strong);
  background: var(--sl-bg-hover);
  color: var(--sl-text-primary);
}

@media (max-width: 820px) {
  .main-shell-empty .composer-wrap.composer-wrap-empty {
    padding: 0 10px max(10px, env(safe-area-inset-bottom));
  }

  .composer-wrap-empty .composer-inner {
    max-width: 800px;
  }

  .composer-wrap-empty .composer {
    row-gap: 3px;
  }

  .prompt-suggestion {
    min-height: 44px;
  }
}

.visual-viewport-constrained .main-shell-empty::after,
.visual-viewport-constrained .prompt-suggestions {
  display: none;
}

.visual-viewport-constrained .chat-welcome {
  --empty-chat-title-size: 24px;
  --empty-chat-description-display: none;
  padding-block: 8px 16px;
}

@media (max-height: 420px) {
  .main-shell-empty::after {
    display: none;
  }

  .chat-welcome {
    --empty-chat-title-size: 24px;
    --empty-chat-description-display: none;
    padding-block: 8px 16px;
  }
}

@media (max-height: 600px), (max-width: 420px) and (max-height: 720px) {
  .prompt-suggestions {
    display: none;
  }
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@media (prefers-reduced-motion: reduce) {
  .session-activity-indicator svg,
  .runtime-progress-badge-spinner,
  .runtime-plan-status.is-in_progress,
  .runtime-activity-indicator.is-current {
    animation: none;
  }
}

.message-attachments {
  @apply mb-2 flex min-w-0 max-w-full flex-wrap justify-end gap-2;
}

.message-attachments :deep(.auth-image) {
  max-width: 220px;
  max-height: 220px;
  border: 1px solid #ebebee;
  border-radius: 0.625rem;
  object-fit: cover;
}

.message-document-card {
  @apply flex w-full min-w-0 max-w-[32.5rem] items-center gap-2.5
    rounded-[12px] border border-[#ebebee] bg-[#fcfcfc] px-3 py-3 text-left
    text-theme-secondary transition-colors;
}

.message-document-card:hover {
  @apply border-primary-300 bg-surface text-primary-700;
}

.message-document-icon {
  @apply flex h-[38px] w-[38px] shrink-0 items-center justify-center rounded-[9px]
    bg-[#eef3fd] text-[#2f62d6];
}

.message-document-meta {
  @apply flex min-w-0 flex-1 flex-col gap-0.5;
}

.message-document-meta strong {
  @apply truncate text-[13.5px] font-medium text-theme;
}

.message-document-meta small {
  @apply text-xs text-[#71717a];
}

.message-document-download {
  @apply shrink-0 text-[#a1a1aa];
}

.message-deliverables {
  @apply mt-3 flex flex-col gap-2;
}

.deliverable-card {
  @apply flex w-full max-w-[32.5rem] items-center gap-3 rounded-[12px] border
    border-[#e4e4e7] bg-surface py-3 pl-3.5 pr-3 text-left transition-all;
}

.deliverable-card:hover {
  @apply border-primary-300 shadow-soft;
}

.deliverable-file {
  @apply flex min-w-0 flex-1 items-center gap-3 text-left;
}

.deliverable-thumb {
  @apply flex h-[38px] w-[38px] shrink-0 items-center justify-center
    rounded-[9px] bg-[#eef3fd] text-[#2f62d6];
}

.deliverable-meta {
  @apply flex min-w-0 flex-1 flex-col gap-0.5;
}

.deliverable-name {
  @apply truncate text-[13.5px] font-medium text-theme;
}

.deliverable-sub {
  @apply text-xs text-[#71717a];
}

.deliverable-actions {
  @apply flex shrink-0 items-center gap-1;
}

.deliverable-action {
  @apply flex h-8 w-8 shrink-0 items-center justify-center rounded-lg
    text-theme-subtle transition-colors;
}

.deliverable-action:hover {
  @apply bg-primary-50 text-primary-600;
}

.deliverable-action-btn {
  @apply flex h-8 shrink-0 items-center gap-1.5 rounded-lg border
    border-[#e4e4e7] bg-surface px-3 text-[13px] font-medium
    text-theme-secondary transition-colors;
}

.deliverable-action-btn:hover {
  @apply border-primary-300 bg-primary-50 text-primary-700;
}

.deliverable-action-btn.is-primary {
  @apply border-transparent bg-ink-900 text-white;
}

.deliverable-action-btn.is-primary:hover {
  @apply bg-ink-700 text-white;
}

.disclaimer {
  margin-top: 8px;
  text-align: center;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--sl-text-subtle);
}

.sidebar-footer {
  @apply shrink-0 border-t border-transparent p-2;
}

@keyframes cursor-blink {
  0%,
  45% {
    opacity: 1;
  }
  46%,
  100% {
    opacity: 0;
  }
}

@keyframes typing-dot {
  0%,
  80%,
  100% {
    opacity: 0.35;
    transform: translateY(0);
  }
  40% {
    opacity: 1;
    transform: translateY(-2px);
  }
}

@media (max-width: 820px) {
  .sidebar {
    @apply fixed inset-y-0 left-0 z-30 -translate-x-full transition-transform duration-300;
    top: var(--chat-viewport-offset-top, 0px);
    width: min(86vw, 18rem);
    height: var(--chat-viewport-height, 100dvh);
    border-right: none;
    border-radius: 0 1rem 1rem 0;
  }

  .sidebar.sidebar-open {
    box-shadow: 0 8px 40px rgba(0, 0, 0, 0.18);
    transform: translateX(0);
  }

  .side-head {
    @apply px-3 pt-3 pb-2;
  }

  .sidebar-brand {
    height: 44px;
    padding-bottom: 0.5rem;
  }

  .side-scroll {
    @apply px-2;
  }

  .new-chat-btn {
    @apply h-11 py-3;
  }

  .sidebar-search {
    margin-top: 13px;
    margin-bottom: 8px;
  }

  .new-chat-btn span {
    @apply text-[15px];
  }

  .session-item,
  .session-select {
    min-height: 44px;
  }

  .session-filters {
    @apply gap-0;
  }

  .session-filters button {
    @apply min-h-11 flex-1 px-3 py-2 text-xs;
  }

  .main-shell {
    padding-top: env(safe-area-inset-top);
  }

  .composer-wrap {
    @apply px-4 pb-4;
  }
}

@media (min-width: 821px) {
  .chat-header {
    min-height: 56px;
    padding: 0 16px;
  }

  .chat-header-list {
    min-height: 48px;
  }

  .chat-header-description {
    margin-top: 1px;
    font-size: 11px;
    line-height: 1.2;
  }
}

@media (min-width: 821px) and (max-width: 1199px) {
  .chat-header-link-public {
    width: 30px;
    padding: 0;
  }

  .chat-header-link-public span {
    display: none;
  }
}

@media (pointer: coarse), (hover: none) {
  .chat-header-link {
    min-width: 44px;
    height: 44px;
  }
}

@media (max-width: 420px) {
  .composer-inline-toolbar :deep(.deep-thinking-toggle),
  .composer-inline-toolbar :deep(.citation-toggle) {
    width: 44px;
    justify-content: center;
    padding-inline: 0;
  }

  .composer-inline-toolbar :deep(.deep-thinking-toggle span),
  .composer-inline-toolbar :deep(.citation-toggle span) {
    display: none;
  }
}

:global(:root[data-theme='dark'] .lens-chat-page .sidebar) {
  background: var(--chat-sidebar-surface);
  border-right: 0;
}

:global(:root[data-theme='dark'] .new-chat-btn),
:global(:root[data-theme='dark'] .session-item-active) {
  background: rgba(120, 147, 255, 0.17);
  color: #a5b8ff;
}

:global(:root[data-theme='dark'] .mobile-topbar),
:global(:root[data-theme='dark'] .chat-header),
:global(:root[data-theme='dark'] .sidebar-footer) {
  border-color: transparent;
}
</style>
