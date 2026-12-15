<template>
  <AdminLayout>
    <div class="channels-page">
      <div v-if="isPlatform" class="channels-scope">
        <Shield :size="15" aria-hidden="true" />
        {{ t('notificationManagement.channels.platformScopeHint') }}
      </div>
      <header class="admin-page-heading">
        <div class="admin-heading-copy">
          <h1>
            {{ t('notificationManagement.channels.title') }}
            <span
              v-if="!loading && !loadError && list.length"
              class="admin-heading-count"
              >{{ list.length }}</span
            >
          </h1>
          <p>{{ t('notificationManagement.channels.subtitle') }}</p>
        </div>
        <div class="channels-actions">
          <BaseButton
            variant="ghost"
            size="sm"
            :loading="loading"
            :title="t('common.refresh')"
            @click="loadList()"
          >
            <RefreshCw :size="15" aria-hidden="true" /><span class="sr-only">{{
              t('common.refresh')
            }}</span>
          </BaseButton>
          <BaseButton
            class="channels-create"
            variant="primary"
            size="sm"
            @click="openAddModal"
          >
            <Plus :size="14" aria-hidden="true" />{{
              t('notificationManagement.channels.addChannel')
            }}
          </BaseButton>
        </div>
      </header>

      <BaseLoading v-if="loading" />
      <div v-else-if="loadError" class="channels-load-error">
        <ListResultState error :error-message="loadError" @retry="loadList()" />
      </div>
      <template v-else>
        <div v-if="list.length === 0" class="channels-empty">
          <span class="channels-empty-icon"
            ><Send :size="18" aria-hidden="true"
          /></span>
          <h2>{{ t('notificationManagement.channels.emptyTitle') }}</h2>
          <p>{{ t('notificationManagement.channels.emptyDescription') }}</p>
          <BaseButton variant="primary" size="sm" @click="openAddModal">
            <Plus :size="14" aria-hidden="true" />{{
              t('notificationManagement.channels.addChannel')
            }}
          </BaseButton>
        </div>
        <template v-else>
          <div class="channels-grid">
            <article
              v-for="row in pagedList"
              :key="row.uuid"
              class="channel-card"
            >
              <div class="channel-card-header">
                <span
                  class="channel-icon"
                  :class="{ 'is-email': row.channel_type === 'email' }"
                >
                  <Mail
                    v-if="row.channel_type === 'email'"
                    :size="16"
                    aria-hidden="true"
                  />
                  <Send v-else :size="16" aria-hidden="true" />
                </span>
                <div class="channel-identity">
                  <button
                    type="button"
                    class="channel-name"
                    :title="row.name"
                    @click="openEditModal(row)"
                  >
                    {{ row.name || '–' }}
                  </button>
                  <span>{{ channelTypeLabel(row.channel_type) }}</span>
                </div>
                <button
                  type="button"
                  role="switch"
                  class="channel-toggle"
                  :class="{ 'is-active': row.is_active }"
                  :aria-checked="!!row.is_active"
                  :aria-label="
                    t('notificationManagement.channels.isActive') +
                    ' — ' +
                    (row.name || channelTypeLabel(row.channel_type))
                  "
                  :aria-disabled="mutating"
                  @click="handleRowAction('toggle', row)"
                >
                  <span />
                </button>
                <RowActionMenu
                  mobile-sheet
                  :actions="rowActions"
                  :label="t('common.moreActions') + ' — ' + row.name"
                  @select="
                    (action, trigger) => handleRowAction(action, row, trigger)
                  "
                />
              </div>
              <div class="channel-meta">
                <span
                  class="channel-dot"
                  :class="{
                    'is-active':
                      row.last_delivery?.status === 'success' ||
                      (!row.last_delivery && row.is_active),
                    'is-failed': row.last_delivery?.status === 'failed'
                  }"
                />
                <span v-if="row.last_delivery">
                  {{
                    t(
                      row.last_delivery.status === 'success'
                        ? 'notificationManagement.channels.lastDeliverySuccess'
                        : 'notificationManagement.channels.lastDeliveryFailed'
                    )
                  }}
                  ·
                  {{
                    t('notificationManagement.channels.lastDeliveryAt', {
                      time: formatRelativeTime(
                        row.last_delivery.attempted_at,
                        locale
                      )
                    })
                  }}
                  <template v-if="!row.is_active">
                    ·
                    {{
                      t('notificationManagement.channels.inactive')
                    }}</template
                  >
                </span>
                <span v-else>{{
                  t(
                    row.is_active
                      ? 'catalog.enabled'
                      : 'notificationManagement.channels.inactive'
                  )
                }}</span>
              </div>
              <div class="channel-tools">
                <button
                  type="button"
                  :aria-disabled="mutating"
                  @click="handleRowAction('test', row)"
                >
                  <Send :size="13" aria-hidden="true" />{{
                    t('notificationManagement.channels.sendTest')
                  }}
                </button>
              </div>
            </article>
          </div>
          <PaginationBar
            prototype
            numbered
            v-model:page-size="pageSize"
            v-model:current-page="currentPage"
            :total="list.length"
            @page-size-change="handlePageSizeChange"
          />
        </template>
      </template>

      <BaseDrawer
        :show="showModal"
        :title="
          editingId
            ? t('notificationManagement.channels.editChannelTitle')
            : t('notificationManagement.channels.addChannelTitle')
        "
        panel-class="channel-form-drawer"
        @close="closeModal"
      >
        <form
          id="notification-channel-form"
          @submit.prevent="submitForm"
          class="channel-form space-y-3.5"
        >
          <p v-if="editingId" class="text-xs text-gray-500 mb-2">
            {{ t('notificationManagement.channels.editSaveHint') }}
          </p>
          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">{{
              t('notificationManagement.channels.name')
            }}</label>
            <input
              v-model="form.name"
              :aria-label="t('notificationManagement.channels.name')"
              type="text"
              required
              class="block w-full px-3 py-2 text-sm border border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500"
              :placeholder="
                t('notificationManagement.channels.namePlaceholder')
              "
            />
          </div>
          <div class="channel-form-row">
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">{{
                t('notificationManagement.channels.channelType')
              }}</label>
              <BaseSelect
                v-model="form.channel_type"
                :disabled="!!editingId"
                :aria-label="t('notificationManagement.channels.channelType')"
                required
              >
                <option
                  v-for="type in nativeTargetTypes"
                  :key="type"
                  :value="type"
                >
                  {{ channelTypeLabel(type) }}
                </option>
                <option v-if="form.channel_type === 'webhook'" value="webhook">
                  {{ t('notificationManagement.channels.typeWebhook') }}
                </option>
                <option value="email">
                  {{ t('notificationManagement.channels.typeEmail') }}
                </option>
              </BaseSelect>
            </div>
            <div
              v-if="
                isRobotTarget(form.channel_type) &&
                form.channel_type !== 'wecom'
              "
            >
              <label class="block text-sm font-medium text-gray-700 mb-1">{{
                t('notificationManagement.channels.signSecret')
              }}</label>
              <div class="channel-secret">
                <input
                  v-model="form.config.sign_secret"
                  :type="showSignSecret ? 'text' : 'password'"
                  autocomplete="off"
                  class="block w-full px-3 py-2 text-sm border border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500"
                  :placeholder="
                    t('notificationManagement.channels.signSecretPlaceholder')
                  "
                />
                <button
                  type="button"
                  class="channel-secret-toggle"
                  :aria-label="
                    t(
                      showSignSecret
                        ? 'notificationManagement.channels.hideSignSecret'
                        : 'notificationManagement.channels.showSignSecret'
                    )
                  "
                  :aria-pressed="showSignSecret"
                  @click="showSignSecret = !showSignSecret"
                >
                  <EyeOff v-if="showSignSecret" :size="16" aria-hidden="true" />
                  <Eye v-else :size="16" aria-hidden="true" />
                </button>
              </div>
              <p class="mt-1 text-xs text-gray-500">
                {{
                  editingId
                    ? t('notificationManagement.channels.signSecretEditHint')
                    : t('notificationManagement.channels.signSecretDesc')
                }}
              </p>
            </div>
          </div>
          <template v-if="isRobotTarget(form.channel_type)">
            <div v-if="form.channel_type === 'webhook'">
              <label class="block text-sm font-medium text-gray-700 mb-1">{{
                t('notificationManagement.channels.providerType')
              }}</label>
              <BaseSelect v-model="form.config.provider_type" required>
                <option value="feishu">{{ channelTypeLabel('feishu') }}</option>
                <option value="wecom">{{ channelTypeLabel('wecom') }}</option>
                <option value="wechat">{{ channelTypeLabel('wecom') }}</option>
              </BaseSelect>
            </div>
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">{{
                form.channel_type === 'webhook'
                  ? t('notificationManagement.channels.url')
                  : t('notificationManagement.channels.robotUrl')
              }}</label>
              <input
                v-model="form.config.url"
                :aria-label="
                  t(
                    form.channel_type === 'webhook'
                      ? 'notificationManagement.channels.url'
                      : 'notificationManagement.channels.robotUrl'
                  )
                "
                type="password"
                autocomplete="off"
                :placeholder="
                  form.config.url_configured
                    ? t('notificationManagement.channels.urlEditHint')
                    : targetUrlPlaceholder
                "
                :required="!form.config.url_configured"
                class="block w-full px-3 py-2 text-sm border border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500"
              />
            </div>
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">{{
                t('notificationManagement.channels.messagePrefix')
              }}</label>
              <input
                v-model="form.config.message_prefix"
                type="text"
                class="block w-full px-3 py-2 text-sm border border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500"
                :placeholder="
                  t('notificationManagement.channels.messagePrefixPlaceholder')
                "
              />
              <p class="mt-1 text-xs text-gray-500">
                {{ t('notificationManagement.channels.messagePrefixDesc') }}
              </p>
            </div>
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">{{
                t('notificationManagement.channels.language')
              }}</label>
              <BaseSelect v-model="form.config.language">
                <option value="zh-hans">
                  {{ t('notificationManagement.channels.languageZhHans') }}
                </option>
                <option value="en">
                  {{ t('notificationManagement.channels.languageEn') }}
                </option>
                <option value="es">
                  {{ t('notificationManagement.channels.languageEs') }}
                </option>
              </BaseSelect>
              <p class="mt-1 text-xs text-gray-500">
                {{
                  t(
                    isRobotTarget(form.channel_type) &&
                      form.channel_type !== 'webhook'
                      ? 'notificationManagement.channels.targetLanguageDesc'
                      : 'notificationManagement.channels.languageDesc'
                  )
                }}
              </p>
            </div>
            <div
              v-if="form.channel_type === 'webhook'"
              class="rounded-xl border border-gray-200 bg-gray-50/80 p-4"
            >
              <h3
                class="mb-3 flex items-center gap-2 text-sm font-semibold text-gray-700"
              >
                <svg
                  class="h-4 w-4 text-gray-500"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M12 6V4m0 2a2 2 0 100 4m0-4a2 2 0 110 4m-6 8a2 2 0 100-4m0 4a2 2 0 110-4m0 4v2m0-6V4m6 6v10m6-2a2 2 0 100-4m0 4a2 2 0 110-4m0 4v2m0-6V4"
                  />
                </svg>
                {{ t('notificationManagement.channels.mergeOptions') }}
              </h3>
              <div class="space-y-3">
                <div>
                  <label class="flex cursor-pointer items-center gap-3">
                    <BaseCheckbox v-model="form.config.merge_enabled" />
                    <span class="text-sm font-medium text-gray-700">{{
                      t('notificationManagement.channels.mergeEnabled')
                    }}</span>
                  </label>
                  <p class="mt-1.5 ml-7 text-xs text-gray-500">
                    {{ t('notificationManagement.channels.mergeEnabledDesc') }}
                  </p>
                </div>
                <div
                  v-if="form.config.merge_enabled"
                  class="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1"
                >
                  <div>
                    <label
                      class="block text-xs font-medium text-gray-600 mb-1"
                      >{{
                        t('notificationManagement.channels.mergeWindowMinutes')
                      }}</label
                    >
                    <input
                      v-model.number="form.config.merge_window_minutes"
                      type="number"
                      min="0"
                      max="1440"
                      class="block w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm shadow-sm focus:border-primary-500 focus:ring-1 focus:ring-primary-500"
                    />
                    <p class="mt-1 text-xs text-gray-500">
                      {{
                        t(
                          'notificationManagement.channels.mergeWindowMinutesDesc'
                        )
                      }}
                    </p>
                  </div>
                </div>
              </div>
            </div>
            <div
              v-if="form.channel_type === 'webhook'"
              class="rounded-xl border border-gray-200 bg-gray-50/80 p-4"
            >
              <h3
                class="mb-3 flex items-center gap-2 text-sm font-semibold text-gray-700"
              >
                <svg
                  class="h-4 w-4 text-gray-500"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M18.364 18.364A9 9 0 005.636 5.636m12.728 12.728A9 9 0 015.636 5.636m12.728 12.728L5.636 5.636"
                  />
                </svg>
                {{ t('notificationManagement.channels.silenceOptions') }}
              </h3>
              <div>
                <label class="block text-xs font-medium text-gray-600 mb-1">{{
                  t('notificationManagement.channels.silenceWindowMinutes')
                }}</label>
                <input
                  v-model.number="form.config.silence_window_minutes"
                  type="number"
                  min="0"
                  max="1440"
                  class="block w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm shadow-sm focus:border-primary-500 focus:ring-1 focus:ring-primary-500"
                />
                <p class="mt-1 text-xs text-gray-500">
                  {{
                    t(
                      'notificationManagement.channels.silenceWindowMinutesDesc'
                    )
                  }}
                </p>
              </div>
            </div>
          </template>
          <template v-if="form.channel_type === 'email'">
            <div class="rounded-xl border border-gray-200 bg-gray-50/80 p-4">
              <h3
                class="mb-3 flex items-center gap-2 text-sm font-semibold text-gray-700"
              >
                <svg
                  class="h-4 w-4 text-gray-500"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M3 8l7.89 5.26a2 2 0 002.22 0L21 8M5 19h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z"
                  />
                </svg>
                {{ t('notificationManagement.channels.smtpOptions') }}
              </h3>
              <div class="space-y-3">
                <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label
                      class="block text-xs font-medium text-gray-600 mb-1"
                      >{{
                        t('notificationManagement.channels.smtpHost')
                      }}</label
                    >
                    <input
                      v-model="form.config.smtp_host"
                      type="text"
                      class="block w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm shadow-sm focus:border-primary-500 focus:ring-1 focus:ring-primary-500"
                      placeholder="smtp.example.com"
                    />
                  </div>
                  <div>
                    <label
                      class="block text-xs font-medium text-gray-600 mb-1"
                      >{{
                        t('notificationManagement.channels.smtpPort')
                      }}</label
                    >
                    <input
                      v-model.number="form.config.smtp_port"
                      type="number"
                      min="1"
                      max="65535"
                      class="block w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm shadow-sm focus:border-primary-500 focus:ring-1 focus:ring-primary-500"
                      placeholder="587"
                    />
                  </div>
                </div>
                <label class="flex cursor-pointer items-center gap-3">
                  <BaseCheckbox v-model="form.config.use_tls" />
                  <span class="text-sm font-medium text-gray-700">{{
                    t('notificationManagement.channels.useTls')
                  }}</span>
                </label>
                <label class="flex cursor-pointer items-center gap-3">
                  <BaseCheckbox v-model="form.config.use_ssl" />
                  <span class="text-sm font-medium text-gray-700">{{
                    t('notificationManagement.channels.useSsl')
                  }}</span>
                </label>
                <div>
                  <label class="block text-sm font-medium text-gray-700 mb-1">{{
                    t('notificationManagement.channels.smtpUser')
                  }}</label>
                  <input
                    v-model="form.config.smtp_user"
                    type="text"
                    class="block w-full px-3 py-2 text-sm border border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500"
                  />
                </div>
                <div>
                  <label class="block text-sm font-medium text-gray-700 mb-1">{{
                    t('notificationManagement.channels.smtpPassword')
                  }}</label>
                  <input
                    v-model="form.config.smtp_password"
                    type="password"
                    autocomplete="new-password"
                    class="block w-full px-3 py-2 text-sm border border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500"
                    :placeholder="
                      editingId
                        ? t(
                            'notificationManagement.channels.smtpPasswordEditHint'
                          )
                        : ''
                    "
                  />
                  <p v-if="editingId" class="mt-1 text-xs text-gray-500">
                    {{
                      t('notificationManagement.channels.smtpPasswordEditHint')
                    }}
                  </p>
                </div>
                <div>
                  <label class="block text-sm font-medium text-gray-700 mb-1">{{
                    t('notificationManagement.channels.fromEmail')
                  }}</label>
                  <input
                    v-model="form.config.from_email"
                    type="email"
                    class="block w-full px-3 py-2 text-sm border border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500"
                    placeholder="noreply@example.com"
                  />
                </div>
                <div>
                  <label class="block text-sm font-medium text-gray-700 mb-1">{{
                    t('notificationManagement.channels.fromName')
                  }}</label>
                  <input
                    v-model="form.config.from_name"
                    type="text"
                    class="block w-full px-3 py-2 text-sm border border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500"
                    :placeholder="
                      t('notificationManagement.channels.fromNamePlaceholder')
                    "
                  />
                  <p class="mt-1 text-xs text-gray-500">
                    {{ t('notificationManagement.channels.fromNameDesc') }}
                  </p>
                </div>
                <div>
                  <label class="block text-sm font-medium text-gray-700 mb-1">{{
                    t('notificationManagement.channels.subjectPrefix')
                  }}</label>
                  <input
                    v-model="form.config.subject_prefix"
                    type="text"
                    class="block w-full px-3 py-2 text-sm border border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500"
                    :placeholder="
                      t(
                        'notificationManagement.channels.subjectPrefixPlaceholder'
                      )
                    "
                  />
                  <p class="mt-1 text-xs text-gray-500">
                    {{ t('notificationManagement.channels.subjectPrefixDesc') }}
                  </p>
                </div>
              </div>
              <label class="block text-sm font-medium text-gray-700">
                {{ t('notificationManagement.channels.automationRecipients') }}
                <input
                  :value="form.config.automation_recipients?.join(', ')"
                  type="text"
                  class="mt-1 block w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
                  @change="
                    form.config.automation_recipients = $event.target.value
                      .split(',')
                      .map((value) => value.trim())
                      .filter(Boolean)
                  "
                />
              </label>
            </div>
          </template>
          <div class="rounded-xl border border-gray-200 bg-gray-50/80 p-4">
            <h3
              class="mb-3 flex items-center gap-2 text-sm font-semibold text-gray-700"
            >
              <svg
                class="h-4 w-4 text-gray-500"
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
              {{ t('notificationManagement.channels.statusOptions') }}
            </h3>
            <div class="space-y-3">
              <div>
                <label class="flex cursor-pointer items-center gap-3">
                  <BaseCheckbox v-model="form.is_active" />
                  <span class="text-sm font-medium text-gray-700">{{
                    t('notificationManagement.channels.isActive')
                  }}</span>
                </label>
                <p class="mt-1.5 ml-7 text-xs text-gray-500">
                  {{ t('notificationManagement.channels.isActiveDesc') }}
                </p>
              </div>
            </div>
          </div>
        </form>
        <template #footer>
          <div
            class="channel-form-actions flex flex-wrap items-center justify-end gap-3"
          >
            <p
              v-if="formMessageKey"
              class="channel-form-feedback"
              :class="{ 'is-success': formMessageSuccess }"
              :role="formMessageSuccess ? 'status' : 'alert'"
            >
              {{ t(`notificationManagement.channels.${formMessageKey}`) }}
            </p>
            <BaseButton
              type="button"
              variant="outline"
              :loading="validating"
              :disabled="validationSuccess"
              @click="validateForm"
            >
              {{ t('notificationManagement.channels.validate') }}
            </BaseButton>
            <BaseButton type="button" variant="outline" @click="closeModal">
              {{ t('common.cancel') }}
            </BaseButton>
            <BaseButton
              type="submit"
              form="notification-channel-form"
              variant="primary"
              :loading="saving"
              :disabled="submitDisabled"
            >
              {{
                editingId
                  ? t('common.save')
                  : t('notificationManagement.channels.addChannel')
              }}
            </BaseButton>
          </div>
        </template>
      </BaseDrawer>

      <BaseModal
        :show="showDeleteConfirm"
        :title="t('notificationManagement.channels.delete')"
        @close="showDeleteConfirm = false"
      >
        <p class="channel-modal-copy text-sm text-gray-700 mb-4">
          {{ t('notificationManagement.channels.confirmDelete') }}
        </p>
        <div class="flex flex-wrap items-center justify-end gap-3">
          <BaseButton variant="outline" @click="showDeleteConfirm = false">
            {{ t('common.cancel') }}
          </BaseButton>
          <BaseButton
            variant="primary"
            :loading="deleting"
            class="bg-red-600 hover:bg-red-700"
            @click="doDelete"
          >
            {{ t('common.delete') }}
          </BaseButton>
        </div>
      </BaseModal>

      <BaseModal
        :show="showValidateEmailModal"
        :title="t('notificationManagement.channels.validateEmailDialogTitle')"
        @close="closeValidateEmailModal"
      >
        <p class="channel-modal-copy text-sm text-gray-700 mb-3">
          {{ t('notificationManagement.channels.validateEmailDialogDesc') }}
        </p>
        <div class="channel-form mb-4">
          <label class="block text-sm font-medium text-gray-700 mb-1">{{
            t('notificationManagement.channels.testRecipientEmail')
          }}</label>
          <input
            v-model="validateModalRecipient"
            type="email"
            class="block w-full px-3 py-2 text-sm border border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500"
            :placeholder="
              t('notificationManagement.channels.testRecipientEmailPlaceholder')
            "
          />
          <p class="mt-1 text-xs text-gray-500">
            {{ t('notificationManagement.channels.testRecipientEmailDesc') }}
          </p>
        </div>
        <div class="flex flex-wrap items-center justify-end gap-3">
          <BaseButton variant="outline" @click="closeValidateEmailModal">
            {{ t('common.cancel') }}
          </BaseButton>
          <BaseButton
            variant="primary"
            :loading="validating"
            @click="confirmValidateEmail"
          >
            {{ t('notificationManagement.channels.validate') }}
          </BaseButton>
        </div>
      </BaseModal>
    </div>
  </AdminLayout>
</template>

<script setup>
import BaseCheckbox from '@/components/ui/BaseCheckbox.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import {
  Eye,
  EyeOff,
  Mail,
  Pencil,
  Plus,
  Power,
  RefreshCw,
  Send,
  Shield,
  Trash2
} from '@lucide/vue'
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref,
  watch
} from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'

import { notificationsAdminApi } from '@/admin/api'
import {
  nativeTargetTypes,
  notificationTargetLabel,
  notificationTestFailureKey
} from '@/admin/utils/notificationTargets'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import { useToast } from '@/composables/useToast'
import { formatRelativeTime } from '@/utils/timezone'
import ListResultState from '@/pages/lens/components/ListResultState.vue'

const { t, locale } = useI18n()
const route = useRoute()
const isPlatform = computed(() => route.meta.console === 'platform')
const { showSuccess, showError } = useToast()

const loading = ref(false)
const loadError = ref('')
const mutating = ref(false)
const list = ref([])
const currentPage = ref(1)
const pageSize = ref(20)
const showModal = ref(false)
const showDeleteConfirm = ref(false)
const editingId = ref(null)
const saving = ref(false)
const validating = ref(false)
const deleting = ref(false)
const deleteTarget = ref(null)
const formMessageKey = ref('')
const formMessageSuccess = ref(false)
const validationSuccess = ref(false)
const showSignSecret = ref(false)
const showValidateEmailModal = ref(false)
const validateModalRecipient = ref('')
const isOpeningEdit = ref(false)

const defaultWebhookConfig = () => ({
  provider_type: 'feishu',
  url: '',
  message_prefix: '',
  language: 'zh-hans',
  sign_secret: '',
  merge_enabled: false,
  merge_window_minutes: 0,
  silence_window_minutes: 0
})
const defaultEmailConfig = () => ({
  smtp_host: '',
  smtp_port: 587,
  use_tls: true,
  use_ssl: false,
  smtp_user: '',
  smtp_password: '',
  from_email: '',
  from_name: '',
  subject_prefix: '',
  automation_recipients: []
})

const form = reactive({
  channel_type: 'feishu',
  name: '',
  is_active: true,
  config: defaultWebhookConfig()
})

const isRobotTarget = (type) =>
  type === 'webhook' || nativeTargetTypes.includes(type)
const targetUrlPlaceholder = computed(
  () =>
    ({
      feishu: 'https://open.feishu.cn/open-apis/bot/v2/hook/…',
      wecom: 'https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=…',
      dingtalk: 'https://oapi.dingtalk.com/robot/send?access_token=…'
    })[form.channel_type] || 'https://…'
)

function channelTypeLabel(type) {
  return notificationTargetLabel(type, t)
}

function normalizeConfig(rawConfig) {
  if (rawConfig && typeof rawConfig === 'object') {
    return { ...rawConfig }
  }
  if (typeof rawConfig === 'string' && rawConfig.trim()) {
    try {
      const parsed = JSON.parse(rawConfig)
      if (parsed && typeof parsed === 'object') {
        return parsed
      }
    } catch (e) {
      return {}
    }
  }
  return {}
}

const submitDisabled = computed(() => {
  return !validationSuccess.value
})

const totalPages = computed(() =>
  Math.max(1, Math.ceil(list.value.length / pageSize.value))
)

const pagedList = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return list.value.slice(start, start + pageSize.value)
})

const rowActions = computed(() => [
  {
    key: 'test',
    label: t('notificationManagement.channels.sendTest'),
    icon: Send,
    loading: mutating.value
  },
  {
    key: 'toggle',
    label: t('notificationManagement.channels.toggleActive'),
    icon: Power,
    loading: mutating.value
  },
  {
    key: 'edit',
    loading: mutating.value,
    label: t('common.edit'),
    icon: Pencil
  },
  {
    key: 'delete',
    loading: mutating.value,
    label: t('common.delete'),
    icon: Trash2,
    variant: 'danger',
    divider: true
  }
])

function handlePageSizeChange() {
  currentPage.value = 1
}

watch(
  () => [form.channel_type, form.config?.url, form.config?.sign_secret],
  () => {
    if (isRobotTarget(form.channel_type)) {
      validationSuccess.value = false
    }
  }
)

watch(
  () => form.config?.use_tls,
  (useTls) => {
    if (form.channel_type !== 'email') return
    if (useTls) {
      form.config.use_ssl = false
    }
  }
)

watch(
  () => form.config?.use_ssl,
  (useSsl) => {
    if (form.channel_type !== 'email') return
    if (useSsl) {
      form.config.use_tls = false
    }
  }
)

function robotConfig() {
  const config = {
    url: (form.config.url || '').trim(),
    message_prefix: (form.config.message_prefix || '').trim(),
    language: form.config.language || 'zh-hans',
    sign_secret: (form.config.sign_secret || '').trim() || undefined
  }
  if (form.channel_type === 'webhook') {
    Object.assign(config, {
      provider_type: form.config.provider_type || 'feishu',
      merge_enabled: !!form.config.merge_enabled,
      merge_window_minutes: Math.max(
        0,
        Math.min(1440, Number(form.config.merge_window_minutes) || 0)
      ),
      silence_window_minutes: Math.max(
        0,
        Math.min(1440, Number(form.config.silence_window_minutes) || 0)
      )
    })
  }
  return config
}

async function validateForm() {
  formMessageKey.value = ''
  if (isRobotTarget(form.channel_type)) {
    const url = (form.config.url || '').trim()
    if (!url && !form.config.url_configured) {
      formMessageKey.value = 'validateUrlRequired'
      formMessageSuccess.value = false
      return
    }
    try {
      if (url) new URL(url)
    } catch {
      formMessageKey.value = 'validateUrlInvalid'
      formMessageSuccess.value = false
      return
    }
  } else if (form.channel_type === 'email') {
    const host = (form.config.smtp_host || '').trim()
    if (!host) {
      formMessageKey.value = 'validateSmtpHostRequired'
      formMessageSuccess.value = false
      return
    }
    const from = (form.config.from_email || '').trim()
    if (!from) {
      formMessageKey.value = 'validateFromEmailRequired'
      formMessageSuccess.value = false
      return
    }
    const emailRe = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
    if (!emailRe.test(from)) {
      formMessageKey.value = 'validateFromEmailInvalid'
      formMessageSuccess.value = false
      return
    }
    showValidateEmailModal.value = true
    validateModalRecipient.value = ''
    return
  }
  validating.value = true
  try {
    const body = {
      channel_type: form.channel_type,
      config: isRobotTarget(form.channel_type)
        ? robotConfig()
        : {
            smtp_host: (form.config.smtp_host || '').trim(),
            smtp_port: Math.max(
              1,
              Math.min(65535, Number(form.config.smtp_port) || 587)
            ),
            use_tls: !!form.config.use_tls,
            use_ssl: !!form.config.use_ssl,
            smtp_user: (form.config.smtp_user || '').trim() || undefined,
            smtp_password:
              (form.config.smtp_password || '').trim() || undefined,
            from_email: (form.config.from_email || '').trim()
          }
    }
    if (editingId.value) body.channel_uuid = editingId.value
    await notificationsAdminApi.validateChannel(body)
    formMessageKey.value = 'validateSuccess'
    formMessageSuccess.value = true
    validationSuccess.value = true
  } catch (error) {
    formMessageKey.value = notificationTestFailureKey(error)
    formMessageSuccess.value = false
  } finally {
    validating.value = false
  }
}

function closeValidateEmailModal() {
  showValidateEmailModal.value = false
  validateModalRecipient.value = ''
}

async function confirmValidateEmail() {
  formMessageKey.value = ''
  const body = {
    channel_type: 'email',
    config: {
      smtp_host: (form.config.smtp_host || '').trim(),
      smtp_port: Math.max(
        1,
        Math.min(65535, Number(form.config.smtp_port) || 587)
      ),
      use_tls: !!form.config.use_tls,
      use_ssl: !!form.config.use_ssl,
      smtp_user: (form.config.smtp_user || '').trim() || undefined,
      smtp_password: (form.config.smtp_password || '').trim() || undefined,
      from_email: (form.config.from_email || '').trim()
    }
  }
  if (editingId.value) body.channel_uuid = editingId.value
  const to = (validateModalRecipient.value || '').trim()
  if (to) body.test_recipient = to
  validating.value = true
  try {
    await notificationsAdminApi.validateChannel(body)
    formMessageKey.value = 'validateSuccess'
    formMessageSuccess.value = true
    validationSuccess.value = true
    closeValidateEmailModal()
  } catch (error) {
    formMessageKey.value = notificationTestFailureKey(error)
    formMessageSuccess.value = false
    closeValidateEmailModal()
  } finally {
    validating.value = false
  }
}

function resetForm() {
  showSignSecret.value = false
  form.channel_type = 'feishu'
  form.name = ''
  form.is_active = true
  form.config = defaultWebhookConfig()
  editingId.value = null
  formMessageKey.value = ''
  formMessageSuccess.value = false
  validationSuccess.value = false
}

watch(
  () => form.channel_type,
  (type) => {
    if (isOpeningEdit.value) return
    showSignSecret.value = false
    validationSuccess.value = false
    if (type === 'email') {
      form.config = defaultEmailConfig()
    } else {
      form.config = defaultWebhookConfig()
    }
  }
)

watch(
  () => form.config,
  () => {
    if (isOpeningEdit.value) return
    validationSuccess.value = false
  },
  { deep: true }
)

function openAddModal() {
  resetForm()
  showModal.value = true
}

function openEditModal(row) {
  showSignSecret.value = false
  isOpeningEdit.value = true
  editingId.value = row.uuid
  form.channel_type = row.channel_type
  form.name = row.name || ''
  form.is_active = !!row.is_active
  const config = normalizeConfig(row.config)
  if (isRobotTarget(row.channel_type)) {
    const c = config
    form.config = {
      ...defaultWebhookConfig(),
      ...c,
      provider_type: c.provider_type || 'feishu',
      message_prefix: (c.message_prefix || '').trim(),
      language: c.language || 'zh-hans',
      sign_secret: (c.sign_secret || '').trim(),
      merge_window_minutes: c.merge_window_minutes ?? 0,
      silence_window_minutes: Math.max(
        0,
        Math.min(1440, Number(c.silence_window_minutes) ?? 0)
      )
    }
  } else if (row.channel_type === 'email') {
    const c = config
    form.config = {
      ...defaultEmailConfig(),
      ...c,
      smtp_port: c.smtp_port ?? 587,
      use_tls: c.use_tls !== false,
      use_ssl: c.use_ssl === true
    }
  } else {
    form.config = config
  }
  showModal.value = true
  nextTick(() => {
    isOpeningEdit.value = false
    validationSuccess.value = true
  })
}

function closeModal() {
  showModal.value = false
  resetForm()
}

let loadRequestId = 0
async function loadList({ background = false } = {}) {
  const requestId = ++loadRequestId
  loading.value = !background
  loadError.value = ''
  try {
    const data = await notificationsAdminApi.getChannels()
    if (requestId !== loadRequestId) return
    const rawList = Array.isArray(data)
      ? data
      : Array.isArray(data?.results)
        ? data.results
        : []
    list.value = rawList.map((row) => ({
      ...row,
      config: normalizeConfig(row?.config)
    }))
    currentPage.value = Math.min(currentPage.value, totalPages.value)
  } catch {
    if (requestId !== loadRequestId) return
    loadError.value = t('notificationManagement.loadFailed')
    list.value = []
  } finally {
    if (requestId === loadRequestId) loading.value = false
  }
}

async function submitForm() {
  saving.value = true
  formMessageKey.value = ''
  try {
    let config
    if (isRobotTarget(form.channel_type)) {
      config = robotConfig()
    } else if (form.channel_type === 'email') {
      config = {
        smtp_host: (form.config.smtp_host || '').trim(),
        smtp_port: Math.max(
          1,
          Math.min(65535, Number(form.config.smtp_port) || 587)
        ),
        use_tls: !!form.config.use_tls,
        use_ssl: !!form.config.use_ssl,
        smtp_user: (form.config.smtp_user || '').trim(),
        smtp_password: (form.config.smtp_password || '').trim(),
        from_email: (form.config.from_email || '').trim(),
        from_name: (form.config.from_name || '').trim(),
        subject_prefix: (form.config.subject_prefix || '').trim(),
        automation_recipients: form.config.automation_recipients || []
      }
    } else {
      config = form.config && typeof form.config === 'object' ? form.config : {}
    }
    const payload = {
      channel_type: form.channel_type,
      name: form.name.trim(),
      is_active: form.is_active,
      config
    }
    if (editingId.value) {
      await notificationsAdminApi.putChannel(editingId.value, payload)
      showSuccess(t('notificationManagement.channels.saveSuccess'))
    } else {
      await notificationsAdminApi.postChannel(payload)
      showSuccess(t('notificationManagement.channels.saveSuccess'))
    }
    closeModal()
    loadList()
  } catch {
    showError(t('notificationManagement.channels.saveFailed'))
  } finally {
    saving.value = false
  }
}

function confirmDelete(row) {
  deleteTarget.value = row
  showDeleteConfirm.value = true
}

async function handleRowAction(action, row, trigger) {
  if (mutating.value) return
  if (action === 'edit' || action === 'delete') {
    trigger?.focus()
    return action === 'edit' ? openEditModal(row) : confirmDelete(row)
  }
  mutating.value = true
  try {
    if (action === 'test') {
      const result = await notificationsAdminApi.testChannel(row.uuid)
      if (result.success) {
        showSuccess(t('notificationManagement.channels.testSent'))
      } else {
        const key = notificationTestFailureKey(result)
        showError(t(`notificationManagement.channels.${key}`))
      }
    } else if (action === 'toggle') {
      await notificationsAdminApi.putChannel(row.uuid, {
        is_active: !row.is_active
      })
      await loadList({ background: true })
    }
  } catch (error) {
    showError(
      action === 'test'
        ? t(
            `notificationManagement.channels.${notificationTestFailureKey(error)}`
          )
        : t('notificationManagement.channels.saveFailed')
    )
  } finally {
    if (action === 'test') await loadList({ background: true })
    mutating.value = false
  }
}

async function doDelete() {
  if (!deleteTarget.value) return
  deleting.value = true
  try {
    await notificationsAdminApi.deleteChannel(deleteTarget.value.uuid)
    showSuccess(t('common.success'))
    showDeleteConfirm.value = false
    deleteTarget.value = null
    loadList()
  } catch {
    showError(t('notificationManagement.channels.saveFailed'))
  } finally {
    deleting.value = false
  }
}

onMounted(() => {
  loadList()
})
onBeforeUnmount(() => {
  loadRequestId++
})
</script>

<style scoped>
.channel-form-row {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  align-items: start;
  gap: 14px;
}
.channel-form-row:has(> :only-child) {
  grid-template-columns: minmax(0, 1fr);
}
.channel-secret {
  position: relative;
}
.channel-secret input {
  padding-right: 42px;
}
.channel-secret-toggle {
  position: absolute;
  top: 0;
  right: 0;
  display: grid;
  width: 38px;
  height: 100%;
  place-items: center;
  color: var(--sl-text-muted);
}
.channel-secret-toggle:focus-visible {
  outline: 2px solid var(--sl-focus-ring, #6584f7);
  outline-offset: -3px;
  border-radius: 6px;
}
.channels-page {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 12px;
}
.channels-load-error {
  border: 1px solid var(--sl-border-default);
  border-radius: 10px;
  background: var(--sl-bg-surface);
}
.channels-actions {
  display: flex;
  flex: none;
  align-items: center;
  gap: 8px;
}
.channels-actions :deep(button[data-ui-button]) {
  height: 36px;
  min-width: 36px;
  border-radius: 999px;
}
.channels-actions :deep(button[data-variant='ghost']) {
  width: 36px;
  padding: 0;
}
.channels-actions :deep(.channels-create) {
  padding: 0 18px;
  border: 0;
  background: linear-gradient(180deg, #7c99f8, #6384f4);
  box-shadow: 0 1px 2px rgb(99 132 244 / 25%);
  font-size: 12.5px;
  font-weight: 600;
}
:global(:root:has(.layout-admin) [data-drawer-panel].channel-form-drawer) {
  width: 100%;
  max-width: 619px;
  border-radius: 0;
}
:global(.channel-form-drawer [data-drawer-header]) {
  min-height: 59px;
  padding: 10px 18px;
}
:global(.channel-form-drawer [data-drawer-body]) {
  padding: 16px 18px;
}
:global(.channel-form-drawer [data-drawer-footer]) {
  padding: 11px 18px;
  background: var(--sl-bg-surface);
}
:global(.channel-form-drawer .channel-form-actions) {
  justify-content: flex-start;
  gap: 8px;
}
.channel-form-feedback {
  flex: 1 1 100%;
  max-height: 20vh;
  overflow: auto;
  overflow-wrap: anywhere;
  color: #b91c1c;
  font-size: 12px;
  line-height: 1.5;
}
.channel-form-feedback.is-success {
  color: var(--sl-success);
}
:global(:root[data-theme='dark'] .channel-form-feedback) {
  color: #f28b8b;
}
:global(:root[data-theme='dark'] .channel-form-feedback.is-success) {
  color: #67d6a2;
}
:global(.channel-form-drawer .channel-form-actions [data-ui-button]) {
  min-height: 36px;
  height: auto;
  padding: 4px 16px;
  border-radius: 999px;
  line-height: 1.25;
}
#notification-channel-form > div > label,
.channel-form-row > div > label {
  margin-bottom: 6px;
  font-size: 12px;
  line-height: 1.3;
}
.channel-form input:not([type='checkbox']) {
  height: 34px;
  padding-block: 0;
  border-radius: 12px;
}
.channel-form :deep(.sl-dropdown-trigger) {
  border-radius: 12px;
}
:global(
  :root[data-theme='dark']
    :is(.channel-form-drawer, .channel-form)
    :is(.text-gray-700, .text-gray-600)
) {
  color: var(--sl-text-secondary);
}
:global(
  :root[data-theme='dark']
    :is(.channel-form-drawer, .channel-form)
    .text-gray-500
) {
  color: var(--sl-text-muted);
}
:global(
  :root[data-theme='dark']
    :is(.channel-form-drawer, .channel-form)
    :is(.bg-white, .bg-gray-50\/80)
) {
  background: var(--sl-bg-hover);
}
:global(
  :root[data-theme='dark']
    :is(.channel-form-drawer, .channel-form)
    :is(.border-gray-200, .border-gray-300)
) {
  border-color: var(--sl-border-default);
}
:global(
  :root[data-theme='dark'] :is(.channel-form-drawer, .channel-form) input
) {
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
}
:global(:root[data-theme='dark'] .channel-modal-copy) {
  color: var(--sl-text-secondary);
}
.channels-scope {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 16px;
  border: 1px solid #c5d7ff;
  border-radius: 14px;
  color: #386fe8;
  background: #eaf2ff;
  font-size: 12px;
}
.channels-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 300px), 1fr));
  gap: 12px;
}
.channel-card {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 10px;
  padding: 14px 16px;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.channel-card-header {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.channel-icon,
.channels-empty-icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 10px;
  color: #5e78f6;
  background: #eef2ff;
}
.channel-icon.is-email,
.channels-empty-icon {
  color: #8a8d9a;
  background: #ededf0;
}
.channel-identity {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
  gap: 0;
  overflow-wrap: anywhere;
  font-size: 12px;
  line-height: 1.2;
  color: var(--sl-text-muted, #8b8e9a);
}
.channel-name {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
  text-align: left;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.3;
  color: var(--sl-text-primary);
}
.channel-name:hover {
  color: #5e78f6;
}
.channel-toggle {
  position: relative;
  flex: none;
  width: 34px;
  height: 20px;
  border-radius: 20px;
  background: #dadbe1;
}
.channel-toggle.is-active {
  background: #6584f7;
}
.channel-toggle span {
  position: absolute;
  top: 2px;
  left: 2px;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: white;
  transition: transform 0.15s;
}
.channel-toggle.is-active span {
  transform: translateX(14px);
}
.channel-toggle:focus-visible {
  outline: 2px solid #6584f7;
  outline-offset: 2px;
}
.channel-toggle[aria-disabled='true'] {
  opacity: 0.5;
}
.channel-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 11.5px;
  line-height: 1.3;
  color: var(--sl-text-muted, #8b8e9a);
}
.channel-dot {
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #a7a8b1;
}
.channel-dot.is-active {
  background: #1fa56f;
}
.channel-dot.is-failed {
  background: var(--sl-danger, #dc4c4c);
}
.channel-tools button {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-height: 30px;
  padding: 0 13px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 20px;
  font-size: 12px;
}
.channel-tools button[aria-disabled='true'] {
  opacity: 0.5;
}
.channels-empty {
  display: flex;
  min-height: 294px;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 32px;
  text-align: center;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.channels-empty-icon {
  width: 44px;
  height: 44px;
  border-radius: 50%;
}
.channels-empty h2 {
  font-size: 14px;
  font-weight: 600;
}
.channels-empty p {
  max-width: 360px;
  font-size: 12px;
  line-height: 1.7;
  color: var(--sl-text-muted, #8b8e9a);
}
:global(:root[data-theme='dark'] .channels-scope) {
  border-color: rgba(127, 176, 245, 0.3);
  color: #7fb0f5;
  background: rgba(127, 176, 245, 0.14);
}
:global(:root[data-theme='dark'] .channel-icon) {
  color: #aebdfb;
  background: rgba(132, 157, 247, 0.15);
}
:global(:root[data-theme='dark'] .channel-icon.is-email),
:global(:root[data-theme='dark'] .channels-empty-icon) {
  color: #9c9fa9;
  background: #2c2e35;
}
@media (max-width: 820px) {
  .channels-page .admin-page-heading {
    gap: 10px;
    margin-bottom: -4px;
  }
  .channels-page .admin-heading-copy p {
    margin-top: 2px;
  }
  .channels-actions {
    width: 100%;
  }
  .channels-actions :deep(.channels-create) {
    flex: 1;
  }
  .channels-grid {
    grid-template-columns: 1fr;
  }
  .channel-card,
  .channels-empty {
    border-radius: 18px;
  }
  .channel-icon {
    width: 30px;
    height: 30px;
  }
  .channel-identity {
    gap: 2px;
    font-size: 10.5px;
  }
  .channel-name {
    font-size: 13px;
  }
  :global(:root:has(.layout-admin) [data-drawer-panel].channel-form-drawer) {
    max-width: none;
  }
  :global(.channel-form-drawer [data-drawer-header]) {
    min-height: 55px;
    padding: 5px 12px;
  }
  :global(.channel-form-drawer [data-drawer-body]) {
    padding: 14px 12px;
  }
  :global(.channel-form-drawer [data-drawer-footer]) {
    padding: 5px 12px;
  }
  .channel-form-row {
    grid-template-columns: minmax(0, 1fr);
  }
  .channel-form input:not([type='checkbox']) {
    height: 42px;
  }
}
@media (max-width: 820px), (any-pointer: coarse) {
  .channels-actions :deep(button[data-ui-button]),
  .channels-empty :deep(button[data-ui-button]),
  :global(.channel-form-drawer .channel-form-actions [data-ui-button]),
  :global(.channel-form-drawer [data-drawer-header] > button) {
    min-width: 44px;
    min-height: 44px;
  }
  :global(.channel-form-drawer .channel-form-actions [data-ui-button]) {
    padding-inline: 10px;
    white-space: normal;
  }
  :global(.channel-form-drawer [data-drawer-header] > button) {
    display: grid;
    place-items: center;
  }
  .channel-toggle {
    width: 44px;
    height: 44px;
    background-clip: content-box;
    padding: 12px 5px;
  }
  .channel-toggle span {
    top: 14px;
    left: 7px;
  }
  .channel-toggle,
  .channel-card-header > :deep(.row-action-menu) {
    margin-block: -5px;
  }
  .channel-tools button {
    position: relative;
  }
  .channel-tools button::after {
    position: absolute;
    inset: -8px -1px;
    content: '';
  }
}
@media (max-width: 820px) {
  .channel-toggle,
  .channel-card-header > :deep(.row-action-menu) {
    margin-block: -7px;
  }
}
</style>
