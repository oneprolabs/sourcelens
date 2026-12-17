<template>
  <div class="admin-form-actions">
    <slot name="primary" />
    <slot name="back" />
    <slot name="secondary" />
    <slot name="cancel" />
    <div v-if="$slots.danger" class="admin-form-danger">
      <slot name="danger" />
    </div>
  </div>
</template>

<style scoped>
.admin-form-actions {
  display: flex;
  width: 100%;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.admin-form-danger {
  margin-inline-start: auto;
}

@media (max-width: 820px) {
  .admin-form-actions :deep([data-ui-button]) {
    flex: 1 1 auto;
    min-height: 44px;
    max-width: 100%;
    white-space: normal;
    overflow-wrap: anywhere;
  }

  .admin-form-danger {
    display: flex;
    justify-content: flex-end;
    flex-basis: 100%;
  }

  .admin-form-danger :deep([data-ui-button]) {
    flex: 0 1 auto;
  }
}
</style>
