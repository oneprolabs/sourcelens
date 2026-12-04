<template>
  <BaseDrawer
    :show="show"
    :title="drawerTitle"
    :subtitle="drawerSubtitle"
    width="5xl"
    :panel-class="
      embedded
        ? 'knowledge-drawer knowledge-form-drawer knowledge-setup-drawer'
        : 'knowledge-drawer knowledge-form-drawer'
    "
    @close="$emit('close')"
  >
    <div class="datasource-wizard-layout">
      <aside class="datasource-wizard-sidebar">
        <nav
          ref="wizardNavigation"
          class="datasource-wizard-steps"
          :class="{ 'datasource-wizard-standalone': !embedded }"
          :aria-label="t('lensAdmin.wizard.stepNavigation')"
        >
          <div
            v-for="(step, i) in visibleWizardSteps"
            :key="step.key"
            class="datasource-wizard-item"
          >
            <button
              type="button"
              class="datasource-wizard-step"
              :class="{
                'datasource-wizard-step-active': step.index === wizardStep,
                'datasource-wizard-step-complete':
                  step.index < wizardStep || step.skipped
              }"
              :aria-label="step.title"
              :aria-current="step.index === wizardStep ? 'step' : undefined"
              :disabled="
                saving ||
                step.skipped ||
                (mode !== 'edit' && step.index > wizardStep)
              "
              @click="goToWizardStep(step.index)"
            >
              <span class="datasource-wizard-number" aria-hidden="true">
                <CheckIcon
                  v-if="embedded && (step.index < wizardStep || step.skipped)"
                  class="h-4 w-4"
                />
                <span v-else>{{
                  step.index < wizardStep || step.skipped ? '✓' : i + 1
                }}</span>
              </span>
              <span class="datasource-wizard-step-copy">
                <strong>{{ step.title }}</strong>
              </span>
            </button>
            <span
              v-if="i < visibleWizardSteps.length - 1"
              class="datasource-wizard-connector"
              aria-hidden="true"
            />
          </div>
        </nav>
      </aside>

      <section class="datasource-wizard-panel">
        <div v-if="embedded" class="datasource-wizard-lead">
          <h3 ref="stepHeading" tabindex="-1">{{ activeWizardStep.title }}</h3>
          <p>{{ stepHint }}</p>
        </div>
        <div v-if="activeStepKey === 'basic'" class="space-y-5">
          <div v-if="!embedded" class="datasource-source-lead">
            <span>{{ t('lensAdmin.datasourceWizard.sourceLead') }}</span
            ><strong>{{
              t('lensAdmin.datasourceWizard.sourceConnectionLead')
            }}</strong
            ><span>{{ t('lensAdmin.datasourceWizard.sourcePublicLead') }}</span>
          </div>
          <div
            class="datasource-source-options"
            :class="{ 'datasource-source-standalone': !embedded }"
            role="group"
            :aria-label="t('lensAdmin.fields.type')"
          >
            <button
              v-for="type in sourceTypes"
              :key="type.value"
              type="button"
              class="datasource-source-option"
              :class="{
                'datasource-source-selected': form.source_type === type.value
              }"
              :aria-pressed="form.source_type === type.value"
              :disabled="saving"
              @click="selectSourceType(type.value)"
            >
              <span class="datasource-source-icon" aria-hidden="true">
                <component
                  :is="sourceTypeIcon(type.value)"
                  :size="embedded ? 18 : 15"
                />
              </span>
              <span
                ><strong>{{ type.label }}</strong
                ><small>{{
                  type.connectionHint
                    ? `${type.description} · ${type.connectionHint}`
                    : type.description
                }}</small></span
              >
            </button>
          </div>
        </div>
        <div
          v-else-if="['connection', 'content'].includes(activeStepKey)"
          :class="
            activeStepKey === 'content' && !embedded
              ? 'datasource-content-standalone'
              : 'space-y-5'
          "
        >
          <i18n-t
            v-if="
              activeStepKey === 'content' &&
              !embedded &&
              (selectedConnection ||
                (isRepositoryPlugin && !form.connection_uuid))
            "
            :keypath="
              selectedConnection
                ? 'lensAdmin.datasourceWizard.contentViaConnection'
                : 'lensAdmin.datasourceWizard.contentViaPublic'
            "
            tag="p"
            scope="global"
            class="datasource-source-lead datasource-content-lead"
          >
            <template #access>
              <strong>{{
                selectedConnection?.name ||
                t('lensAdmin.datasourceWizard.publicAccess')
              }}</strong>
            </template>
          </i18n-t>
          <p
            v-else-if="
              activeStepKey === 'content' && !embedded && connectionUnavailable
            "
            class="rounded-lg border border-danger-200 bg-danger-50 p-3 text-sm text-danger-700"
            role="alert"
          >
            {{
              t('lensAdmin.datasourceWizard.selectedConnectionUnavailable', {
                source: selectedSourceTypeLabel
              })
            }}
          </p>
          <FormRow
            v-if="activeStepKey === 'content'"
            :label="
              t(
                embedded
                  ? 'lensAdmin.fields.name'
                  : 'lensAdmin.datasourceWizard.knowledgeName'
              )
            "
            :for-id="datasourceNameId"
            class="datasource-content-name"
            required
          >
            <input
              :id="datasourceNameId"
              v-model="form.name"
              class="form-input"
              required
            />
          </FormRow>
          <template
            v-if="isPluginSourceType(form.source_type) && !isManagedWorkspace"
          >
            <section
              v-if="activeStepKey === 'connection'"
              :class="{ 'connection-standalone': !embedded }"
            >
              <p
                v-if="connectionUnavailable || !activePluginConnections.length"
                class="connection-notice"
                :class="
                  connectionUnavailable || pluginConnections.length
                    ? 'bg-danger-50 text-danger-700'
                    : 'bg-warning-50 text-warning-700'
                "
              >
                <KeyRoundIcon class="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{{
                  t(
                    connectionUnavailable
                      ? 'lensAdmin.datasourceWizard.selectedConnectionUnavailable'
                      : pluginConnections.length
                        ? 'lensAdmin.datasourceWizard.connectionsUnavailable'
                        : !embedded && isRepositoryPlugin
                          ? 'lensAdmin.datasourceWizard.noRepositoryConnections'
                          : 'lensAdmin.datasourceWizard.noConnections',
                    { source: selectedSourceTypeLabel }
                  )
                }}</span>
              </p>
              <p v-else class="datasource-source-lead">
                {{ t('lensAdmin.datasourceWizard.connectionLead') }}
              </p>
              <fieldset
                class="connection-options"
                :aria-invalid="connectionFieldInvalid || connectionUnavailable"
              >
                <legend class="sr-only">
                  {{ t('lensAdmin.pages.connections.label') }}
                </legend>
                <label
                  v-for="connection in pluginConnections"
                  :key="connection.uuid"
                  class="connection-card"
                  :class="{
                    'connection-card-selected':
                      form.connection_uuid === connection.uuid,
                    'connection-card-disabled': connection.status !== 'active'
                  }"
                >
                  <input
                    type="radio"
                    name="datasource-connection"
                    class="sr-only"
                    :value="connection.uuid"
                    :checked="form.connection_uuid === connection.uuid"
                    :disabled="saving || connection.status !== 'active'"
                    @change="handlePluginConnectionChange(connection.uuid)"
                  />
                  <span class="connection-card-icon" aria-hidden="true">
                    <KeyRoundIcon class="h-4 w-4" />
                  </span>
                  <span class="connection-card-copy">
                    <span class="connection-card-title">{{
                      connection.name
                    }}</span>
                    <span
                      v-if="connection.endpoint"
                      class="connection-card-description"
                      >{{ connection.endpoint }}</span
                    >
                    <span class="connection-card-description">{{
                      t('lensAdmin.datasourceWizard.connectionUsage', {
                        count: connection.datasource_count || 0
                      })
                    }}</span>
                  </span>
                  <span
                    class="connection-card-status"
                    :class="
                      connection.status === 'active'
                        ? 'text-success-700'
                        : 'text-danger-700'
                    "
                    >{{
                      connection.status === 'active'
                        ? t('common.status.active')
                        : t('common.status.disabled')
                    }}</span
                  >
                </label>
                <label
                  v-if="isRepositoryPlugin"
                  class="connection-card"
                  :class="{ 'connection-card-selected': !form.connection_uuid }"
                >
                  <input
                    type="radio"
                    name="datasource-connection"
                    class="sr-only"
                    value=""
                    :checked="!form.connection_uuid"
                    :disabled="saving"
                    @change="handlePluginConnectionChange('')"
                  />
                  <span class="connection-card-icon" aria-hidden="true">
                    <EyeIcon class="h-4 w-4" />
                  </span>
                  <span class="connection-card-copy">
                    <span class="connection-card-title">{{
                      t('lensAdmin.datasourceWizard.publicAccess')
                    }}</span>
                    <span class="connection-card-description">{{
                      t('lensAdmin.datasourceWizard.publicAccessHint')
                    }}</span>
                  </span>
                </label>
                <component
                  :is="inlineConnections ? 'button' : 'a'"
                  :type="inlineConnections ? 'button' : undefined"
                  :disabled="inlineConnections && saving ? true : undefined"
                  :href="
                    inlineConnections
                      ? undefined
                      : '/management/lens/resources/connections'
                  "
                  :target="inlineConnections ? undefined : '_blank'"
                  :rel="inlineConnections ? undefined : 'noopener noreferrer'"
                  class="connection-card"
                  @click="inlineConnections && $emit('create-connection')"
                >
                  <span class="connection-card-icon" aria-hidden="true">
                    <PlusIcon class="h-4 w-4" />
                  </span>
                  <span class="connection-card-copy">
                    <span class="connection-card-title">{{
                      t('lensAdmin.datasourceWizard.newSourceConnection', {
                        source: selectedSourceTypeLabel
                      })
                    }}</span>
                    <span class="connection-card-description">{{
                      t('lensAdmin.datasourceWizard.reuseConnectionHint')
                    }}</span>
                  </span>
                </component>
              </fieldset>
              <button
                v-if="inlineConnections"
                type="button"
                class="connection-refresh text-xs font-medium text-brand-600 hover:text-brand-700"
                :disabled="saving"
                @click="$emit('refresh-connections')"
              >
                {{ t('common.refresh') }}
              </button>
            </section>
            <div
              v-if="testingConnection && form.plugin_key !== 'feishu'"
              class="flex items-center gap-2 rounded-md border border-primary-200 bg-primary-50 p-3 text-sm text-primary-700"
            >
              <LoaderCircleIcon class="h-4 w-4 animate-spin" />
              <span>{{ t('lensAdmin.datasourceWizard.loadingGitScope') }}</span>
            </div>
            <p
              v-if="
                activeStepKey === 'content' && selectedConnectionScopeSummary
              "
              class="text-xs text-ink-500"
            >
              {{ selectedConnectionScopeSummary }}
            </p>
            <ManifestSchemaForm
              v-if="activeStepKey === 'content' && datasourceSchema"
              :class="{
                'datasource-repository-fields min-[821px]:!space-y-0':
                  !embedded && isRepositoryPlugin
              }"
              :model-value="config"
              :resources="pluginResources"
              :loading-resource="loadingResourceOptions"
              :schema="datasourceSchema"
              :normalize-custom-resource="
                form.plugin_key === 'github'
                  ? normalizeGitHubRepositoryAddress
                  : undefined
              "
              :custom-resource-label="
                t('lensAdmin.connections.repositoryAddress')
              "
              :custom-resource-placeholder="
                form.plugin_key === 'gitlab'
                  ? 'group/project or https://gitlab.example/group/project'
                  : 'owner/repo or https://github.com/owner/repo'
              "
              :add-array-item-label="t('common.add')"
              :remove-array-item-label="t('common.delete')"
              :empty-resource-text="t('lensAdmin.pluginForm.noResourcesLoaded')"
              :tree-search-placeholder="
                t('lensAdmin.pluginForm.searchResources')
              "
              :resource-search-empty-text="
                t('lensAdmin.pluginForm.noMatchingResources')
              "
              :resource-count-label="t('lensAdmin.pluginForm.resources')"
              :selected-count-label="t('lensAdmin.pluginForm.selected')"
              :invalid-fields="missingDatasourceFields"
              :required-field-error="
                t('lensAdmin.datasourceWizard.requiredField')
              "
              :private-resource-label="t('lensAdmin.pluginForm.private')"
              :select-option-label="t('lensAdmin.pluginForm.selectOption')"
              :loading-options-label="t('lensAdmin.pluginForm.loadingOptions')"
              @resource-options-request="
                $emit('request-resource-options', $event)
              "
              @update:model-value="updatePluginConfig"
            >
              <template #field-actions="{ field }">
                <BaseButton
                  v-if="
                    isRepositoryPlugin &&
                    form.connection_uuid &&
                    ['repositories', 'projects'].includes(field.key) &&
                    connectionResult?.details?.next_cursor
                  "
                  size="sm"
                  variant="secondary"
                  :disabled="loadingMoreRepositories || testingConnection"
                  @click="$emit('load-more-repositories')"
                >
                  {{
                    t(
                      loadingMoreRepositories
                        ? 'common.loading'
                        : 'common.loadMore'
                    )
                  }}
                </BaseButton>
              </template>
              <template #field-suffix="{ field, index }">
                <span
                  v-if="
                    form.plugin_key === 'feishu' &&
                    field.key === 'resource_urls' &&
                    index !== undefined
                  "
                  class="flex h-9 w-9 shrink-0 items-center justify-center"
                  :class="{
                    'text-primary-600':
                      feishuResourceStatus(index) === 'checking',
                    'text-success-600':
                      feishuResourceStatus(index) === 'success',
                    'text-danger-600': feishuResourceStatus(index) === 'failed'
                  }"
                  :title="feishuResourceLabel(index)"
                  role="status"
                  :aria-label="feishuResourceLabel(index)"
                >
                  <LoaderCircleIcon
                    v-if="feishuResourceStatus(index) === 'checking'"
                    class="h-3.5 w-3.5 animate-spin"
                  />
                  <CheckCircleIcon
                    v-else-if="feishuResourceStatus(index) === 'success'"
                    class="h-3.5 w-3.5"
                  />
                  <XCircleIcon
                    v-else-if="feishuResourceStatus(index) === 'failed'"
                    class="h-3.5 w-3.5"
                  />
                </span>
              </template>
            </ManifestSchemaForm>
            <div v-if="showRepositoryCheck" class="space-y-3">
              <BaseButton
                variant="outline"
                :disabled="
                  (!config.repositories?.length && !config.projects?.length) ||
                  testingConnection
                "
                @click="$emit('test-connection')"
              >
                {{ t('lensAdmin.datasourceWizard.checkRepositoryAccess') }}
              </BaseButton>
              <p
                v-if="repositoryCheckMessage"
                class="repository-check-banner"
                :class="{
                  'repository-check-success': repositoryCheckSucceeded
                }"
                :role="repositoryCheckSucceeded ? 'status' : 'alert'"
              >
                <component
                  :is="
                    repositoryCheckSucceeded ? CheckCircleIcon : KeyRoundIcon
                  "
                  aria-hidden="true"
                />
                <span>{{ repositoryCheckMessage }}</span>
              </p>
              <div
                v-for="item in connectionResult?.details
                  ?.validatedRepositories || []"
                :key="item.repository"
                class="text-xs text-ink-600"
              >
                {{ item.repository }} ·
                {{
                  item.private
                    ? t('lensAdmin.pluginForm.private')
                    : t('lensAdmin.datasourceWizard.publicRepository')
                }}
                · {{ item.default_branch }}
              </div>
            </div>
          </template>
          <template v-else-if="isGitSourceType(form.source_type)">
            <FormRow
              v-if="activeStepKey === 'connection'"
              :label="t('lensAdmin.fields.credential')"
              required
            >
              <div class="flex flex-col gap-2">
                <div class="flex gap-2">
                  <BaseSelect
                    :model-value="form.credential_uuid"
                    @update:model-value="handleCredentialChange"
                  >
                    <option value="">
                      {{ t('lensAdmin.datasourceWizard.selectCredential') }}
                    </option>
                    <option
                      v-for="credential in filteredCredentials"
                      :key="credential.uuid"
                      :value="credential.uuid"
                    >
                      {{ credentialOptionLabel(credential) }}
                    </option>
                  </BaseSelect>
                  <BaseButton
                    class="shrink-0"
                    size="sm"
                    variant="outline"
                    :disabled="refreshingCredentials"
                    :title="t('common.refresh')"
                    @click="$emit('refresh-credentials')"
                  >
                    <RefreshCwIcon
                      class="h-4 w-4"
                      :class="{ 'animate-spin': refreshingCredentials }"
                    />
                    <span class="sr-only">{{ t('common.refresh') }}</span>
                  </BaseButton>
                </div>
              </div>
            </FormRow>
            <div
              v-if="activeStepKey === 'connection' && selectedCredential"
              class="grid gap-2 rounded-md border border-line bg-surface-sunken p-3 text-xs text-ink-600"
            >
              <div class="flex flex-wrap items-center gap-2">
                <span class="font-medium text-ink-900">
                  {{ selectedCredential.name }}
                </span>
                <span
                  class="rounded border border-line bg-surface px-1.5 py-0.5"
                >
                  {{ credentialProviderText(selectedCredential) }}
                </span>
                <span
                  class="rounded border px-1.5 py-0.5"
                  :class="credentialValidationClass(selectedCredential)"
                >
                  {{ credentialValidationText(selectedCredential) }}
                </span>
              </div>
              <div class="break-all font-mono">
                {{ credentialScopeText(selectedCredential) }}
              </div>
            </div>
            <FormRow
              v-if="
                activeStepKey === 'content' &&
                !testingConnection &&
                gitBranchOptions.length
              "
              :label="t('lensAdmin.fields.branch')"
              required
            >
              <BaseSelect v-model="config.branch">
                <option value="">
                  {{ t('lensAdmin.datasourceWizard.branchPlaceholder') }}
                </option>
                <option
                  v-for="branch in gitBranchOptions"
                  :key="branch"
                  :value="branch"
                >
                  {{ branch }}
                </option>
              </BaseSelect>
            </FormRow>
          </template>
          <template v-else-if="isManagedWorkspace">
            <div v-if="isFileUpload" class="file-upload-panel">
              <button
                ref="fileUploadDropzone"
                type="button"
                class="file-upload-dropzone"
                :class="{ 'file-upload-dropzone-active': fileUploadDragging }"
                :aria-labelledby="`${fileUploadId}-label`"
                :aria-describedby="`${fileUploadId}-hint`"
                @click="fileUploadInput?.click()"
                @dragover.prevent="fileUploadDragging = true"
                @dragleave.prevent="fileUploadDragging = false"
                @drop.prevent="handleFileUploadDrop"
              >
                <ArrowUpToLineIcon
                  class="h-6 w-6 text-ink-400"
                  aria-hidden="true"
                />
                <span
                  :id="`${fileUploadId}-label`"
                  class="text-sm font-semibold leading-[1.4] text-ink-900"
                >
                  {{ t('lensAdmin.datasourceWizard.fileUploadChoose') }}
                </span>
                <span :id="`${fileUploadId}-hint`" class="file-upload-hint">
                  {{ t('lensAdmin.datasourceWizard.fileUploadHint') }}
                </span>
              </button>
              <input
                ref="fileUploadInput"
                type="file"
                class="hidden"
                multiple
                :accept="DATASOURCE_UPLOAD_ACCEPT"
                @change="handleFileUploadChange"
              />
              <p class="text-xs leading-5 text-ink-500">
                {{ t('lensAdmin.datasourceWizard.fileUploadDesc') }}
              </p>
              <ul
                v-if="uploadFiles.length"
                ref="fileUploadList"
                class="divide-y divide-line rounded-md border border-line"
              >
                <li
                  v-for="file in uploadFiles"
                  :key="`${file.name}:${file.size}:${file.lastModified}`"
                  class="file-upload-row"
                >
                  <span
                    class="min-w-0 truncate text-sm text-ink-800"
                    :title="file.name"
                  >
                    {{ file.name }}
                  </span>
                  <span class="shrink-0 text-right text-xs text-ink-500">
                    {{ formatUploadFileSize(file.size) }}
                  </span>
                  <button
                    type="button"
                    class="file-upload-remove"
                    :aria-label="
                      t('lensAdmin.upload.remove', { name: file.name })
                    "
                    :title="t('common.delete')"
                    @click="removeUploadFile(file, $event)"
                  >
                    <XIcon class="h-4 w-4" aria-hidden="true" />
                  </button>
                </li>
              </ul>
            </div>
            <FormRow
              :label="t('lensAdmin.fields.lensnode')"
              :for-id="datasourceNodeId"
              required
            >
              <BaseSelect
                :id="datasourceNodeId"
                v-model="form.lensnode_uuid"
                :aria-label="t('lensAdmin.fields.lensnode')"
                required
              >
                <option value="">
                  {{ t('lensAdmin.placeholders.selectLensNode') }}
                </option>
                <option
                  v-for="node in onlineLensNodes"
                  :key="node.uuid"
                  :value="node.uuid"
                >
                  {{ node.name }} · {{ node.workspace_path || '/workspace' }}
                </option>
              </BaseSelect>
              <p v-if="!embedded" class="mt-1 text-xs text-ink-500">
                {{ t('lensAdmin.datasourceWizard.onlineNodeHint') }}
              </p>
            </FormRow>
            <div
              v-if="!isFileUpload"
              class="rounded-md border border-primary-200 bg-primary-50 p-3 text-sm text-primary-800"
            >
              {{ t('lensAdmin.datasourceWizard.managedWorkspaceDesc') }}
            </div>
            <p v-if="!onlineLensNodes.length" class="text-xs text-warning-700">
              {{ t('lensAdmin.datasourceWizard.noOnlineNodes') }}
            </p>
          </template>
          <template v-else>
            <FormRow
              v-if="activeStepKey === 'connection'"
              :label="t('lensAdmin.fields.credential')"
              required
            >
              <div class="flex flex-col gap-2">
                <div class="flex gap-2">
                  <BaseSelect
                    :model-value="form.credential_uuid"
                    @update:model-value="handleCredentialChange"
                  >
                    <option value="">
                      {{
                        t('lensAdmin.datasourceWizard.selectFeishuCredential')
                      }}
                    </option>
                    <option
                      v-for="credential in filteredCredentials"
                      :key="credential.uuid"
                      :value="credential.uuid"
                    >
                      {{ credentialOptionLabel(credential) }}
                    </option>
                  </BaseSelect>
                  <BaseButton
                    class="shrink-0"
                    size="sm"
                    variant="outline"
                    :disabled="refreshingCredentials"
                    :title="t('common.refresh')"
                    @click="$emit('refresh-credentials')"
                  >
                    <RefreshCwIcon
                      class="h-4 w-4"
                      :class="{ 'animate-spin': refreshingCredentials }"
                    />
                    <span class="sr-only">{{ t('common.refresh') }}</span>
                  </BaseButton>
                </div>
              </div>
            </FormRow>
            <div
              v-if="activeStepKey === 'connection' && selectedCredential"
              class="grid gap-2 rounded-md border border-line bg-surface-sunken p-3 text-xs text-ink-600"
            >
              <div class="flex flex-wrap items-center gap-2">
                <span class="font-medium text-ink-900">
                  {{ selectedCredential.name }}
                </span>
                <span
                  class="rounded border border-line bg-surface px-1.5 py-0.5"
                >
                  {{ credentialProviderText(selectedCredential) }}
                </span>
                <span
                  class="rounded border px-1.5 py-0.5"
                  :class="credentialValidationClass(selectedCredential)"
                >
                  {{ credentialValidationText(selectedCredential) }}
                </span>
              </div>
              <div class="break-all font-mono">
                {{ credentialScopeText(selectedCredential) }}
              </div>
            </div>
            <div
              v-if="testingConnection"
              class="flex items-center gap-2 rounded-md border border-primary-200 bg-primary-50 p-3 text-sm text-primary-700"
            >
              <LoaderCircleIcon class="h-4 w-4 animate-spin" />
              <span>{{
                t('lensAdmin.datasourceWizard.loadingFeishuScope')
              }}</span>
            </div>
            <div
              v-else-if="activeStepKey === 'content'"
              class="grid gap-4 md:grid-cols-2"
            >
              <FormRow :label="t('lensAdmin.fields.recursive')">
                <label
                  class="inline-flex items-center gap-2 text-sm text-ink-600"
                >
                  <input
                    v-model="config.recursive"
                    type="checkbox"
                    class="h-4 w-4 rounded border-line text-brand-600 focus:ring-brand-500"
                  />
                  {{ t('lensAdmin.datasourceWizard.recursiveHint') }}
                </label>
              </FormRow>
              <FormRow
                v-if="config.recursive"
                :label="t('lensAdmin.fields.maxDepth')"
              >
                <input
                  v-model.number="config.max_depth"
                  class="form-input"
                  min="1"
                  type="number"
                />
              </FormRow>
            </div>
          </template>
          <div
            v-if="
              !isPluginSourceType(form.source_type) &&
              isGitSourceType(form.source_type) &&
              testingConnection
            "
            class="flex items-center gap-2 rounded-md border border-primary-200 bg-primary-50 p-3 text-sm text-primary-700"
          >
            <LoaderCircleIcon class="h-4 w-4 animate-spin" />
            <span>{{ t('lensAdmin.datasourceWizard.loadingGitScope') }}</span>
          </div>
          <div
            v-if="
              !isPluginSourceType(form.source_type) &&
              isGitSourceType(form.source_type) &&
              !testingConnection &&
              gitBranchOptions.length
            "
            class="text-xs text-ink-500"
          >
            {{
              t('lensAdmin.datasourceWizard.branchCount', {
                count: gitBranchOptions.length
              })
            }}
          </div>
          <div class="flex items-center gap-2">
            <span
              v-if="
                !isPluginSourceType(form.source_type) &&
                isGitSourceType(form.source_type) &&
                !testingConnection &&
                !gitBranchOptions.length &&
                !gitOrganizationRepositories.length
              "
              class="text-xs text-ink-500"
            >
              {{ t('lensAdmin.datasourceWizard.branchTestHint') }}
            </span>
          </div>
          <section
            v-if="
              activeStepKey === 'content' &&
              !testingConnection &&
              gitOrganizationRepositories.length
            "
            class="space-y-3 rounded-md border border-line bg-surface p-3"
          >
            <div class="flex items-center justify-between gap-3">
              <div>
                <h3 class="text-sm font-semibold text-ink-900">
                  {{
                    t('lensAdmin.datasourceWizard.gitOrganizationReposTitle')
                  }}
                </h3>
                <p class="mt-1 text-xs text-ink-500">
                  {{
                    t('lensAdmin.datasourceWizard.gitOrganizationReposHint', {
                      count: gitOrganizationRepositories.length
                    })
                  }}
                </p>
              </div>
              <label
                class="flex shrink-0 items-center gap-2 text-xs text-ink-600"
              >
                <input
                  type="checkbox"
                  class="h-4 w-4 rounded border-line text-brand-600 focus:ring-brand-500"
                  :checked="allGitOrganizationRepositoriesSelected"
                  @change="toggleAllGitOrganizationRepositories"
                />
                {{ t('common.selectAll') }}
              </label>
            </div>
            <div class="grid gap-2 md:grid-cols-[minmax(0,1fr)_220px_auto]">
              <input
                v-model="gitRepositorySearch"
                class="form-input h-9"
                :placeholder="t('common.search')"
              />
              <BaseSelect v-model="gitBulkBranch" size="sm">
                <option value="">{{ t('lensAdmin.fields.branch') }}</option>
                <option
                  v-for="branch in organizationBranchOptions"
                  :key="branch"
                  :value="branch"
                >
                  {{ branch }}
                </option>
              </BaseSelect>
              <BaseButton
                size="sm"
                variant="outline"
                :disabled="!gitBulkBranch.trim()"
                @click="applyGitBulkBranch"
              >
                {{ t('common.apply') }}
              </BaseButton>
            </div>
            <div class="max-h-72 overflow-y-auto rounded-md border border-line">
              <div
                v-for="repo in filteredGitOrganizationRepositories"
                :key="repo.repo_url"
                class="grid gap-3 border-b border-line px-3 py-2 last:border-b-0 md:grid-cols-[minmax(0,1fr)_180px]"
              >
                <label class="flex min-w-0 items-start gap-3">
                  <input
                    v-model="repo.selected"
                    type="checkbox"
                    class="mt-1 h-4 w-4 rounded border-line text-brand-600 focus:ring-brand-500"
                  />
                  <span class="min-w-0">
                    <span
                      class="block truncate text-sm font-medium text-ink-900"
                    >
                      {{ repo.name || repo.path }}
                    </span>
                    <span class="block truncate font-mono text-xs text-ink-500">
                      {{ repo.repo_url }}
                    </span>
                  </span>
                </label>
                <BaseSelect
                  v-model="repo.branch"
                  size="sm"
                  :disabled="!repo.selected || !repo.branches?.length"
                >
                  <option value="">
                    {{ t('lensAdmin.datasourceWizard.branchPlaceholder') }}
                  </option>
                  <option
                    v-for="branch in repo.branches || []"
                    :key="branch"
                    :value="branch"
                  >
                    {{ branch }}
                  </option>
                </BaseSelect>
              </div>
            </div>
            <p class="text-xs text-ink-500">
              {{
                t('lensAdmin.datasourceWizard.gitOrganizationSelectedHint', {
                  count: selectedGitOrganizationRepositories.length
                })
              }}
            </p>
          </section>
          <div
            v-if="
              connectionResult &&
              connectionResult.status !== 'success' &&
              connectionFailureLabel &&
              !testingConnection &&
              form.plugin_key !== 'feishu' &&
              !showRepositoryCheck
            "
            class="whitespace-pre-line rounded-md border border-danger-200 bg-danger-50 p-3 text-sm text-danger-800"
            role="alert"
          >
            {{ connectionFailureLabel }}
          </div>
        </div>

        <div
          v-else-if="activeStepKey === 'sync'"
          class="space-y-5"
          :class="{ 'datasource-sync-standalone': !embedded }"
        >
          <FormRow
            v-if="showTargetPath"
            :label="t('lensAdmin.fields.targetPath')"
            required
          >
            <div class="space-y-3">
              <input
                v-if="isManagedWorkspace"
                v-model="form.workspace_relative_path"
                class="form-input font-mono"
                :placeholder="
                  t('lensAdmin.datasourceWizard.managedPathPlaceholder')
                "
                @change="$emit('check-path')"
              />
              <div
                class="rounded-md border border-line bg-surface-sunken px-3 py-2"
              >
                <div class="text-xs text-ink-500">
                  {{ t('lensAdmin.datasourceWizard.selectedTargetPath') }}
                </div>
                <div class="mt-1 flex items-center gap-2">
                  <div
                    class="min-w-0 flex-1 break-all font-mono text-sm text-ink-900"
                  >
                    {{
                      form.workspace_relative_path
                        ? targetPath
                        : workspacePrefix
                    }}
                  </div>
                  <LoaderCircleIcon
                    v-if="checkingPath"
                    class="h-4 w-4 shrink-0 animate-spin text-primary-600"
                  />
                  <CheckCircleIcon
                    v-else-if="pathResult?.status === 'available'"
                    class="h-4 w-4 shrink-0 text-success-600"
                  />
                  <XCircleIcon
                    v-else-if="pathResult"
                    class="h-4 w-4 shrink-0 text-danger-600"
                  />
                </div>
                <p
                  v-if="pathCheckLabel"
                  class="mt-1 text-xs"
                  :class="
                    pathResult?.status === 'available'
                      ? 'text-success-700'
                      : 'text-danger-700'
                  "
                >
                  {{ pathCheckLabel }}
                </p>
              </div>
              <div class="rounded-md border border-line bg-surface">
                <div
                  class="flex items-center justify-between border-b border-line px-3 py-2"
                >
                  <div class="text-sm font-medium text-ink-900">
                    {{ workspaceRoot }}
                  </div>
                  <div class="flex items-center gap-1">
                    <button
                      class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded text-ink-500 hover:bg-surface-sunken hover:text-ink-900 disabled:cursor-not-allowed disabled:opacity-40"
                      type="button"
                      :disabled="refreshingDirectories || !form.lensnode_uuid"
                      :title="
                        t('lensAdmin.datasourceWizard.refreshDirectories')
                      "
                      @click="$emit('refresh-dirs')"
                    >
                      <RefreshCwIcon
                        class="h-4 w-4"
                        :class="{ 'animate-spin': refreshingDirectories }"
                      />
                      <span class="sr-only">
                        {{ t('lensAdmin.datasourceWizard.refreshDirectories') }}
                      </span>
                    </button>
                    <button
                      v-if="!isManagedWorkspace"
                      class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded text-ink-500 hover:bg-surface-sunken hover:text-ink-900"
                      type="button"
                      :title="t('lensAdmin.datasourceWizard.createAtWorkspace')"
                      @click="startCreateTargetDirectory('')"
                    >
                      <PlusIcon class="h-4 w-4" />
                    </button>
                  </div>
                </div>
                <div class="max-h-64 overflow-y-auto p-2">
                  <div
                    v-if="!isManagedWorkspace && creatingDirectoryParent === ''"
                    class="flex gap-1 px-2 py-1"
                  >
                    <span class="h-7 w-7 shrink-0" />
                    <input
                      v-model="newDirectoryName"
                      class="directory-name-input"
                      :placeholder="
                        t('lensAdmin.datasourceWizard.newDirPlaceholder')
                      "
                      @keyup.enter="selectNewTargetDirectory"
                    />
                    <button
                      class="directory-action-button text-success-600 hover:bg-success-50 hover:text-success-700 disabled:cursor-not-allowed disabled:opacity-40"
                      type="button"
                      :disabled="!canCreateTargetDirectory"
                      :title="t('common.confirm')"
                      @click="selectNewTargetDirectory"
                    >
                      <CheckIcon class="h-4 w-4" />
                    </button>
                    <button
                      class="directory-action-button text-ink-500 hover:bg-surface-sunken hover:text-ink-900"
                      type="button"
                      :title="t('common.cancel')"
                      @click="cancelCreateTargetDirectory"
                    >
                      <XIcon class="h-4 w-4" />
                    </button>
                  </div>
                  <div
                    v-if="!workspaceDirectoryTree.length"
                    class="px-2 py-3 text-sm text-ink-500"
                  >
                    {{ t('lensAdmin.datasourceWizard.noWorkspaceDirs') }}
                  </div>
                  <div
                    v-for="dir in workspaceDirectoryTree"
                    :key="dir.path"
                    class="space-y-1"
                  >
                    <div class="flex items-center gap-1">
                      <button
                        class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded text-ink-500 hover:bg-surface-sunken hover:text-ink-900"
                        type="button"
                        @click="toggleDirectoryExpanded(dir.relative)"
                      >
                        <component
                          :is="
                            isDirectoryExpanded(dir.relative)
                              ? ChevronDownIcon
                              : ChevronRightIcon
                          "
                          class="h-4 w-4"
                        />
                      </button>
                      <button
                        class="flex min-w-0 flex-1 items-center gap-2 rounded px-2 py-1.5 text-left text-sm hover:bg-surface-sunken"
                        :class="directoryButtonClass(dir.relative)"
                        type="button"
                        @click="selectTargetDirectory(dir.relative)"
                      >
                        <component
                          :is="
                            isSelectedDirectory(dir.relative)
                              ? FolderOpenIcon
                              : FolderIcon
                          "
                          class="h-4 w-4 shrink-0"
                        />
                        <span class="truncate">{{ dir.name }}</span>
                      </button>
                      <button
                        v-if="!isManagedWorkspace"
                        class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded text-ink-500 hover:bg-surface-sunken hover:text-ink-900"
                        type="button"
                        :title="t('lensAdmin.datasourceWizard.createTargetDir')"
                        @click="startCreateTargetDirectory(dir.relative)"
                      >
                        <PlusIcon class="h-4 w-4" />
                      </button>
                    </div>
                    <div
                      v-if="
                        !isManagedWorkspace &&
                        creatingDirectoryParent === dir.relative
                      "
                      class="ml-5 flex gap-1 border-l border-line pl-10"
                    >
                      <input
                        v-model="newDirectoryName"
                        class="directory-name-input"
                        :placeholder="
                          t('lensAdmin.datasourceWizard.newDirPlaceholder')
                        "
                        @keyup.enter="selectNewTargetDirectory"
                      />
                      <button
                        class="directory-action-button text-success-600 hover:bg-success-50 hover:text-success-700 disabled:cursor-not-allowed disabled:opacity-40"
                        type="button"
                        :disabled="!canCreateTargetDirectory"
                        :title="t('common.confirm')"
                        @click="selectNewTargetDirectory"
                      >
                        <CheckIcon class="h-4 w-4" />
                      </button>
                      <button
                        class="directory-action-button text-ink-500 hover:bg-surface-sunken hover:text-ink-900"
                        type="button"
                        :title="t('common.cancel')"
                        @click="cancelCreateTargetDirectory"
                      >
                        <XIcon class="h-4 w-4" />
                      </button>
                    </div>
                    <div
                      v-if="isDirectoryExpanded(dir.relative)"
                      class="ml-5 space-y-1 border-l border-line pl-2"
                    >
                      <div
                        v-if="!dir.children.length"
                        class="px-2 py-1.5 text-xs text-ink-400"
                      >
                        {{ t('lensAdmin.datasourceWizard.noChildDirs') }}
                      </div>
                      <div
                        v-for="child in dir.children"
                        :key="child.path"
                        class="space-y-1"
                      >
                        <div class="flex items-center gap-1">
                          <span class="h-7 w-7 shrink-0" />
                          <button
                            class="flex min-w-0 flex-1 items-center gap-2 rounded px-2 py-1.5 text-left text-sm hover:bg-surface-sunken"
                            :class="directoryButtonClass(child.relative)"
                            type="button"
                            @click="selectTargetDirectory(child.relative)"
                          >
                            <component
                              :is="
                                isSelectedDirectory(child.relative)
                                  ? FolderOpenIcon
                                  : FolderIcon
                              "
                              class="h-4 w-4 shrink-0"
                            />
                            <span class="truncate">{{ child.name }}</span>
                          </button>
                          <button
                            v-if="!isManagedWorkspace"
                            class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded text-ink-500 hover:bg-surface-sunken hover:text-ink-900"
                            type="button"
                            :title="
                              t('lensAdmin.datasourceWizard.createTargetDir')
                            "
                            @click="startCreateTargetDirectory(child.relative)"
                          >
                            <PlusIcon class="h-4 w-4" />
                          </button>
                        </div>
                        <div
                          v-if="
                            !isManagedWorkspace &&
                            creatingDirectoryParent === child.relative
                          "
                          class="ml-8 flex gap-1"
                        >
                          <input
                            v-model="newDirectoryName"
                            class="directory-name-input"
                            :placeholder="
                              t('lensAdmin.datasourceWizard.newDirPlaceholder')
                            "
                            @keyup.enter="selectNewTargetDirectory"
                          />
                          <button
                            class="directory-action-button text-success-600 hover:bg-success-50 hover:text-success-700 disabled:cursor-not-allowed disabled:opacity-40"
                            type="button"
                            :disabled="!canCreateTargetDirectory"
                            :title="t('common.confirm')"
                            @click="selectNewTargetDirectory"
                          >
                            <CheckIcon class="h-4 w-4" />
                          </button>
                          <button
                            class="directory-action-button text-ink-500 hover:bg-surface-sunken hover:text-ink-900"
                            type="button"
                            :title="t('common.cancel')"
                            @click="cancelCreateTargetDirectory"
                          >
                            <XIcon class="h-4 w-4" />
                          </button>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
            <p class="mt-1 text-xs text-ink-500">
              {{
                isManagedWorkspace
                  ? t('lensAdmin.datasourceWizard.managedPathHint')
                  : isGitOrganizationMode
                    ? t('lensAdmin.datasourceWizard.gitOrganizationPathHint')
                    : t('lensAdmin.datasourceWizard.pathHint')
              }}
            </p>
          </FormRow>
          <div
            v-if="!isManagedWorkspace || (!embedded && isFileUpload)"
            :class="embedded ? 'space-y-5' : 'datasource-sync-grid'"
          >
            <div v-if="isFileUpload">
              <p class="datasource-sync-label">
                {{ t('lensAdmin.fields.syncPolicy') }}
              </p>
              <p class="datasource-sync-readonly">
                {{ t('lensAdmin.knowledgeBulk.presets.manual') }}
              </p>
            </div>
            <template v-else>
              <FormRow
                :label="t('lensAdmin.fields.syncPolicy')"
                :for-id="syncPolicyId"
                required
              >
                <div class="flex items-center gap-2">
                  <BaseSelect
                    :id="syncPolicyId"
                    v-model="syncPolicyMode"
                    :aria-label="t('lensAdmin.fields.syncPolicy')"
                    class="min-w-0 flex-1"
                    required
                  >
                    <option value="interval">
                      {{ t('lensAdmin.datasourceWizard.syncPolicyInterval') }}
                    </option>
                    <option value="crontab">
                      {{ t('lensAdmin.datasourceWizard.syncPolicyCrontab') }}
                    </option>
                    <option value="manual">
                      {{ t('lensAdmin.knowledgeBulk.presets.manual') }}
                    </option>
                  </BaseSelect>
                  <BaseButton
                    v-if="form.lensnode_uuid"
                    class="h-10 w-10 shrink-0"
                    size="sm"
                    variant="outline"
                    :aria-label="
                      t('lensAdmin.datasourceWizard.refreshDirectories')
                    "
                    :disabled="refreshingDirectories"
                    @click="emit('refresh-dirs')"
                  >
                    <RefreshCwIcon
                      class="h-4 w-4"
                      :class="{ 'animate-spin': refreshingDirectories }"
                    />
                  </BaseButton>
                </div>
              </FormRow>
              <FormRow
                v-if="syncPolicyMode === 'interval'"
                :label="t('lensAdmin.fields.syncInterval')"
                :for-id="syncIntervalId"
                required
              >
                <input
                  :id="syncIntervalId"
                  v-model.number="syncIntervalSeconds"
                  class="form-input w-40"
                  min="600"
                  type="number"
                />
                <p class="mt-1 text-xs text-ink-500">
                  {{ t('lensAdmin.datasourceWizard.intervalHint') }}
                </p>
              </FormRow>
              <div
                v-else-if="syncPolicyMode === 'crontab'"
                class="datasource-sync-cron grid gap-4 md:grid-cols-2"
              >
                <FormRow
                  :label="t('lensAdmin.fields.cron')"
                  :for-id="syncCronId"
                  required
                >
                  <input
                    :id="syncCronId"
                    v-model="syncCron"
                    class="form-input font-mono"
                    placeholder="0 2 * * *"
                  />
                </FormRow>
                <FormRow
                  :label="t('lensAdmin.fields.timezone')"
                  :for-id="syncTimezoneId"
                >
                  <input
                    :id="syncTimezoneId"
                    v-model="syncTimezone"
                    class="form-input"
                    placeholder="Asia/Shanghai"
                  />
                </FormRow>
              </div>
            </template>
          </div>
          <section v-if="form.source_type === 'feishu'" class="space-y-3 pt-1">
            <button
              class="flex w-full items-center justify-between text-left"
              type="button"
              @click="feishuAdvancedOpen = !feishuAdvancedOpen"
            >
              <span class="text-sm font-semibold text-ink-900">
                {{ t('lensAdmin.datasourceWizard.feishuAdvancedTitle') }}
              </span>
              <component
                :is="feishuAdvancedOpen ? ChevronDownIcon : ChevronRightIcon"
                class="h-4 w-4 text-ink-500"
              />
            </button>
            <div v-if="feishuAdvancedOpen" class="space-y-3">
              <label class="flex items-start gap-3">
                <input
                  v-model="config.feishu_incremental"
                  type="checkbox"
                  class="mt-0.5 h-4 w-4 rounded border-line text-brand-600 focus:ring-brand-500"
                />
                <span>
                  <span class="block text-sm font-medium text-ink-800">
                    {{ t('lensAdmin.datasourceWizard.feishuIncrementalTitle') }}
                  </span>
                  <span class="mt-0.5 block text-xs leading-5 text-ink-500">
                    {{ t('lensAdmin.datasourceWizard.feishuIncrementalHint') }}
                  </span>
                </span>
              </label>
              <label class="flex items-start gap-3">
                <input
                  v-model="config.feishu_delete_missing"
                  type="checkbox"
                  class="mt-0.5 h-4 w-4 rounded border-line text-brand-600 focus:ring-brand-500"
                />
                <span>
                  <span class="block text-sm font-medium text-ink-800">
                    {{
                      t('lensAdmin.datasourceWizard.feishuDeleteMissingTitle')
                    }}
                  </span>
                  <span class="mt-0.5 block text-xs leading-5 text-ink-500">
                    {{
                      t('lensAdmin.datasourceWizard.feishuDeleteMissingHint')
                    }}
                  </span>
                </span>
              </label>
            </div>
          </section>
        </div>

        <section
          v-if="activeStepKey === 'sync'"
          class="mt-5 rounded-xl border border-line bg-surface"
        >
          <button
            type="button"
            class="flex w-full items-center justify-between gap-3 px-4 py-3 text-left"
            :aria-expanded="conversionOpen"
            @click="conversionOpen = !conversionOpen"
          >
            <span>
              <span class="block text-sm font-semibold text-ink-900">
                {{ t('lensAdmin.datasourceWizard.processingTitle') }}
              </span>
              <span class="mt-0.5 block text-xs text-ink-500">
                {{ t('lensAdmin.datasourceWizard.processingHint') }}
              </span>
            </span>
            <component
              :is="conversionOpen ? ChevronDownIcon : ChevronRightIcon"
              class="h-4 w-4 shrink-0 text-ink-500"
            />
          </button>
          <div v-if="conversionOpen" class="space-y-5 border-t border-line p-4">
            <section class="space-y-4 rounded-md border border-line p-3">
              <div>
                <h3 class="text-sm font-semibold text-ink-900">
                  {{ t('lensAdmin.datasourceWizard.documentContentTitle') }}
                </h3>
                <p class="mt-1 text-xs text-ink-500">
                  {{ t('lensAdmin.datasourceWizard.documentContentHint') }}
                </p>
              </div>
              <label class="flex items-start gap-3 text-sm text-ink-700">
                <input
                  v-model="form.conversion_document"
                  type="checkbox"
                  class="mt-0.5 h-4 w-4 rounded border-line text-brand-600 focus:ring-brand-500"
                />
                <span>
                  <span class="font-medium">
                    {{ t('lensAdmin.datasourceWizard.convertDocuments') }}
                  </span>
                  <span class="block text-xs text-ink-500">
                    {{ t('lensAdmin.datasourceWizard.convertDocumentsHint') }}
                  </span>
                </span>
              </label>
              <FormRow
                v-if="form.conversion_document"
                :label="t('lensAdmin.fields.documentModel')"
                :hint="t('lensAdmin.datasourceWizard.documentModelTooltip')"
              >
                <BaseSelect v-model="form.conversion_document_model_ref">
                  <option value="">
                    {{ t('lensAdmin.placeholders.noModel') }}
                  </option>
                  <option
                    v-for="config in llmConfigOptions"
                    :key="config.uuid || config.id"
                    :value="config.uuid || config.id"
                  >
                    {{ formatLLMConfigLabel(config) }}
                  </option>
                </BaseSelect>
                <p class="mt-1 text-xs text-ink-500">
                  {{ t('lensAdmin.datasourceWizard.documentModelHint') }}
                </p>
              </FormRow>
              <label
                class="flex items-start gap-3 text-sm"
                :class="
                  form.conversion_document ? 'text-ink-700' : 'text-ink-400'
                "
              >
                <input
                  v-model="form.conversion_embedded_image"
                  type="checkbox"
                  class="mt-0.5 h-4 w-4 rounded border-line text-brand-600 focus:ring-brand-500 disabled:opacity-50"
                  :disabled="!form.conversion_document"
                />
                <span>
                  <span class="font-medium">
                    {{ t('lensAdmin.datasourceWizard.convertEmbeddedImages') }}
                  </span>
                  <span class="block text-xs text-ink-500">
                    {{
                      t('lensAdmin.datasourceWizard.convertEmbeddedImagesHint')
                    }}
                  </span>
                </span>
              </label>
              <section
                v-if="
                  form.conversion_document && form.conversion_embedded_image
                "
                class="rounded-md border border-line bg-ink-50/50"
              >
                <button
                  type="button"
                  class="flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm font-medium text-ink-800"
                  @click="pdfAdvancedOpen = !pdfAdvancedOpen"
                >
                  <span>
                    {{ t('lensAdmin.datasourceWizard.pdfAdvancedTitle') }}
                  </span>
                  <component
                    :is="pdfAdvancedOpen ? ChevronDownIcon : ChevronRightIcon"
                    class="h-4 w-4 text-ink-500"
                  />
                </button>
                <div
                  v-if="pdfAdvancedOpen"
                  class="space-y-4 border-t border-line p-3"
                >
                  <p class="text-xs leading-5 text-ink-500">
                    {{ t('lensAdmin.datasourceWizard.pdfAdvancedHint') }}
                  </p>
                  <label class="flex items-start gap-3 text-sm text-ink-700">
                    <input
                      v-model="form.conversion_pdf_extract_images"
                      type="checkbox"
                      class="mt-0.5 h-4 w-4 rounded border-line text-brand-600 focus:ring-brand-500"
                    />
                    <span>
                      <span class="font-medium">
                        {{ t('lensAdmin.datasourceWizard.pdfExtractImages') }}
                      </span>
                      <span class="block text-xs text-ink-500">
                        {{
                          t('lensAdmin.datasourceWizard.pdfExtractImagesHint')
                        }}
                      </span>
                    </span>
                  </label>
                  <label class="flex items-start gap-3 text-sm text-ink-700">
                    <input
                      v-model="form.conversion_pdf_render_scanned_pages"
                      type="checkbox"
                      class="mt-0.5 h-4 w-4 rounded border-line text-brand-600 focus:ring-brand-500"
                    />
                    <span>
                      <span class="font-medium">
                        {{
                          t('lensAdmin.datasourceWizard.pdfRenderScannedPages')
                        }}
                      </span>
                      <span class="block text-xs text-amber-700">
                        {{
                          t(
                            'lensAdmin.datasourceWizard.pdfRenderScannedPagesHint'
                          )
                        }}
                      </span>
                    </span>
                  </label>
                  <label class="flex items-start gap-3 text-sm text-ink-700">
                    <input
                      v-model="form.conversion_pdf_extract_images_on_text_pages"
                      type="checkbox"
                      class="mt-0.5 h-4 w-4 rounded border-line text-brand-600 focus:ring-brand-500"
                    />
                    <span>
                      <span class="font-medium">
                        {{
                          t(
                            'lensAdmin.datasourceWizard.pdfExtractImagesOnTextPages'
                          )
                        }}
                      </span>
                      <span class="block text-xs text-amber-700">
                        {{
                          t(
                            'lensAdmin.datasourceWizard.pdfExtractImagesOnTextPagesHint'
                          )
                        }}
                      </span>
                    </span>
                  </label>
                  <div class="grid gap-4 md:grid-cols-2">
                    <FormRow
                      :label="t('lensAdmin.fields.pdfMaxPages')"
                      :hint="t('lensAdmin.datasourceWizard.pdfMaxPagesTooltip')"
                    >
                      <input
                        v-model.number="form.conversion_pdf_max_pages"
                        class="form-input"
                        min="1"
                        type="number"
                      />
                    </FormRow>
                    <FormRow
                      :label="t('lensAdmin.fields.pdfMaxImagesPerPage')"
                      :hint="
                        t(
                          'lensAdmin.datasourceWizard.pdfMaxImagesPerPageTooltip'
                        )
                      "
                    >
                      <input
                        v-model.number="form.conversion_pdf_max_images_per_page"
                        class="form-input"
                        min="1"
                        type="number"
                      />
                    </FormRow>
                    <FormRow
                      :label="t('lensAdmin.fields.pdfRenderDpi')"
                      :hint="
                        t('lensAdmin.datasourceWizard.pdfRenderDpiTooltip')
                      "
                    >
                      <input
                        v-model.number="form.conversion_pdf_render_dpi"
                        class="form-input"
                        min="1"
                        type="number"
                      />
                    </FormRow>
                    <FormRow
                      :label="t('lensAdmin.fields.pdfMinTextChars')"
                      :hint="
                        t('lensAdmin.datasourceWizard.pdfMinTextCharsTooltip')
                      "
                    >
                      <input
                        v-model.number="form.conversion_pdf_min_text_chars"
                        class="form-input"
                        min="1"
                        type="number"
                      />
                    </FormRow>
                    <FormRow
                      :label="t('lensAdmin.fields.pdfMinImageAreaRatio')"
                      :hint="
                        t(
                          'lensAdmin.datasourceWizard.pdfMinImageAreaRatioTooltip'
                        )
                      "
                    >
                      <input
                        v-model.number="
                          form.conversion_pdf_min_image_area_ratio
                        "
                        class="form-input"
                        max="1"
                        min="0.01"
                        step="0.01"
                        type="number"
                      />
                    </FormRow>
                  </div>
                </div>
              </section>
            </section>
            <section class="space-y-4 rounded-md border border-line p-3">
              <div>
                <h3 class="text-sm font-semibold text-ink-900">
                  {{ t('lensAdmin.datasourceWizard.standaloneImagesTitle') }}
                </h3>
                <p class="mt-1 text-xs text-ink-500">
                  {{ t('lensAdmin.datasourceWizard.standaloneImagesHint') }}
                </p>
              </div>
              <label class="flex items-start gap-3 text-sm text-ink-700">
                <input
                  v-model="form.conversion_image"
                  type="checkbox"
                  class="mt-0.5 h-4 w-4 rounded border-line text-brand-600 focus:ring-brand-500"
                />
                <span>
                  <span class="font-medium">
                    {{ t('lensAdmin.datasourceWizard.convertImages') }}
                  </span>
                  <span class="block text-xs text-ink-500">
                    {{ t('lensAdmin.datasourceWizard.convertImagesHint') }}
                  </span>
                </span>
              </label>
              <FormRow
                v-if="form.conversion_image"
                :label="t('lensAdmin.fields.visionModel')"
                :hint="t('lensAdmin.datasourceWizard.visionModelTooltip')"
              >
                <BaseSelect v-model="form.conversion_vision_model_ref">
                  <option value="">
                    {{ t('lensAdmin.placeholders.noModel') }}
                  </option>
                  <option
                    v-for="config in llmConfigOptions"
                    :key="config.uuid || config.id"
                    :value="config.uuid || config.id"
                  >
                    {{ formatLLMConfigLabel(config) }}
                  </option>
                </BaseSelect>
                <p class="mt-1 text-xs text-ink-500">
                  {{ t('lensAdmin.datasourceWizard.visionModelHint') }}
                </p>
              </FormRow>
            </section>
            <section class="space-y-4 rounded-md border border-line p-3">
              <div>
                <h3 class="text-sm font-semibold text-ink-900">
                  {{
                    t('lensAdmin.datasourceWizard.globalConversionLimitsTitle')
                  }}
                </h3>
                <p class="mt-1 text-xs text-ink-500">
                  {{
                    t('lensAdmin.datasourceWizard.globalConversionLimitsHint')
                  }}
                </p>
              </div>
              <div class="grid gap-4 md:grid-cols-2">
                <FormRow
                  :label="t('lensAdmin.fields.maxFileSizeMb')"
                  :hint="t('lensAdmin.datasourceWizard.maxFileSizeTooltip')"
                >
                  <input
                    v-model.number="form.conversion_max_file_size_mb"
                    class="form-input"
                    min="1"
                    type="number"
                  />
                </FormRow>
                <FormRow
                  :label="t('lensAdmin.fields.maxImages')"
                  :hint="t('lensAdmin.datasourceWizard.maxImagesTooltip')"
                >
                  <input
                    v-model.number="form.conversion_max_images"
                    class="form-input"
                    min="1"
                    type="number"
                  />
                </FormRow>
              </div>
            </section>
          </div>
        </section>

        <p v-if="fromAssistant" class="mt-4 text-sm text-ink-600">
          {{ t('lensAdmin.creation.resourceRetention') }}
        </p>
        <p v-if="formError" class="mt-4 text-sm text-danger-700">
          {{ formError }}
        </p>
      </section>
    </div>

    <template #footer>
      <div
        class="flex flex-wrap items-center justify-between gap-3"
        :class="
          embedded ? 'datasource-setup-footer' : 'datasource-wizard-footer'
        "
      >
        <div class="flex items-center gap-2">
          <BaseButton
            variant="outline"
            :disabled="saving"
            @click="wizardStep > 1 ? prevWizardStep() : $emit('close')"
          >
            {{
              wizardStep > 1 ? t('lensAdmin.wizard.back') : t('common.cancel')
            }}
          </BaseButton>
          <BaseButton
            v-if="skipLabel"
            variant="outline"
            :disabled="saving"
            @click="$emit('skip')"
          >
            {{ skipLabel }}
          </BaseButton>
        </div>
        <div
          v-if="embedded || activeStepKey !== 'basic'"
          class="flex flex-wrap items-center gap-3"
        >
          <BaseButton
            v-if="wizardStep < wizardStepCount"
            variant="primary"
            :disabled="!canProceedWizard"
            @click="nextWizardStep"
          >
            {{ t('lensAdmin.wizard.next') }}
          </BaseButton>
          <template v-else>
            <BaseButton
              :variant="continueLabel ? 'outline' : 'primary'"
              :loading="saving"
              :disabled="
                !canProceedWizard ||
                (!isManagedWorkspace && connectionResult?.status !== 'success')
              "
              @click="$emit('save')"
            >
              {{
                isFileUpload && mode === 'create' && uploadFiles.length
                  ? t('lensAdmin.actions.uploadFile')
                  : mode === 'create'
                    ? t('lensAdmin.wizard.finish')
                    : t('common.save')
              }}
            </BaseButton>
            <BaseButton
              v-if="continueLabel"
              :loading="saving"
              :disabled="
                !canProceedWizard ||
                (!isManagedWorkspace && connectionResult?.status !== 'success')
              "
              @click="$emit('save', true)"
              >{{ continueLabel }}</BaseButton
            >
          </template>
        </div>
      </div>
    </template>
  </BaseDrawer>

  <ConfirmDeleteModal
    :show="credentialConfirmOpen"
    :title="t('lensAdmin.datasourceWizard.credentialChangeTitle')"
    :message="t('lensAdmin.datasourceWizard.credentialChangeWarning')"
    icon-type="warning"
    variant="primary"
    :confirm-text="t('lensAdmin.datasourceWizard.credentialChangeConfirm')"
    :cancel-text="t('common.cancel')"
    @confirm="confirmCredentialChange"
    @cancel="cancelCredentialChange"
  />
</template>

<script setup>
import { normalizeGitHubRepositoryAddress } from '@/utils/githubRepository'
import {
  ArrowUpToLine as ArrowUpToLineIcon,
  CheckCircle as CheckCircleIcon,
  Check as CheckIcon,
  ChevronDown as ChevronDownIcon,
  ChevronRight as ChevronRightIcon,
  Database as DatabaseIcon,
  Eye as EyeIcon,
  FileText as FileTextIcon,
  GitBranch as GitBranchIcon,
  Folder as FolderIcon,
  FolderOpen as FolderOpenIcon,
  HelpCircle as HelpCircleIcon,
  KeyRound as KeyRoundIcon,
  LoaderCircle as LoaderCircleIcon,
  Plus as PlusIcon,
  RefreshCw as RefreshCwIcon,
  UploadCloud as UploadCloudIcon,
  X as XIcon,
  XCircle as XCircleIcon
} from '@lucide/vue'
import { computed, defineComponent, h, nextTick, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import ConfirmDeleteModal from '@/components/ui/ConfirmDeleteModal.vue'
import ManifestSchemaForm from '@/components/lens/ManifestSchemaForm.vue'
import { DATASOURCE_UPLOAD_ACCEPT } from '@/utils/lens'
import { localizePluginManifest } from '@/utils/pluginI18n'

import { formatLLMConfigLabel } from './adminHelpers'
import {
  datasourceAccessMessage,
  datasourceCheckMessage,
  isFileUploadDatasource
} from './datasourceHelpers.js'

const props = defineProps({
  show: Boolean,
  embedded: Boolean,
  fromAssistant: Boolean,
  mode: { type: String, default: 'create' },
  form: { type: Object, required: true },
  config: { type: Object, required: true },
  lensnodes: { type: Array, default: () => [] },
  credentials: { type: Array, default: () => [] },
  connections: { type: Array, default: () => [] },
  plugins: { type: Array, default: () => [] },
  pluginManifest: { type: Object, default: null },
  llmConfigOptions: { type: Array, default: () => [] },
  syncIntervalSeconds: { type: Number, default: 86400 },
  syncPolicyMode: { type: String, default: 'interval' },
  syncCron: { type: String, default: '0 2 * * *' },
  syncTimezone: { type: String, default: 'Asia/Shanghai' },
  pathResult: { type: Object, default: null },
  connectionResult: { type: Object, default: null },
  loadingMoreRepositories: Boolean,
  loadingResourceOptions: { type: String, default: '' },
  checkingPath: Boolean,
  testingConnection: Boolean,
  refreshingCredentials: Boolean,
  refreshingDirectories: Boolean,
  saving: Boolean,
  continueLabel: { type: String, default: '' },
  inlineConnections: Boolean,
  skipLabel: { type: String, default: '' },
  formError: { type: String, default: '' },
  uploadFiles: { type: Array, default: () => [] }
})

const emit = defineEmits([
  'close',
  'save',
  'create-connection',
  'refresh-connections',
  'skip',
  'upload',
  'upload-files',
  'remove-upload-file',
  'type-change',
  'check-path',
  'test-connection',
  'connection-change',
  'refresh-credentials',
  'refresh-dirs',
  'request-resource-options',
  'load-more-repositories',
  'update:syncIntervalSeconds',
  'update:syncPolicyMode',
  'update:syncCron',
  'update:syncTimezone'
])

const { t, te, n } = useI18n()
const wizardStep = ref(1)
const wizardNavigation = ref(null)
const stepHeading = ref(null)
const creatingDirectoryParent = ref(null)
const expandedDirectories = ref(new Set())
const newDirectoryName = ref('')
const feishuAdvancedOpen = ref(false)
const pdfAdvancedOpen = ref(false)
const gitRepositorySearch = ref('')
const gitBulkBranch = ref('')
const acceptedCredentialUuid = ref('')
const credentialConfirmOpen = ref(false)
const pendingCredentialUuid = ref('')
const previousCredentialUuid = ref('')
const conversionOpen = ref(false)
const fileUploadInput = ref(null)
const fileUploadDropzone = ref(null)
const fileUploadList = ref(null)
const fileUploadId = useId()
const datasourceNameId = useId()
const datasourceNodeId = useId()
const syncPolicyId = useId()
const syncIntervalId = useId()
const syncCronId = useId()
const syncTimezoneId = useId()
const fileUploadDragging = ref(false)

const syncIntervalSeconds = computed({
  get() {
    return props.syncIntervalSeconds
  },
  set(value) {
    emit('update:syncIntervalSeconds', value)
  }
})

const syncPolicyMode = computed({
  get() {
    return props.syncPolicyMode
  },
  set(value) {
    emit('update:syncPolicyMode', value)
  }
})

const syncCron = computed({
  get() {
    return props.syncCron
  },
  set(value) {
    emit('update:syncCron', value)
  }
})

const syncTimezone = computed({
  get() {
    return props.syncTimezone
  },
  set(value) {
    emit('update:syncTimezone', value)
  }
})

const FormRow = defineComponent({
  props: {
    forId: {
      type: String,
      default: undefined
    },
    hint: {
      type: String,
      default: ''
    },
    label: {
      type: String,
      required: true
    },
    required: {
      type: Boolean,
      default: false
    }
  },
  setup(rowProps, { slots }) {
    const hintVisible = ref(false)
    const hintTrigger = ref(null)
    const hintStyle = ref({})

    function showHint() {
      const rect = hintTrigger.value?.getBoundingClientRect()
      if (!rect) return
      const width = 288
      const margin = 12
      const left = Math.min(
        window.innerWidth - width - margin,
        Math.max(margin, rect.left)
      )
      hintStyle.value = {
        left: `${left}px`,
        top: `${rect.bottom + 8}px`,
        width: `${width}px`
      }
      hintVisible.value = true
    }

    function hideHint() {
      hintVisible.value = false
    }

    return () =>
      h('div', [
        h(
          'label',
          {
            for: rowProps.forId,
            class:
              'mb-1 flex items-center gap-1 text-sm font-medium text-ink-700'
          },
          [
            h('span', rowProps.label),
            rowProps.required
              ? h('span', { class: 'text-danger-600' }, '*')
              : null,
            rowProps.hint
              ? h(
                  'span',
                  {
                    ref: hintTrigger,
                    class:
                      'relative inline-flex h-4 w-4 items-center ' +
                      'justify-center text-ink-400',
                    onBlur: hideHint,
                    onFocus: showHint,
                    onMouseenter: showHint,
                    onMouseleave: hideHint,
                    tabindex: 0
                  },
                  [
                    h(HelpCircleIcon, { class: 'h-3.5 w-3.5' }),
                    h(
                      'span',
                      {
                        'aria-hidden': !hintVisible.value,
                        class:
                          'pointer-events-none fixed z-[60] rounded-md ' +
                          'border border-line bg-surface p-2 text-xs ' +
                          'font-normal leading-5 text-ink-600 shadow-lg ' +
                          'transition-opacity ' +
                          (hintVisible.value ? 'opacity-100' : 'opacity-0'),
                        style: hintStyle.value
                      },
                      rowProps.hint
                    )
                  ]
                )
              : null
          ]
        ),
        slots.default?.()
      ])
  }
})

const drawerTitle = computed(() => {
  if (props.mode !== 'create') return t('lensAdmin.datasourceWizard.editTitle')
  const title = t('lensAdmin.datasourceWizard.createTitle')
  return !props.embedded && activeStepKey.value !== 'basic'
    ? `${title} · ${selectedSourceTypeLabel.value}`
    : title
})

const drawerSubtitle = computed(() =>
  t('lensAdmin.datasourceWizard.stepProgress', {
    step:
      visibleWizardSteps.value.findIndex(
        (step) => step.index === wizardStep.value
      ) + 1,
    total: visibleWizardSteps.value.length,
    title: activeWizardStep.value.title
  })
)

const sourceTypes = computed(() => {
  const nativeUpload = props.form.source_type === 'upload'
  const types = [
    ...props.plugins.map((plugin) => {
      const localized = localizePluginManifest(plugin, t, te)
      const fileUploadPlugin = plugin.key === 'file_upload'
      return {
        value:
          fileUploadPlugin && nativeUpload ? 'upload' : `plugin:${plugin.key}`,
        label: fileUploadPlugin
          ? t('lensAdmin.datasourceWizard.fileUploadTitle')
          : localized.display_name,
        description: ['github', 'gitlab', 'feishu', 'file_upload'].includes(
          plugin.key
        )
          ? t(`lensAdmin.datasourceWizard.sourceHints.${plugin.key}`)
          : localized.description || '',
        connectionHint: props.embedded ? '' : sourceConnectionHint(plugin.key)
      }
    })
  ]
  if (nativeUpload && !types.some((type) => type.value === 'upload')) {
    types.push({
      value: 'upload',
      label: t('lensAdmin.datasourceWizard.fileUploadTitle'),
      description: t('lensAdmin.datasourceWizard.fileUploadDesc')
    })
  }
  if (props.mode === 'edit' && props.form.source_type === 'managed_workspace') {
    types.push({
      value: 'managed_workspace',
      label: t('lensAdmin.datasourceWizard.managedWorkspace'),
      description: t('lensAdmin.datasourceWizard.managedWorkspaceDesc')
    })
  }
  if (
    props.mode === 'edit' &&
    props.form.source_type === 'gitlab' &&
    !props.form.connection_uuid
  ) {
    types.splice(types.length - 1, 0, {
      value: 'gitlab',
      label: 'GitLab',
      description: t('lensAdmin.datasourceWizard.gitlabDesc')
    })
  }
  if (props.mode === 'edit' && props.form.source_type === 'feishu') {
    types.splice(types.length - 1, 0, {
      value: 'feishu',
      label: t('lensAdmin.datasourceWizard.feishu'),
      description: t('lensAdmin.datasourceWizard.feishuDesc')
    })
  }
  const order = [
    'plugin:github',
    'plugin:gitlab',
    'plugin:feishu',
    'plugin:file_upload',
    'upload'
  ]
  return types.sort((a, b) => {
    const rank = (value) =>
      order.includes(value) ? order.indexOf(value) : order.length
    return rank(a.value) - rank(b.value)
  })
})

const selectedSourceTypeLabel = computed(() => {
  const selected = sourceTypes.value.find(
    (type) => type.value === props.form.source_type
  )
  return selected?.label || t('lensAdmin.datasourceWizard.summaryNotSelected')
})

function sourceConnectionHint(pluginKey) {
  if (!['github', 'gitlab', 'feishu'].includes(pluginKey)) return ''
  const count = props.connections.filter(
    (connection) =>
      connection.plugin_key === pluginKey && connection.status === 'active'
  ).length
  if (count)
    return t('lensAdmin.datasourceWizard.sourceConnectionsAvailable', { count })
  return t(
    pluginKey === 'feishu'
      ? 'lensAdmin.datasourceWizard.sourceConnectionRequired'
      : 'lensAdmin.datasourceWizard.sourcePrivateConnectionRequired'
  )
}

const localizedPluginManifest = computed(() =>
  localizePluginManifest(props.pluginManifest, t, te)
)

const datasourceSchema = computed(
  () => localizedPluginManifest.value?.datasource_schema || null
)

const pluginResources = computed(
  () => props.connectionResult?.details?.resources || {}
)

const isFileUpload = computed(() => isFileUploadDatasource(props.form))

const isManagedWorkspace = computed(
  () =>
    isFileUpload.value ||
    props.form.source_type === 'managed_workspace' ||
    ['managed_workspace', 'upload'].includes(
      localizedPluginManifest.value?.datasource_source_type
    )
)

const showTargetPath = computed(
  () =>
    !isFileUpload.value &&
    (props.form.source_type === 'managed_workspace' ||
      localizedPluginManifest.value?.datasource_source_type ===
        'managed_workspace')
)

const wizardStepsMeta = computed(() => {
  return [
    {
      key: 'basic',
      title: t('lensAdmin.datasourceWizard.step1Title'),
      description: t('lensAdmin.datasourceWizard.step1Desc')
    },
    {
      key: 'connection',
      title: t(
        isManagedWorkspace.value
          ? 'lensAdmin.datasourceWizard.connectionNotNeeded'
          : 'lensAdmin.datasourceWizard.step2Title'
      ),
      skipped: isManagedWorkspace.value
    },
    {
      key: 'content',
      title: t('lensAdmin.datasourceWizard.contentTitle')
    },
    {
      key: 'sync',
      title: t('lensAdmin.datasourceWizard.step3Title'),
      description: t('lensAdmin.datasourceWizard.step3Desc')
    }
  ]
})

const wizardStepCount = computed(() => wizardStepsMeta.value.length)
const visibleWizardSteps = computed(() =>
  wizardStepsMeta.value
    .map((step, i) => ({ ...step, index: i + 1 }))
    .filter((step) => !props.embedded || !step.skipped)
)
const activeWizardStep = computed(
  () => wizardStepsMeta.value[wizardStep.value - 1]
)
const activeStepKey = computed(() => activeWizardStep.value.key)
const stepHint = computed(() => {
  const step = activeWizardStep.value
  if (step.key === 'basic') {
    return ['sourceConnectionLead', 'sourcePublicLead']
      .map((key) => t(`lensAdmin.datasourceWizard.${key}`))
      .join(' ')
  }
  if (step.key === 'content') {
    return t(
      isManagedWorkspace.value
        ? 'lensAdmin.datasourceWizard.onlineNodeHint'
        : 'lensAdmin.datasourceWizard.step2Desc'
    )
  }
  return step.key === 'sync' && isManagedWorkspace.value
    ? t('lensAdmin.datasourceWizard.processingHint')
    : step.description || t('lensAdmin.datasourceWizard.step2Desc')
})

function goToWizardStep(step) {
  if (step < 1 || step > wizardStepCount.value) return
  if (props.saving || (props.mode !== 'edit' && step > wizardStep.value)) return
  if (wizardStepsMeta.value[step - 1]?.skipped) return
  wizardStep.value = step
}

const onlineLensNodes = computed(() =>
  props.lensnodes.filter(
    (node) => node.status === 'online' && !node.token_revoked
  )
)

const selectedLensNode = computed(() =>
  props.lensnodes.find((node) => node.uuid === props.form.lensnode_uuid)
)

const workspaceRoot = computed(() =>
  String(selectedLensNode.value?.workspace_path || '/workspace').replace(
    /\/+$/,
    ''
  )
)

const workspacePrefix = computed(() => `${workspaceRoot.value}/`)

const workspaceDirectoryTree = computed(() => {
  const dirs = Array.isArray(selectedLensNode.value?.available_dirs)
    ? selectedLensNode.value.available_dirs
    : []
  return [
    {
      path: workspaceRoot.value,
      relative: '',
      name: workspaceRoot.value.split('/').pop() || workspaceRoot.value,
      children: []
    }
  ]
})

const targetPath = computed(() => {
  const relative = String(props.form.workspace_relative_path || '').trim()
  return relative
    ? `${workspacePrefix.value}${relative}`
    : workspacePrefix.value
})

const canCreateTargetDirectory = computed(
  () => !!normalizeRelativePathInput(newDirectoryName.value)
)

const isRepositoryPlugin = computed(() =>
  ['github', 'gitlab'].includes(props.form.plugin_key)
)

const canTestConnection = computed(() => {
  if (isManagedWorkspace.value) {
    return false
  }
  if (isPluginSourceType(props.form.source_type)) {
    return canUsePluginConnection.value
  }
  if (!props.form.lensnode_uuid) {
    return false
  }
  if (isGitSourceType(props.form.source_type)) {
    return !!(
      props.form.credential_uuid && credentialScopeUrl(selectedCredential.value)
    )
  }
  return !!(
    hasFeishuCredential() && credentialScopeUrl(selectedCredential.value)
  )
})

const missingDatasourceFields = computed(() => {
  if (!datasourceSchema.value || !isPluginSourceType(props.form.source_type))
    return []
  return (datasourceSchema.value.required || []).filter((key) => {
    const value = props.config?.[key]
    return (
      value === undefined ||
      value === null ||
      value === '' ||
      (Array.isArray(value) && value.length === 0)
    )
  })
})

const connectionFieldInvalid = computed(
  () =>
    isPluginSourceType(props.form.source_type) &&
    !isManagedWorkspace.value &&
    !isRepositoryPlugin.value &&
    !props.form.connection_uuid
)

const canProceedWizard = computed(() => {
  if (props.saving) return false
  if (activeStepKey.value !== 'basic' && connectionUnavailable.value)
    return false
  if (activeStepKey.value === 'basic') {
    return !!props.form.source_type
  }
  if (activeStepKey.value === 'connection') {
    if (isManagedWorkspace.value) return true
    if (isPluginSourceType(props.form.source_type)) {
      return canUsePluginConnection.value
    }
    return !!props.form.credential_uuid
  }
  if (activeStepKey.value === 'content') {
    if (!props.form.name?.trim()) return false
    if (isManagedWorkspace.value) {
      return onlineLensNodes.value.some(
        (node) => node.uuid === props.form.lensnode_uuid
      )
    }
    if (props.connectionResult?.status !== 'success') {
      return false
    }
    if (isPluginSourceType(props.form.source_type)) {
      return Boolean(
        canUsePluginConnection.value &&
          schemaRequiredFieldsHaveValues(datasourceSchema.value, props.config)
      )
    }
    if (isGitSourceType(props.form.source_type)) {
      if (isGitOrganizationMode.value) {
        return selectedGitOrganizationRepositories.value.length > 0
      }
      return (
        gitBranchOptions.value.length > 0 &&
        gitBranchOptions.value.includes(props.config.branch)
      )
    }
    return true
  }
  return true
})

const gitBranchOptions = computed(() => {
  if (!isGitSourceType(props.form.source_type)) {
    return []
  }
  const branches = props.connectionResult?.details?.branches
  return Array.isArray(branches) ? branches : []
})

const organizationBranchOptions = computed(() =>
  [
    ...new Set(
      gitOrganizationRepositories.value.flatMap((repo) => repo.branches || [])
    )
  ].sort()
)

const pluginConnections = computed(() =>
  props.connections
    .filter((connection) => connection.plugin_key === props.form.plugin_key)
    .sort(
      (a, b) => Number(b.status === 'active') - Number(a.status === 'active')
    )
)

const activePluginConnections = computed(() =>
  pluginConnections.value.filter((connection) => connection.status === 'active')
)

const selectedConnection = computed(() =>
  activePluginConnections.value.find(
    (connection) => connection.uuid === props.form.connection_uuid
  )
)

const connectionUnavailable = computed(() =>
  Boolean(
    isPluginSourceType(props.form.source_type) &&
      !isManagedWorkspace.value &&
      props.form.connection_uuid &&
      !selectedConnection.value
  )
)

const canUsePluginConnection = computed(() =>
  props.form.connection_uuid
    ? !!selectedConnection.value
    : isRepositoryPlugin.value
)

const selectedConnectionScopeSummary = computed(() => {
  const scope = selectedConnection.value?.allowed_scope || {}
  const values = Array.isArray(scope.repositories)
    ? scope.repositories
    : Object.entries(scope).flatMap(([key, value]) => {
        if (Array.isArray(value)) return value
        if (value === undefined || value === null || value === '') return []
        return [`${key}: ${value}`]
      })
  if (!values.length) return ''
  const visible = values.slice(0, 2)
  const suffix =
    values.length > visible.length ? ` +${values.length - visible.length}` : ''
  return `${visible.join(' · ')}${suffix}`
})

const isGitOrganizationMode = computed(
  () =>
    isGitSourceType(props.form.source_type) &&
    !gitBranchOptions.value.length &&
    (Array.isArray(props.config.git_repositories) ||
      Array.isArray(props.connectionResult?.details?.repositories))
)

const gitOrganizationRepositories = computed(() => {
  if (!isGitOrganizationMode.value) {
    return []
  }
  return Array.isArray(props.config.git_repositories)
    ? props.config.git_repositories
    : []
})

const selectedGitOrganizationRepositories = computed(() =>
  gitOrganizationRepositories.value.filter(
    (repo) => repo.selected && repo.branch
  )
)

const filteredGitOrganizationRepositories = computed(() => {
  const keyword = gitRepositorySearch.value.trim().toLowerCase()
  if (!keyword) {
    return gitOrganizationRepositories.value
  }
  return gitOrganizationRepositories.value.filter((repo) =>
    [repo.name, repo.path, repo.repo_url]
      .filter(Boolean)
      .some((value) => String(value).toLowerCase().includes(keyword))
  )
})

const allGitOrganizationRepositoriesSelected = computed(
  () =>
    filteredGitOrganizationRepositories.value.length > 0 &&
    filteredGitOrganizationRepositories.value.every((repo) => repo.selected)
)

const selectedCredential = computed(() =>
  props.credentials.find(
    (credential) => credential.uuid === props.form.credential_uuid
  )
)

const filteredCredentials = computed(() => {
  const selectedUuid = props.form.credential_uuid
  if (props.form.source_type === 'feishu') {
    return props.credentials.filter(
      (credential) =>
        credential.uuid === selectedUuid ||
        credential.auth_type === 'feishu_app'
    )
  }
  return props.credentials.filter(
    (credential) =>
      credential.uuid === selectedUuid ||
      (['https_token', 'none'].includes(credential.auth_type) &&
        [props.form.source_type, 'generic'].includes(credential.provider))
  )
})

function isGitSourceType(sourceType) {
  return ['git', 'github', 'gitlab'].includes(sourceType)
}

function isPluginSourceType(sourceType) {
  return String(sourceType || '').startsWith('plugin:')
}

function schemaRequiredFieldsHaveValues(schema, value) {
  const required = Array.isArray(schema?.required) ? schema.required : []
  return required.every((key) => {
    const fieldValue = value?.[key]
    return Array.isArray(fieldValue)
      ? fieldValue.some((item) => String(item ?? '').trim().length > 0)
      : String(fieldValue ?? '').trim().length > 0
  })
}

async function handlePluginConnectionChange(connectionUuid) {
  if (
    props.saving ||
    (connectionUuid &&
      !activePluginConnections.value.some(
        (connection) => connection.uuid === connectionUuid
      ))
  )
    return
  props.form.connection_uuid = connectionUuid
  props.form.public_endpoint = ''
  Object.keys(props.config).forEach((key) => delete props.config[key])
  emit('connection-change')
  await nextTick()
  testConnectionIfVisible()
}

function updatePluginConfig(value) {
  Object.keys(props.config).forEach((key) => {
    if (!(key in value)) delete props.config[key]
  })
  Object.assign(props.config, value)
  emit('connection-change')
}

function emitUploadFiles(files) {
  const selected = Array.from(files || [])
  fileUploadDragging.value = false
  if (!selected.length) return
  emit('upload-files', selected)
}

async function removeUploadFile(file, event) {
  const button = event.currentTarget
  const index = props.uploadFiles.indexOf(file)
  const restoreFocus = button === button.ownerDocument.activeElement
  emit('remove-upload-file', file)
  if (!restoreFocus) return
  await nextTick()
  const remaining = fileUploadList.value?.querySelectorAll(
    '.file-upload-remove'
  )
  const nextTarget =
    remaining?.[index] ??
    remaining?.[remaining.length - 1] ??
    fileUploadDropzone.value
  nextTarget?.focus()
}

function formatUploadFileSize(bytes) {
  return `${n(Math.ceil(bytes / 1024))} KB`
}

function handleFileUploadChange(event) {
  emitUploadFiles(event.target.files)
  event.target.value = ''
}

function handleFileUploadDrop(event) {
  emitUploadFiles(event.dataTransfer?.files)
}

const connectionFailureLabel = computed(() => {
  const result = props.connectionResult
  if (result?.accessFailure)
    return datasourceAccessMessage(
      result.accessFailure,
      props.form.plugin_key,
      t
    )
  return result?.checkResult
    ? datasourceCheckMessage(result.checkResult, 'connection', t)
    : ''
})

const repositoryCheckSucceeded = computed(
  () => props.connectionResult?.status === 'success'
)
const showRepositoryCheck = computed(
  () =>
    activeStepKey.value === 'content' &&
    isPluginSourceType(props.form.source_type) &&
    isRepositoryPlugin.value
)
const repositoryCheckMessage = computed(() => {
  if (props.testingConnection) return ''
  return repositoryCheckSucceeded.value
    ? t('lensAdmin.datasourceWizard.repositoriesAccessible')
    : connectionFailureLabel.value
})

const pathCheckLabel = computed(() =>
  props.pathResult ? datasourceCheckMessage(props.pathResult, 'path', t) : ''
)

function feishuResourceResult(index) {
  const url = String(props.config.resource_urls?.[index] || '').trim()
  const result = props.connectionResult?.details?.resources?.[index]
  return url && result?.url === url ? result : null
}

function feishuResourceStatus(index) {
  return feishuResourceResult(index)?.status || ''
}

function feishuResourceLabel(index) {
  const result = feishuResourceResult(index)
  if (result?.duplicate)
    return t('lensAdmin.datasourceWizard.duplicateResourceUrl')
  if (result?.status === 'success')
    return t('lensAdmin.credentials.validationSuccess')
  if (result?.status === 'failed') {
    return datasourceAccessMessage(result.failure, 'feishu', t)
  }
  return ''
}

function credentialOptionLabel(credential) {
  const provider = credentialProviderText(credential)
  const scope = credentialScopeUrl(credential)
  return [credential.name || scope, provider].filter(Boolean).join(' · ')
}

function credentialProviderText(credential) {
  if (credential?.provider === 'gitlab') {
    return 'GitLab'
  }
  if (credential?.provider === 'github') {
    return 'GitHub'
  }
  if (credential?.provider === 'feishu') {
    return t('lensAdmin.datasourceWizard.feishu')
  }
  return 'Git'
}

function credentialValidationText(credential) {
  if (credential?.validation_status === 'success') {
    return t('lensAdmin.credentials.validationSuccess')
  }
  if (credential?.validation_status === 'failed') {
    return t('lensAdmin.credentials.validationFailed')
  }
  return t('lensAdmin.credentials.validationUnchecked')
}

function credentialValidationClass(credential) {
  if (credential?.validation_status === 'success') {
    return 'border-success-200 bg-success-50 text-success-700'
  }
  if (credential?.validation_status === 'failed') {
    return 'border-danger-200 bg-danger-50 text-danger-700'
  }
  return 'border-line bg-surface text-ink-500'
}

function credentialScopeText(credential) {
  return credentialScopeUrl(credential) || '-'
}

function credentialScopeUrl(credential) {
  const summary = credential?.scope_summary || {}
  return (
    summary.organization_url || summary.folder_url || summary.folder_token || ''
  )
}

function sourceTypeIcon(value) {
  if (/github|gitlab|^git$/.test(value)) return GitBranchIcon
  if (/feishu/.test(value)) return FileTextIcon
  if (/upload/.test(value))
    return props.embedded ? UploadCloudIcon : ArrowUpToLineIcon
  return DatabaseIcon
}

async function selectSourceType(value) {
  if (props.saving) return
  if (props.form.source_type !== value) {
    props.form.source_type = value
    emit('type-change')
  }
  await nextTick()
  if (props.show && !props.saving && activeStepKey.value === 'basic')
    nextWizardStep()
}

function nextWizardStep() {
  if (!canProceedWizard.value) return
  const next =
    wizardStep.value +
    (wizardStep.value === 1 && isManagedWorkspace.value ? 2 : 1)
  if (next <= wizardStepCount.value) wizardStep.value = next
}

function prevWizardStep() {
  if (props.saving) return
  if (wizardStep.value === 3 && isManagedWorkspace.value) wizardStep.value = 1
  else if (wizardStep.value > 1) wizardStep.value--
}

function normalizeDirectoryNode(raw) {
  const path = typeof raw === 'string' ? raw : raw?.path || raw?.name || ''
  const name = typeof raw === 'string' ? path.split('/').pop() : raw?.name
  const relative = pathToWorkspaceRelative(path)
  const children = Array.isArray(raw?.children)
    ? raw.children
        .map((child) => normalizeDirectoryNode(child))
        .filter((child) => child.relative)
    : []
  return {
    path,
    name: name || relative || path,
    relative,
    children
  }
}

function pathToWorkspaceRelative(path) {
  const value = String(path || '').replace(/\/+$/, '')
  const workspace = workspaceRoot.value
  if (!value || value === workspace) {
    return ''
  }
  if (value.startsWith(`${workspace}/`)) {
    return value.slice(workspace.length + 1)
  }
  return value.replace(/^\/+/, '')
}

function isSelectedDirectory(relative) {
  return props.form.workspace_relative_path === relative
}

function directoryButtonClass(relative) {
  return isSelectedDirectory(relative)
    ? 'bg-brand-50 text-brand-700'
    : 'text-ink-700'
}

function isDirectoryExpanded(relative) {
  return expandedDirectories.value.has(relative)
}

function toggleDirectoryExpanded(relative) {
  const next = new Set(expandedDirectories.value)
  if (next.has(relative)) {
    next.delete(relative)
  } else {
    next.add(relative)
  }
  expandedDirectories.value = next
}

function selectTargetDirectory(relative) {
  props.form.workspace_relative_path = relative
  emit('check-path')
}

function normalizeRelativePathInput(value) {
  const path = String(value || '')
    .trim()
    .replace(/\/+$/, '')
  if (!path || path.startsWith('/')) {
    return ''
  }
  const parts = path.split('/')
  if (parts.some((part) => !part || part === '.' || part === '..')) {
    return ''
  }
  return parts.join('/')
}

function startCreateTargetDirectory(parent) {
  creatingDirectoryParent.value = parent
  newDirectoryName.value = ''
  if (parent) {
    expandedDirectories.value = new Set([
      ...expandedDirectories.value,
      parent.split('/')[0]
    ])
  }
}

function selectNewTargetDirectory() {
  if (!canCreateTargetDirectory.value) {
    return
  }
  const parent = String(creatingDirectoryParent.value || '').replace(/\/+$/, '')
  const name = normalizeRelativePathInput(newDirectoryName.value)
  props.form.workspace_relative_path = parent ? `${parent}/${name}` : name
  newDirectoryName.value = ''
  creatingDirectoryParent.value = null
  emit('check-path')
}

function toggleAllGitOrganizationRepositories(event) {
  const checked = event.target.checked
  filteredGitOrganizationRepositories.value.forEach((repo) => {
    repo.selected = checked
  })
}

function applyGitBulkBranch() {
  const branch = gitBulkBranch.value.trim()
  if (!branch) {
    return
  }
  filteredGitOrganizationRepositories.value.forEach((repo) => {
    if (repo.selected) {
      repo.branch = branch
    }
  })
}

function cancelCreateTargetDirectory() {
  newDirectoryName.value = ''
  creatingDirectoryParent.value = null
}

function checkCurrentPathIfNeeded() {
  if (!props.show || activeStepKey.value !== 'sync' || !showTargetPath.value) {
    return
  }
  if (
    props.checkingPath ||
    props.pathResult ||
    !props.form.lensnode_uuid ||
    !props.form.workspace_relative_path?.trim()
  ) {
    return
  }
  emit('check-path')
}

function hasFeishuCredential() {
  return !!props.form.credential_uuid
}

function applySelectedCredentialToConfig(options = {}) {
  const credential = selectedCredential.value
  if (!credential) {
    return
  }
  const scopeUrl = credentialScopeUrl(credential)
  if (isGitSourceType(props.form.source_type)) {
    if (options.clearGitSelection) {
      clearGitSelectionConfig()
    }
    props.config.auth_scheme =
      credential.auth_type === 'none' ? 'none' : 'token'
    props.config.repo_url = scopeUrl
    props.config.organization_url = scopeUrl
    return
  }
  props.config.sync_mode = 'drive_folder'
  props.config.folder_url = scopeUrl
  props.config.recursive = props.config.recursive !== false
  props.config.max_depth = Number(props.config.max_depth) || 10
}

function clearGitSelectionConfig() {
  delete props.config.git_repositories
  delete props.config.repositories
  delete props.config.scope_type
  delete props.config.branch
}

function hasGitSelectionConfig() {
  return Boolean(
    props.config.branch ||
      props.config.scope_type ||
      (Array.isArray(props.config.git_repositories) &&
        props.config.git_repositories.length) ||
      (Array.isArray(props.config.repositories) &&
        props.config.repositories.length)
  )
}

function shouldConfirmCredentialChange(nextUuid, previousUuid) {
  return Boolean(
    props.mode === 'edit' &&
      props.show &&
      previousUuid &&
      nextUuid &&
      nextUuid !== previousUuid &&
      isGitSourceType(props.form.source_type) &&
      hasGitSelectionConfig()
  )
}

function testConnectionIfVisible() {
  const pluginConnectionStep =
    isPluginSourceType(props.form.source_type) &&
    ['connection', 'content', 'sync'].includes(activeStepKey.value)
  const legacyConnectionStep =
    !isPluginSourceType(props.form.source_type) &&
    !isManagedWorkspace.value &&
    ['connection', 'content', 'sync'].includes(activeStepKey.value)
  if (
    props.show &&
    (pluginConnectionStep || legacyConnectionStep) &&
    canTestConnection.value
  ) {
    if (
      pluginConnectionStep &&
      props.form.plugin_key === 'feishu' &&
      !schemaRequiredFieldsHaveValues(datasourceSchema.value, props.config)
    ) {
      return
    }
    emit('test-connection', { automatic: true })
  }
}

async function handleCredentialChange(nextUuid) {
  const previousUuid =
    acceptedCredentialUuid.value || props.form.credential_uuid
  if (nextUuid === props.form.credential_uuid) {
    return
  }
  if (shouldConfirmCredentialChange(nextUuid, previousUuid)) {
    pendingCredentialUuid.value = nextUuid
    previousCredentialUuid.value = previousUuid
    credentialConfirmOpen.value = true
    return
  }
  await applyCredentialChange(nextUuid, previousUuid)
}

async function applyCredentialChange(nextUuid, previousUuid) {
  props.form.credential_uuid = nextUuid
  const clearGitSelection = Boolean(
    previousUuid && nextUuid && nextUuid !== previousUuid
  )
  await nextTick()
  applySelectedCredentialToConfig({ clearGitSelection })
  acceptedCredentialUuid.value = nextUuid || ''
  await nextTick()
  testConnectionIfVisible()
}

async function confirmCredentialChange() {
  const nextUuid = pendingCredentialUuid.value
  const previousUuid = previousCredentialUuid.value
  credentialConfirmOpen.value = false
  pendingCredentialUuid.value = ''
  previousCredentialUuid.value = ''
  await applyCredentialChange(nextUuid, previousUuid)
}

function cancelCredentialChange() {
  credentialConfirmOpen.value = false
  pendingCredentialUuid.value = ''
  props.form.credential_uuid = previousCredentialUuid.value
  previousCredentialUuid.value = ''
}

watch(
  () => props.show,
  (show) => {
    if (show) {
      wizardStep.value = 1
      if (props.mode === 'create' && !props.embedded && props.form.source_type)
        nextWizardStep()
      creatingDirectoryParent.value = null
      expandedDirectories.value = new Set()
      newDirectoryName.value = ''
      feishuAdvancedOpen.value = false
      pdfAdvancedOpen.value = false
      conversionOpen.value = false
      gitRepositorySearch.value = ''
      gitBulkBranch.value = ''
      acceptedCredentialUuid.value = props.form.credential_uuid || ''
    }
  }
)

watch(
  () => props.form.lensnode_uuid,
  () => {
    creatingDirectoryParent.value = null
    expandedDirectories.value = new Set()
    newDirectoryName.value = ''
  }
)

watch(
  () => [
    props.show,
    wizardStep.value,
    props.form.lensnode_uuid,
    props.form.workspace_relative_path,
    props.pathResult,
    props.checkingPath
  ],
  checkCurrentPathIfNeeded,
  { flush: 'post' }
)

watch(
  () => props.form.conversion_document,
  (value) => {
    if (!value) {
      props.form.conversion_embedded_image = false
      props.form.conversion_document_model_ref = ''
      pdfAdvancedOpen.value = false
    }
  }
)

watch(
  () => props.form.conversion_embedded_image,
  (value) => {
    if (!value) {
      pdfAdvancedOpen.value = false
    }
  }
)

watch(
  () => props.form.conversion_image,
  (value) => {
    if (!value) {
      props.form.conversion_vision_model_ref = ''
    }
  }
)

watch(
  () => [
    props.form.lensnode_uuid,
    props.form.source_type,
    props.form.credential_uuid,
    props.form.connection_uuid,
    props.form.public_endpoint,
    datasourceConnectionConfigSignature()
  ],
  () => {
    emit('connection-change')
  }
)

watch(
  () => wizardStep.value,
  () => {
    if (props.show) {
      const target = props.embedded
        ? stepHeading.value
        : wizardNavigation.value?.querySelector('[aria-current="step"]')
      const body = target?.closest('[data-drawer-body]')
      if (body) {
        body.scrollTop = 0
        target.focus({ preventScroll: true })
      }
    }
    testConnectionIfVisible()
  },
  { flush: 'post' }
)

function datasourceConnectionConfigSignature() {
  if (isPluginSourceType(props.form.source_type)) {
    return JSON.stringify(props.config || {})
  }
  const config = { ...(props.config || {}) }
  delete config.git_repositories
  delete config.organization_url
  return JSON.stringify(config)
}
</script>

<style scoped>
.datasource-wizard-layout {
  display: grid;
  gap: 16px;
}
.datasource-wizard-sidebar,
.datasource-wizard-panel {
  min-width: 0;
}
.datasource-wizard-steps {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.datasource-wizard-item {
  display: contents;
}
.datasource-wizard-standalone {
  --datasource-step-complete: #1fa56f;
}
:global(:root[data-theme='dark'] .datasource-wizard-standalone) {
  --datasource-step-complete: #49d39a;
}
.datasource-wizard-standalone .datasource-wizard-item {
  display: flex;
  max-width: 100%;
  align-items: center;
  gap: 8px;
}
.datasource-wizard-step {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--sl-text-subtle);
  font-size: 12.5px;
  text-align: left;
}
.datasource-wizard-standalone .datasource-wizard-step {
  min-width: 0;
  font-family: var(--admin-font-family, inherit);
  line-height: 1;
}
.datasource-wizard-standalone .datasource-wizard-step-copy {
  overflow-wrap: anywhere;
}
.datasource-wizard-number {
  display: grid;
  width: 22px;
  height: 22px;
  flex: none;
  place-items: center;
  border: 1.5px solid var(--sl-border-strong);
  border-radius: 50%;
  font:
    600 10.5px/1 ui-monospace,
    monospace;
}
.datasource-wizard-step-copy strong {
  font-weight: 500;
}
.datasource-wizard-step-active {
  color: var(--sl-text-primary);
}
.datasource-wizard-step-active .datasource-wizard-number {
  border-color: var(--sl-accent);
  background: var(--sl-accent);
  color: white;
}
.datasource-wizard-step-complete {
  color: var(--sl-text-secondary);
}
.datasource-wizard-step-complete .datasource-wizard-number {
  border-color: #389d76;
  background: #389d76;
  color: white;
}
.datasource-wizard-standalone
  .datasource-wizard-step-complete
  .datasource-wizard-number {
  border-color: var(--datasource-step-complete);
  background: var(--datasource-step-complete);
  color: var(--sl-on-accent);
}
.datasource-wizard-step:disabled {
  cursor: not-allowed;
}
.datasource-wizard-step:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: 3px;
}
.knowledge-setup-drawer .datasource-wizard-step {
  line-height: 1;
}
.datasource-wizard-step-active strong {
  font-weight: 600;
}
.datasource-wizard-connector {
  width: 24px;
  height: 1.5px;
  flex: none;
  background: var(--sl-border-strong);
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .datasource-wizard-standalone {
    margin-block: -11px;
  }
  .datasource-wizard-standalone .datasource-wizard-step {
    min-width: 44px;
    min-height: 44px;
    margin-inline: -11px;
    padding-inline: 11px;
  }
  .datasource-wizard-standalone .datasource-wizard-step:focus-visible {
    outline-offset: -2px;
  }
}
.datasource-wizard-lead {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin-bottom: 14px;
  padding: 10px 12px;
  border-inline-start: 3px solid var(--sl-accent);
  border-radius: 8px;
  background: #ebebee;
  color: var(--sl-text-muted);
  font-size: 13px;
  line-height: 1.55;
}
.datasource-wizard-lead h3 {
  color: var(--sl-text-primary);
  font-size: 13.5px;
  font-weight: 600;
}
:global(:root[data-theme='dark'] .datasource-wizard-lead) {
  background: #151619;
}
.datasource-setup-footer,
.datasource-setup-footer > div {
  gap: 8px;
}
.datasource-wizard-footer :deep([data-ui-button]) {
  position: relative;
  line-height: 1;
}
.datasource-wizard-footer :deep([data-variant='outline']) {
  background: var(--sl-bg-surface);
  border-color: var(--sl-border-strong);
}
.datasource-wizard-footer :deep([data-variant='outline']:hover:not(:disabled)) {
  background: var(--sl-bg-hover);
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .datasource-wizard-footer :deep([data-ui-button])::after {
    position: absolute;
    inset: -6px 0;
    content: '';
  }
}
@media (max-width: 820px) {
  .datasource-wizard-footer {
    display: grid;
    grid-auto-flow: column;
    grid-auto-columns: minmax(0, 1fr);
  }
  .datasource-wizard-footer:has(> div + div) {
    gap: 16px;
  }
  .datasource-wizard-footer > div {
    display: contents;
  }
  .datasource-wizard-footer > :only-child :deep(button) {
    margin-inline-end: 8px;
  }
}
@media (min-width: 821px) {
  :global(.knowledge-form-drawer[data-drawer-panel]) {
    border-inline-start: 1px solid var(--sl-border-default);
  }
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  :global(
    :root:has(.layout-admin)
      .knowledge-setup-drawer
      [data-drawer-footer]
      button[data-ui-button]
  ) {
    height: auto;
    min-width: 44px;
    min-height: 44px;
    padding: 4px 8px;
    line-height: 16px;
    overflow-wrap: anywhere;
  }
}
@media (max-width: 820px) {
  :global(.knowledge-setup-drawer [data-drawer-footer]) {
    padding-block: 5px;
  }
  .datasource-setup-footer > div {
    display: contents;
  }
  .datasource-setup-footer :deep(button) {
    flex: 1 1 44px;
    max-width: 100%;
  }
  .datasource-setup-footer > :first-child :deep(button + button) {
    flex-grow: 3;
  }
  .datasource-setup-footer :deep(button[data-variant='primary']) {
    flex-grow: 4;
  }
}
.datasource-source-lead {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 16px 0 30px;
  padding: 10px 12px;
  border-left: 3px solid var(--sl-accent);
  border-radius: 8px;
  background: #ebebee;
  font-size: 13px;
  line-height: 1.55;
  color: var(--sl-text-primary);
}
.datasource-source-lead strong {
  font-size: 13.5px;
  font-weight: 600;
}
.datasource-content-standalone {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 14px;
  padding-top: 16px;
}
.datasource-content-lead {
  margin: 0 0 16px;
  overflow-wrap: anywhere;
}
.repository-check-banner {
  --check-color: #d4503f;
  --check-ink: #ab3325;
  --check-bg: #fdeceb;
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid color-mix(in srgb, var(--check-color) 22%, transparent);
  border-radius: 8px;
  background: var(--check-bg);
  color: var(--check-ink);
  font-size: 12.5px;
  line-height: 1.55;
}
.repository-check-success {
  --check-color: #1fa56f;
  --check-ink: #12744d;
  --check-bg: #e6f7ef;
}
:global(:root[data-theme='dark'] .repository-check-banner) {
  --check-color: #f2806f;
  --check-ink: var(--check-color);
  --check-bg: rgb(242 128 111 / 14%);
}
:global(:root[data-theme='dark'] .repository-check-success) {
  --check-color: #49d39a;
  --check-bg: rgb(73 211 154 / 14%);
}
.repository-check-banner > svg {
  flex: none;
  width: 16px;
  height: 16px;
  margin-top: 2px;
  color: var(--check-color);
}
.repository-check-banner > span {
  min-width: 0;
  overflow-wrap: anywhere;
  white-space: pre-line;
}
.datasource-content-standalone .datasource-content-name :deep(label),
.datasource-sync-grid :deep(label),
.datasource-sync-label {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin-bottom: 6px;
  color: var(--sl-text-secondary);
  font: 600 12px / 1.3 var(--admin-font-family, inherit);
}
.datasource-content-standalone .datasource-content-name input {
  height: 34px;
  padding: 0 10px;
  font: 400 13px / 1 var(--admin-font-family, inherit);
}
.datasource-sync-standalone {
  padding-top: 16px;
}
.datasource-sync-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 14px;
}
.datasource-sync-grid .datasource-sync-cron {
  display: contents;
}
.datasource-sync-grid input.form-input,
.datasource-sync-readonly {
  width: 100%;
  height: 34px;
  padding: 0 10px;
  font-size: 13px;
}
.datasource-sync-readonly {
  display: flex;
  align-items: center;
  border: 1px solid var(--sl-border-strong);
  border-radius: 8px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
}
@media (min-width: 821px) {
  .datasource-sync-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .datasource-repository-fields {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 14px;
  }
  .datasource-repository-fields :deep(> div) {
    grid-column: 1 / -1;
    min-width: 0;
  }
  .datasource-repository-fields
    :deep(
      > div:has(
          > label:is(
              [for='manifest-field-branch'],
              [for='manifest-field-directory']
            )
        )
    ) {
    grid-column: auto;
  }
}
@media (max-width: 820px) {
  .datasource-content-standalone .datasource-content-name input,
  .datasource-sync-grid input.form-input,
  .datasource-sync-readonly {
    height: 42px;
    font-size: 15px;
  }
}
.datasource-source-options {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 10px;
}
.datasource-source-option {
  display: flex;
  align-items: flex-start;
  gap: 11px;
  width: 100%;
  border: 1px solid var(--sl-border-strong);
  border-radius: 18px;
  padding: 11px 13px;
  text-align: left;
  background: var(--sl-bg-surface);
}
.datasource-source-option:hover {
  background: var(--sl-bg-hover);
}
.datasource-source-selected {
  border-color: var(--sl-accent);
  background: var(--sl-brand-soft);
}
.datasource-source-icon {
  display: grid;
  width: 34px;
  height: 34px;
  flex: none;
  place-items: center;
  border-radius: 10px;
  background: var(--sl-bg-hover);
  color: var(--sl-text-muted);
}
.datasource-source-option > span {
  min-width: 0;
}
.datasource-source-option strong {
  display: block;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.3;
}
.datasource-source-option small {
  display: block;
  margin-top: 3px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--sl-text-muted);
  overflow-wrap: anywhere;
}
.datasource-source-standalone .datasource-source-option {
  font-family: var(--admin-font-family, inherit);
}
.datasource-source-standalone .datasource-source-icon {
  width: 30px;
  height: 30px;
  background: rgb(var(--sl-bg-selected-rgb));
}
.datasource-source-standalone
  .datasource-source-selected
  .datasource-source-icon {
  background: var(--sl-brand-soft);
  color: var(--sl-brand-strong);
}
.datasource-source-standalone .datasource-source-option strong {
  color: var(--sl-text-muted);
}
.datasource-source-standalone .datasource-source-option small {
  margin-top: 0;
}
.datasource-source-standalone .datasource-source-option:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}
@media (max-width: 820px) {
  .datasource-source-options {
    grid-template-columns: 1fr;
  }
  .datasource-wizard-step:not(.datasource-wizard-step-active)
    .datasource-wizard-step-copy {
    display: none;
  }
}

.connection-notice {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin-top: 16px;
  margin-bottom: 16px;
  padding: 10px 14px;
  border: 1px solid color-mix(in srgb, currentColor 22%, transparent);
  border-radius: 8px;
  font-size: 12.5px;
  line-height: 1.55;
}

.connection-options {
  display: grid;
  min-width: 0;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 10px;
}

.connection-card {
  display: flex;
  align-items: flex-start;
  gap: 11px;
  width: 100%;
  min-width: 0;
  min-height: 44px;
  padding: 11px 13px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 16px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
  cursor: pointer;
  text-align: left;
}

.connection-card:not(.connection-card-disabled):hover {
  background: var(--sl-bg-hover);
}

.connection-card.connection-card-selected {
  border-color: var(--sl-accent);
  background: var(--sl-brand-soft);
}

.connection-card:is(:focus-visible, :has(input:focus-visible)) {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}

.connection-card:is(
  .connection-card-disabled,
  :disabled,
  :has(input:disabled)
) {
  cursor: not-allowed;
}

.connection-card-disabled {
  color: var(--sl-text-muted);
}

.connection-card-icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 8px;
  background: var(--sl-bg-selected);
  color: var(--sl-text-muted);
}

.connection-card-selected .connection-card-icon {
  background: var(--sl-brand-soft);
  color: var(--sl-brand-strong);
}

.connection-card-copy {
  flex: 1;
  min-width: 0;
  font-size: 12px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.connection-card-title {
  display: block;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.3;
}

.connection-card-description {
  color: var(--sl-text-muted);
}

.connection-card-description + .connection-card-description::before {
  content: ' · ';
}

.connection-card-status {
  flex: 0 1 auto;
  max-width: 35%;
  font-size: 12px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.connection-card-status::before {
  display: inline-block;
  width: 6px;
  height: 6px;
  margin-inline-end: 5px;
  border-radius: 50%;
  background: currentColor;
  vertical-align: 1px;
  content: '';
}

.connection-standalone .connection-notice > svg {
  margin-top: 2px;
}

.connection-standalone .connection-card {
  border-radius: 18px;
  font-family: var(--admin-font-family, inherit);
}

.connection-standalone .connection-card.connection-card-selected {
  background: var(--sl-brand-soft);
}

.connection-standalone .connection-card-icon {
  width: 34px;
  height: 34px;
  border-radius: 10px;
}

.connection-standalone
  .connection-card:not(.connection-card-selected)
  .connection-card-icon {
  background: rgb(var(--sl-bg-selected-rgb));
}

.connection-standalone .connection-card-icon > svg {
  width: 17px;
  height: 17px;
}

.connection-standalone .connection-card-title {
  color: var(--sl-text-muted);
}

.connection-refresh {
  min-height: 32px;
}

.connection-standalone .connection-refresh {
  min-height: 34px;
  min-width: 44px;
  text-align: start;
}

@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .connection-standalone .connection-refresh {
    min-height: 44px;
  }
}

@media (max-width: 820px) {
  .connection-options {
    grid-template-columns: 1fr;
  }

  .connection-standalone .connection-card-icon {
    width: 30px;
    height: 30px;
  }

  .connection-standalone .connection-card-icon > svg {
    width: 15px;
    height: 15px;
  }

  .connection-refresh {
    min-height: 44px;
  }
}

.form-input {
  @apply w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/20;
}

.directory-action-button {
  @apply inline-flex h-7 w-7 shrink-0 items-center justify-center rounded transition-colors focus:outline-none focus:ring-2 focus:ring-brand-500/20;
}

.directory-name-input {
  @apply h-7 min-w-0 flex-1 rounded border border-line bg-surface px-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/20;
}

.file-upload-panel {
  @apply space-y-3;
}

.file-upload-dropzone {
  @apply flex w-full flex-col items-center justify-center gap-2 rounded-lg border-[1.5px] border-dashed border-line-strong bg-surface-sunken px-4 py-7 text-center transition-colors focus-visible:outline focus-visible:outline-2;
  outline-color: var(--sl-accent);
}

.file-upload-dropzone:hover,
.file-upload-dropzone-active {
  border-color: var(--sl-accent);
  background: var(--sl-brand-soft);
}

.file-upload-hint {
  @apply text-[13px] leading-[1.4] text-ink-500;
}

.file-upload-row {
  @apply grid grid-cols-[minmax(0,1fr)_auto_2rem] items-center gap-3 px-3 py-2;
}

.file-upload-remove {
  @apply flex h-7 w-7 items-center justify-center rounded text-ink-400 hover:bg-danger-50 hover:text-danger-600 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-500;
}

@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .file-upload-row {
    grid-template-columns: minmax(0, 1fr) auto 44px;
  }

  .file-upload-remove {
    @apply h-11 w-11;
  }
}

@media (max-width: 820px) {
  .file-upload-hint {
    @apply text-xs leading-[1.4];
  }
}
</style>
