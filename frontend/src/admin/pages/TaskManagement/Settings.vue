<template>
  <AdminLayout>
    <div class="task-settings-page">
      <header class="admin-page-heading mb-4">
        <div class="admin-heading-copy">
          <h1>{{ t('taskManagement.settings.title') }}</h1>
          <p>{{ t('taskManagement.settings.subtitle') }}</p>
        </div>
      </header>
      <TaskConfigSection />
    </div>
  </AdminLayout>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import TaskConfigSection from '@/components/task-management/TaskConfigSection.vue'

const { t } = useI18n()
</script>

<style scoped>
:global(.admin-page-content:has(> .task-settings-page)) {
  height: auto;
}
.task-settings-page .admin-page-heading {
  min-height: 26px;
  margin-bottom: 12px;
}
</style>
