<template>
  <BaseModal
    :show="targets.length > 0"
    :title="title"
    :icon="result ? undefined : Trash2"
    description-id="group-delete-description"
    confirmation
    :close-on-backdrop="!saving"
    @close="close"
  >
    <div id="group-delete-description">
      <p v-if="result" class="confirmation-description" role="status">
        {{ t('management.groupDeleteResult', result) }}
      </p>
      <i18n-t
        v-else-if="single && !single.skip_reason"
        keypath="management.groupDeleteSingleImpact"
        tag="p"
        scope="global"
        class="confirmation-description"
      >
        <template #members
          ><strong>{{ single.member_count }}</strong></template
        >
        <template #assistants
          ><strong>{{ single.assistant_count }}</strong></template
        >
      </i18n-t>
      <p v-else class="confirmation-description">
        {{ t('management.groupDeleteScope') }}
      </p>
    </div>
    <BaseLoading v-if="loading" />
    <p
      v-if="error"
      ref="errorNote"
      role="alert"
      tabindex="-1"
      class="mt-2 text-sm text-danger-700"
    >
      {{ error }}
    </p>
    <ul v-if="result?.skipped_items?.length" class="group-delete-list">
      <li v-for="item in result.skipped_items" :key="item.uuid">
        <strong>{{
          snapshot.find((group) => group.uuid === item.uuid)?.name
        }}</strong>
        <p>{{ t('management.groupForeignAssociations') }}</p>
      </li>
    </ul>
    <ul
      v-else-if="
        review &&
        !result &&
        (!single || single.skip_reason || single.assistants.length)
      "
      class="group-delete-list"
    >
      <li v-for="group in review.groups" :key="group.uuid">
        <strong v-if="!single">{{ group.name }}</strong>
        <p v-if="group.skip_reason" class="text-warning-700">
          {{ t('management.groupForeignAssociations') }}
        </p>
        <template v-else>
          <p v-if="!single">
            {{
              t('management.groupDeleteHint', {
                members: group.member_count,
                assistants: group.assistant_count
              })
            }}
          </p>
          <details
            v-if="group.assistants.length"
            class="group-delete-assistants"
          >
            <summary>{{ t('management.groupDeleteSeeAssistants') }}</summary>
            <ul>
              <li v-for="assistant in group.assistants" :key="assistant.uuid">
                {{ assistant.name }}
              </li>
            </ul>
          </details>
        </template>
      </li>
    </ul>
    <template #footer>
      <BaseButton
        ref="cancelButton"
        variant="outline"
        :disabled="saving"
        @click="close"
        >{{ t(result ? 'common.close' : 'common.cancel') }}</BaseButton
      >
      <BaseButton
        v-if="!result && !loading && (!review || conflict)"
        :disabled="saving"
        @click="load(true)"
        >{{ t('management.groupReviewAgain') }}</BaseButton
      >
      <BaseButton
        v-if="review && !result && !conflict"
        variant="danger"
        :disabled="!canDelete"
        :loading="saving"
        @click="submit"
        >{{ t('common.delete') }}</BaseButton
      >
    </template>
  </BaseModal>
</template>

<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { Trash2 } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import { deleteTenantGroups, getTenantGroups } from '@/api/tenant'

const props = defineProps({ targets: { type: Array, default: () => [] } })
const emit = defineEmits(['close', 'applied'])
const { t } = useI18n()
const snapshot = ref([])
const review = ref(null)
const result = ref(null)
const loading = ref(false)
const saving = ref(false)
const conflict = ref(false)
const error = ref('')
const cancelButton = ref(null)
const errorNote = ref(null)
let generation = 0
const single = computed(() =>
  snapshot.value.length === 1 ? review.value?.groups[0] : null
)
const title = computed(() => {
  if (result.value) return t('management.groupDeleteResultTitle')
  if (snapshot.value.length === 1)
    return t('management.groupDeleteSingleTitle', {
      name: single.value?.name || snapshot.value[0].name
    })
  return t('management.groupDeleteManyTitle', { count: snapshot.value.length })
})
const canDelete = computed(
  () =>
    !loading.value &&
    !saving.value &&
    !conflict.value &&
    review.value?.groups.some((group) => !group.skip_reason)
)
function fail(err, preview = false) {
  conflict.value = [403, 404, 409].includes(err?.response?.status)
  error.value = t(
    conflict.value
      ? 'management.groupSelectionChanged'
      : preview
        ? 'management.groupLoadFailed'
        : 'management.groupSaveFailed'
  )
}
async function load(refresh = false) {
  if (loading.value || saving.value || !snapshot.value.length) return
  const current = generation
  loading.value = true
  review.value = null
  error.value = ''
  try {
    let targets = snapshot.value.map((row) => ({ ...row }))
    if (refresh) {
      const response = await getTenantGroups()
      targets = targets.map((target) => {
        const group = response.results.find((row) => row.uuid === target.uuid)
        if (!group) throw { response: { status: 409 } }
        return { ...group }
      })
    }
    const response = await deleteTenantGroups({
      groups: targets.map(({ uuid, version }) => ({ uuid, version })),
      preview: true
    })
    if (current !== generation) return
    snapshot.value = targets
    review.value = response
    conflict.value = false
  } catch (err) {
    if (current === generation) fail(err, true)
  } finally {
    if (current === generation) loading.value = false
  }
  if (refresh) await focusFeedback(current)
}
async function submit() {
  if (!canDelete.value || result.value) return
  const current = generation
  const payload = {
    groups: snapshot.value.map(({ uuid, version }) => ({ uuid, version })),
    preview: false,
    confirmation: review.value.confirmation
  }
  saving.value = true
  error.value = ''
  try {
    const response = await deleteTenantGroups(payload)
    if (current !== generation) return
    result.value = response
    emit('applied', response)
  } catch (err) {
    if (current === generation) fail(err)
  } finally {
    if (current === generation) saving.value = false
  }
  await focusFeedback(current)
}
async function focusFeedback(current) {
  await nextTick()
  if (current !== generation) return
  ;(errorNote.value || cancelButton.value?.$el)?.focus()
}
function close() {
  if (!saving.value) emit('close', conflict.value)
}
watch(
  () => props.targets,
  () => {
    generation++
    snapshot.value = props.targets.map((row) => ({ ...row }))
    review.value = null
    result.value = null
    error.value = ''
    conflict.value = false
    loading.value = false
    saving.value = false
    if (snapshot.value.length) load()
  },
  { immediate: true }
)
</script>

<style scoped>
:global(
  [aria-describedby='group-delete-description'] .modal-confirmation-title
) {
  overflow-wrap: anywhere;
}
.group-delete-list {
  color: var(--sl-text-secondary);
  font-size: 13px;
  overflow-wrap: anywhere;
}
.group-delete-list > li:not(:empty) {
  margin-top: 10px;
}
.group-delete-list > li + li {
  border-top: 1px solid var(--sl-border-default);
  padding-top: 10px;
}
.group-delete-assistants summary {
  display: list-item;
  min-height: 28px;
  align-content: center;
  color: var(--sl-brand-strong);
  cursor: pointer;
}
.group-delete-assistants ul {
  list-style: disc;
  padding-inline-start: 20px;
}
@media (max-width: 820px) and (any-pointer: coarse) {
  .group-delete-assistants summary {
    min-height: 44px;
  }
}
</style>
