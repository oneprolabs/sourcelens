<template>
  <div
    v-if="modelConfigured === false"
    class="model-setup-notice"
    role="status"
  >
    <p>
      {{ t(canManage ? 'lens.modelSetup.admin' : 'lens.modelSetup.member') }}
    </p>
    <router-link v-if="canManage" to="/management/llm/config">
      {{ t('lens.modelSetup.configure') }}
    </router-link>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { getModelAvailability } from '@/api/lens'
import { useUserStore } from '@/store/user'
import { canManageTenantModels } from '@/utils/modelSetup'

const userStore = useUserStore()
const { t } = useI18n()
const modelConfigured = ref(null)
const canManage = computed(() =>
  canManageTenantModels(userStore.userInfo, userStore.delegation)
)

onMounted(async () => {
  try {
    modelConfigured.value =
      (await getModelAvailability())?.model_configured ?? null
  } catch {
    modelConfigured.value = null
  }
})
</script>

<style scoped>
.model-setup-notice {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 8px 14px;
  width: 100%;
  max-width: 720px;
  border: 1px solid #e5c16e;
  border-radius: 10px;
  padding: 12px 16px;
  color: #704b0b;
  background: #fff8e8;
  font-size: 13px;
  line-height: 1.5;
}

.model-setup-notice p {
  margin: 0;
}

.model-setup-notice a {
  color: inherit;
  font-weight: 600;
  text-decoration: underline;
  text-underline-offset: 3px;
}

.model-setup-notice a:focus-visible {
  outline: 2px solid currentColor;
  outline-offset: 3px;
}

:global(:root[data-theme='dark']) .model-setup-notice {
  border-color: #806329;
  color: #f2d99e;
  background: #39301f;
}
</style>
