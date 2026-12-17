<template>
  <article
    class="admin-group-card min-w-0"
    :class="{ 'is-selected': selected }"
    @click="$emit('detail')"
  >
    <label class="admin-member-card-selection" @click.stop>
      <input
        type="checkbox"
        class="admin-record-checkbox"
        :checked="selected"
        :disabled="disabled"
        :aria-label="
          t('common.selectRow', {
            name: member.display_name || member.username || member.email
          })
        "
        @change="select"
      />
    </label>
    <button
      type="button"
      class="admin-group-card-heading"
      @click.stop="$emit('detail')"
    >
      <span class="admin-avatar">{{
        (member.display_name || member.username || member.email).charAt(0)
      }}</span>
      <span class="min-w-0">
        <span
          class="block text-sm font-semibold text-ink-900 [overflow-wrap:anywhere]"
          >{{ member.display_name || member.username || member.email }}</span
        >
        <span class="member-email block truncate" :title="member.email">{{
          member.email
        }}</span>
      </span>
    </button>
    <dl>
      <div class="admin-group-card-meta">
        <dt>{{ t('management.roles') }}</dt>
        <dd>
          <span
            class="admin-member-role"
            :class="{ 'is-admin': member.role === 'tenant_admin' }"
            >{{ roleLabel }}</span
          >
        </dd>
      </div>
      <div class="admin-group-card-meta">
        <dt>{{ t('management.memberStatus') }}</dt>
        <dd class="admin-member-status">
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
          />{{ statusLabel }}
        </dd>
      </div>
      <div class="admin-group-card-meta admin-member-extra">
        <dt>{{ t('management.memberGroups') }}</dt>
        <dd class="break-words">
          {{
            member.groups?.length
              ? member.groups.map((group) => group.name).join(' / ')
              : '—'
          }}
        </dd>
      </div>
      <div class="admin-group-card-meta">
        <dt>{{ t('management.memberLastLogin') }}</dt>
        <dd>
          <time
            v-if="member.last_login"
            :datetime="member.last_login"
            :title="dateTimeLabel"
            >{{ lastLogin }}</time
          ><span v-else>{{ lastLogin }}</span>
        </dd>
      </div>
      <div class="admin-group-card-meta admin-member-extra">
        <dt>{{ t('management.memberRuns') }}</dt>
        <dd class="font-mono">{{ member.runs_30d ?? 0 }}</dd>
      </div>
    </dl>
    <div class="admin-group-card-actions" @click.stop>
      <RowActionMenu
        :actions="actions"
        :label="`${t('common.moreActions')} · ${member.display_name || member.username || member.email}`"
        mobile-sheet
        @select="(action, trigger) => $emit('action', action, trigger)"
      />
    </div>
  </article>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'

const props = defineProps({
  member: { type: Object, required: true },
  selected: Boolean,
  disabled: Boolean,
  roleLabel: { type: String, required: true },
  statusLabel: { type: String, required: true },
  lastLogin: { type: String, required: true },
  actions: { type: Array, required: true }
})
const emit = defineEmits(['select', 'detail', 'action'])
const { t } = useI18n()
const dateTimeLabel = computed(() => {
  const date = new Date(props.member.last_login)
  return Number.isNaN(date.getTime())
    ? props.member.last_login
    : date.toLocaleString()
})

function select() {
  if (!props.disabled) emit('select')
}
</script>

<style scoped>
.admin-group-card.is-selected {
  background: var(--sl-brand-soft);
  box-shadow: inset 2px 0 var(--sl-accent);
}

.admin-group-card-meta {
  padding-top: 4px;
}

.admin-group-card-heading > span:last-child {
  flex: 1;
}

@media (max-width: 820px) {
  .admin-group-card-heading {
    gap: 10px;
  }
  .admin-group-card-actions :deep(.row-action-trigger svg) {
    width: 15px;
    height: 15px;
    transform: rotate(90deg);
  }
}
</style>
