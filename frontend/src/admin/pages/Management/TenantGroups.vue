<template>
  <AdminLayout>
    <div class="admin-list-page tenant-groups-page">
      <section ref="groupsSurface" class="admin-list-surface">
        <div class="admin-page-heading">
          <div class="admin-heading-copy">
            <h1>
              {{ t('management.tenantGroupTitle') }}
              <span
                v-if="!error && !appliedSearch && groups.length"
                class="admin-heading-count"
                >{{ groups.length }}</span
              >
            </h1>
            <p>{{ t('management.tenantGroupSubtitle') }}</p>
          </div>
          <BaseButton @click="openCreate"
            ><Plus :size="14" aria-hidden="true" />{{
              t('management.newTenantGroup')
            }}</BaseButton
          >
        </div>
        <div class="admin-list-panel">
          <form
            v-if="groups.length || searchInput || loading"
            class="admin-list-toolbar"
            @submit.prevent="fetchGroups"
          >
            <div class="admin-toolbar-search platform-list-search">
              <Search :size="14" aria-hidden="true" />
              <input
                v-model="searchInput"
                type="search"
                :aria-label="t('common.search')"
                :placeholder="t('management.groupSearchPlaceholder')"
                @input="queueSearch"
              />
              <button
                v-if="searchInput"
                type="button"
                class="platform-list-search-clear"
                :aria-label="t('lensAdmin.datasourceSearch.clear')"
                @click="resetSearch"
              >
                <X :size="14" aria-hidden="true" />
              </button>
            </div>
            <BaseButton
              v-if="searchInput"
              variant="ghost"
              size="sm"
              @click="resetSearch"
              >{{ t('management.resetFilters') }}</BaseButton
            >
          </form>
          <div v-if="selectedGroups.length" class="admin-bulk-toolbar">
            <span>{{
              t('common.selectedCount', { count: selectedGroups.length })
            }}</span>
            <BaseButton
              variant="danger-outline"
              size="sm"
              :disabled="loading"
              @click="openDelete(selectedGroups, $event.currentTarget)"
              >{{ t('management.groupBulkDelete') }}</BaseButton
            >
            <BaseButton
              variant="ghost"
              size="sm"
              @click="selectedGroups = []"
              >{{ t('common.clearSelection') }}</BaseButton
            >
          </div>
          <BaseLoading v-if="loading && !groups.length" />

          <div v-else-if="error" class="tenant-groups-empty" role="alert">
            <div>
              <span class="tenant-groups-error-icon" aria-hidden="true">
                <AlertTriangle :size="22" />
              </span>
              <strong class="tenant-groups-error-title">
                {{ t('catalog.sectionUnavailableTitle') }}
              </strong>
              <p class="tenant-groups-error-detail">{{ error }}</p>
              <BaseButton class="mt-3" @click="fetchGroups">
                {{ t('management.memberRetry') }}
              </BaseButton>
            </div>
          </div>

          <div
            v-else-if="!groups.length && !appliedSearch"
            class="tenant-groups-empty"
            role="status"
          >
            <div>
              <span class="tenant-groups-empty-icon" aria-hidden="true">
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
                  <path d="m12 3 9 5-9 5-9-5zM3 13l9 5 9-5M3 17.5l9 5 9-5" />
                </svg>
              </span>
              <p class="tenant-groups-empty-title">
                {{ t('management.groupNoGroups') }}
              </p>
              <p class="tenant-groups-empty-detail">
                {{ t('management.groupNoGroupsHint') }}
              </p>
              <BaseButton class="mt-3" size="md" @click="openCreate">
                <Plus :size="14" aria-hidden="true" />
                {{ t('management.newTenantGroup') }}
              </BaseButton>
            </div>
          </div>
          <div
            v-else-if="!groups.length"
            class="tenant-groups-empty"
            role="status"
          >
            <div>
              <span class="tenant-groups-empty-icon" aria-hidden="true">
                <Search :size="22" />
              </span>
              <p class="tenant-groups-empty-title">
                {{ t('management.memberNoResults') }}
              </p>
              <p class="tenant-groups-empty-detail">
                {{
                  t('management.groupNoResultsSearch', { query: appliedSearch })
                }}
              </p>
              <BaseButton variant="outline" size="md" @click="resetSearch">
                {{ t('management.memberClearFilters') }}
              </BaseButton>
            </div>
          </div>

          <div v-else class="admin-list-table relative min-h-0">
            <table
              class="admin-group-desktop-table w-full divide-y divide-line"
            >
              <colgroup>
                <col class="w-11" />
                <col />
                <col class="w-[96px]" />
                <col class="w-[126px]" />
                <col class="w-[116px]" />
                <col class="w-[68px]" />
              </colgroup>
              <thead class="sticky top-0 z-10 bg-surface-sunken">
                <tr>
                  <th class="table-head">
                    <input
                      type="checkbox"
                      :checked="allGroupsSelected"
                      :disabled="loading || pagedGroups.length > 100"
                      :aria-label="t('management.groupSelectPage')"
                      @change="toggleAll"
                    />
                  </th>
                  <th class="table-head">{{ t('management.groupName') }}</th>
                  <th
                    class="table-head"
                    :aria-sort="
                      sortDirection === 'asc'
                        ? 'ascending'
                        : sortDirection === 'desc'
                          ? 'descending'
                          : 'none'
                    "
                  >
                    <button
                      type="button"
                      class="tenant-group-sort"
                      @click="toggleMemberSort"
                    >
                      {{ t('management.groupMembers') }}
                      <span v-if="sortDirection" aria-hidden="true">{{
                        sortDirection === 'asc' ? '▲' : '▼'
                      }}</span>
                    </button>
                  </th>
                  <th class="table-head">
                    {{ t('management.groupAssistants') }}
                  </th>
                  <th class="table-head">
                    {{ t('management.groupCreatedAt') }}
                  </th>
                  <th class="table-head">
                    <span class="sr-only">{{ t('common.actions') }}</span>
                  </th>
                </tr>
              </thead>
              <tbody class="divide-y divide-line bg-surface">
                <tr
                  v-for="group in pagedGroups"
                  :key="group.uuid"
                  :data-group-uuid="group.uuid"
                  class="cursor-pointer transition-colors hover:bg-line-soft"
                  :class="{
                    'is-selected': selectedGroups.some(
                      (row) => row.uuid === group.uuid
                    )
                  }"
                  @click="
                    openDetail(
                      group,
                      'members',
                      $event.currentTarget.querySelector('.tenant-group-name')
                    )
                  "
                >
                  <td class="px-4 py-3" @click.stop>
                    <input
                      type="checkbox"
                      :checked="
                        selectedGroups.some((row) => row.uuid === group.uuid)
                      "
                      :disabled="
                        loading ||
                        (selectedGroups.length >= 100 &&
                          !selectedGroups.some(
                            (row) => row.uuid === group.uuid
                          ))
                      "
                      :aria-label="t('common.selectRow', { name: group.name })"
                      @change="toggleGroup(group)"
                    />
                  </td>
                  <td class="px-4 py-3">
                    <div class="flex min-w-0 items-center gap-3">
                      <span class="admin-group-thumb"
                        ><Layers :size="16" aria-hidden="true"
                      /></span>
                      <div class="min-w-0">
                        <button
                          type="button"
                          class="tenant-group-name max-w-full truncate text-left text-sm font-medium text-ink-900"
                          :aria-label="`${t('management.groupMembersTitle')} — ${group.name}`"
                          @click.stop="
                            openDetail(group, 'members', $event.currentTarget)
                          "
                        >
                          {{ group.name }}
                        </button>
                        <p
                          v-if="group.description"
                          class="truncate text-xs text-ink-500"
                        >
                          {{ group.description }}
                        </p>
                      </div>
                    </div>
                  </td>
                  <td class="px-4 py-3 font-mono text-sm text-ink-500">
                    {{
                      t('management.groupMemberTotal', {
                        count: group.member_count ?? 0
                      })
                    }}
                  </td>
                  <td class="px-4 py-3 font-mono text-sm text-ink-500">
                    {{
                      t('management.groupAssistantTotal', {
                        count: group.assistant_count ?? 0
                      })
                    }}
                  </td>
                  <td class="px-4 py-3 text-sm text-ink-500">
                    <span :title="dateTimeLabel(group.created_at)">
                      {{ formatGroupDate(group.created_at) }}
                    </span>
                  </td>
                  <td class="tenant-group-actions text-right" @click.stop>
                    <RowActionMenu
                      icon-anchor
                      :label="`${t('common.moreActions')} — ${group.name}`"
                      :actions="groupActions"
                      @select="
                        (action, trigger) =>
                          handleGroupAction(action, group, trigger)
                      "
                    />
                  </td>
                </tr>
              </tbody>
            </table>
            <div class="admin-group-mobile-list">
              <article
                v-for="group in pagedGroups"
                :key="group.uuid"
                :data-group-uuid="group.uuid"
                class="admin-group-card"
                :class="{
                  'is-selected': selectedGroups.some(
                    (row) => row.uuid === group.uuid
                  )
                }"
                @click="
                  openDetail(
                    group,
                    'members',
                    $event.currentTarget.querySelector('.tenant-group-name')
                  )
                "
              >
                <input
                  type="checkbox"
                  class="admin-group-card-check"
                  :checked="
                    selectedGroups.some((row) => row.uuid === group.uuid)
                  "
                  :disabled="
                    loading ||
                    (selectedGroups.length >= 100 &&
                      !selectedGroups.some((row) => row.uuid === group.uuid))
                  "
                  :aria-label="t('common.selectRow', { name: group.name })"
                  @click.stop
                  @change="toggleGroup(group)"
                />
                <button
                  type="button"
                  class="admin-group-card-heading tenant-group-name"
                  @click.stop="
                    openDetail(group, 'members', $event.currentTarget)
                  "
                >
                  <span class="admin-group-thumb"
                    ><Layers :size="16" aria-hidden="true" /></span
                  ><span class="min-w-0 break-words text-sm font-semibold">{{
                    group.name
                  }}</span>
                </button>
                <dl>
                  <div class="admin-group-card-meta">
                    <dt>{{ t('management.groupMembers') }}</dt>
                    <dd>
                      {{
                        t('management.groupMemberTotal', {
                          count: group.member_count ?? 0
                        })
                      }}
                    </dd>
                  </div>
                  <div class="admin-group-card-meta">
                    <dt>{{ t('management.groupCreatedAt') }}</dt>
                    <dd :title="dateTimeLabel(group.created_at)">
                      {{ formatGroupDate(group.created_at) }}
                    </dd>
                  </div>
                </dl>
                <div class="admin-group-card-actions" @click.stop>
                  <RowActionMenu
                    :label="`${t('common.actions')} · ${group.name}`"
                    :actions="groupActions"
                    @select="
                      (action, trigger) =>
                        handleGroupAction(action, group, trigger)
                    "
                  />
                </div>
              </article>
            </div>
          </div>
          <PaginationBar
            prototype
            v-if="!loading && !error && groups.length"
            :current-page="currentPage"
            :page-size="pageSize"
            :total="groups.length"
            @prev="currentPage--"
            @next="currentPage++"
            @update:page-size="changeGroupPageSize"
          />
        </div>
      </section>

      <GroupDeleteDialog
        :targets="deleteTargets"
        @close="closeDelete"
        @applied="groupsDeleted"
      />
      <BaseDrawer
        :show="showCreate"
        :title="t('management.newTenantGroup')"
        @close="closeCreate"
      >
        <form class="space-y-4" @submit.prevent="createGroup">
          <label class="block">
            <span class="mb-1 block text-sm font-medium text-ink-700">
              {{ t('management.groupName') }}
              <span class="text-danger-600">*</span>
            </span>
            <input
              v-model="createForm.name"
              type="text"
              class="form-input"
              maxlength="100"
            />
          </label>
          <label class="block">
            <span class="mb-1 block text-sm font-medium text-ink-700">
              {{ t('management.groupDescription') }}
            </span>
            <textarea
              v-model="createForm.description"
              rows="3"
              class="form-input"
              maxlength="500"
            />
          </label>
          <p v-if="createError" class="text-sm text-danger-700">
            {{ createError }}
          </p>
        </form>
        <template #footer>
          <AdminFormActions>
            <template #primary>
              <BaseButton
                variant="primary"
                size="sm"
                :loading="createSaving"
                :disabled="createSaving"
                @click="createGroup"
              >
                {{ t('common.save') }}
              </BaseButton>
            </template>
            <template #cancel>
              <BaseButton
                variant="outline"
                size="sm"
                :disabled="createSaving"
                @click="closeCreate"
              >
                {{ t('common.cancel') }}
              </BaseButton>
            </template>
          </AdminFormActions>
        </template>
      </BaseDrawer>

      <BaseDrawer
        :show="!!detailGroup"
        :title="
          detailMode === 'settings'
            ? t('management.groupRename')
            : t('management.groupMembersTitle')
        "
        :subtitle="detailGroup?.name || ''"
        width="md"
        :panel-class="
          detailMode === 'members' ? 'tenant-group-members-drawer' : ''
        "
        @close="closeDetail"
      >
        <BaseLoading v-if="detailLoading" />
        <div
          v-else-if="!detailLoaded"
          role="alert"
          class="text-sm text-danger-700"
        >
          <p>{{ detailError }}</p>
          <BaseButton
            class="mt-3"
            variant="outline"
            size="sm"
            @click="loadDetail(detailGroup.uuid)"
          >
            {{ t('common.tryAgain') }}
          </BaseButton>
        </div>
        <div
          v-else-if="detailGroup"
          class="space-y-4"
          :class="{
            'group-members-content-fill':
              detailMode === 'members' &&
              pagedDetailMembers.length === 8 &&
              !memberSearch.trim()
          }"
        >
          <p v-if="detailError" role="alert" class="text-sm text-danger-700">
            {{ detailError }}
          </p>
          <section v-if="detailMode === 'settings'" class="space-y-3">
            <h3 class="text-sm font-semibold text-ink-900">
              {{ t('management.groupSettings') }}
            </h3>
            <label class="block">
              <span class="mb-1 block text-sm font-medium text-ink-700">
                {{ t('management.groupName') }}
              </span>
              <input
                v-model="detailForm.name"
                type="text"
                class="form-input"
                maxlength="100"
              />
            </label>
            <label class="block">
              <span class="mb-1 block text-sm font-medium text-ink-700">
                {{ t('management.groupDescription') }}
              </span>
              <textarea
                v-model="detailForm.description"
                rows="2"
                class="form-input"
                maxlength="500"
              />
            </label>
          </section>

          <section
            v-if="detailMode === 'members'"
            class="space-y-4"
            :class="{
              'group-members-fill':
                pagedDetailMembers.length === 8 && !memberSearch.trim()
            }"
          >
            <div class="group-member-search-wrap relative">
              <Search
                class="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-400"
              />
              <input
                v-model="memberSearch"
                type="search"
                class="form-input group-member-search"
                :aria-label="t('management.groupSearchAndAdd')"
                :placeholder="t('management.groupSearchAndAdd')"
                @input="queueMemberSearch"
              />
            </div>
            <div
              v-if="memberSearch.trim()"
              class="rounded-md border border-line"
            >
              <p
                v-if="tenantMembersLoading"
                class="px-3 py-2 text-sm text-ink-500"
              >
                {{ t('common.loading') }}
              </p>
              <div
                v-else-if="tenantMembersError"
                class="flex items-center gap-2 px-3 py-2 text-sm text-danger-700"
                role="alert"
              >
                <span>{{ tenantMembersError }}</span>
                <BaseButton
                  variant="outline"
                  size="sm"
                  @click="fetchTenantMembers"
                  >{{ t('common.tryAgain') }}</BaseButton
                >
              </div>
              <template v-else>
                <div
                  v-for="member in availableMembers"
                  :key="member.id"
                  class="flex items-center gap-3 border-b border-line px-3 py-2 last:border-b-0"
                >
                  <div class="min-w-0 flex-1">
                    <p class="truncate text-sm font-medium text-ink-900">
                      {{ member.display_name || member.username }}
                    </p>
                    <p class="truncate text-xs text-ink-500">
                      {{ member.email }}
                    </p>
                  </div>
                  <BaseButton
                    variant="outline"
                    size="sm"
                    :disabled="detailSaving"
                    @click="selectMember(member)"
                    >{{ t('common.add') }}</BaseButton
                  >
                </div>
                <p
                  v-if="!availableMembers.length"
                  class="px-3 py-2 text-sm text-ink-500"
                >
                  {{
                    t(
                      tenantMembersCount
                        ? 'management.groupNoAvailableMembersOnPage'
                        : 'management.groupNoAvailableMembers'
                    )
                  }}
                </p>
                <div
                  v-if="tenantMembersCount > memberPageSize"
                  class="flex items-center justify-between gap-2 border-t border-line px-3 py-2"
                >
                  <BaseButton
                    variant="outline"
                    size="sm"
                    :disabled="memberPage === 1"
                    @click="changeMemberPage(memberPage - 1)"
                    >{{ t('common.previous') }}</BaseButton
                  >
                  <span class="text-xs text-ink-500">{{
                    t('management.groupSearchPage', {
                      page: memberPage,
                      pages: Math.ceil(tenantMembersCount / memberPageSize)
                    })
                  }}</span>
                  <BaseButton
                    variant="outline"
                    size="sm"
                    :disabled="
                      memberPage * memberPageSize >= tenantMembersCount
                    "
                    @click="changeMemberPage(memberPage + 1)"
                    >{{ t('common.next') }}</BaseButton
                  >
                </div>
              </template>
            </div>
            <div>
              <div
                v-for="member in pagedDetailMembers"
                :key="member.id"
                class="group-member-row flex items-center gap-2.5 border-b border-line py-2"
              >
                <span
                  class="group-member-avatar flex h-7 w-7 items-center justify-center rounded-full text-[11px] font-semibold text-white"
                  :class="memberAvatarClass(member)"
                >
                  {{ memberInitial(member) }}
                </span>
                <div class="min-w-0 flex-1">
                  <p class="truncate text-[13px] font-semibold text-ink-900">
                    {{ member.display_name || member.username }}
                  </p>
                  <p class="truncate font-mono text-[10.5px] text-ink-500">
                    {{ member.email }}
                  </p>
                </div>
                <BaseButton
                  class="group-member-remove"
                  variant="outline"
                  size="sm"
                  :disabled="detailSaving"
                  @click="removeMember(member)"
                >
                  {{ t('management.groupMemberRemove') }}
                </BaseButton>
              </div>
              <p v-if="!detailMembers.length" class="text-sm text-ink-500">
                {{ t('management.groupNoMembers') }}
              </p>
              <p class="mt-2 text-[11.5px] text-ink-500">
                {{
                  t('management.groupMemberCount', {
                    count: detailMembers.length
                  })
                }}
              </p>
              <div
                v-if="detailMemberPages > 1"
                class="mt-3 flex items-center justify-between gap-2"
                role="navigation"
                :aria-label="t('management.groupMembersTitle')"
              >
                <BaseButton
                  variant="outline"
                  size="sm"
                  :disabled="detailMemberPage <= 1 || detailSaving"
                  @click="detailMemberPage--"
                  >{{ t('common.previous') }}</BaseButton
                >
                <span class="text-xs text-ink-500" aria-live="polite">{{
                  t('management.groupSearchPage', {
                    page: detailMemberPage,
                    pages: detailMemberPages
                  })
                }}</span>
                <BaseButton
                  variant="outline"
                  size="sm"
                  :disabled="
                    detailMemberPage >= detailMemberPages || detailSaving
                  "
                  @click="detailMemberPage++"
                  >{{ t('common.next') }}</BaseButton
                >
              </div>
            </div>
          </section>

          <section
            v-if="detailMode === 'settings'"
            class="tenant-group-danger rounded-md border border-danger-200 bg-danger-50 px-3 py-3"
          >
            <p class="text-sm font-medium text-danger-800">
              {{ t('management.groupDelete') }}
            </p>
            <p class="mt-1 text-xs text-danger-700">
              {{
                t('management.groupDeleteHint', {
                  members: detailGroup.member_count ?? 0,
                  assistants: detailGroup.assistant_count ?? 0
                })
              }}
            </p>
            <BaseButton
              class="mt-2"
              variant="danger-outline"
              size="sm"
              :disabled="detailSaving"
              @click="
                openDelete(
                  [detailGroup],
                  $event.currentTarget,
                  detailGroup.uuid
                )
              "
            >
              {{ t('management.groupDelete') }}
            </BaseButton>
          </section>
        </div>

        <template #footer>
          <AdminFormActions>
            <template #primary>
              <BaseButton
                v-if="detailMode === 'settings'"
                variant="primary"
                size="sm"
                :loading="detailSaving"
                :disabled="detailSaving || detailLoading || !detailLoaded"
                @click="saveDetail"
              >
                {{ t('common.save') }}
              </BaseButton>
              <BaseButton v-else size="sm" @click="closeDetail">{{
                t('management.groupDone')
              }}</BaseButton>
            </template>
            <template #cancel>
              <BaseButton
                v-if="detailMode === 'settings'"
                variant="outline"
                size="sm"
                :disabled="detailSaving"
                @click="closeDetail"
                >{{ t('common.cancel') }}</BaseButton
              >
            </template>
          </AdminFormActions>
        </template>
      </BaseDrawer>
    </div>
  </AdminLayout>
</template>

<script setup>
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

import {
  AlertTriangle,
  Layers,
  Pencil,
  Plus,
  Search,
  Trash2,
  Users,
  X
} from '@lucide/vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import GroupDeleteDialog from './GroupDeleteDialog.vue'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import AdminFormActions from '@/components/ui/AdminFormActions.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import {
  addTenantGroupMember,
  createTenantGroup,
  getTenantGroup,
  getTenantGroups,
  getTenantMembers,
  removeTenantGroupMember,
  updateTenantGroup
} from '@/api/tenant'
import { useToast } from '@/composables/useToast'
import { dateTimeLabel } from '@/admin/utils/apiKeyTime'
import { formatRelativeDate } from '@/utils/timezone'

const { t } = useI18n()
const { showSuccess } = useToast()

const groups = ref([])
const currentPage = ref(1)
const pageSize = ref(20)
const sortDirection = ref('')
const sortedGroups = computed(() => {
  if (!sortDirection.value) return groups.value
  const multiplier = sortDirection.value === 'asc' ? 1 : -1
  return [...groups.value].sort((a, b) => {
    if (a.member_count == null) return b.member_count == null ? 0 : 1
    if (b.member_count == null) return -1
    return (a.member_count - b.member_count) * multiplier
  })
})
const pagedGroups = computed(() =>
  sortedGroups.value.slice(
    (currentPage.value - 1) * pageSize.value,
    currentPage.value * pageSize.value
  )
)
const loading = ref(false)
const error = ref('')
const searchInput = ref('')
const appliedSearch = ref('')
const selectedGroups = ref([])
const deleteTargets = ref([])
const groupsSurface = ref(null)
let deleteReturnTarget = null
let listRequest = 0
let detailRequest = 0
let searchTimer
let detailReturnTarget = null
const allGroupsSelected = computed(
  () =>
    pagedGroups.value.length > 0 &&
    pagedGroups.value.every((group) =>
      selectedGroups.value.some((row) => row.uuid === group.uuid)
    )
)
const groupActions = computed(() => [
  { key: 'members', label: t('management.groupManageMembers'), icon: Users },
  { key: 'rename', label: t('management.groupRename'), icon: Pencil },
  { key: 'delete-divider', divider: true },
  {
    key: 'delete',
    label: t('common.delete'),
    variant: 'danger',
    icon: Trash2
  }
])
function changeGroupPageSize(value) {
  pageSize.value = Number(value)
  currentPage.value = 1
}

function toggleMemberSort() {
  sortDirection.value = sortDirection.value === 'asc' ? 'desc' : 'asc'
  currentPage.value = 1
  selectedGroups.value = []
}

function queueSearch() {
  clearTimeout(searchTimer)
  listRequest++
  loading.value = true
  searchTimer = setTimeout(fetchGroups, 250)
}
function toggleGroup(group) {
  if (loading.value) return
  if (selectedGroups.value.some((row) => row.uuid === group.uuid))
    selectedGroups.value = selectedGroups.value.filter(
      (row) => row.uuid !== group.uuid
    )
  else if (selectedGroups.value.length < 100)
    selectedGroups.value.push({ ...group })
}
function toggleAll() {
  if (!loading.value && pagedGroups.value.length <= 100)
    selectedGroups.value = allGroupsSelected.value
      ? []
      : pagedGroups.value.map((group) => ({ ...group }))
}
function handleGroupAction(action, group, trigger) {
  if (action === 'delete') openDelete([group], trigger, group.uuid)
  else openDetail(group, action === 'rename' ? 'settings' : 'members', trigger)
}
function openDelete(targets, trigger, uuid) {
  if (loading.value || detailSaving.value || detailLoading.value) return
  deleteReturnTarget = { trigger, uuid }
  deleteTargets.value = targets.map((row) => ({ ...row }))
}
async function closeDelete(refresh = false) {
  const { trigger, uuid, pending } = deleteReturnTarget || {}
  deleteReturnTarget = null
  deleteTargets.value = []
  if (refresh) await fetchGroups()
  else if (pending) await pending
  await nextTick()
  await nextTick()
  if (deleteTargets.value.length) return
  if (trigger?.isConnected && trigger.getClientRects().length) {
    trigger.focus()
    return
  }
  const row = [
    ...(groupsSurface.value?.querySelectorAll('[data-group-uuid]') || [])
  ].find(
    (item) => item.dataset.groupUuid === uuid && item.getClientRects().length
  )
  const fallback =
    groupsSurface.value?.querySelector('.admin-list-toolbar input') ||
    groupsSurface.value?.querySelector('.admin-page-heading button')
  ;(row?.querySelector('.row-action-trigger') || fallback)?.focus()
}
function groupsDeleted(result) {
  if (result.deleted_uuids.includes(detailGroup.value?.uuid)) closeDetail()
  const pending = fetchGroups()
  if (deleteReturnTarget) deleteReturnTarget.pending = pending
}

watch([currentPage, pageSize], () => {
  selectedGroups.value = []
})

const showCreate = ref(false)
const createSaving = ref(false)
const createError = ref('')
const createForm = reactive({ name: '', description: '' })

const detailGroup = ref(null)
const detailMode = ref('members')
const detailLoading = ref(false)
const detailLoaded = ref(false)
const detailMembers = ref([])
const detailMemberPage = ref(1)
const detailMemberPageSize = 8
const detailMemberPages = computed(() =>
  Math.max(1, Math.ceil(detailMembers.value.length / detailMemberPageSize))
)
const pagedDetailMembers = computed(() =>
  detailMembers.value.slice(
    (detailMemberPage.value - 1) * detailMemberPageSize,
    detailMemberPage.value * detailMemberPageSize
  )
)
const detailSaving = ref(false)
const detailError = ref('')
const detailForm = reactive({ name: '', description: '' })
const tenantMembers = ref([])
let tenantMemberRequest = 0
let memberSearchTimer
const tenantMembersLoading = ref(false)
const tenantMembersError = ref('')
const tenantMembersCount = ref(0)
const memberSearch = ref('')
const memberPage = ref(1)
const memberPageSize = 20
const memberToAdd = ref('')

function memberInitial(member) {
  const value = member.display_name || member.username || ''
  return value.trim().charAt(0).toUpperCase() || 'U'
}

function memberAvatarClass(member) {
  const name = member.display_name || member.username || '?'
  let hash = 2166136261
  for (let index = 0; index < name.length; index++) {
    hash ^= name.charCodeAt(index)
    hash = Math.imul(hash, 16777619)
  }
  const colors = ['c1', 'c2', 'c3', 'c4', 'c5', 'c6']
  return colors[(hash >>> 0) % colors.length]
}

function formatGroupDate(value) {
  if (!value) return '—'
  const timestamp = new Date(value).getTime()
  if (Number.isNaN(timestamp)) return String(value)
  if (timestamp > Date.now()) return dateTimeLabel(value)
  return formatRelativeDate(value, t)
}

async function fetchGroups() {
  clearTimeout(searchTimer)
  const request = ++listRequest
  const query = searchInput.value.trim()
  selectedGroups.value = []
  loading.value = true
  error.value = ''
  try {
    const data = await getTenantGroups({
      search: query || undefined
    })
    if (request !== listRequest) return
    groups.value = data?.results || []
    appliedSearch.value = query
    currentPage.value = 1
  } catch (err) {
    if (request !== listRequest) return
    error.value = t('management.groupLoadFailed')
  } finally {
    if (request === listRequest) loading.value = false
  }
}

function resetSearch() {
  searchInput.value = ''
  fetchGroups()
}

function openCreate() {
  if (createSaving.value) return
  createForm.name = ''
  createForm.description = ''
  createError.value = ''
  showCreate.value = true
}

function closeCreate() {
  if (createSaving.value) return
  showCreate.value = false
}

async function createGroup() {
  if (createSaving.value) return
  if (!createForm.name.trim()) {
    createError.value = t('management.groupNameRequired')
    return
  }
  createSaving.value = true
  createError.value = ''
  try {
    await createTenantGroup({
      name: createForm.name.trim(),
      description: createForm.description
    })
    showSuccess(t('management.groupCreated'))
    showCreate.value = false
    await fetchGroups()
  } catch (err) {
    const code = err?.response?.data?.name
    createError.value =
      code === 'GROUP_NAME_TAKEN'
        ? t('management.groupNameTaken')
        : t('management.groupSaveFailed')
  } finally {
    createSaving.value = false
  }
}

async function fetchTenantMembers() {
  clearTimeout(memberSearchTimer)
  const request = ++tenantMemberRequest
  const query = memberSearch.value.trim()
  if (!detailGroup.value || detailMode.value !== 'members' || !query) {
    tenantMembers.value = []
    tenantMembersCount.value = 0
    tenantMembersLoading.value = false
    return
  }
  tenantMembersLoading.value = true
  tenantMembersError.value = ''
  try {
    const data = await getTenantMembers({
      search: query,
      status: 'active',
      page: memberPage.value,
      page_size: memberPageSize
    })
    if (request !== tenantMemberRequest) return
    tenantMembers.value = data?.results || []
    tenantMembersCount.value = data?.count || 0
  } catch {
    if (request !== tenantMemberRequest) return
    tenantMembers.value = []
    tenantMembersCount.value = 0
    tenantMembersError.value = t('management.memberLoadFailed')
  } finally {
    if (request === tenantMemberRequest) tenantMembersLoading.value = false
  }
}

function queueMemberSearch() {
  clearTimeout(memberSearchTimer)
  tenantMemberRequest++
  tenantMembers.value = []
  tenantMembersCount.value = 0
  tenantMembersError.value = ''
  memberPage.value = 1
  tenantMembersLoading.value = !!memberSearch.value.trim()
  if (tenantMembersLoading.value)
    memberSearchTimer = setTimeout(fetchTenantMembers, 250)
}

function changeMemberPage(page) {
  memberPage.value = page
  fetchTenantMembers()
}

async function openDetail(group, mode = 'members', target = null) {
  if (detailSaving.value) return
  detailReturnTarget = target
  detailMode.value = mode
  detailRequest++
  detailMembers.value = []
  detailMemberPage.value = 1
  detailLoaded.value = false
  detailError.value = ''
  detailGroup.value = group
  detailForm.name = group.name
  detailForm.description = group.description || ''
  memberToAdd.value = ''
  memberSearch.value = ''
  queueMemberSearch()
  await loadDetail(group.uuid)
}

async function loadDetail(groupUuid) {
  const request = detailRequest
  detailLoading.value = true
  detailLoaded.value = false
  detailError.value = ''
  try {
    const data = await getTenantGroup(groupUuid)
    if (request !== detailRequest || detailGroup.value?.uuid !== groupUuid)
      return
    detailGroup.value = data
    detailMembers.value = data?.members || []
    detailMemberPage.value = Math.min(
      detailMemberPage.value,
      detailMemberPages.value
    )
    detailLoaded.value = true
  } catch (err) {
    if (request !== detailRequest || detailGroup.value?.uuid !== groupUuid)
      return
    detailError.value = t('management.groupLoadFailed')
  } finally {
    if (request === detailRequest) detailLoading.value = false
  }
}

function closeDetail() {
  if (detailSaving.value) return
  const target = detailReturnTarget
  const uuid = detailGroup.value?.uuid
  detailReturnTarget = null
  detailRequest++
  tenantMemberRequest++
  clearTimeout(memberSearchTimer)
  detailGroup.value = null
  detailMembers.value = []
  detailLoading.value = false
  if (target)
    nextTick(() =>
      nextTick(() => {
        if (detailGroup.value) return
        if (target.isConnected && target.getClientRects().length) {
          target.focus()
          return
        }
        const row = [
          ...document.querySelectorAll('.tenant-groups-page [data-group-uuid]')
        ].find(
          (item) =>
            item.dataset.groupUuid === uuid && item.getClientRects().length
        )
        const selector = target.matches('.row-action-trigger')
          ? '.row-action-trigger'
          : '.tenant-group-name'
        const fallback = document.querySelector(
          '.tenant-groups-page .admin-page-heading button'
        )
        ;(row?.querySelector(selector) || fallback)?.focus()
      })
    )
}

async function saveDetail() {
  if (
    !detailGroup.value ||
    detailSaving.value ||
    detailLoading.value ||
    !detailLoaded.value
  )
    return
  if (!detailForm.name.trim()) {
    detailError.value = t('management.groupNameRequired')
    return
  }
  detailSaving.value = true
  detailError.value = ''
  try {
    const updated = await updateTenantGroup(detailGroup.value.uuid, {
      name: detailForm.name.trim(),
      description: detailForm.description
    })
    detailGroup.value = { ...detailGroup.value, ...updated }
    showSuccess(t('management.groupSaved'))
    await fetchGroups()
  } catch (err) {
    const code = err?.response?.data?.name
    detailError.value =
      code === 'GROUP_NAME_TAKEN'
        ? t('management.groupNameTaken')
        : t('management.groupSaveFailed')
  } finally {
    detailSaving.value = false
  }
}

async function addMember() {
  if (
    !detailGroup.value ||
    !memberToAdd.value ||
    detailSaving.value ||
    detailLoading.value ||
    !detailLoaded.value
  )
    return
  const uuid = detailGroup.value.uuid
  const userId = Number(memberToAdd.value)
  detailSaving.value = true
  detailError.value = ''
  try {
    await addTenantGroupMember(uuid, userId)
    memberToAdd.value = ''
    await loadDetail(uuid)
    await fetchGroups()
  } catch {
    detailError.value = t('management.groupSaveFailed')
  } finally {
    detailSaving.value = false
  }
}

function selectMember(member) {
  memberToAdd.value = String(member.id)
  return addMember()
}

async function removeMember(member) {
  if (
    !detailGroup.value ||
    detailSaving.value ||
    detailLoading.value ||
    !detailLoaded.value
  )
    return
  const uuid = detailGroup.value.uuid
  detailSaving.value = true
  detailError.value = ''
  try {
    await removeTenantGroupMember(uuid, member.id)
    await loadDetail(uuid)
    await fetchGroups()
  } catch {
    detailError.value = t('management.groupSaveFailed')
  } finally {
    detailSaving.value = false
  }
}

const availableMembers = ref([])

onBeforeUnmount(() => {
  clearTimeout(searchTimer)
  clearTimeout(memberSearchTimer)
  listRequest++
  detailRequest++
  tenantMemberRequest++
})

onMounted(fetchGroups)

watch(
  [tenantMembers, detailMembers],
  () => {
    const currentIds = new Set(detailMembers.value.map((item) => item.id))
    availableMembers.value = tenantMembers.value.filter(
      (item) => item.status === 'active' && !currentIds.has(item.id)
    )
  },
  { immediate: true }
)
</script>

<style scoped>
.tenant-groups-empty {
  display: flex;
  justify-content: center;
  padding: 56px 20px;
  text-align: center;
}

.group-member-avatar {
  background: var(--sl-accent);
}

.group-member-avatar.c2 {
  background: #12a594;
}

.group-member-avatar.c3 {
  background: #e08a1e;
}

.group-member-avatar.c4 {
  background: #d6409f;
}

.group-member-avatar.c5 {
  background: #2b8fd6;
}

.group-member-avatar.c6 {
  background: #7a8494;
}

.tenant-groups-empty > div {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 11px;
  max-width: 46ch;
}

.tenant-groups-empty-icon,
.tenant-groups-error-icon {
  display: grid;
  width: 44px;
  height: 44px;
  margin: 0 auto;
  place-items: center;
  border-radius: 22px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-subtle);
}

.tenant-group-sort {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: inherit;
}

.tenant-group-sort:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: 3px;
}

.tenant-groups-error-icon {
  background: #fdeceb;
  color: #d4503f;
}

.tenant-groups-empty-title,
.tenant-groups-error-title {
  display: block;
  color: var(--sl-text-primary);
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.015em;
  line-height: 1.4;
}

.tenant-groups-empty-detail,
.tenant-groups-error-detail {
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
}

.tenant-groups-empty > div > button {
  gap: 6px;
  margin-top: 4px;
  padding-right: 18px;
  padding-left: 18px;
  letter-spacing: normal;
}

.tenant-groups-empty > div > button[data-variant='outline'] {
  border-color: var(--sl-border-strong);
  background: var(--sl-bg-surface);
  color: var(--sl-text-secondary);
}

:global(:root[data-theme='dark'] .tenant-groups-error-icon) {
  background: rgb(242 128 111 / 14%);
  color: #f2806f;
}

:global(:root[data-theme='dark'] .tenant-groups-page .admin-group-thumb) {
  background: #2c2e35;
}

:global(:root[data-theme='dark'] .tenant-group-danger) {
  border-color: rgb(242 128 111 / 30%);
}

.admin-group-desktop-table tbody tr.is-selected td {
  background: var(--sl-brand-soft);
}

.admin-group-desktop-table tbody tr.is-selected td:first-child {
  box-shadow: inset 2px 0 var(--sl-accent);
}

.tenant-groups-page .admin-group-desktop-table {
  min-width: 0;
}

.tenant-groups-page .admin-list-table {
  container-type: inline-size;
}

.tenant-groups-page .tenant-group-name:focus-visible {
  overflow-wrap: anywhere;
  white-space: normal;
}

@container (max-width: 585px) {
  .admin-group-desktop-table col:nth-child(3) {
    width: 14%;
  }

  .admin-group-desktop-table col:nth-child(4) {
    width: 18%;
  }

  .admin-group-desktop-table col:nth-child(5) {
    width: 16%;
  }

  .admin-group-desktop-table :is(th, td) {
    overflow-wrap: anywhere;
  }

  .admin-group-desktop-table td:nth-child(2) > div {
    gap: 8px;
  }
}

.admin-group-desktop-table td.tenant-group-actions {
  /* Keep the icon at the prototype inset with either shared hit target size. */
  padding: 4px calc(30px - var(--sl-dropdown-height) / 2) 6px 0;
}

.tenant-group-actions :deep(.row-action-trigger svg) {
  width: 15px;
  height: 15px;
}

@media (hover: hover) and (min-width: 821px) {
  .tenant-group-actions :deep(.row-action-menu) {
    opacity: 0;
    transition: opacity 120ms ease;
  }

  .admin-group-desktop-table tbody tr:hover :deep(.row-action-menu),
  .admin-group-desktop-table tbody tr:focus-within :deep(.row-action-menu),
  .tenant-group-actions :deep(.row-action-menu-open) {
    opacity: 1;
  }
}

@media (max-width: 820px) {
  .admin-group-card {
    padding-block: 10px;
  }

  .admin-group-card-heading {
    gap: 10px;
    font-size: 13px;
  }

  .admin-group-card-heading > span:last-child {
    font-size: 13px;
    line-height: 1.3;
  }

  .admin-group-card .admin-group-thumb {
    width: 30px;
    height: 30px;
  }

  .admin-group-card.is-selected {
    background: var(--sl-brand-soft);
    box-shadow: inset 2px 0 var(--sl-accent);
  }

  .tenant-groups-empty button {
    min-height: 44px;
  }
}

:global(
  :root:has(.layout-admin) [data-drawer-panel].tenant-group-members-drawer
) {
  max-width: 860px;
  border-radius: 0;
}

:global(.tenant-group-members-drawer [data-drawer-header]) {
  min-height: 68px;
  padding: 10px 18px;
}

:global(.tenant-group-members-drawer [data-drawer-body]) {
  display: flex;
  flex-direction: column;
  padding: 16px 18px;
}

:global(.tenant-group-members-drawer [data-drawer-footer]) {
  padding: 12px 18px;
  background: var(--sl-bg-surface);
}

:global(
  :root:has(.layout-admin) .tenant-group-members-drawer [data-ui-button]
) {
  border-radius: 8px;
}

:global(
  :root:has(.layout-admin)
    .tenant-group-members-drawer
    .form-input.group-member-search
) {
  --sl-form-bg: var(--sl-bg-canvas);
  height: 30px;
  padding-left: 32px;
  font-size: 12.5px;
}

.group-member-row + .group-member-row {
  margin-top: 16px;
}

.group-members-content-fill {
  display: flex;
  flex: 1 1 0;
  flex-direction: column;
  min-height: 100%;
}

.group-members-fill {
  display: flex;
  flex: 1 1 0;
  flex-direction: column;
  min-height: 0;
}

.group-members-fill .group-member-search-wrap {
  flex: 1 1 200px;
  min-height: 30px;
}

.group-members-fill > div:last-child {
  flex: none;
}

:global(
  :root:has(.layout-admin)
    .tenant-group-members-drawer
    .group-members-fill
    .form-input.group-member-search
) {
  height: 100%;
}

@media (min-width: 821px) {
  :global(.tenant-group-members-drawer .group-member-remove) {
    height: 28px;
    padding-inline: 10px;
    font-size: 11.5px;
  }

  :global(.tenant-group-members-drawer [data-drawer-footer] [data-ui-button]) {
    height: 34px;
    padding-inline: 14px;
  }
}

@media (max-width: 820px) {
  :global(.tenant-group-members-drawer .group-member-remove) {
    height: 44px;
    min-height: 44px;
    padding-inline: 10px;
  }

  .group-member-row {
    min-height: 45px;
    padding-block: 0;
  }

  :global(.tenant-group-members-drawer [data-drawer-header]) {
    min-height: 64px;
    padding: 8px 12px;
  }

  :global(.tenant-group-members-drawer [data-drawer-header] > button) {
    display: grid;
    width: 44px;
    height: 44px;
    place-items: center;
  }

  :global(.tenant-group-members-drawer [data-drawer-body]) {
    padding: 14px 12px;
  }

  :global(.tenant-group-members-drawer [data-drawer-footer]) {
    padding: 5px 12px;
  }

  :global(.tenant-group-members-drawer [data-drawer-footer] > div > button) {
    width: 100%;
    min-height: 44px;
  }
}
</style>
