<template>
  <BaseModal
    :show="show"
    :title="t('auth.login')"
    max-width="sm"
    @close="$emit('close')"
  >
    <div class="mb-5 text-center">
      <BrandLogo variant="mark" class="mx-auto mb-4 flex h-8 justify-center" />
      <p class="mx-auto max-w-[16rem] text-sm leading-relaxed text-theme-muted">
        {{ t('auth.codeLogin.modalSubtitle') }}
      </p>
    </div>

    <LoginForm @success="$emit('success')" />
  </BaseModal>
</template>

<script setup>
import { useI18n } from 'vue-i18n'

import LoginForm from '@/components/auth/LoginForm.vue'
import BrandLogo from '@/components/layout/BrandLogo.vue'
import BaseModal from '@/components/ui/BaseModal.vue'

defineProps({
  show: {
    type: Boolean,
    default: false
  }
})

defineEmits(['close', 'success'])

const { t } = useI18n()
</script>
