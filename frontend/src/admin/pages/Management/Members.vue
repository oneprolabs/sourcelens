<template>
  <AdminLayout>
    <div class="admin-list-page">
      <section class="admin-list-surface">
        <div class="admin-page-heading">
          <div class="admin-heading-copy">
            <h1>
              {{ t('management.userManagement') }}
              <span
                v-if="statusCounts.all || totalCount"
                class="admin-heading-count"
                >{{ statusCounts.all ?? totalCount }}</span
              >
            </h1>
            <p>{{ t('management.usersSubtitle') }}</p>
          </div>
          <BaseButton @click="openInvitation()">
            <Plus :size="14" aria-hidden="true" />{{ t('invitations.title') }}
          </BaseButton>
        </div>
        <div ref="memberListPanel" class="admin-list-panel">
          <form
            v-if="showToolbar"
            class="admin-list-toolbar member-list-toolbar"
            @submit.prevent="applyFilters"
          >
            <div
              class="admin-status-tabs"
              role="group"
              :aria-label="t('management.memberStatus')"
            >
              <button
                v-for="tab in statusTabs"
                :key="tab.value"
                type="button"
                :aria-pressed="statusFilter === tab.value"
                @click="selectStatus(tab.value)"
              >
                {{ t(tab.label) }}
                <small v-if="tab.value === ''">{{
                  statusCounts.all ?? totalCount
                }}</small>
                <small
                  v-else-if="tab.value === 'invited' && statusCounts.invited"
                  >{{ statusCounts.invited }}</small
                >
              </button>
            </div>
            <div class="admin-toolbar-search platform-list-search">
              <Search :size="14" aria-hidden="true" />
              <input
                ref="searchField"
                v-model="searchInput"
                type="search"
                :aria-label="t('common.search')"
                :placeholder="t('management.memberSearchPlaceholder')"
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
            <BaseSelect
              v-model="roleFilter"
              class="admin-filter-chip"
              :class="{ 'is-set': roleFilter }"
              :full-width="false"
              :menu-min-width="164"
              filter-menu
              :aria-label="t('management.roles')"
              @update:model-value="applyFilters"
            >
              <template #selected="{ option }"
                ><span class="admin-filter-label"
                  ><Plus v-if="!roleFilter" :size="12" aria-hidden="true" />{{
                    option?.label
                  }}</span
                ></template
              >
              <option value="">{{ t('management.roles') }}</option>
              <option value="tenant_admin">
                {{ t('management.tenantAdminRole') }}
              </option>
              <option value="member">{{ t('management.memberRole') }}</option>
            </BaseSelect>
            <BaseSelect
              v-model="groupFilter"
              class="admin-filter-chip member-group-filter"
              :class="{ 'is-set': groupFilter }"
              :full-width="false"
              :menu-min-width="264"
              filter-menu
              :aria-label="
                selectedGroupName
                  ? `${t('management.memberGroups')}: ${selectedGroupName}`
                  : t('management.memberGroups')
              "
              @update:model-value="applyFilters"
            >
              <template #selected="{ option }"
                ><span class="admin-filter-label"
                  ><Plus v-if="!groupFilter" :size="12" aria-hidden="true" />
                  <span class="truncate" :title="option?.label">{{
                    option?.label
                  }}</span></span
                ></template
              >
              <template #option="{ option }">
                <span class="block py-1.5 [overflow-wrap:anywhere]">{{
                  option.label
                }}</span>
              </template>
              <option value="">{{ t('management.memberGroups') }}</option>
              <option
                v-for="group in groups"
                :key="group.id"
                :value="String(group.id)"
              >
                {{ group.name }}
              </option>
            </BaseSelect>
            <BaseButton
              v-if="hasFilters"
              variant="ghost"
              size="sm"
              @click="resetFilters"
            >
              {{ t('management.resetFilters') }}
            </BaseButton>
          </form>

          <div
            v-if="selectedMembers.length"
            class="admin-bulk-toolbar member-bulk-toolbar"
          >
            <div class="member-bulk-count">
              <BaseButton
                variant="ghost"
                class="member-bulk-clear"
                :aria-label="t('common.clearSelection')"
                :title="t('common.clearSelection')"
                @click="clearBulkSelection"
              >
                <X :size="14" aria-hidden="true" />
              </BaseButton>
              <span role="status">{{
                t('common.selectedCount', { count: selectedMembers.length })
              }}</span>
            </div>
            <span class="member-bulk-separator" aria-hidden="true" />
            <BaseButton
              v-for="(icon, action) in bulkActions"
              :key="action"
              variant="outline"
              :disabled="loading"
              @click="openBulk(action)"
            >
              <component :is="icon" :size="13" aria-hidden="true" />
              {{ t(`management.memberBulk.toolbar.${action}`) }}
            </BaseButton>
            <BaseButton
              variant="danger-outline"
              :disabled="loading"
              @click="openDelete(selectedMembers)"
            >
              <Trash2 :size="13" aria-hidden="true" />
              {{ t('common.delete') }}
            </BaseButton>
          </div>

          <BaseLoading v-if="loading && !members.length && !error" />

          <div v-else-if="error && !showPageError" class="member-empty">
            <div>
              <span class="member-error-icon" aria-hidden="true">
                <AlertTriangle :size="22" />
              </span>
              <strong class="member-error-title">
                {{ t('catalog.sectionUnavailableTitle') }}
              </strong>
              <p class="member-error-detail" role="alert">{{ error }}</p>
              <BaseButton
                class="mt-3"
                :aria-busy="loading || undefined"
                @click="retryMembers"
              >
                {{ t('management.memberRetry') }}
              </BaseButton>
            </div>
          </div>

          <div v-else-if="!members.length" class="member-empty" role="status">
            <div>
              <span class="member-empty-icon" aria-hidden="true">
                <Search v-if="hasFilters" :size="22" />
                <Users v-else :size="22" />
              </span>
              <p class="member-empty-title">
                {{
                  t(
                    hasFilters
                      ? 'management.memberNoResults'
                      : 'management.noMembers'
                  )
                }}
              </p>
              <p class="member-empty-detail">
                {{
                  hasFilters
                    ? search
                      ? t('management.memberNoResultsSearch', { query: search })
                      : t('management.memberNoResultsDescription')
                    : t('management.noMembersHint')
                }}
              </p>
              <BaseButton
                v-if="hasFilters"
                variant="ghost"
                size="sm"
                @click="resetFilters"
              >
                {{ t('management.memberClearFilters') }}
              </BaseButton>
              <BaseButton
                v-else
                class="mt-3"
                size="sm"
                @click="openInvitation()"
              >
                <Plus :size="14" aria-hidden="true" />{{
                  t('invitations.title')
                }}
              </BaseButton>
            </div>
          </div>

          <div v-else class="admin-list-table relative min-h-0 min-w-0">
            <div class="member-mobile-list lg:hidden">
              <label
                class="flex min-h-11 cursor-pointer items-center gap-3 text-sm font-medium text-ink-700"
              >
                <input
                  type="checkbox"
                  :checked="allPageSelected"
                  :indeterminate="
                    selectedMembers.length > 0 && !allPageSelected
                  "
                  :disabled="loading"
                  class="h-4 w-4 rounded border-line text-brand-600"
                  @change="togglePageSelection"
                />
                {{ t('management.memberBulk.selectPage') }}
              </label>
              <MemberMobileCard
                v-for="member in members"
                :key="member.id"
                :member="member"
                :selected="selectedMembers.some((row) => row.id === member.id)"
                :disabled="loading"
                :role-label="roleLabel(member.role)"
                :status-label="statusLabel(member.status)"
                :last-login="formatLastLogin(member.last_login)"
                :actions="rowActions(member)"
                @select="toggleSelection(member)"
                @detail="openDetail(member)"
                @action="
                  (action, trigger) => handleRowAction(action, member, trigger)
                "
              />
            </div>
            <table
              class="member-desktop-table hidden w-full divide-y divide-line lg:table"
            >
              <colgroup>
                <col class="w-11" />
                <col />
                <col class="w-[106px]" />
                <col class="w-[114px]" />
                <col class="w-[114px]" />
                <col class="w-[124px]" />
                <col class="w-[114px]" />
                <col class="w-[66px]" />
              </colgroup>
              <thead class="sticky top-0 z-10 bg-surface-sunken">
                <tr>
                  <th class="table-head">
                    <input
                      type="checkbox"
                      :checked="allPageSelected"
                      :indeterminate="
                        selectedMembers.length > 0 && !allPageSelected
                      "
                      :disabled="loading"
                      :aria-label="t('management.memberBulk.selectPage')"
                      @change="togglePageSelection"
                    />
                  </th>
                  <th class="table-head">
                    {{ t('management.memberUser') }}
                  </th>
                  <th class="table-head">{{ t('management.roles') }}</th>
                  <th class="table-head">{{ t('management.memberGroups') }}</th>
                  <th class="table-head">{{ t('management.memberStatus') }}</th>
                  <th
                    class="table-head text-right"
                    :aria-sort="sortAria('runs_30d')"
                  >
                    <button
                      type="button"
                      class="member-sort"
                      @click="toggleSort('runs_30d')"
                    >
                      {{ t('management.memberRuns') }}
                      <component
                        :is="sortDirection === 'asc' ? ArrowUp : ArrowDown"
                        v-if="sortKey === 'runs_30d'"
                        :size="12"
                        aria-hidden="true"
                      />
                    </button>
                  </th>
                  <th class="table-head" :aria-sort="sortAria('login_age')">
                    <button
                      type="button"
                      class="member-sort"
                      @click="toggleSort('login_age')"
                    >
                      {{ t('management.memberLastLogin') }}
                      <component
                        :is="sortDirection === 'asc' ? ArrowUp : ArrowDown"
                        v-if="sortKey === 'login_age'"
                        :size="12"
                        aria-hidden="true"
                      />
                    </button>
                  </th>
                  <th class="table-head text-right">
                    <span class="sr-only">{{ t('common.actions') }}</span>
                  </th>
                </tr>
              </thead>
              <tbody class="divide-y divide-line bg-surface">
                <tr
                  v-for="member in members"
                  :key="member.id"
                  class="cursor-pointer transition-colors hover:bg-line-soft"
                  :class="{
                    'is-selected': selectedMembers.some(
                      (row) => row.id === member.id
                    )
                  }"
                  @click="openDetail(member)"
                >
                  <td class="px-4 py-3" @click.stop>
                    <input
                      type="checkbox"
                      :checked="
                        selectedMembers.some((row) => row.id === member.id)
                      "
                      :disabled="loading"
                      :aria-label="
                        t('common.selectRow', {
                          name: member.display_name || member.username
                        })
                      "
                      @change="toggleSelection(member)"
                    />
                  </td>
                  <td class="px-4 py-3">
                    <div
                      class="member-identity flex min-w-0 items-center gap-3"
                    >
                      <span
                        class="member-identity-avatar flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-full"
                      >
                        {{ initial(member) }}
                      </span>
                      <div class="min-w-0">
                        <button
                          type="button"
                          class="max-w-full truncate text-left text-sm font-medium text-ink-900"
                          @click.stop="openDetail(member)"
                        >
                          {{ member.display_name || member.username }}
                        </button>
                        <p
                          class="member-email truncate text-xs text-ink-500"
                          :title="member.email"
                        >
                          {{ member.email }}
                        </p>
                      </div>
                    </div>
                  </td>
                  <td class="px-4 py-3">
                    <span
                      class="admin-member-role"
                      :class="{ 'is-admin': member.role === 'tenant_admin' }"
                    >
                      {{ roleLabel(member.role) }}
                    </span>
                  </td>
                  <td class="px-4 py-3 text-sm text-ink-600">
                    <div
                      v-if="member.groups?.length"
                      class="member-group-summary"
                      :title="
                        member.groups.map((group) => group.name).join('、')
                      "
                    >
                      <span class="truncate">{{ member.groups[0].name }}</span>
                      <template v-if="member.groups.length > 1">
                        <span class="member-group-count" aria-hidden="true"
                          >+{{ member.groups.length - 1 }}</span
                        >
                        <span class="sr-only">{{
                          t('management.memberOtherGroups', {
                            count: member.groups.length - 1
                          })
                        }}</span>
                      </template>
                    </div>
                    <span v-else class="text-ink-400">—</span>
                  </td>
                  <td class="px-4 py-3">
                    <span class="admin-member-status">
                      <span
                        class="h-1.5 w-1.5 rounded-full"
                        :class="
                          member.status === 'active'
                            ? 'admin-status-active'
                            : member.status === 'locked'
                              ? 'admin-status-locked'
                              : member.status === 'disabled'
                                ? 'admin-status-disabled'
                                : 'admin-status-invited'
                        "
                      />
                      {{ statusLabel(member.status) }}
                    </span>
                  </td>
                  <td
                    class="px-4 py-3 text-right font-mono text-sm text-ink-700"
                  >
                    {{ member.runs_30d ?? 0 }}
                  </td>
                  <td class="px-4 py-3 text-sm text-ink-500">
                    <span :title="dateTimeLabel(member.last_login)">
                      {{ formatLastLogin(member.last_login) }}
                    </span>
                  </td>
                  <td
                    class="member-row-actions px-4 py-3 text-right"
                    @click.stop
                  >
                    <RowActionMenu
                      :actions="rowActions(member)"
                      compact
                      @select="
                        (action, trigger) =>
                          handleRowAction(action, member, trigger)
                      "
                    />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <div v-if="showPageError" class="member-page-error">
            <p role="alert">
              {{ t('management.memberPageFailed', { page: currentPage }) }}
            </p>
            <BaseButton
              variant="outline"
              size="sm"
              :aria-busy="loading || undefined"
              @click="retryMembers"
            >
              {{ t('management.memberRetry') }}
            </BaseButton>
          </div>
          <PaginationBar
            prototype
            numbered
            v-if="!error || showPageError"
            class="member-list-pagination admin-list-pagination flex-shrink-0"
            :page-size="pageSize"
            :current-page="currentPage"
            :total="totalCount"
            @update:page-size="handlePageSizeChange"
            @update:current-page="goToPage"
          />
        </div>
      </section>

      <BaseDrawer
        :show="!!detailMember"
        :title="detailMember?.display_name || detailMember?.username || ''"
        :subtitle="detailMember?.email || ''"
        width="5xl"
        panel-class="member-detail-drawer"
        @close="detailMember = null"
      >
        <template #tabs>
          <div
            class="member-detail-tabs"
            role="tablist"
            :aria-label="t('management.memberDetailTabs')"
          >
            <button
              v-for="value in detailTabs"
              :key="value"
              type="button"
              role="tab"
              :id="`member-detail-tab-${value}`"
              :aria-selected="detailTab === value"
              :aria-controls="`member-detail-panel-${value}`"
              :tabindex="detailTab === value ? 0 : -1"
              :ref="(element) => setDetailTabRef(value, element)"
              @click="selectDetailTab(value)"
              @keydown="handleDetailTabKeydown($event, value)"
            >
              {{
                t(
                  `management.memberTab${value[0].toUpperCase()}${value.slice(1)}`
                )
              }}
            </button>
          </div>
        </template>
        <div
          v-if="detailMember"
          v-show="detailTab === 'usage'"
          class="member-detail-content"
          role="tabpanel"
          id="member-detail-panel-usage"
          aria-labelledby="member-detail-tab-usage"
          tabindex="0"
        >
          <MemberUsagePanel
            v-if="detailTab === 'usage'"
            :member-id="detailMember.id"
          />
        </div>
        <div
          v-if="detailMember"
          v-show="detailTab === 'login'"
          class="member-detail-content"
          role="tabpanel"
          id="member-detail-panel-login"
          aria-labelledby="member-detail-tab-login"
          tabindex="0"
        >
          <div class="member-login-unavailable" role="status">
            <p>{{ t('management.memberLoginHistoryUnavailable') }}</p>
          </div>
        </div>
        <div
          v-if="detailMember"
          v-show="detailTab === 'overview'"
          class="member-detail-content"
          role="tabpanel"
          id="member-detail-panel-overview"
          aria-labelledby="member-detail-tab-overview"
          tabindex="0"
        >
          <div
            v-if="detailMember.status === 'locked'"
            class="space-y-3 rounded-md border border-danger-100 bg-danger-50 p-3"
          >
            <p class="text-sm text-danger-700">
              {{
                t('management.memberLockReason', {
                  time: formatLockTime(detailMember.locked_until)
                })
              }}
            </p>
            <BaseButton
              variant="outline"
              :loading="unlockingMember === detailMember.id"
              :disabled="unlockingMember !== null"
              @click="unlockMember(detailMember)"
            >
              {{ t('management.unlockMember') }}
            </BaseButton>
          </div>
          <section class="member-detail-section">
            <h3>{{ t('management.memberBasicInfo') }}</h3>
            <dl class="member-detail-kv">
              <dt>{{ t('management.memberDetailName') }}</dt>
              <dd>{{ detailMember.display_name || detailMember.username }}</dd>
              <dt>{{ t('invitations.email') }}</dt>
              <dd>{{ detailMember.email || '—' }}</dd>
              <dt>{{ t('management.memberStatus') }}</dt>
              <dd>
                <span class="admin-member-status">
                  <span
                    class="h-1.5 w-1.5 rounded-full"
                    :class="
                      detailMember.status === 'active'
                        ? 'admin-status-active'
                        : detailMember.status === 'locked'
                          ? 'admin-status-locked'
                          : detailMember.status === 'disabled'
                            ? 'admin-status-disabled'
                            : 'admin-status-invited'
                    "
                  />{{ statusLabel(detailMember.status) }}
                </span>
              </dd>
              <dt>{{ t('management.memberLastLogin') }}</dt>
              <dd>
                {{
                  detailMember.last_login
                    ? dateTimeLabel(detailMember.last_login)
                    : t('management.memberNever')
                }}
              </dd>
              <dt>{{ t('management.dateJoined') }}</dt>
              <dd>{{ formatDate(detailMember.date_joined) }}</dd>
              <dt>{{ t('management.memberRuns') }}</dt>
              <dd>{{ detailMember.runs_30d ?? 0 }}</dd>
            </dl>
          </section>

          <section class="member-detail-section">
            <h3>
              {{ t('management.memberRoleGroups') }}
            </h3>
            <div class="member-detail-fields">
              <label class="block">
                <span class="mb-1 block text-sm font-medium text-ink-700">
                  {{ t('management.roles') }}
                </span>
                <BaseSelect v-model="detailForm.role">
                  <option value="tenant_admin">
                    {{ t('management.tenantAdminRole') }}
                  </option>
                  <option value="member">
                    {{ t('management.memberRole') }}
                  </option>
                </BaseSelect>
                <span class="mt-1 block text-xs text-ink-500">
                  {{ t('management.memberRoleHint') }}
                </span>
              </label>
              <div>
                <span class="mb-1 block text-sm font-medium text-ink-700">
                  {{ t('management.memberGroups') }}
                </span>
                <div
                  v-if="groups.length"
                  class="member-detail-groups max-h-40 space-y-2 overflow-y-auto rounded-md border border-line bg-surface-sunken p-3"
                >
                  <label
                    v-for="group in groups"
                    :key="group.id"
                    class="flex items-center gap-2 text-sm text-ink-700"
                  >
                    <input
                      v-model="detailForm.groupIds"
                      type="checkbox"
                      :value="group.id"
                      class="h-4 w-4 shrink-0 rounded border-line text-brand-600 focus:ring-brand-500"
                    />
                    <span class="min-w-0 [overflow-wrap:anywhere]">{{
                      group.name
                    }}</span>
                  </label>
                </div>
                <p v-else class="text-sm text-ink-500">
                  {{ t('management.noGroups') }}
                </p>
              </div>
            </div>
            <label class="block">
              <span class="mb-1 block text-sm font-medium text-ink-700">
                {{ t('management.memberStatus') }}
              </span>
              <BaseSelect
                v-model="detailForm.status"
                :disabled="
                  detailMember.is_self ||
                  detailMember.status === 'invited' ||
                  detailMember.requires_invitation
                "
              >
                <option
                  v-if="detailMember.status === 'invited'"
                  value="invited"
                >
                  {{ t('management.memberInvited') }}
                </option>
                <option value="active">
                  {{ t('management.memberActive') }}
                </option>
                <option value="disabled">
                  {{ t('management.memberDisabled') }}
                </option>
              </BaseSelect>
              <span
                v-if="
                  detailMember.status === 'invited' ||
                  detailMember.requires_invitation
                "
                class="mt-1 block text-xs text-ink-500"
              >
                {{ t('invitations.activationRequired') }}
              </span>
              <span
                v-if="detailMember.is_self"
                class="mt-1 block text-xs text-ink-500"
              >
                {{ t('management.cannotDisableSelf') }}
              </span>
            </label>
          </section>

          <p v-if="detailError" class="text-sm text-danger-700">
            {{ detailError }}
          </p>
        </div>

        <template #footer>
          <div class="member-detail-footer">
            <BaseButton
              variant="primary"
              size="sm"
              :loading="detailSaving"
              :disabled="detailSaving"
              @click="saveDetail"
            >
              {{ t('common.save') }}
            </BaseButton>
            <BaseButton
              variant="outline"
              size="sm"
              :disabled="detailSaving"
              @click="detailMember = null"
            >
              {{ t('common.cancel') }}
            </BaseButton>
          </div>
        </template>
      </BaseDrawer>
    </div>
    <BaseModal
      :show="!!disableTarget"
      :title="t('management.disableMemberTitle')"
      @close="closeDisableDialog"
    >
      <p class="text-sm text-ink-700">
        {{ t('management.disableMemberKeysHint') }}
      </p>
      <p v-if="disableError" class="mt-3 text-sm text-danger-700">
        {{ disableError }}
      </p>
      <template #footer>
        <div class="flex flex-wrap justify-end gap-2">
          <BaseButton
            variant="outline"
            :disabled="disableSaving"
            @click="closeDisableDialog"
          >
            {{ t('common.cancel') }}
          </BaseButton>
          <BaseButton
            variant="outline"
            :disabled="disableSaving"
            @click="confirmDisable(false)"
          >
            {{ t('management.disableMemberOnly') }}
          </BaseButton>
          <BaseButton
            :loading="disableSaving"
            :disabled="disableSaving"
            @click="confirmDisable(true)"
          >
            {{ t('management.disableMemberWithKeys') }}
          </BaseButton>
        </div>
      </template>
    </BaseModal>
    <MemberBulkDialog
      :action="bulkAction"
      :targets="bulkTargets"
      :groups="groups"
      @close="closeBulk"
      @applied="bulkApplied"
    />
    <MemberDeleteDialog
      :targets="deleteTargets"
      @close="deleteTargets = []"
      @applied="membersDeleted"
    />
    <TenantInvitationDrawer
      :show="invitationOpen"
      :reinvite="reinvitationTarget"
      @close="closeInvitation"
      @saved="invitationSent"
    />
  </AdminLayout>
</template>

<script setup>
import BaseSelect from '@/components/ui/BaseSelect.vue'
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Ban,
  Eye,
  KeyRound,
  Layers,
  Mail,
  Play,
  Plus,
  Search,
  Shield,
  Trash2,
  Users,
  X
} from '@lucide/vue'
import {
  onBeforeUnmount,
  computed,
  nextTick,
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
import PaginationBar from '@/components/ui/PaginationBar.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import {
  getTenantGroups,
  getTenantMembers,
  resetTenantMemberPassword,
  resendTenantInvitation,
  unlockTenantMember,
  updateTenantMember
} from '@/api/tenant'
import TenantInvitationDrawer from './TenantInvitationDrawer.vue'
import MemberBulkDialog from './MemberBulkDialog.vue'
import MemberMobileCard from './MemberMobileCard.vue'
import MemberUsagePanel from './MemberUsagePanel.vue'
import MemberDeleteDialog from './MemberDeleteDialog.vue'
import { authApi } from '@/api/auth'
import { useUserStore } from '@/store/user'
import router from '@/router'
import { useToast } from '@/composables/useToast'

const { t } = useI18n()
const { showSuccess, showError } = useToast()

const bulkActions = {
  role: Shield,
  groups: Layers,
  enable: Play,
  disable: Ban,
  resend: Mail
}
const selectedMembers = ref([])
const bulkAction = ref('')
const bulkTargets = ref([])
const deleteTargets = ref([])

function openDelete(targets) {
  if (loading.value) return
  deleteTargets.value = targets.map(
    ({ id, version, email, label, display_name }) => ({
      id,
      version,
      email,
      label: label || display_name || email || String(id)
    })
  )
}

async function membersDeleted(result) {
  if (result.deleted_ids.includes(detailMember.value?.id))
    detailMember.value = null
  await fetchMembers()
}
const members = ref([])
const allPageSelected = computed(
  () =>
    members.value.length > 0 &&
    members.value.every((member) =>
      selectedMembers.value.some((row) => row.id === member.id)
    )
)

function toggleSelection(member) {
  if (loading.value) return
  const index = selectedMembers.value.findIndex((row) => row.id === member.id)
  if (index >= 0) selectedMembers.value.splice(index, 1)
  else if (selectedMembers.value.length < 100)
    selectedMembers.value.push({
      id: member.id,
      version: member.version,
      email: member.email,
      label: member.display_name || member.username || member.email,
      is_self: member.is_self,
      role: member.role
    })
}

function togglePageSelection() {
  if (loading.value) return
  if (allPageSelected.value) selectedMembers.value = []
  else {
    selectedMembers.value = []
    members.value.forEach(toggleSelection)
  }
}

function openBulk(action) {
  if (!selectedMembers.value.length || loading.value) return
  bulkTargets.value = selectedMembers.value.map((row) => ({ ...row }))
  bulkAction.value = action
}

async function clearBulkSelection() {
  selectedMembers.value = []
  await nextTick()
  searchField.value?.focus()
}

async function closeBulk(refresh = false) {
  bulkAction.value = ''
  if (refresh) fetchMembers()
  if (!selectedMembers.value.length) {
    await nextTick()
    searchField.value?.focus()
  }
}

async function bulkApplied({ action, role, targets, result }) {
  selectedMembers.value = []
  const self = targets.find((target) => target.is_self)
  if (
    action === 'role' &&
    role === 'member' &&
    self &&
    result.items.some(
      (item) => item.id === self.id && item.status === 'changed'
    )
  ) {
    await leaveMemberManagement()
    return
  }
  await fetchMembers()
}

async function leaveMemberManagement() {
  const store = useUserStore()
  store.setUser({ ...store.user, tenant_role: 'member' })
  try {
    const response = await authApi.getProfile()
    store.setUser(response.data.data || response.data)
  } catch {
    showError(t('management.memberBulk.authorityChanged'))
  } finally {
    await router.replace('/lens/chat')
  }
}

const groups = ref([])
const loading = ref(false)
const error = ref('')
const failedLoad = ref(null)
const memberListPanel = ref(null)
let memberRequest = 0
const totalCount = ref(0)
const currentPage = ref(1)
const pageSize = ref(20)
const showPageError = computed(
  () =>
    !!error.value && !!failedLoad.value?.keepPage && members.value.length > 0
)
const invitationOpen = ref(false)
const reinvitationTarget = ref(null)

function closeInvitation(refresh = false) {
  invitationOpen.value = false
  if (refresh) fetchMembers()
}

function openInvitation(member = null) {
  reinvitationTarget.value = member ? JSON.parse(JSON.stringify(member)) : null
  invitationOpen.value = true
}
const resendingMember = ref(null)
const unlockingMember = ref(null)
const resettingMember = ref(null)
const searchField = ref(null)
const searchInput = ref('')
const search = ref('')
const roleFilter = ref('')
const statusFilter = ref('')
const statusCounts = ref({})
const sortKey = ref('')
const sortDirection = ref('asc')
const statusTabs = [
  { value: '', label: 'management.statusAll' },
  { value: 'active', label: 'management.memberActive' },
  { value: 'invited', label: 'management.memberInvited' },
  { value: 'locked', label: 'management.statusLocked' },
  { value: 'disabled', label: 'management.memberDisabled' }
]
let searchTimer
function queueSearch() {
  clearTimeout(searchTimer)
  memberRequest++
  selectedMembers.value = []
  loading.value = true
  searchTimer = setTimeout(applyFilters, 250)
}
function selectStatus(value) {
  statusFilter.value = value
  applyFilters()
}
const groupFilter = ref('')
const selectedGroupName = computed(
  () =>
    groups.value.find((group) => String(group.id) === groupFilter.value)?.name
)

const disableTarget = ref(null)
const disableSaving = ref(false)
const disableError = ref('')
const detailMember = ref(null)
const detailTab = ref('overview')
const detailTabs = ['overview', 'usage', 'login']
const detailTabRefs = ref({})
const detailSaving = ref(false)
const detailError = ref('')
const detailForm = reactive({
  role: 'member',
  status: 'active',
  groupIds: []
})

const hasFilters = computed(
  () =>
    !!searchInput.value ||
    !!search.value ||
    !!roleFilter.value ||
    !!statusFilter.value ||
    !!groupFilter.value
)

const showToolbar = computed(
  () =>
    loading.value ||
    !!error.value ||
    hasFilters.value ||
    !!totalCount.value ||
    !!statusCounts.value.all ||
    members.value.length > 0 ||
    currentPage.value > 1
)

function initial(member) {
  const value = member.display_name || member.username || ''
  return value.trim().charAt(0).toUpperCase() || 'U'
}

function roleLabel(role) {
  return role === 'tenant_admin'
    ? t('management.tenantAdminRole')
    : t('management.memberRole')
}

function statusLabel(status) {
  if (status === 'locked') return t('management.memberLocked')
  if (status === 'disabled') return t('management.memberDisabled')
  if (status === 'invited') return t('management.memberInvited')
  return t('management.memberActive')
}

function sortAria(key) {
  if (sortKey.value !== key) return 'none'
  const ascending = sortDirection.value === 'asc'
  if (key === 'login_age') return ascending ? 'descending' : 'ascending'
  return ascending ? 'ascending' : 'descending'
}

function toggleSort(key) {
  if (sortKey.value === key)
    sortDirection.value = sortDirection.value === 'asc' ? 'desc' : 'asc'
  else {
    sortKey.value = key
    sortDirection.value = 'asc'
  }
  applyFilters()
}

function formatLockTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? '—'
    : date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

async function unlockMember(member) {
  if (unlockingMember.value !== null || member.status !== 'locked') return
  const target = { id: member.id, version: member.version }
  unlockingMember.value = target.id
  try {
    const updated = await unlockTenantMember(target.id, target.version)
    if (
      detailMember.value?.id === target.id &&
      detailMember.value.version === target.version
    ) {
      detailMember.value = {
        ...detailMember.value,
        ...updated,
        runs_30d: detailMember.value.runs_30d
      }
    }
    showSuccess(t('management.memberUnlocked'))
    await fetchMembers()
  } catch (err) {
    showError(
      t(
        err?.response?.status === 409
          ? 'management.memberUnlockConflict'
          : 'management.memberUnlockFailed'
      )
    )
  } finally {
    unlockingMember.value = null
  }
}

function formatDate(value) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString()
}

async function resetMemberPassword(member) {
  if (resettingMember.value !== null || !member.can_reset_password) return
  const target = { id: member.id, version: member.version, email: member.email }
  resettingMember.value = target.id
  try {
    await resetTenantMemberPassword(target.id, target.version)
    showSuccess(t('management.memberResetSent', { email: target.email }))
  } catch (err) {
    const key =
      {
        400: 'memberResetUnavailable',
        403: 'memberResetForbidden',
        404: 'memberResetConflict',
        409: 'memberResetConflict',
        429: 'memberResetLimited'
      }[err?.response?.status] || 'memberResetFailed'
    showError(t(`management.${key}`))
  } finally {
    resettingMember.value = null
  }
}

function formatLastLogin(value) {
  if (!value) return t('management.memberNever')
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const diff = Date.now() - date.getTime()
  if (diff < 0) return date.toLocaleString()
  const minutes = Math.floor(diff / 60000)
  if (minutes < 1) return t('management.memberJustNow')
  if (minutes < 60) return t('time.minutesAgo', { count: minutes })
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return t('time.hoursAgo', { count: hours })
  const days = Math.floor(hours / 24)
  if (days < 7) return t('time.daysAgo', { count: days })
  return date.toLocaleDateString()
}

function dateTimeLabel(value) {
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

function rowActions(member) {
  const actions = [
    {
      key: 'detail',
      label: t('common.viewDetails'),
      icon: Eye
    }
  ]
  const disabled =
    member.is_self ||
    (member.status === 'disabled' && member.requires_invitation)
  if (member.status === 'disabled' && member.requires_invitation)
    actions.push({
      key: 'reinvite',
      label: t('invitations.bulk.reinvite'),
      icon: Play
    })
  if (member.status === 'invited')
    actions.push({
      key: 'resend',
      label: t('invitations.resend'),
      icon: Play,
      disabled: resendingMember.value !== null
    })
  if (member.status === 'locked')
    actions.push({
      key: 'unlock',
      label: t('management.unlockMember'),
      icon: Play,
      disabled: unlockingMember.value !== null
    })
  actions.push({
    key: 'reset-password',
    label: t('management.memberResetPassword'),
    icon: KeyRound,
    disabled: resettingMember.value !== null || !member.can_reset_password,
    disabledReason: !member.can_reset_password
      ? t('management.memberResetUnavailable')
      : ''
  })
  actions.push({
    key: 'toggle',
    label:
      member.status === 'invited'
        ? t('invitations.revoke')
        : member.status === 'disabled'
          ? t('management.enable')
          : t('management.disable'),
    icon: member.status === 'disabled' ? Play : Ban,
    variant: member.status === 'disabled' ? undefined : 'danger',
    divider: true,
    disabled
  })
  actions.push({
    key: 'delete',
    label: t('management.memberDelete.title'),
    icon: Trash2,
    variant: 'danger',
    disabled: member.is_self,
    disabledReason: member.is_self
      ? t('management.memberDelete.reasons.self')
      : ''
  })
  return actions
}

async function handleRowAction(action, member, trigger) {
  if (action === 'delete') {
    if (!member.is_self) openDelete([member])
    return
  }
  if (action === 'reset-password') {
    await resetMemberPassword(member)
    return
  }
  if (action === 'unlock') {
    await unlockMember(member)
    return
  }
  if (action === 'reinvite') {
    openInvitation(member)
    return
  }
  if (action === 'resend') {
    if (resendingMember.value !== null) return
    resendingMember.value = member.id
    try {
      await resendTenantInvitation(member.id)
      showSuccess(t('invitations.sent'))
      await fetchMembers()
    } catch {
      showError(t('invitations.deliveryFailed'))
    } finally {
      resendingMember.value = null
    }
    return
  }
  if (action === 'detail') {
    trigger?.focus()
    openDetail(member)
    return
  }
  if (action === 'toggle') {
    await toggleMember(member)
  }
}

async function fetchMembers(
  { page = currentPage.value, size = pageSize.value, keepPage = false } = {},
  retry = false
) {
  const requestId = ++memberRequest
  selectedMembers.value = []
  loading.value = true
  if (!retry) {
    error.value = ''
    failedLoad.value = null
  }
  try {
    const params = { page, page_size: size }
    if (search.value) params.search = search.value
    if (roleFilter.value) params.role = roleFilter.value
    if (statusFilter.value) params.status = statusFilter.value
    if (groupFilter.value) params.group = groupFilter.value
    if (sortKey.value)
      params.ordering = `${sortDirection.value === 'desc' ? '-' : ''}${sortKey.value}`
    const data = await getTenantMembers(params)
    if (requestId !== memberRequest) return false
    statusCounts.value = data?.status_counts || {}
    members.value = data?.results || []
    totalCount.value = data?.count || 0
    currentPage.value = page
    pageSize.value = size
    error.value = ''
    failedLoad.value = null
    return true
  } catch (err) {
    if (requestId !== memberRequest) return false
    error.value =
      err?.response?.data?.detail || t('management.memberLoadFailed')
    failedLoad.value = { page, size, keepPage }
    return false
  } finally {
    if (requestId === memberRequest) loading.value = false
  }
}

async function retryMembers(event) {
  if (!failedLoad.value || loading.value) return
  const target = failedLoad.value
  const trigger = event.currentTarget
  const restoreFocus = document.activeElement === trigger
  if (!(await fetchMembers(target, true)) || !restoreFocus) return
  await nextTick()
  if (document.activeElement !== document.body) return
  const pageButton = target.keepPage
    ? memberListPanel.value?.querySelector('[aria-current="page"]')
    : null
  const focusTarget =
    pageButton ||
    searchField.value ||
    memberListPanel.value?.previousElementSibling?.querySelector('button')
  focusTarget?.focus()
}

async function fetchGroups() {
  try {
    const data = await getTenantGroups()
    groups.value = data.results || []
  } catch {
    groups.value = []
  }
}

async function invitationSent(options = {}) {
  clearTimeout(searchTimer)
  if (!options.keepOpen) invitationOpen.value = false
  statusFilter.value = 'invited'
  search.value = ''
  searchInput.value = ''
  roleFilter.value = ''
  groupFilter.value = ''
  await fetchMembers({ page: 1 })
}

function applyFilters() {
  clearTimeout(searchTimer)
  search.value = searchInput.value.trim()
  fetchMembers({ page: 1 })
}

function clearSearch(event) {
  searchInput.value = ''
  applyFilters()
  restoreSearchFocus(event)
}

function resetFilters(event) {
  clearTimeout(searchTimer)
  searchInput.value = ''
  search.value = ''
  roleFilter.value = ''
  statusFilter.value = ''
  groupFilter.value = ''
  fetchMembers({ page: 1 })
  restoreSearchFocus(event)
}

function restoreSearchFocus(event) {
  if (event?.detail === 0) {
    nextTick(() => searchField.value?.focus())
  }
}

function goToPage(page) {
  if (page === currentPage.value || loading.value) return
  return fetchMembers({ page, keepPage: true })
}

function handlePageSizeChange(value) {
  if (value === pageSize.value || loading.value) return
  return fetchMembers({ page: 1, size: value, keepPage: true })
}

function openDetail(member) {
  detailTab.value = 'overview'
  detailMember.value = member
  detailError.value = ''
  detailForm.role = member.role
  detailForm.status = member.membership_status || member.status
  detailForm.groupIds = (member.groups || []).map((group) => group.id)
}

function setDetailTabRef(value, element) {
  if (element) detailTabRefs.value[value] = element
  else delete detailTabRefs.value[value]
}

function selectDetailTab(value, focus = false) {
  detailTab.value = value
  if (focus) nextTick(() => detailTabRefs.value[value]?.focus())
}

function handleDetailTabKeydown(event, value) {
  const index = detailTabs.indexOf(value)
  let nextIndex = index
  if (event.key === 'ArrowRight' || event.key === 'ArrowDown')
    nextIndex = (index + 1) % detailTabs.length
  else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp')
    nextIndex = (index - 1 + detailTabs.length) % detailTabs.length
  else if (event.key === 'Home') nextIndex = 0
  else if (event.key === 'End') nextIndex = detailTabs.length - 1
  else return
  event.preventDefault()
  selectDetailTab(detailTabs[nextIndex], true)
}

async function saveDetail() {
  if (!detailMember.value) return
  if (
    detailForm.status === 'disabled' &&
    detailMember.value.status !== 'disabled'
  ) {
    disableError.value = ''
    disableTarget.value = {
      member: detailMember.value,
      payload: {
        role: detailForm.role,
        status: 'disabled',
        group_ids: [...detailForm.groupIds]
      }
    }
    return
  }
  detailSaving.value = true
  detailError.value = ''
  try {
    const updated = await updateTenantMember(detailMember.value.id, {
      role: detailForm.role,
      status: detailForm.status,
      group_ids: detailForm.groupIds
    })
    showSuccess(t('management.memberSaved'))
    detailMember.value = null
    if (updated?.is_self && updated.role === 'member')
      await leaveMemberManagement()
    else await fetchMembers()
    return updated
  } catch (err) {
    const payload = err?.response?.data
    if (payload?.role === 'LAST_TENANT_ADMIN_REQUIRED') {
      detailError.value = t('management.lastAdminRequired')
    } else if (payload?.status === 'CANNOT_DISABLE_SELF') {
      detailError.value = t('management.cannotDisableSelf')
    } else {
      detailError.value = payload?.detail || t('management.memberSaveFailed')
    }
    showError(detailError.value)
  } finally {
    detailSaving.value = false
  }
}

function closeDisableDialog() {
  if (!disableSaving.value) disableTarget.value = null
}

async function confirmDisable(disableKeys) {
  if (!disableTarget.value || disableSaving.value) return
  const target = disableTarget.value
  disableSaving.value = true
  disableError.value = ''
  try {
    await updateTenantMember(target.member.id, {
      ...target.payload,
      disable_api_keys: disableKeys
    })
    disableTarget.value = null
    if (detailMember.value?.id === target.member.id) detailMember.value = null
    showSuccess(t('management.memberSaved'))
    await fetchMembers()
  } catch (err) {
    const payload = err?.response?.data
    disableError.value =
      payload?.role === 'LAST_TENANT_ADMIN_REQUIRED'
        ? t('management.lastAdminRequired')
        : payload?.status === 'CANNOT_DISABLE_SELF'
          ? t('management.cannotDisableSelf')
          : payload?.detail || t('management.memberSaveFailed')
    showError(disableError.value)
  } finally {
    disableSaving.value = false
  }
}

async function toggleMember(member) {
  const nextStatus = member.status === 'disabled' ? 'active' : 'disabled'
  if (nextStatus === 'disabled') {
    disableError.value = ''
    disableTarget.value = { member, payload: { status: nextStatus } }
    return
  }
  try {
    await updateTenantMember(member.id, { status: nextStatus })
    showSuccess(t('management.memberSaved'))
    await fetchMembers()
  } catch (err) {
    const payload = err?.response?.data
    showError(
      payload?.status === 'CANNOT_DISABLE_SELF'
        ? t('management.cannotDisableSelf')
        : t('management.memberSaveFailed')
    )
  }
}

onBeforeUnmount(() => {
  clearTimeout(searchTimer)
  memberRequest++
})

onMounted(() => {
  fetchGroups()
  fetchMembers()
})
</script>

<style scoped>
.member-empty {
  display: flex;
  justify-content: center;
  padding: 56px 20px;
  text-align: center;
}
.member-empty > div {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 11px;
  max-width: 46ch;
}
.member-empty-icon,
.member-error-icon {
  display: grid;
  width: 44px;
  height: 44px;
  margin: 0 auto;
  place-items: center;
  border-radius: 22px;
  background: var(--sl-bg-hover);
  color: var(--sl-text-subtle);
}
.member-error-icon {
  background: #fdeceb;
  color: #d4503f;
}
.member-empty-title,
.member-error-title {
  display: block;
  color: var(--sl-text-primary);
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.015em;
  line-height: 1.4;
}
.member-empty-detail,
.member-error-detail {
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
}
.member-empty > div > button {
  margin-top: 4px;
}
.member-page-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 16px;
  border-top: 1px solid var(--sl-border-default);
  padding: 8px 12px;
  font-size: 12.5px;
}
.member-page-error p {
  color: var(--sl-text-secondary);
}
:global(:root[data-theme='dark'] .member-error-icon) {
  background: rgb(242 128 111 / 14%);
  color: #f2806f;
}
.member-sort {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.member-sort:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: 3px;
}

.member-group-filter {
  max-width: min(100%, 184px);
}
.member-group-filter .admin-filter-label {
  display: flex;
}
.member-group-filter .admin-filter-label > svg {
  flex-shrink: 0;
}
.member-group-summary {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 4px;
}
.member-group-count {
  flex: none;
  color: var(--sl-text-muted);
  font-size: 11px;
  white-space: nowrap;
}

.member-desktop-table tbody tr.is-selected td {
  background: var(--sl-brand-soft);
}
.member-desktop-table tbody tr.is-selected td:first-child {
  box-shadow: inset 2px 0 var(--sl-accent);
}

@media (821px <= width <= 1247px) {
  .admin-list-panel .member-desktop-table {
    min-width: 460px;
  }

  .member-desktop-table col:first-child {
    width: 32px;
  }

  .member-desktop-table col:nth-child(3) {
    width: 64px;
  }

  .member-desktop-table col:nth-child(4) {
    width: clamp(64px, calc(64px + (100vw - 821px) / 5), 114px);
  }

  .member-desktop-table col:nth-child(5) {
    width: 56px;
  }

  .member-desktop-table col:nth-child(6) {
    width: 48px;
  }

  .member-desktop-table col:nth-child(7) {
    width: 62px;
  }

  .member-desktop-table col:last-child {
    width: 36px;
  }

  .admin-list-panel .member-desktop-table th,
  .admin-list-panel .member-desktop-table td {
    padding-inline: 4px;
    overflow-wrap: anywhere;
  }

  .admin-list-panel .member-desktop-table :is(th, td):first-child {
    padding-inline-start: 8px;
  }

  .admin-list-panel .member-desktop-table :is(th, td):last-child {
    padding-inline: 2px;
  }

  .member-identity {
    gap: 6px;
  }

  .member-desktop-table :is(.admin-member-role, .admin-member-status) {
    white-space: normal;
  }

  .admin-member-status > span {
    flex-shrink: 0;
  }
}

@media (hover: hover) and (min-width: 821px) {
  .member-row-actions :deep(.row-action-menu) {
    opacity: 0;
    transition: opacity 120ms ease;
  }
  .member-desktop-table tbody tr:hover :deep(.row-action-menu),
  .member-desktop-table tbody tr:focus-within :deep(.row-action-menu),
  .member-row-actions :deep(.row-action-menu-open) {
    opacity: 1;
  }
}
.member-bulk-toolbar {
  gap: 10px;
  padding: 8px 14px;
}
.member-bulk-count {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: var(--sl-brand-strong);
  font-size: 12.5px;
  font-weight: 600;
}
.member-bulk-separator {
  width: 1px;
  height: 18px;
  flex: none;
  background: var(--sl-accent);
  opacity: 0.25;
}
.member-bulk-toolbar :deep([data-ui-button]) {
  min-height: 28px;
  height: auto;
  gap: 6px;
  border-radius: 8px;
  padding: 3px 10px;
  font-size: 12px;
  font-weight: 500;
}
.member-bulk-toolbar :deep(.member-bulk-clear) {
  width: 28px;
  min-width: 28px;
  padding: 0;
}
.member-bulk-toolbar :deep([data-variant='outline']) {
  border-color: var(--sl-border-strong);
  background: var(--sl-bg-surface);
}
.member-bulk-toolbar :deep([data-variant='outline']:hover) {
  background: var(--sl-bg-hover);
}
@media (max-width: 640px) {
  .member-bulk-toolbar {
    padding: 10px 16px;
  }
}
@media (max-width: 820px) and (any-pointer: coarse) {
  .member-bulk-toolbar :deep([data-ui-button]) {
    min-height: 44px;
  }
  .member-bulk-toolbar :deep(.member-bulk-clear) {
    width: 44px;
  }
}
@media (max-width: 820px) {
  .member-list-toolbar {
    reading-flow: flex-visual;
  }
  .member-list-toolbar .admin-toolbar-search {
    height: 36px;
    padding-inline: 14px;
  }
  .member-list-toolbar .admin-toolbar-search > svg {
    flex-shrink: 0;
  }
  .member-list-toolbar .admin-toolbar-search input {
    padding-inline-start: 7px;
  }
  .member-list-toolbar .admin-status-tabs {
    gap: 2px;
  }
  .member-list-toolbar .admin-status-tabs button {
    height: 28px;
    padding-inline: 11px;
  }
  .member-list-toolbar .admin-status-tabs button:focus-visible {
    outline: 2px solid var(--sl-accent);
    outline-offset: -2px;
  }
  .member-list-toolbar .platform-list-search-clear {
    width: 32px;
    height: 32px;
    flex-basis: 32px;
  }
  .member-empty button {
    min-height: 44px;
  }
}
@media (max-width: 560px) {
  .member-group-filter {
    max-width: min(52%, 168px);
  }
}
@media (max-width: 560px) and (any-pointer: coarse), (max-width: 360px) {
  .member-list-pagination
    :deep(
      .admin-page-nav-wide
        .admin-page-distant:is(:nth-of-type(2), :nth-last-of-type(2))
    ) {
    display: inline-flex;
  }
}
@media (max-width: 560px) and (any-pointer: coarse) {
  .member-list-pagination :deep(.admin-page-nav-wide) {
    order: 1;
    flex-basis: 100%;
  }
  .member-list-pagination
    :deep(
      .admin-page-nav-wide
        .admin-page-button:not(
          :first-child,
          :last-child,
          :nth-of-type(2),
          :nth-last-of-type(2),
          [aria-current='page']
        )
    ) {
    display: none;
  }
}
@media (max-width: 820px) and (pointer: coarse) {
  .member-list-toolbar .admin-toolbar-search,
  .member-list-toolbar .admin-status-tabs button,
  .member-detail-groups label,
  .member-page-error button {
    min-height: 44px;
  }
  .member-list-toolbar .admin-status-tabs {
    padding-block: 0;
  }
  .member-list-toolbar .platform-list-search-clear {
    width: 44px;
    height: 44px;
    flex-basis: 44px;
  }
}

:global(:root:has(.layout-admin) [data-drawer-panel].member-detail-drawer) {
  max-width: 860px;
  border-radius: 0;
}
:global(
  :root[data-theme='dark'] .member-detail-drawer button[role='combobox']
) {
  border-color: var(--sl-border-strong);
}
:global(.member-detail-drawer [data-drawer-header]) {
  min-height: 68px;
  padding: 14px 18px;
}
:global(.member-detail-drawer [data-drawer-body]) {
  padding: 16px 18px;
}
:global(.member-detail-drawer [data-drawer-footer]) {
  padding: 12px 18px;
}

.member-detail-tabs {
  display: flex;
  gap: 18px;
  overflow-x: auto;
  border-bottom: 1px solid var(--sl-border-default);
  padding: 0 18px;
}
.member-detail-tabs button {
  display: flex;
  height: 38px;
  flex: none;
  align-items: center;
  margin-bottom: -1px;
  border-bottom: 2px solid transparent;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  font-weight: 500;
  white-space: nowrap;
}
.member-detail-tabs button[aria-selected='true'] {
  border-bottom-color: var(--sl-accent);
  color: var(--sl-brand-strong);
  font-weight: 600;
}
.member-detail-tabs button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}
.member-login-unavailable {
  display: grid;
  min-height: 160px;
  place-items: center;
  border: 1px dashed var(--sl-border-default);
  color: var(--sl-text-muted);
  font-size: 12px;
  text-align: center;
}

.member-detail-content {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.member-detail-footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.member-detail-section {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.member-detail-section h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--sl-text-subtle);
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.09em;
  line-height: 1;
  text-transform: uppercase;
}
.member-detail-section h3::after {
  flex: 1;
  height: 1px;
  background: var(--sl-border-default);
  content: '';
}
.member-detail-kv {
  display: grid;
  grid-template-columns: 110px minmax(0, 1fr);
  align-items: baseline;
  gap: 9px 12px;
}
.member-detail-kv dt {
  color: var(--sl-text-secondary);
  font-size: 12px;
  line-height: 1.5;
}
.member-detail-kv dd {
  min-width: 0;
  overflow-wrap: anywhere;
  font-size: 12.5px;
  line-height: 1.5;
}
.member-detail-fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
@media (max-width: 820px) {
  :global(:root:has(.layout-admin) [data-drawer-panel].member-detail-drawer) {
    max-width: 100%;
  }
  .member-detail-kv {
    grid-template-columns: 88px minmax(0, 1fr);
  }
  .member-detail-fields {
    grid-template-columns: minmax(0, 1fr);
  }
  .member-detail-footer > * {
    flex: 1;
  }
}
</style>
