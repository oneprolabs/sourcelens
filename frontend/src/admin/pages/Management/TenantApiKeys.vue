<template>
  <AdminLayout>
    <div class="admin-list-page tenant-api-keys-page">
      <section class="admin-list-surface">
        <div class="admin-page-heading">
          <div class="admin-heading-copy">
            <h1 ref="pageHeading" tabindex="-1">
              {{ t('management.tenantApiKeyTitle') }}
              <span
                v-if="!error && statusCounts.all > 0"
                class="admin-heading-count"
                >{{ statusCounts.all }}</span
              >
            </h1>
            <p>{{ t('management.tenantApiKeySubtitle') }}</p>
          </div>
          <BaseButton :disabled="mutating || createSaving" @click="openCreate"
            ><Plus :size="14" aria-hidden="true" />{{
              t('management.tenantApiKeyCreate')
            }}</BaseButton
          >
        </div>
        <ApiKeyRiskSummary v-if="!error" :summary="summary" />
        <div class="admin-list-panel">
          <form
            v-if="keys.length || hasFilters || loading"
            class="admin-list-toolbar"
            @submit.prevent="applyFilters"
          >
            <div
              class="admin-status-tabs"
              :aria-label="t('management.memberStatus')"
            >
              <button
                v-for="tab in keyStatusTabs"
                :key="tab.value"
                type="button"
                :aria-pressed="statusFilter === tab.value"
                @click="selectKeyStatus(tab.value)"
              >
                {{ t(tab.label) }}
                <small v-if="statusCounts[tab.countKey] != null">
                  {{ statusCounts[tab.countKey] }}
                </small>
              </button>
            </div>
            <div class="admin-toolbar-search platform-list-search">
              <Search :size="14" aria-hidden="true" />
              <input
                ref="searchField"
                v-model="searchInput"
                type="search"
                :aria-label="t('common.search')"
                :placeholder="t('management.tenantApiKeySearch')"
                @input="queueSearch"
              />
              <button
                v-if="searchInput"
                type="button"
                class="platform-list-search-clear"
                :aria-label="t('lensAdmin.datasourceSearch.clear')"
                @click="clearSearch"
              >
                <X :size="14" aria-hidden="true" />
              </button>
            </div>
            <BaseButton
              v-if="searchInput || statusFilter"
              variant="ghost"
              size="sm"
              @click="resetFilters"
              >{{ t('management.resetFilters') }}</BaseButton
            >
          </form>
          <ApiKeyBulkToolbar
            v-if="selectedKeys.length"
            :count="selectedKeys.length"
            :disabled="loading || mutating || !!bulkAction"
            @action="openBulk"
            @clear="clearBulkSelection"
          />

          <BaseLoading v-if="loading && !keys.length" />

          <div v-else-if="error" class="tenant-api-keys-error" role="alert">
            <div class="tenant-api-keys-error-content">
              <span class="tenant-api-keys-error-icon" aria-hidden="true">
                <AlertTriangle :size="22" />
              </span>
              <strong>
                {{ t('catalog.sectionUnavailableTitle') }}
              </strong>
              <p>{{ error }}</p>
              <BaseButton
                class="mt-1"
                type="button"
                size="md"
                @click="fetchKeys"
              >
                {{ t('management.memberRetry') }}
              </BaseButton>
            </div>
          </div>

          <div
            v-else-if="!keys.length && hasFilters"
            class="tenant-api-keys-empty"
            role="status"
          >
            <div>
              <span class="tenant-api-keys-empty-icon" aria-hidden="true">
                <Search :size="22" />
              </span>
              <strong>
                {{ t('management.memberNoResults') }}
              </strong>
              <p>
                {{
                  search
                    ? t('management.platformApiKeysNoResultsSearch', {
                        query: search
                      })
                    : t('management.platformApiKeysNoResults')
                }}
              </p>
              <BaseButton
                class="mt-1"
                type="button"
                size="md"
                variant="outline"
                @click="resetFilters"
              >
                {{ t('management.memberClearFilters') }}
              </BaseButton>
            </div>
          </div>

          <div
            v-else-if="!keys.length"
            class="tenant-api-keys-empty"
            role="status"
          >
            <div>
              <span class="tenant-api-keys-empty-icon" aria-hidden="true">
                <svg
                  viewBox="0 0 24 24"
                  width="22"
                  height="22"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="1.8"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                >
                  <circle cx="8" cy="15" r="4" />
                  <path d="m11 12 9-9M16 7l3 3" />
                </svg>
              </span>
              <strong>
                {{ t('management.apiKeyNoKeys') }}
              </strong>
              <p>
                {{ t('management.apiKeyNoKeysHint') }}
              </p>
              <BaseButton
                class="mt-1"
                size="md"
                :disabled="mutating || createSaving"
                @click="openCreate"
              >
                <Plus :size="14" aria-hidden="true" />
                {{ t('management.tenantApiKeyCreate') }}
              </BaseButton>
            </div>
          </div>

          <div v-else class="admin-list-table relative min-h-0">
            <table class="admin-key-desktop-table w-full divide-y divide-line">
              <colgroup>
                <col class="w-12" />
                <col class="w-[22%]" />
                <col class="tenant-api-key-secondary w-[14%]" />
                <col class="tenant-api-key-secondary w-[12%]" />
                <col class="w-[14%]" />
                <col class="w-[18%]" />
                <col class="w-[12%]" />
                <col class="w-[8%]" />
                <col class="w-14" />
              </colgroup>
              <thead class="sticky top-0 z-10 bg-surface-sunken">
                <tr>
                  <th class="table-head">
                    <input
                      type="checkbox"
                      :aria-label="t('management.apiKeyBulk.selectPage')"
                      :checked="allSelected"
                      :indeterminate="selectedKeys.length > 0 && !allSelected"
                      :disabled="loading || mutating || !!bulkAction"
                      class="h-4 w-4 rounded border-line text-brand-600"
                      @change="selectPage($event.target.checked)"
                    />
                  </th>
                  <th class="table-head">{{ t('management.apiKeyName') }}</th>
                  <th class="table-head tenant-api-key-secondary">
                    {{ t('management.apiKeyCreator') }}
                  </th>
                  <th class="table-head tenant-api-key-secondary">
                    {{ t('management.apiKeyScope') }}
                  </th>
                  <th class="table-head">{{ t('management.apiKeyExpiry') }}</th>
                  <th class="table-head">
                    {{ t('management.apiKeyLastUsed') }}
                  </th>
                  <th class="table-head">{{ t('management.memberStatus') }}</th>
                  <th class="table-head text-right">
                    {{ t('management.apiKeyInsights.calls7d') }}
                  </th>
                  <th class="table-head text-right">
                    <span class="sr-only">{{ t('common.actions') }}</span>
                  </th>
                </tr>
              </thead>
              <tbody class="divide-y divide-line bg-surface">
                <tr
                  v-for="key in keys"
                  :key="key.uuid"
                  class="cursor-pointer transition-colors hover:bg-line-soft"
                  :class="{ 'is-selected': selectedKeys.includes(key.uuid) }"
                  @click="openDetail(key)"
                >
                  <td class="px-4 py-3" @click.stop>
                    <input
                      v-model="selectedKeys"
                      type="checkbox"
                      :value="key.uuid"
                      :aria-label="
                        t('management.apiKeyBulk.selectKey', { name: key.name })
                      "
                      :disabled="loading || mutating || !!bulkAction"
                      class="h-4 w-4 rounded border-line text-brand-600"
                    />
                  </td>
                  <td class="px-4 py-3">
                    <div class="flex min-w-0 items-center gap-3">
                      <span class="admin-group-thumb"
                        ><KeyRound :size="16" aria-hidden="true"
                      /></span>
                      <div class="min-w-0">
                        <button
                          type="button"
                          class="tenant-api-key-name max-w-full truncate text-left text-sm font-medium text-ink-900 hover:text-brand-700"
                          :aria-label="`${t('management.apiKeyDetail')} — ${key.name}`"
                          :title="key.name"
                          @click.stop="openDetail(key)"
                        >
                          {{ key.name }}
                        </button>
                        <p class="member-email truncate">
                          {{ key.key_display || `${key.key_prefix}••••` }}
                        </p>
                      </div>
                    </div>
                  </td>
                  <td
                    class="tenant-api-key-secondary px-4 py-3 text-sm text-ink-600"
                  >
                    <span
                      class="tenant-api-key-creator"
                      :title="key.created_by || '—'"
                    >
                      {{ key.created_by || '—' }}
                    </span>
                  </td>
                  <td
                    class="tenant-api-key-secondary px-4 py-3 text-sm text-ink-600"
                  >
                    {{
                      key.scope === 'all'
                        ? t('management.apiKeyAllAssistants')
                        : t('management.apiKeySelectedAssistants', {
                            count: key.assistant_count
                          })
                    }}
                  </td>
                  <td class="px-4 py-3 text-sm text-ink-500">
                    <span
                      :title="dateTimeLabel(key.expires_at)"
                      :class="{ 'tenant-api-key-warning': key.expiring_soon }"
                      >{{ expiryLabel(key) }}</span
                    >
                  </td>
                  <td class="px-4 py-3 text-sm text-ink-500">
                    <div class="tenant-api-key-last-used">
                      <span
                        v-if="key.last_used_at || !key.unused"
                        class="tenant-api-key-last-used-date"
                        :title="dateTimeLabel(key.last_used_at)"
                      >
                        {{ lastUsedLabel(key.last_used_at) }}
                      </span>
                      <span v-if="key.unused" class="tenant-api-key-warning">{{
                        t(
                          `management.apiKeyInsights.${key.last_used_at ? 'longUnused' : 'neverUsed'}`
                        )
                      }}</span>
                    </div>
                  </td>
                  <td class="px-4 py-3">
                    <span class="admin-member-status">
                      <span
                        class="h-1.5 w-1.5 rounded-full"
                        :class="
                          key.status === 'active'
                            ? 'admin-status-active'
                            : key.status === 'expired'
                              ? 'admin-status-invited'
                              : key.status === 'revoked'
                                ? 'admin-status-locked'
                                : 'admin-status-disabled'
                        "
                      />{{ statusLabel(key.status) }}
                    </span>
                  </td>
                  <td class="px-4 py-3 text-right">
                    <span class="text-sm tabular-nums text-ink-700">{{
                      key.calls_7d ?? '—'
                    }}</span>
                  </td>
                  <td
                    class="tenant-api-key-actions px-4 py-3 text-right"
                    @click.stop
                  >
                    <RowActionMenu
                      compact
                      mobile-sheet
                      prototype-desktop
                      touch-targets
                      :label="`${t('common.moreActions')} — ${key.name}`"
                      :actions="rowActions(key)"
                      @select="handleRowAction($event, key)"
                    />
                  </td>
                </tr>
              </tbody>
            </table>
            <div class="admin-key-mobile-list">
              <article
                v-for="key in keys"
                :key="key.uuid"
                class="admin-group-card"
                :class="{ 'is-selected': selectedKeys.includes(key.uuid) }"
                @click="openDetail(key)"
              >
                <label class="tenant-api-key-card-selection" @click.stop>
                  <input
                    v-model="selectedKeys"
                    type="checkbox"
                    :value="key.uuid"
                    :disabled="loading || mutating || !!bulkAction"
                    :aria-label="
                      t('management.apiKeyBulk.selectKey', { name: key.name })
                    "
                  />
                </label>
                <button
                  type="button"
                  class="admin-group-card-heading"
                  :aria-label="`${t('management.apiKeyDetail')} — ${key.name}`"
                  @click.stop="openDetail(key)"
                >
                  <span class="admin-group-thumb"
                    ><KeyRound :size="16" aria-hidden="true" /></span
                  ><span class="min-w-0"
                    ><span class="block break-words text-sm font-semibold">{{
                      key.name
                    }}</span
                    ><span class="member-email block break-all">{{
                      key.key_display || `${key.key_prefix}••••`
                    }}</span></span
                  >
                </button>
                <dl>
                  <div
                    class="admin-group-card-meta admin-api-key-mobile-hidden"
                  >
                    <dt>{{ t('management.apiKeyCreator') }}</dt>
                    <dd>{{ key.created_by || '—' }}</dd>
                  </div>
                  <div class="admin-group-card-meta">
                    <dt>{{ t('management.apiKeyExpiry') }}</dt>
                    <dd>
                      <span
                        :title="dateTimeLabel(key.expires_at)"
                        :class="{ 'tenant-api-key-warning': key.expiring_soon }"
                        >{{ expiryLabel(key) }}</span
                      >
                    </dd>
                  </div>
                  <div class="admin-group-card-meta">
                    <dt>{{ t('management.apiKeyLastUsed') }}</dt>
                    <dd>
                      <span
                        v-if="key.last_used_at || !key.unused"
                        :title="dateTimeLabel(key.last_used_at)"
                        >{{ lastUsedLabel(key.last_used_at) }}</span
                      >
                      <span v-if="key.unused" class="tenant-api-key-warning">
                        {{
                          t(
                            `management.apiKeyInsights.${key.last_used_at ? 'longUnused' : 'neverUsed'}`
                          )
                        }}
                      </span>
                    </dd>
                  </div>
                  <div class="admin-group-card-meta">
                    <dt>{{ t('management.memberStatus') }}</dt>
                    <dd>
                      <span class="admin-member-status">
                        <span
                          class="h-1.5 w-1.5 rounded-full"
                          :class="
                            key.status === 'active'
                              ? 'admin-status-active'
                              : key.status === 'expired'
                                ? 'admin-status-invited'
                                : key.status === 'revoked'
                                  ? 'admin-status-locked'
                                  : 'admin-status-disabled'
                          "
                          aria-hidden="true"
                        />{{ statusLabel(key.status) }}
                      </span>
                    </dd>
                  </div>
                </dl>
                <div class="admin-group-card-actions" @click.stop>
                  <RowActionMenu
                    compact
                    mobile-sheet
                    prototype-desktop
                    touch-targets
                    :label="`${t('common.actions')} · ${key.name}`"
                    :actions="rowActions(key)"
                    @select="handleRowAction($event, key)"
                  />
                </div>
              </article>
            </div>
          </div>
          <PaginationBar
            prototype
            v-if="!loading && !error && totalCount"
            :page-size="pageSize"
            :current-page="currentPage"
            :total="totalCount"
            @update:page-size="changePageSize"
            @prev="changePage(-1)"
            @next="changePage(1)"
          />
        </div>
      </section>

      <ApiKeyBulkModal
        v-if="bulkAction"
        :action="bulkAction"
        :keys="bulkSelection"
        @updated="refreshAfterBulk"
        @close="closeBulk"
      />

      <ApiKeyDetailDrawer
        v-if="detailKey"
        :selected="detailKey"
        :revision="detailRevision"
        :busy="mutating || !!bulkAction"
        @close="detailKey = null"
        @action="handleRowAction"
      />

      <BaseModal
        :show="!!keyReview"
        :title="
          keyReview
            ? t(
                rotatingKey
                  ? 'management.apiKeyRotateConfirm'
                  : 'management.apiKeyRevokeConfirm',
                { name: keyReview.name }
              )
            : ''
        "
        description-id="tenant-key-review-description"
        :icon="rotatingKey ? RefreshCw : Trash2"
        :close-on-backdrop="!mutating"
        confirmation
        @close="closeKeyReview"
      >
        <p
          v-if="rotatingKey"
          id="tenant-key-review-description"
          class="confirmation-description"
        >
          {{
            t(
              keyReview.expired
                ? 'management.apiKeyRotateExpiredImpact'
                : 'management.apiKeyRotateImpact'
            )
          }}
        </p>
        <i18n-t
          v-else-if="keyReview"
          id="tenant-key-review-description"
          class="confirmation-description"
          keypath="management.apiKeyRevokeImpact"
          scope="global"
          tag="p"
        >
          <template #effect>
            <strong>{{ t('management.apiKeyRevokeEffect') }}</strong>
          </template>
          <template #calls>
            <strong>{{ n(keyReview.calls) }}</strong>
          </template>
        </i18n-t>
        <p v-if="keyReviewError" class="tenant-key-review-error" role="alert">
          {{ keyReviewError }}
        </p>
        <template #footer>
          <BaseButton
            variant="outline"
            :disabled="mutating"
            @click="closeKeyReview"
          >
            {{ t('common.cancel') }}
          </BaseButton>
          <BaseButton
            ref="keyConfirmButton"
            variant="danger"
            class="tenant-key-review-confirm"
            :disabled="loading"
            :loading="mutating"
            @click="confirmKeyAction"
          >
            {{
              t(
                rotatingKey
                  ? 'management.apiKeyRotate'
                  : 'management.apiKeyRevoke'
              )
            }}
          </BaseButton>
        </template>
      </BaseModal>

      <BaseDrawer
        :show="showCreate"
        :title="
          t(
            editingKey
              ? 'management.apiKeySettings'
              : 'management.tenantApiKeyCreate'
          )
        "
        :subtitle="editingKey ? '' : t('management.apiKeyCreateSubtitle')"
        width="5xl"
        panel-class="tenant-api-key-drawer tenant-api-key-flow-drawer"
        @close="closeCreate"
      >
        <form
          id="tenant-api-key-form"
          class="tenant-api-key-form"
          @submit.prevent="createKey"
        >
          <fieldset :disabled="createSaving">
            <label class="block">
              <span class="mb-1 block text-sm font-medium text-ink-700">
                {{ t('management.apiKeyNameLabel') }}
                <span class="text-danger-600">*</span>
              </span>
              <input
                ref="createNameInput"
                v-model="createForm.name"
                type="text"
                class="form-input"
                maxlength="150"
                :placeholder="t('management.apiKeyNamePlaceholder')"
                :aria-invalid="createErrorField === 'name' || undefined"
                :aria-describedby="
                  createErrorField === 'name'
                    ? 'tenant-api-key-name-error tenant-api-key-name-hint'
                    : 'tenant-api-key-name-hint'
                "
                @input="clearCreateFieldError('name')"
              />
              <span
                v-if="createErrorField === 'name'"
                id="tenant-api-key-name-error"
                class="tenant-api-key-field-error text-danger-700"
                role="alert"
                >{{ createError }}</span
              >
              <span
                id="tenant-api-key-name-hint"
                class="tenant-api-key-field-hint"
                >{{ t('management.apiKeyNameHint') }}</span
              >
            </label>

            <label class="block">
              <span class="mb-1 block text-sm font-medium text-ink-700">{{
                t('management.apiKeyPurpose')
              }}</span>
              <input
                v-model="createForm.description"
                type="text"
                class="form-input"
                maxlength="1000"
                :placeholder="t('management.apiKeyPurposePlaceholder')"
              />
            </label>

            <div>
              <span class="tenant-api-key-section-title">
                {{ t('management.apiKeyScope') }}
              </span>
              <div class="tenant-api-key-scope-options">
                <label
                  class="tenant-api-key-scope-option flex items-start gap-2 rounded-md border border-line p-3"
                >
                  <input
                    v-model="createForm.scope"
                    type="radio"
                    value="all"
                    class="mt-1 h-4 w-4 text-brand-600 focus:ring-brand-500"
                    @change="clearCreateFieldError('scope')"
                  />
                  <span>
                    <span class="block text-sm font-medium text-ink-800">
                      {{ t('management.apiKeyAllAssistants') }}
                    </span>
                    <span class="block text-xs text-ink-500">
                      {{ t('management.apiKeyAllAssistantsHint') }}
                    </span>
                  </span>
                </label>
                <label
                  class="tenant-api-key-scope-option flex items-start gap-2 rounded-md border border-line p-3"
                >
                  <input
                    ref="createScopeInput"
                    v-model="createForm.scope"
                    type="radio"
                    value="selected"
                    class="mt-1 h-4 w-4 text-brand-600 focus:ring-brand-500"
                    :aria-invalid="createErrorField === 'scope' || undefined"
                    :aria-describedby="
                      createErrorField === 'scope'
                        ? 'tenant-api-key-scope-error'
                        : undefined
                    "
                  />
                  <span>
                    <span class="block text-sm font-medium text-ink-800">
                      {{ t('management.apiKeySelectedAssistantsLabel') }}
                    </span>
                    <span class="block text-xs text-ink-500">
                      {{ t('management.apiKeySelectedAssistantsHint') }}
                    </span>
                  </span>
                </label>
              </div>
              <div v-if="createForm.scope === 'selected'" class="mt-2">
                <div
                  v-if="assistants.length"
                  class="tenant-api-key-scope-list"
                  role="group"
                  :aria-label="t('management.apiKeySelectedAssistantsLabel')"
                >
                  <label
                    v-for="assistant in assistants"
                    :key="assistant.uuid"
                    class="tenant-api-key-scope-chip"
                  >
                    <input
                      v-model="createForm.assistantUuids"
                      type="checkbox"
                      :value="assistant.uuid"
                      @change="clearCreateFieldError('scope')"
                    />
                    <span>{{ assistant.name }}</span>
                  </label>
                </div>
                <BaseLoading v-if="assistantLoading" />
                <div
                  v-else-if="assistantLoadFailed"
                  class="space-y-2 text-xs text-danger-700"
                  role="alert"
                >
                  <p>{{ t('management.apiKeyAssistantsFailed') }}</p>
                  <BaseButton
                    size="sm"
                    variant="outline"
                    @click="fetchAssistants"
                    >{{ t('common.refresh') }}</BaseButton
                  >
                </div>
                <p v-else-if="!assistants.length" class="text-xs text-ink-500">
                  {{ t('management.apiKeyNoAssistants') }}
                </p>
                <div
                  v-for="uuid in unavailableSelections"
                  :key="uuid"
                  class="flex items-center justify-between gap-2 text-xs text-ink-500"
                >
                  <span>{{
                    t('management.apiKeyInsights.unavailableAssistant')
                  }}</span>
                  <BaseButton
                    size="sm"
                    variant="outline"
                    @click="removeUnavailableSelection(uuid)"
                    >{{ t('management.apiKeyRemoveSelection') }}</BaseButton
                  >
                </div>
              </div>
              <ul
                v-else-if="assistants.length"
                class="tenant-api-key-scope-list tenant-api-key-scope-preview"
                :aria-label="t('management.apiKeyAllAssistants')"
              >
                <li
                  v-for="assistant in assistants.slice(0, scopePreviewLimit)"
                  :key="assistant.uuid"
                  class="tenant-api-key-scope-chip"
                >
                  {{ assistant.name }}
                </li>
                <li
                  v-if="assistants.length > scopePreviewLimit"
                  class="tenant-api-key-scope-chip"
                >
                  +{{ assistants.length - scopePreviewLimit }}
                </li>
              </ul>
              <p
                v-if="createErrorField === 'scope'"
                id="tenant-api-key-scope-error"
                class="tenant-api-key-field-error text-danger-700"
                role="alert"
              >
                {{ createError }}
              </p>
            </div>

            <label v-if="!editingKey" class="tenant-api-key-expiry-field block">
              <span class="mb-1 block text-sm font-medium text-ink-700">
                {{ t('management.apiKeyExpiry') }}
              </span>
              <BaseSelect
                v-model="createForm.expiresInDays"
                class="tenant-api-key-expiry"
              >
                <option value="30">{{ t('management.apiKeyDays30') }}</option>
                <option value="90">{{ t('management.apiKeyDays90') }}</option>
                <option value="365">{{ t('management.apiKeyDays365') }}</option>
                <option value="0">{{ t('management.apiKeyNever') }}</option>
              </BaseSelect>
              <span class="tenant-api-key-field-hint">{{
                t('management.apiKeyExpiryHint')
              }}</span>
            </label>

            <p
              v-if="createError && !createErrorField"
              ref="createAlert"
              class="text-sm text-danger-700"
              role="alert"
              tabindex="-1"
            >
              {{ createError }}
            </p>
          </fieldset>
        </form>
        <template #footer>
          <div class="flex gap-2">
            <BaseButton
              variant="primary"
              size="sm"
              type="submit"
              form="tenant-api-key-form"
              :loading="createSaving"
              :disabled="createSaving"
            >
              {{
                t(editingKey ? 'common.save' : 'management.apiKeyCreateButton')
              }}
            </BaseButton>
            <BaseButton
              variant="outline"
              size="sm"
              :disabled="createSaving"
              @click="closeCreate"
            >
              {{ t('common.cancel') }}
            </BaseButton>
          </div>
        </template>
      </BaseDrawer>

      <BaseDrawer
        :show="!!createdSecret"
        :title="
          t(
            secretRotated
              ? 'management.apiKeyRotated'
              : 'management.apiKeyCreatedTitle'
          )
        "
        :subtitle="secretName"
        width="5xl"
        panel-class="tenant-api-key-drawer tenant-api-key-flow-drawer"
        @close="closeSecret"
      >
        <div class="space-y-4">
          <div class="tenant-api-key-secret-warning" role="status">
            <AlertTriangle :size="16" aria-hidden="true" />
            <div>
              <strong>{{ t('management.apiKeySecretWarning') }}</strong>
              {{ t('management.apiKeyCreatedHint') }}
              <span v-if="secretRotated">{{
                t('management.apiKeyOldInvalid')
              }}</span>
            </div>
          </div>
          <div>
            <span class="tenant-api-key-secret-label">{{
              t('management.apiKeySecretLabel')
            }}</span>
            <div class="tenant-api-key-secret-value">
              <code class="font-mono">
                {{ createdSecret }}
              </code>
              <BaseButton
                variant="ghost"
                size="sm"
                :aria-label="t('management.apiKeyCopy')"
                @click="copySecret"
              >
                <Copy :size="14" aria-hidden="true" />
              </BaseButton>
            </div>
          </div>
          <div>
            <span class="tenant-api-key-section-title">{{
              t('management.apiKeyUsageTitle')
            }}</span>
            <p class="tenant-api-key-usage-hint">
              {{ t('management.apiKeyUsageHint') }}
            </p>
          </div>
        </div>
        <template #footer>
          <div class="flex">
            <BaseButton variant="primary" size="sm" @click="closeSecret">
              {{ t('management.apiKeySavedClose') }}
            </BaseButton>
          </div>
        </template>
      </BaseDrawer>
    </div>
  </AdminLayout>
</template>

<script setup>
import BaseSelect from '@/components/ui/BaseSelect.vue'
import {
  AlertTriangle,
  Copy,
  Eye,
  KeyRound,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Search,
  Settings2,
  Trash2,
  X
} from '@lucide/vue'
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref
} from 'vue'
import { useI18n } from 'vue-i18n'

import AdminLayout from '@/admin/layout/AdminLayout.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import ApiKeyBulkModal from './ApiKeyBulkModal.vue'
import ApiKeyBulkToolbar from './ApiKeyBulkToolbar.vue'
import ApiKeyDetailDrawer from './ApiKeyDetailDrawer.vue'
import ApiKeyRiskSummary from './ApiKeyRiskSummary.vue'
import {
  apiKeyExpiryLabel,
  apiKeyLastUsedLabel,
  dateTimeLabel
} from '@/admin/utils/apiKeyTime'
import {
  createTenantApiKey,
  getTenantApiKeys,
  revokeTenantApiKey,
  rotateTenantApiKey,
  updateTenantApiKey
} from '@/api/tenant'
import { listAssistants } from '@/api/lens'
import { useToast } from '@/composables/useToast'

const { n, t } = useI18n()
const { showSuccess, showError } = useToast()

const keys = ref([])
const assistants = ref([])
const assistantLoading = ref(false)
const assistantLoadFailed = ref(false)
let assistantRequest = 0
const loading = ref(false)
const error = ref('')
const pageHeading = ref(null)
const searchField = ref(null)
const searchInput = ref('')
const search = ref('')
const statusFilter = ref('')
const hasFilters = computed(() => Boolean(search.value || statusFilter.value))
const keyStatusTabs = [
  { value: '', label: 'management.statusAll', countKey: 'all' },
  { value: 'active', label: 'management.apiKeyActive', countKey: 'active' },
  {
    value: 'disabled',
    label: 'management.memberDisabled',
    countKey: 'disabled'
  },
  { value: 'expired', label: 'management.apiKeyExpired', countKey: 'expired' },
  { value: 'revoked', label: 'management.apiKeyRevoked', countKey: 'revoked' }
]
let searchTimer
function queueSearch() {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(applyFilters, 250)
}
onBeforeUnmount(() => {
  clearTimeout(searchTimer)
  keyRequest++
  assistantRequest++
})
const totalCount = ref(0)
const statusCounts = ref({})
const summary = ref(null)
const detailKey = ref(null)
const detailRevision = ref(0)
const currentPage = ref(1)
const pageSize = ref(20)
const mutating = ref(false)
const keyReview = ref(null)
const rotatingKey = computed(() => keyReview.value?.action === 'rotate')
const keyReviewError = ref('')
const keyConfirmButton = ref(null)
const selectedKeys = ref([])
const bulkAction = ref('')
const bulkSelection = ref([])
let bulkApplied = false
const allSelected = computed(
  () =>
    keys.value.length > 0 &&
    keys.value.every((key) => selectedKeys.value.includes(key.uuid))
)
let keyRequest = 0

const showCreate = ref(false)
const createSaving = ref(false)
const createError = ref('')
const createErrorField = ref('')
const createNameInput = ref(null)
const createScopeInput = ref(null)
const createAlert = ref(null)
const editingKey = ref(null)
const scopePreviewLimit = 5
const createForm = reactive({
  name: '',
  description: '',
  scope: 'all',
  assistantUuids: [],
  expiresInDays: '90'
})
const unavailableSelections = computed(() => {
  if (assistantLoading.value || assistantLoadFailed.value) return []
  const known = new Set(assistants.value.map((assistant) => assistant.uuid))
  return createForm.assistantUuids.filter((uuid) => !known.has(uuid))
})

function removeUnavailableSelection(uuid) {
  createForm.assistantUuids = createForm.assistantUuids.filter(
    (value) => value !== uuid
  )
}

const createdSecret = ref('')
const secretRotated = ref(false)
const secretName = ref('')

function selectPage(checked) {
  selectedKeys.value = checked
    ? keys.value.slice(0, 100).map((key) => key.uuid)
    : []
}

async function clearBulkSelection() {
  selectedKeys.value = []
  await nextTick()
  searchField.value?.focus()
}

function openBulk(action) {
  if (
    loading.value ||
    mutating.value ||
    bulkAction.value ||
    !['enable', 'disable', 'extend', 'revoke'].includes(action)
  )
    return
  bulkSelection.value = keys.value
    .filter((key) => selectedKeys.value.includes(key.uuid))
    .map((key) => ({ ...key }))
  if (bulkSelection.value.length) bulkAction.value = action
}

function refreshAfterBulk() {
  bulkApplied = true
  return fetchKeys()
}

async function closeBulk(refresh = false) {
  const restoreFocus = refresh || bulkApplied
  bulkApplied = false
  bulkAction.value = ''
  bulkSelection.value = []
  if (refresh) fetchKeys()
  if (restoreFocus) {
    await nextTick()
    if (document.activeElement === document.body) {
      const target = searchField.value || pageHeading.value
      target?.focus()
    }
  }
}

const statusLabels = computed(() => ({
  active: t('management.apiKeyActive'),
  disabled: t('management.memberDisabled'),
  expired: t('management.apiKeyExpired'),
  revoked: t('management.apiKeyRevoked')
}))

function statusLabel(value) {
  return statusLabels.value[value] || value
}

function expiryLabel(key, now = Date.now()) {
  return apiKeyExpiryLabel(key, t, now)
}

function lastUsedLabel(value, now = Date.now()) {
  return apiKeyLastUsedLabel(value, t, now)
}

function rowActions(key) {
  const actions = [
    { key: 'detail', label: t('common.viewDetails'), icon: Eye },
    {
      key: 'settings',
      label: t('management.apiKeySettings'),
      icon: Settings2,
      disabled:
        key.status === 'revoked' ||
        loading.value ||
        mutating.value ||
        !!bulkAction.value ||
        createSaving.value
    },
    {
      key: 'rotate',
      label: t('management.apiKeyRotate'),
      icon: RefreshCw,
      disabled:
        key.status === 'revoked' ||
        loading.value ||
        mutating.value ||
        !!bulkAction.value
    },
    {
      key: 'toggle',
      label:
        key.raw_status === 'disabled'
          ? t('management.enable')
          : t('management.disable'),
      icon: key.raw_status === 'disabled' ? Play : Pause,
      disabled:
        ['revoked', 'expired'].includes(key.status) ||
        loading.value ||
        mutating.value ||
        !!bulkAction.value
    },
    {
      key: 'revoke',
      label: t('management.apiKeyRevoke'),
      icon: Trash2,
      variant: 'danger',
      divider: true,
      disabled:
        key.status === 'revoked' ||
        loading.value ||
        mutating.value ||
        !!bulkAction.value
    }
  ]
  return actions
}

async function handleRowAction(action, key) {
  if (rowActions(key).find((item) => item.key === action)?.disabled) return
  if (action === 'detail') {
    // Let the menu restore its trigger before the drawer records focus.
    await nextTick()
    openDetail(key)
    return
  }
  if (action === 'settings') {
    await nextTick()
    openSettings(key)
    return
  }
  if (action === 'toggle') {
    await toggleKey(key)
    return
  }
  if (action === 'rotate' || action === 'revoke') {
    await nextTick()
    openKeyReview(action, key)
  }
}

async function fetchKeys() {
  const request = ++keyRequest
  selectedKeys.value = []
  loading.value = true
  error.value = ''
  try {
    const params = { page: currentPage.value, page_size: pageSize.value }
    if (search.value) params.search = search.value
    if (statusFilter.value) params.status = statusFilter.value
    const data = await getTenantApiKeys(params)
    if (request !== keyRequest) return
    keys.value = data?.results || []
    summary.value = data?.summary || null
    statusCounts.value = data?.status_counts || {}
    detailRevision.value++
    totalCount.value = data?.count ?? keys.value.length
    const lastPage = Math.max(1, Math.ceil(totalCount.value / pageSize.value))
    if (currentPage.value > lastPage) {
      currentPage.value = lastPage
      return fetchKeys()
    }
  } catch (err) {
    if (request !== keyRequest) return
    error.value =
      err?.response?.data?.detail || t('management.apiKeyLoadFailed')
  } finally {
    if (request === keyRequest) loading.value = false
  }
}

async function fetchAssistants() {
  const request = ++assistantRequest
  assistantLoading.value = true
  assistantLoadFailed.value = false
  assistants.value = []
  try {
    const result =
      (await listAssistants({
        managed: true,
        ...(editingKey.value ? { archived: 'all' } : {})
      })) || []
    if (request === assistantRequest) assistants.value = result
  } catch {
    if (request === assistantRequest) assistantLoadFailed.value = true
  } finally {
    if (request === assistantRequest) assistantLoading.value = false
  }
}

function selectKeyStatus(value) {
  statusFilter.value = value
  applyFilters()
}

function resetFilters() {
  searchInput.value = ''
  statusFilter.value = ''
  applyFilters()
}

function clearSearch() {
  searchInput.value = ''
  applyFilters()
}

function openDetail(key) {
  detailKey.value = { ...key }
}

function applyFilters() {
  clearTimeout(searchTimer)
  search.value = searchInput.value.trim()
  currentPage.value = 1
  fetchKeys()
}

function changePage(delta) {
  if (loading.value || bulkAction.value || mutating.value) return
  const next = currentPage.value + delta
  if (next < 1 || next > Math.ceil(totalCount.value / pageSize.value)) return
  currentPage.value = next
  fetchKeys()
}

function changePageSize(value) {
  pageSize.value = Number(value)
  applyFilters()
}

function openCreate() {
  if (createSaving.value || mutating.value) return
  editingKey.value = null
  createForm.name = ''
  createForm.description = ''
  createForm.scope = 'all'
  createForm.assistantUuids = []
  createForm.expiresInDays = '90'
  createError.value = ''
  createErrorField.value = ''
  showCreate.value = true
  fetchAssistants()
}

function openSettings(key) {
  if (createSaving.value || mutating.value || key.status === 'revoked') return
  editingKey.value = { uuid: key.uuid, updated_at: key.updated_at }
  createForm.name = key.name
  createForm.description = key.description || ''
  createForm.scope = key.scope
  createForm.assistantUuids = [...(key.assistant_uuids || [])]
  createError.value = ''
  createErrorField.value = ''
  detailKey.value = null
  showCreate.value = true
  fetchAssistants()
}

function closeCreate() {
  if (createSaving.value) return
  showCreate.value = false
  editingKey.value = null
}

function clearCreateFieldError(field) {
  if (createErrorField.value !== field) return
  createErrorField.value = ''
  createError.value = ''
}

function showCreateFieldError(field, message) {
  createErrorField.value = field
  createError.value = t(message)
  const target = field === 'name' ? createNameInput : createScopeInput
  nextTick(() => target.value?.focus())
}

async function createKey() {
  if (createSaving.value) return
  if (!createForm.name.trim()) {
    showCreateFieldError('name', 'management.apiKeyNameRequired')
    return
  }
  if (createForm.scope === 'selected' && !createForm.assistantUuids.length) {
    showCreateFieldError('scope', 'management.apiKeySelectAssistantRequired')
    return
  }
  createSaving.value = true
  createError.value = ''
  createErrorField.value = ''
  try {
    const payload = {
      name: createForm.name.trim(),
      description: createForm.description.trim(),
      scope: createForm.scope,
      assistant_uuids:
        createForm.scope === 'selected' ? [...createForm.assistantUuids] : []
    }
    if (editingKey.value) {
      await updateTenantApiKey(editingKey.value.uuid, {
        ...payload,
        updated_at: editingKey.value.updated_at
      })
      showCreate.value = false
      editingKey.value = null
      showSuccess(t('management.apiKeySettingsSaved'))
      await fetchKeys()
      return
    }
    const data = await createTenantApiKey({
      ...payload,
      expires_in_days: Number(createForm.expiresInDays)
    })
    showCreate.value = false
    createSaving.value = false
    // Let the form return focus to its opener before activating the result drawer.
    await nextTick()
    await nextTick()
    secretRotated.value = false
    secretName.value = createForm.name.trim()
    createdSecret.value = data.key
    detailKey.value = null
    showSuccess(t('management.apiKeyCreated'))
    await fetchKeys()
  } catch (err) {
    if (err?.response?.status === 409) {
      createError.value = t('management.apiKeySettingsConflict')
    } else if (err?.response?.data?.name === 'API_KEY_NAME_REQUIRED') {
      showCreateFieldError('name', 'management.apiKeyNameRequired')
    } else if (
      err?.response?.data?.assistant_uuids === 'INVALID_ASSISTANT_SCOPE'
    ) {
      showCreateFieldError('scope', 'management.apiKeySelectAssistantRequired')
    } else {
      createError.value = t('management.apiKeySaveFailed')
    }
  } finally {
    createSaving.value = false
  }
  if (createError.value && !createErrorField.value) {
    await nextTick()
    createAlert.value?.focus()
  }
}

async function toggleKey(key) {
  if (mutating.value || ['revoked', 'expired'].includes(key.status)) return
  const nextStatus = key.raw_status === 'disabled' ? 'active' : 'disabled'
  mutating.value = true
  try {
    await updateTenantApiKey(key.uuid, { status: nextStatus })
    showSuccess(t('management.apiKeySaved'))
    await fetchKeys()
  } catch {
    showError(t('management.apiKeySaveFailed'))
  } finally {
    mutating.value = false
  }
}

function openKeyReview(action, key) {
  if (
    mutating.value ||
    loading.value ||
    keyReview.value ||
    bulkAction.value ||
    key.status === 'revoked'
  )
    return
  keyReviewError.value = ''
  keyReview.value = {
    action,
    uuid: key.uuid,
    name: key.name,
    expired: key.status === 'expired',
    calls: key.calls_7d ?? 0
  }
}

function closeKeyReview() {
  if (!mutating.value) keyReview.value = null
}

async function confirmKeyAction() {
  const review = keyReview.value
  if (!review || mutating.value || loading.value) return
  const rotating = review.action === 'rotate'
  keyReviewError.value = ''
  mutating.value = true
  try {
    const data = rotating
      ? await rotateTenantApiKey(
          review.uuid,
          review.expired ? { expires_in_days: 90 } : {}
        )
      : await revokeTenantApiKey(review.uuid)
    keyReview.value = null
    detailKey.value = null
    if (rotating) {
      // Restore focus from the closing dialog and detail before recording the result drawer's opener.
      await nextTick()
      await nextTick()
      secretName.value = review.name
      secretRotated.value = true
      createdSecret.value = data.key
    }
    showSuccess(
      t(rotating ? 'management.apiKeyRotated' : 'management.apiKeyRevoked')
    )
    await fetchKeys()
    if (!rotating) await restoreKeyListFocus()
  } catch {
    keyReviewError.value = t(
      rotating
        ? 'management.apiKeyRotateFailed'
        : 'management.apiKeyRevokeFailed'
    )
  } finally {
    mutating.value = false
  }
  if (keyReviewError.value) {
    await nextTick()
    keyConfirmButton.value?.$el?.focus()
  }
}

async function restoreKeyListFocus(fromSecret = false) {
  await nextTick()
  const target = searchField.value || pageHeading.value
  const page = target?.ownerDocument
  const leavingSecret =
    fromSecret && page?.activeElement?.closest('.tenant-api-key-flow-drawer')
  if (page && (page.activeElement === page.body || leavingSecret))
    target.focus()
}

async function closeSecret() {
  createdSecret.value = ''
  secretName.value = ''
  await nextTick()
  await restoreKeyListFocus(true)
}

async function copySecret() {
  try {
    await navigator.clipboard.writeText(createdSecret.value)
    showSuccess(t('common.copied'))
  } catch {
    showError(t('common.error'))
  }
}

onMounted(() => {
  fetchKeys()
  fetchAssistants()
})
</script>

<style scoped>
:global(
  [aria-describedby='tenant-key-review-description'] .modal-confirmation-title
) {
  overflow-wrap: anywhere;
}
.tenant-key-review-error {
  margin-top: 10px;
  color: #ac382b;
  font-size: 13px;
}
:global(:root[data-theme='dark'] .tenant-key-review-error) {
  color: #f2806f;
}
.tenant-key-review-confirm {
  line-height: 1;
}
:global(
  :root[data-theme='dark'] .tenant-key-review-confirm[data-variant='danger']
) {
  border-color: transparent;
  background: #f2806f;
  color: #17181c;
}
:global(
  :root[data-theme='dark'] .tenant-key-review-confirm:hover:not(:disabled)
) {
  filter: brightness(1.08);
}

.tenant-api-keys-page .admin-key-desktop-table {
  min-width: 0;
}

.tenant-api-key-name:focus-visible {
  overflow-wrap: anywhere;
  white-space: normal;
}

.admin-key-desktop-table .admin-member-status {
  overflow-wrap: anywhere;
}

.admin-key-desktop-table .admin-member-status > span {
  flex-shrink: 0;
}

.tenant-api-key-creator {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tenant-api-key-last-used {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  min-width: 0;
}

.tenant-api-key-last-used-date {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tenant-api-key-last-used .tenant-api-key-warning {
  flex-shrink: 0;
}

.admin-key-desktop-table tbody tr.is-selected td {
  background: var(--sl-brand-soft);
}

.admin-key-desktop-table tbody tr.is-selected td:first-child {
  box-shadow: inset 2px 0 var(--sl-accent);
}

.tenant-api-key-actions {
  text-align: right;
}

.tenant-api-key-warning {
  display: inline-flex;
  height: 22px;
  align-items: center;
  padding: 0 10px;
  border-radius: 6px;
  background: #fff4de;
  color: #c27a0a;
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}

.admin-key-desktop-table .tenant-api-key-warning {
  height: auto;
  min-height: 22px;
  max-width: 100%;
  overflow-wrap: anywhere;
  white-space: normal;
}

:global(:root[data-theme='dark'] .tenant-api-key-warning) {
  background: rgb(239 176 76 / 0.14);
  color: #efb04c;
}

:global(:root[data-theme='dark'] .admin-key-desktop-table .admin-status-active),
:global(:root[data-theme='dark'] .admin-key-mobile-list .admin-status-active) {
  background: #49d39a;
}

:global(
  :root[data-theme='dark'] .admin-key-desktop-table .admin-status-invited
),
:global(:root[data-theme='dark'] .admin-key-mobile-list .admin-status-invited) {
  background: #efb04c;
}

:global(:root[data-theme='dark'] .admin-key-desktop-table .admin-status-locked),
:global(:root[data-theme='dark'] .admin-key-mobile-list .admin-status-locked) {
  background: #f2806f;
}

@media (min-width: 821px) and (max-width: 1100px) {
  .admin-key-desktop-table col:first-child {
    width: 32px;
  }

  .admin-key-desktop-table col:nth-child(2) {
    width: auto;
  }

  .admin-key-desktop-table col:nth-child(3) {
    width: 11%;
  }

  .admin-key-desktop-table col:nth-child(4) {
    width: 10%;
  }

  .admin-key-desktop-table col:nth-child(5) {
    width: 12%;
  }

  .admin-key-desktop-table col:nth-child(6) {
    width: 16%;
  }

  .admin-key-desktop-table col:last-child {
    width: 44px;
  }

  .tenant-api-keys-page .admin-key-desktop-table :is(th, td) {
    padding-inline: 6px;
    overflow-wrap: anywhere;
  }

  .admin-key-desktop-table td:nth-child(2) > div {
    gap: 8px;
  }

  .admin-key-desktop-table .admin-group-thumb {
    width: 30px;
    height: 30px;
  }

  .admin-key-desktop-table .tenant-api-key-warning {
    padding-inline: 6px;
  }
}

@media (min-width: 821px) and (max-width: 1000px) {
  .admin-key-desktop-table .tenant-api-key-secondary {
    display: none;
  }

  .admin-key-desktop-table col:nth-child(5) {
    width: 17%;
  }

  .admin-key-desktop-table col:nth-child(6) {
    width: 19%;
  }

  .admin-key-desktop-table col:nth-child(7) {
    width: 11%;
  }

  .admin-key-desktop-table col:nth-child(8) {
    width: 10%;
  }
}

@media (hover: hover) and (min-width: 821px) {
  .tenant-api-key-actions :deep(.row-action-menu) {
    opacity: 0;
    transition: opacity 120ms ease;
  }

  .admin-key-desktop-table tbody tr:hover :deep(.row-action-menu),
  .admin-key-desktop-table tbody tr:focus-within :deep(.row-action-menu),
  .tenant-api-key-actions :deep(.row-action-menu-open) {
    opacity: 1;
  }
}

@media (max-width: 820px) {
  .admin-list-toolbar {
    padding-block: 6px;
  }

  .admin-key-mobile-list .admin-group-card {
    padding-block: 10px;
  }

  .tenant-api-key-card-selection {
    position: absolute;
    top: 1px;
    right: 1px;
    display: grid;
    width: 44px;
    height: 44px;
    place-items: center;
  }

  .admin-group-card-heading {
    gap: 10px;
  }

  .admin-group-card-heading > span:last-child > span:first-child {
    font-size: 13px;
    line-height: 17px;
  }

  .admin-group-card-heading .member-email {
    line-height: 15px;
  }

  .admin-key-mobile-list .admin-group-thumb {
    width: 30px;
    height: 30px;
  }

  .admin-key-mobile-list .admin-group-card-meta {
    padding-top: 6px;
  }

  .admin-api-key-mobile-hidden {
    display: none;
  }

  .admin-group-card.is-selected {
    background: var(--sl-brand-soft);
    box-shadow: inset 2px 0 var(--sl-accent);
  }
}

.tenant-api-keys-empty {
  display: flex;
  justify-content: center;
  padding: 56px 20px;
  text-align: center;
}

.tenant-api-keys-empty > div {
  display: flex;
  max-width: 46ch;
  flex-direction: column;
  align-items: center;
  gap: 11px;
}

.tenant-api-keys-error {
  display: flex;
  justify-content: center;
  padding: 56px 20px;
  text-align: center;
}

.tenant-api-keys-error-content {
  display: flex;
  max-width: 46ch;
  flex-direction: column;
  align-items: center;
  gap: 11px;
}

.tenant-api-keys-error-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 22px;
  background: #fdeceb;
  color: #d4503f;
}

.tenant-api-keys-error-content p {
  margin: 0;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
}

.tenant-api-keys-empty-icon {
  display: grid;
  width: 44px;
  height: 44px;
  margin: 0 auto;
  place-items: center;
  border-radius: 50%;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-subtle);
}

.tenant-api-keys-empty strong,
.tenant-api-keys-error strong {
  display: block;
  margin: 0;
  color: var(--sl-text-primary);
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.015em;
  line-height: 1.4;
}

.tenant-api-keys-empty p {
  margin: 0;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
}

.tenant-api-keys-empty button,
.tenant-api-keys-error button {
  margin-top: 4px;
  padding-right: 18px;
  padding-left: 18px;
}

.tenant-api-keys-empty button[data-variant='outline'] {
  border-color: var(--sl-border-strong);
  background: var(--sl-bg-surface);
  color: var(--sl-text-secondary);
}

@media (max-width: 820px) {
  .tenant-api-keys-empty button,
  .tenant-api-keys-error button {
    height: 44px;
  }
}

:global(:root[data-theme='dark'] .tenant-api-keys-error-icon) {
  background: rgb(242 128 111 / 0.14);
  color: #f2806f;
}

:global(:root[data-theme='dark'] .tenant-api-keys-page .admin-group-thumb) {
  background: var(--sl-bg-hover);
}

:global(:root[data-theme='dark'] .tenant-api-key-drawer) {
  --sl-form-bg: var(--sl-bg-surface);
}

:global(:root[data-theme='dark'] .tenant-api-key-secret-warning) {
  background: rgb(239 176 76 / 14%);
  color: #efb04c;
}

:global(
  :root[data-theme='dark'] .tenant-api-key-expiry button[role='combobox']
) {
  border-color: var(--sl-border-strong);
}

.tenant-api-key-scope-options {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 10px;
}

.tenant-api-key-form fieldset > * + * {
  margin-top: 16px;
}

.tenant-api-key-form fieldset > label + label {
  margin-top: 14px;
}

.tenant-api-key-form fieldset > label > span:first-child {
  margin-bottom: 6px;
  font-size: 12px;
  line-height: 1.3;
}

:global(
  :root:has(.layout-admin) [role='dialog'] .tenant-api-key-form .form-input
) {
  height: 34px;
  padding: 0 10px;
}

.tenant-api-key-scope-option {
  gap: 11px;
  padding: 11px 13px;
  border-color: var(--sl-border-strong);
  border-radius: 18px;
  background: var(--sl-bg-surface);
  text-align: left;
  transition:
    border-color 120ms ease,
    background-color 120ms ease;
}

.tenant-api-key-scope-option:has(input:checked) {
  border-color: var(--sl-accent);
  background: var(--sl-brand-soft);
}

.tenant-api-key-scope-option span > span:first-child {
  font-size: 13px;
  line-height: 1.3;
}

.tenant-api-key-scope-option span > span:nth-child(2) {
  line-height: 1.5;
}

.tenant-api-key-scope-list {
  display: flex;
  flex-wrap: wrap;
  align-content: flex-start;
  gap: 6px;
}

.tenant-api-key-scope-preview {
  margin-top: 18px;
}

.tenant-api-key-form
  div:has(> .tenant-api-key-scope-preview)
  + .tenant-api-key-expiry-field {
  margin-top: 28px;
}

.tenant-api-key-scope-list[role='group'] {
  max-height: 160px;
  overflow: auto;
}

.tenant-api-key-scope-chip {
  display: flex;
  max-width: 100%;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: 999px;
  background: var(--sl-bg-hover);
  color: var(--sl-text-secondary);
  font-family: var(--admin-font-family);
  font-size: 12px;
  letter-spacing: 0.07px;
  line-height: 1.375;
  overflow-wrap: anywhere;
}

label.tenant-api-key-scope-chip {
  cursor: pointer;
  border-radius: 12px;
}

label.tenant-api-key-scope-chip:focus-within {
  outline: 2px solid var(--sl-brand-strong);
  outline-offset: -2px;
}

label.tenant-api-key-scope-chip:has(input:checked) {
  background: var(--sl-brand-soft);
  color: var(--sl-text-primary);
}

.tenant-api-key-scope-chip input {
  width: 14px;
  height: 14px;
  flex: none;
  border-color: var(--sl-border-strong);
  border-radius: 4px;
  color: var(--sl-brand-strong);
}

@media (max-width: 820px), (pointer: coarse) {
  label.tenant-api-key-scope-chip {
    min-width: 44px;
    min-height: 44px;
  }
}

.tenant-api-key-section-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  color: var(--sl-text-subtle);
  font-size: 10px;
  font-weight: 600;
  line-height: 1;
}

.tenant-api-key-section-title::after {
  content: '';
  flex: 1;
  height: 1px;
  background: var(--sl-border-default);
}

.tenant-api-key-field-hint {
  display: block;
  margin-top: 6px;
  color: var(--sl-text-subtle);
  font-size: 11.5px;
  line-height: 1.5;
}

.tenant-api-key-field-error {
  display: block;
  margin-top: 6px;
  font-size: 11.5px;
  line-height: 1.4;
}

.tenant-api-key-secret-warning {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid color-mix(in srgb, currentColor 22%, transparent);
  border-radius: 8px;
  background: #fff4de;
  color: #8b5300;
  font-size: 12.5px;
  line-height: 1.55;
}

.tenant-api-key-secret-warning svg {
  flex-shrink: 0;
  margin-top: 2px;
}

.tenant-api-key-secret-warning strong {
  font-weight: 600;
}

.tenant-api-key-secret-label {
  display: block;
  margin-bottom: 6px;
  color: var(--sl-text-secondary);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
}

.tenant-api-key-secret-value {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 34px;
  padding: 0 4px 0 10px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 8px;
  background: var(--sl-bg-surface);
}

.tenant-api-key-secret-value code {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
  color: var(--sl-text-primary);
  font-size: 12px;
  line-height: 1.4;
}

.tenant-api-key-secret-value button[data-ui-button] {
  flex: 0 0 28px;
  width: 28px;
  min-width: 28px;
  height: 28px;
  min-height: 28px;
  padding: 0;
  border-radius: 5px;
}

.tenant-api-key-usage-hint {
  color: var(--sl-text-subtle);
  font-size: 11.5px;
  line-height: 1.5;
}

.tenant-api-key-scope-option:hover {
  background: var(--sl-bg-hover);
}

.tenant-api-key-scope-option:has(input:checked) {
  border-color: var(--sl-accent);
  background: var(--sl-brand-soft);
}

.tenant-api-key-expiry {
  width: calc((100% - 14px) / 2);
}

.tenant-api-key-expiry :deep(button[role='combobox']) {
  height: 34px;
  padding: 0 10px;
  font-size: 13px;
}

:global(:root:has(.layout-admin) [data-drawer-panel].tenant-api-key-drawer) {
  width: 100%;
  max-width: 860px;
  border-radius: 0;
}

:global(.tenant-api-key-drawer [data-drawer-header]) {
  min-height: 68px;
  padding: 14px 18px;
}

:global(.tenant-api-key-drawer [data-drawer-header] h2) {
  font-size: 16px;
  line-height: 1.3;
}

:global(.tenant-api-key-drawer [data-drawer-header] p) {
  margin-top: 4px;
  font-size: 11px;
  line-height: 1.3;
}

:global(.tenant-api-key-drawer [data-drawer-body]) {
  padding: 16px 18px;
}

:global(.tenant-api-key-drawer [data-drawer-footer]) {
  padding: 12px 18px;
  background: var(--sl-bg-surface);
}

:global(.tenant-api-key-drawer [data-drawer-footer] [data-ui-button]) {
  border-radius: 8px;
}

@media (min-width: 821px) {
  :global(.tenant-api-key-flow-drawer[data-drawer-panel]) {
    border-left: 1px solid var(--sl-border-default);
  }

  :global(.tenant-api-key-drawer [data-drawer-footer] [data-ui-button]) {
    height: 34px;
    min-height: 34px;
    padding-right: 14px;
    padding-left: 14px;
  }
}

@media (max-width: 820px) {
  :global(
    :root:has(.layout-admin) [role='dialog'] .tenant-api-key-form .form-input
  ) {
    height: 42px;
  }

  .tenant-api-key-scope-options {
    grid-template-columns: 1fr;
  }

  .tenant-api-key-expiry {
    width: 100%;
  }

  .tenant-api-key-expiry :deep(button[role='combobox']) {
    height: 42px;
    font-size: 15px;
  }

  :global(.tenant-api-key-drawer [data-drawer-header]) {
    padding: 12px;
  }

  :global(.tenant-api-key-drawer [data-drawer-body]) {
    padding: 14px 12px;
  }

  :global(.tenant-api-key-drawer [data-drawer-footer]) {
    padding: 10px 12px;
  }

  :global(.tenant-api-key-drawer [data-drawer-footer] [data-ui-button]) {
    flex: 1;
  }

  :global(.tenant-api-key-flow-drawer [data-drawer-header]) {
    min-height: 0;
  }

  :global(.tenant-api-key-flow-drawer [data-drawer-footer]) {
    padding-block: 5px;
  }

  :global(.tenant-api-key-flow-drawer [data-drawer-footer] [data-ui-button]) {
    height: 44px;
    min-height: 44px;
  }

  .tenant-api-key-secret-value button[data-ui-button] {
    flex-basis: 44px;
    width: 44px;
    min-width: 44px;
    height: 44px;
    min-height: 44px;
  }
}
</style>
