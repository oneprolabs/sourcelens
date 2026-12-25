<template>
  <BaseDrawer
    :show="show && !resourceEditorOpen"
    :title="drawerTitle"
    :subtitle="drawerSubtitle"
    width="6xl"
    :panel-class="
      [
        'assistant-drawer assistant-form-drawer',
        mode === 'create' && !embedded && 'assistant-standalone-create',
        useSetupLayout &&
          (typePickerOpen
            ? 'assistant-setup-picker'
            : quickCreate
              ? 'assistant-setup-flow assistant-setup-quick'
              : 'assistant-setup-flow')
      ]
        .filter(Boolean)
        .join(' ')
    "
    @close="!saving && $emit('close')"
  >
    <div v-if="!typePickerOpen && quickCreate" class="assistant-type-summary">
      <span class="assistant-current-type">{{
        t('lensAdmin.creation.currentType')
      }}</span>
      <span class="text-sm font-medium text-ink-800">{{
        selectedTypeLabel
      }}</span>
      <BaseButton
        variant="outline"
        :disabled="saving || (mode === 'edit' && form.status !== 'active')"
        @click="typePickerOpen = true"
        >{{ t('lensAdmin.creation.changeType') }}</BaseButton
      >
    </div>
    <div
      v-if="typePickerOpen"
      class="space-y-4"
      data-testid="assistant-type-picker"
    >
      <div class="assistant-type-lead">
        <h3 ref="flowHeading" :tabindex="useSetupLayout ? -1 : undefined">
          {{ t('lensAdmin.creation.chooseTypeTitle') }}
        </h3>
        <p>{{ t('lensAdmin.creation.chooseTypeDescription') }}</p>
      </div>
      <div class="assistant-type-grid grid gap-4 sm:grid-cols-2">
        <div
          v-for="type in pickerTypeOptions"
          :key="type.value"
          class="assistant-type-card space-y-3 rounded-xl border border-line p-4"
        >
          <h3 class="assistant-type-title">
            <component :is="type.icon" :size="14" aria-hidden="true" />{{
              type.label
            }}
          </h3>
          <p class="assistant-type-description text-sm text-ink-600">
            {{ t(`lensAdmin.creation.${type.value}Hint`) }}
          </p>
          <p class="assistant-type-meta">{{ type.requirement }}</p>
          <p class="assistant-type-meta">{{ type.steps.join(' → ') }}</p>
          <div class="assistant-type-actions flex flex-wrap gap-2">
            <BaseButton
              :disabled="saving"
              @click="selectAssistantType(type.value)"
              >{{ t('lensAdmin.creation.stepByStep') }}</BaseButton
            >
            <BaseButton
              v-if="mode === 'create'"
              variant="outline"
              :disabled="saving"
              @click="selectAssistantType(type.value, true)"
              >{{ t('lensAdmin.creation.quickCreate') }}</BaseButton
            >
          </div>
        </div>
      </div>
    </div>
    <fieldset
      v-else-if="quickCreate"
      :disabled="saving"
      class="min-w-0 space-y-5"
      data-testid="assistant-quick-create"
    >
      <div class="assistant-quick-lead">
        <h3 ref="flowHeading" tabindex="-1">
          {{ t('lensAdmin.creation.quickCreate') }} · {{ selectedTypeLabel }}
        </h3>
        <p>{{ t('lensAdmin.creation.quickHint') }}</p>
      </div>
      <FormRow :label="t('lensAdmin.fields.name') + ' *'">
        <input
          v-model="form.name"
          class="form-input"
          required
          maxlength="160"
        />
      </FormRow>
      <AssistantRuntimeConnectionSelect
        :model-value="form.runtime_connection_ref"
        :connection-name="form.runtime_connection_name"
        :model-source="form.runtime_model_mode"
        :model-override="Boolean(form.agent_model_ref)"
        :model-label="currentModelLabel"
        :connections="runtimeConnections"
        :disabled="formResourcesLoading || runtimeConnectionsError"
        @update:model-value="selectConnection"
      />
      <div v-if="runtimeConnectionsError" role="alert" class="flex flex-wrap items-center gap-2 text-sm text-theme-muted">
        {{ t('lensAdmin.assistantRuntime.connectionsFailed') }}
        <BaseButton size="sm" variant="outline" @click="emit('retry-runtime-connections')">
          {{ t('common.tryAgain') }}
        </BaseButton>
      </div>
      <p v-if="modelConfigMissing" class="text-xs leading-relaxed text-warning-700" role="status">
        {{ t('lensAdmin.wizard.noChatModel') }}
        <router-link
          v-if="isAdmin"
          to="/management/llm/config"
          target="_blank"
          rel="noopener"
          class="ml-1 font-medium text-brand-700 underline underline-offset-2 hover:text-brand-800"
          @click="emit('model-settings-opened')"
          @auxclick.middle="emit('model-settings-opened')"
        >
          {{ t('lensAdmin.wizard.configureModel') }}
        </router-link>
      </p>
      <details class="space-y-3 rounded-lg border border-line p-3">
        <summary class="cursor-pointer text-sm font-medium">
          {{ t('lensAdmin.assistantRuntime.advancedSettings') }}
        </summary>
        <AssistantRuntimeModelSource
          :model-value="form.runtime_model_mode"
          v-model:subscription-model-id="form.subscription_model_id"
          :connection-ref="form.runtime_connection_ref"
          :connections="runtimeConnections"
          :disabled="formResourcesLoading"
        />
        <BaseSelect
          v-if="!personalSubscription"
          v-model="form.agent_model_ref"
          :label="t('lensAdmin.assistantRuntime.model')"
        >
          <option value="">
            {{ t(`lensAdmin.assistantRuntime.${gatewayDefaultLabel}`) }}
          </option>
          <option
            v-for="model in chatModelOptions"
            :key="model.uuid"
            :value="model.uuid"
          >
            {{ formatLLMConfigLabel(model) }}
          </option>
        </BaseSelect>
      </details>
      <FormRow
        v-if="requiresWorkspace"
        :label="t('lensAdmin.datasourceSelection.title') + ' *'"
      >
        <div class="space-y-2">
          <label
            v-for="source in filteredDatasourceOptions"
            :key="source.uuid"
            class="flex items-center gap-2 rounded-lg border border-line p-3 text-sm"
          >
            <input
              type="checkbox"
              :checked="hasAnySourceBinding(source)"
              @change="toggleQuickDatasource(source, $event.target.checked)"
            />
            <span>{{ source.name }}</span>
            <small class="ml-auto text-ink-500">{{
              knowledgeSourceStatus(source)
            }}</small>
          </label>
          <AssistantResourceAction
            v-if="mode === 'create'"
            kind="knowledge"
            v-bind="
              resourceActionProps(
                'knowledge',
                filteredDatasourceOptions.length > 0
              )
            "
            @create="requestResource('knowledge')"
            @refresh="$emit('refresh-resource', 'knowledge')"
          />
        </div>
      </FormRow>
      <FormRow
        v-else-if="isSmartMode"
        :label="t('lensAdmin.wizard.collaborationMembers') + ' *'"
      >
        <div class="space-y-2">
          <label
            v-for="assistant in collaborationMemberOptions"
            :key="assistant.uuid"
            class="flex items-center gap-2 rounded-lg border border-line p-3 text-sm"
          >
            <input
              v-model="form.collaboration_member_uuids"
              type="checkbox"
              :value="assistant.uuid"
            />
            <span>{{ assistant.name }}</span>
          </label>
          <p
            v-if="!collaborationMemberOptions.length"
            class="text-sm text-amber-700"
          >
            {{ t('lensAdmin.wizard.noCollaborationMembers') }}
          </p>
        </div>
      </FormRow>
      <FormRow v-else-if="!personalSubscription" :label="t('lensAdmin.wizard.skillsSection') + ' *'">
        <div class="space-y-2">
          <label
            v-for="skill in quickSkillOptions"
            :key="skill.uuid"
            class="flex items-center gap-2 rounded-lg border border-line p-3 text-sm"
          >
            <input
              v-model="form.skill_uuids"
              type="checkbox"
              :value="skill.uuid"
            />
            <span>{{ skill.name }}</span>
          </label>
          <p class="text-xs text-ink-500">
            {{ t('lensAdmin.creation.quickSkillsHint') }}
          </p>
          <AssistantResourceAction
            v-if="mode === 'create'"
            kind="skills"
            v-bind="resourceActionProps('skills', quickSkillOptions.length > 0)"
            @create="requestResource('skills')"
            @refresh="$emit('refresh-resource', 'skills')"
          />
        </div>
      </FormRow>
      <p class="text-xs text-theme-muted">{{ t('lensAdmin.creation.quickDefaults') }}</p>
    </fieldset>
    <fieldset v-else :disabled="saving" class="assistant-wizard-layout min-w-0">
      <aside class="assistant-wizard-sidebar">
        <nav
          class="assistant-wizard-steps"
          :aria-label="t('lensAdmin.wizard.stepNavigation')"
        >
          <template v-for="(step, i) in wizardStepsMeta" :key="step.key">
            <button
              type="button"
              class="assistant-wizard-step"
              :class="{
                'assistant-wizard-step-active': i + 1 === wizardStep,
                'assistant-wizard-step-complete': i + 1 < wizardStep
              }"
              :aria-label="step.title"
              :aria-current="i + 1 === wizardStep ? 'step' : undefined"
              :disabled="saving"
              @click="wizardStep = i + 1"
            >
              <span class="assistant-wizard-number">
                <svg
                  v-if="i + 1 < wizardStep"
                  class="h-4 w-4"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2.5"
                    d="M5 13l4 4L19 7"
                  />
                </svg>
                <span v-else>{{ i + 1 }}</span>
              </span>
              <span class="assistant-wizard-step-copy">
                <strong>{{ step.title }}</strong>
                <small>{{ step.description }}</small>
              </span>
            </button>
          </template>
        </nav>
        <p class="assistant-wizard-sidebar-note">
          {{
            mode === 'edit'
              ? t('lensAdmin.wizard.editProgressHint')
              : t('lensAdmin.wizard.createProgressHint')
          }}
        </p>
      </aside>
      <div class="assistant-type-summary">
        <span class="assistant-current-type">{{
          t('lensAdmin.creation.currentType')
        }}</span>
        <span class="text-sm font-medium text-ink-800">{{
          selectedTypeLabel
        }}</span>
        <BaseButton
          variant="outline"
          :disabled="saving || (mode === 'edit' && form.status !== 'active')"
          @click="typePickerOpen = true"
          >{{ t('lensAdmin.creation.changeType') }}</BaseButton
        >
      </div>

      <section class="assistant-wizard-panel">
        <header class="assistant-wizard-heading">
          <div>
            <h3 ref="flowHeading" :tabindex="useSetupLayout ? -1 : undefined">
              {{
                useSetupLayout
                  ? t('lensAdmin.creation.stepHeading', {
                      step: wizardStep,
                      title: wizardStepsMeta[wizardStep - 1]?.title
                    })
                  : wizardStepsMeta[wizardStep - 1]?.title
              }}
            </h3>
            <p>{{ wizardStepDescription }}</p>
          </div>
          <span
            >{{ String(wizardStep).padStart(2, '0') }} /
            {{ String(wizardStepCount).padStart(2, '0') }}</span
          >
        </header>

        <!-- Wizard Step 1 — Basics & Models -->
        <div
          v-if="activeStepKey === 'basic'"
          class="assistant-basic-fields min-w-0"
        >
          <FormRow :label="t('lensAdmin.fields.name')">
            <input v-model="form.name" class="form-input" required />
          </FormRow>
          <FormRow :label="t('lensAdmin.fields.description')">
            <input
              v-model="form.description"
              class="form-input"
              :placeholder="t('lensAdmin.placeholders.assistantDescription')"
            />
            <p class="mt-1 text-xs text-ink-500">
              {{ t('lensAdmin.wizard.assistantDescriptionHint') }}
            </p>
          </FormRow>
          <FormRow :label="t('lensAdmin.fields.slug')">
            <input
              v-model="form.slug"
              class="form-input form-input-mono"
              :maxlength="slugMaxLength"
              pattern="[-a-zA-Z0-9_]+"
              required
            />
            <p class="mt-1 flex items-start justify-between gap-3 text-xs">
              <span class="text-ink-500">{{
                t('lensAdmin.wizard.slugHint')
              }}</span>
              <span class="shrink-0 tabular-nums" :class="slugLengthClass">
                {{ slugLength }}/{{ slugMaxLength }}
              </span>
            </p>
          </FormRow>
          <AssistantRuntimeConnectionSelect
            :model-value="form.runtime_connection_ref"
            :connection-name="form.runtime_connection_name"
            @update:model-value="selectConnection"
            :model-source="form.runtime_model_mode"
            :model-override="Boolean(form.agent_model_ref)"
            :model-label="currentModelLabel"
            :connections="runtimeConnections"
            :disabled="formResourcesLoading || runtimeConnectionsError"
          />
          <div v-if="runtimeConnectionsError" role="alert" class="flex flex-wrap items-center gap-2 text-sm text-theme-muted">
            {{ t('lensAdmin.assistantRuntime.connectionsFailed') }}
            <BaseButton size="sm" variant="outline" @click="emit('retry-runtime-connections')">
              {{ t('common.tryAgain') }}
            </BaseButton>
          </div>
          <p v-if="modelConfigMissing" class="text-xs leading-relaxed text-warning-700" role="status">
            {{ t('lensAdmin.wizard.noChatModel') }}
            <router-link
              v-if="isAdmin"
              to="/management/llm/config"
              target="_blank"
              rel="noopener"
              class="ml-1 font-medium text-brand-700 underline underline-offset-2 hover:text-brand-800"
              @click="emit('model-settings-opened')"
              @auxclick.middle="emit('model-settings-opened')"
            >
              {{ t('lensAdmin.wizard.configureModel') }}
            </router-link>
          </p>
          <details class="space-y-4 rounded-lg border border-line p-3">
            <summary
              class="cursor-pointer text-sm font-medium"
            >
              {{ t('lensAdmin.assistantRuntime.advancedSettings') }}
            </summary>
            <AssistantRuntimeModelSource
              :model-value="form.runtime_model_mode"
              v-model:subscription-model-id="form.subscription_model_id"
              :connection-ref="form.runtime_connection_ref"
              :connections="runtimeConnections"
              :disabled="formResourcesLoading"
            />
            <FormRow
              v-if="!personalSubscription"
              :label="t('lensAdmin.fields.agentModel')"
            >
              <BaseSelect
                v-model="form.agent_model_ref"
                :disabled="formResourcesLoading"
              >
                <option value="">
                  {{ t(`lensAdmin.assistantRuntime.${gatewayDefaultLabel}`) }}
                </option>
                <option
                  v-for="c in chatModelOptions"
                  :key="c.uuid"
                  :value="c.uuid"
                >
                  {{ formatLLMConfigLabel(c) }}
                </option>
                <template #selected="{ option }">
                  <span :class="formResourcesLoading ? 'text-ink-400' : ''">{{
                    formResourcesLoading
                      ? t('lensAdmin.placeholders.loadingModels')
                      : option?.label || ''
                  }}</span>
                </template>
              </BaseSelect>
              <p class="mt-1 text-xs text-ink-500">
                {{
                  t(
                    `lensAdmin.wizard.${isSmartMode ? 'smartAgentModelHint' : 'agentModelHint'}`
                  )
                }}
              </p>
            </FormRow>
            <FormRow
              v-if="!isSmartMode && !personalSubscription"
              :label="t('lensAdmin.fields.multimodalModel')"
            >
              <BaseSelect v-model="form.multimodal_model_ref">
                <option value="">
                  {{ t('lensAdmin.placeholders.noModel') }}
                </option>
                <option
                  v-for="c in visionModelOptions"
                  :key="c.uuid"
                  :value="c.uuid"
                  :disabled="!isVisionModelEligible(c)"
                >
                  {{ formatLLMConfigLabel(c) }}
                  {{
                    isVisionModelEligible(c) ? ' · Vision' : ' · Unavailable'
                  }}
                </option>
              </BaseSelect>
              <p
                v-if="!visionModelOptions.some(isVisionModelEligible)"
                class="mt-1 text-xs text-amber-700"
              >
                {{ t('lensAdmin.wizard.noVisionModel') }}
                <router-link
                  v-if="isAdmin"
                  to="/management/llm/config"
                  target="_blank"
                  rel="noopener"
                  class="ml-1 font-medium text-brand-700 underline underline-offset-2 hover:text-brand-800"
                  @click="emit('model-settings-opened')"
                  @auxclick.middle="emit('model-settings-opened')"
                >
                  {{ t('lensAdmin.wizard.configureVisionModel') }}
                </router-link>
              </p>
              <p class="mt-1 text-xs text-ink-500">
                {{ t('lensAdmin.wizard.multimodalModelHint') }}
              </p>
            </FormRow>
            <FormRow v-if="!personalSubscription" :label="t('lensAdmin.fields.decisionModel')">
              <BaseSelect
                v-model="form.decision_model_ref"
                :disabled="formResourcesLoading"
              >
                <option value="">
                  {{ t('lensAdmin.wizard.noDecisionModel') }}
                </option>
                <option
                  v-for="config in decisionModelOptions"
                  :key="config.uuid"
                  :value="config.uuid"
                >
                  {{ formatLLMConfigLabel(config) }}
                </option>
                <template #selected="{ option }">
                  <span :class="formResourcesLoading ? 'text-ink-400' : ''">{{
                    formResourcesLoading
                      ? t('lensAdmin.placeholders.loadingModels')
                      : option?.label || ''
                  }}</span>
                </template>
              </BaseSelect>
              <p class="mt-1 text-xs text-ink-500">
                {{ t('lensAdmin.wizard.decisionModelHint') }}
              </p>
              <router-link
                v-if="
                  isAdmin &&
                  !formResourcesLoading &&
                  !decisionModelOptions.length
                "
                to="/management/llm/config"
                target="_blank"
                rel="noopener"
                class="mt-1 block text-xs text-brand-700 underline"
                @click="emit('model-settings-opened')"
                @auxclick.middle="emit('model-settings-opened')"
              >
                {{ t('lensAdmin.wizard.configureDecisionModel') }}
              </router-link>
              <div
                v-if="form.decision_model_ref"
                class="mt-3 space-y-3 rounded-lg border border-line p-3"
              >
                <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
                  <label
                    class="flex cursor-pointer items-center gap-2 text-xs text-ink-700"
                  >
                    <input
                      type="radio"
                      name="builtin-decision-mode"
                      class="h-4 w-4 border-line text-brand-600 focus:ring-brand-500"
                      :checked="form.decision_auto !== false"
                      @change="setBuiltinDecisionAuto(true)"
                    />
                    {{ t('lensAdmin.wizard.decisionAutomatic') }}
                  </label>
                  <label
                    class="flex cursor-pointer items-center gap-2 text-xs text-ink-700"
                  >
                    <input
                      type="radio"
                      name="builtin-decision-mode"
                      class="h-4 w-4 border-line text-brand-600 focus:ring-brand-500"
                      :checked="form.decision_auto === false"
                      @change="setBuiltinDecisionAuto(false)"
                    />
                    {{ t('lensAdmin.wizard.decisionModeAdvanced') }}
                  </label>
                </div>
                <div v-if="form.decision_auto === false" class="space-y-3">
                  <div
                    v-for="gate in builtinGates"
                    :key="gate.key"
                    class="space-y-2 rounded-md bg-surface-sunken p-3"
                  >
                    <label
                      class="flex cursor-pointer items-center gap-2 text-xs font-medium text-ink-800"
                    >
                      <input
                        type="checkbox"
                        class="h-4 w-4 rounded border-line text-brand-600 focus:ring-brand-500"
                        :checked="Boolean(form.decision_gates?.[gate.key])"
                        @change="
                          toggleBuiltinDecision(
                            'decision_gates',
                            gate,
                            $event.target.checked
                          )
                        "
                      />
                      {{ decisionTitle('', gate) }}
                    </label>
                    <p class="pl-6 text-xs leading-5 text-ink-500">
                      {{ decisionDescription('', gate) }}
                    </p>
                    <div
                      v-if="
                        form.decision_gates?.[gate.key] && gate.kind === 'noul'
                      "
                      class="grid grid-cols-1 gap-3 pl-6 sm:grid-cols-2"
                    >
                      <label class="text-xs text-ink-500"
                        >{{ t('lensAdmin.wizard.decisionGateThreshold') }}
                        <input
                          v-model.number="
                            form.decision_gates[gate.key].threshold
                          "
                          type="number"
                          min="0"
                          max="1"
                          step="0.05"
                          class="form-input mt-1"
                        />
                      </label>
                      <label class="text-xs text-ink-500"
                        >{{ t('lensAdmin.wizard.decisionGateMargin') }}
                        <input
                          v-model.number="form.decision_gates[gate.key].margin"
                          type="number"
                          min="0"
                          max="1"
                          step="0.05"
                          class="form-input mt-1"
                        />
                      </label>
                    </div>
                  </div>
                </div>
                <div class="space-y-2 border-t border-line pt-3">
                  <p class="text-xs font-medium text-ink-700">
                    {{ t('lensAdmin.wizard.decisionAnalyses') }}
                  </p>
                  <label
                    v-for="analysis in builtinAnalyses"
                    :key="analysis.key"
                    class="flex cursor-pointer items-start gap-2 rounded-md bg-surface-sunken p-3"
                  >
                    <input
                      type="checkbox"
                      class="mt-0.5 h-4 w-4 rounded border-line text-brand-600 focus:ring-brand-500"
                      :checked="Boolean(form.decision_analyses?.[analysis.key])"
                      @change="
                        toggleBuiltinDecision(
                          'decision_analyses',
                          analysis,
                          $event.target.checked
                        )
                      "
                    />
                    <span class="min-w-0 flex-1">
                      <span class="block text-xs font-medium text-ink-800">
                        {{ decisionTitle('', analysis) }}
                      </span>
                      <span class="mt-0.5 block text-xs leading-5 text-ink-500">
                        {{ decisionDescription('', analysis) }}
                      </span>
                    </span>
                  </label>
                </div>
              </div>
            </FormRow>
          </details>
          <FormRow
            v-if="mode === 'edit'"
            :label="t('lensAdmin.fields.maxConcurrency')"
          >
            <input
              v-model.number="form.max_concurrency"
              type="number"
              min="1"
              max="50"
              class="form-input w-32"
            />
            <p class="mt-1 text-xs text-ink-500">
              {{ t('lensAdmin.wizard.maxConcurrencyHint') }}
            </p>
          </FormRow>
          <h4 v-if="!personalSubscription" class="assistant-budget-heading">
            {{ t('lensAdmin.assistantDetail.executionBudget') }}
          </h4>
          <FormRow
            v-if="!personalSubscription"
            class="assistant-budget-field"
            :label="t('lensAdmin.fields.executionMaxTokens')"
          >
            <input
              v-model.number="form.execution_max_tokens"
              type="number"
              min="0"
              max="2147483647"
              step="1"
              class="form-input w-40"
            />
          </FormRow>
          <FormRow
            v-if="!personalSubscription"
            class="assistant-budget-field"
            :label="t('lensAdmin.fields.executionMaxTurns')"
          >
            <input
              v-model.number="form.execution_max_agent_turns"
              type="number"
              min="0"
              max="2147483647"
              step="1"
              class="form-input w-40"
            />
            <p class="mt-1 text-xs text-ink-500">
              {{ t('lensAdmin.executionBudgetHint') }}
            </p>
          </FormRow>
          <div v-if="isSmartMode" class="space-y-2">
            <span class="text-sm font-medium text-ink-700">{{
              t('lensAdmin.wizard.contextLabel')
            }}</span>
            <p class="mb-2 text-xs text-ink-500">
              {{
                t(
                  `lensAdmin.wizard.${
                    isSmartMode ? 'smartContextHint' : 'contextHint'
                  }`
                )
              }}
            </p>
            <textarea
              v-model="form.workspace_guide_overview"
              class="form-input min-h-60"
              :placeholder="t('lensAdmin.wizard.contextPlaceholder')"
            />
          </div>
        </div>

        <!-- Wizard Step 2 — Execution -->
        <div v-else-if="activeStepKey === 'execution'" class="space-y-4">
          <div
            v-if="isSmartMode"
            class="space-y-2 rounded-md border border-primary-200 bg-primary-50/50 p-3"
            data-testid="fixed-collaboration-members"
          >
            <div class="text-sm font-medium text-ink-800">
              {{ t('lensAdmin.wizard.collaborationMembers') }}
            </div>
            <p class="text-xs text-ink-600">
              {{ t('lensAdmin.wizard.collaborationMembersHint') }}
            </p>
            <div class="grid gap-2 sm:grid-cols-2">
              <label
                v-for="assistant in collaborationMemberOptions"
                :key="assistant.uuid"
                class="flex cursor-pointer items-center gap-2 rounded-md border border-line bg-surface px-3 py-2 text-sm"
              >
                <input
                  v-model="form.collaboration_member_uuids"
                  type="checkbox"
                  :value="assistant.uuid"
                  class="h-4 w-4 rounded border-line text-brand-600"
                />
                <span class="min-w-0 truncate">{{ assistant.name }}</span>
              </label>
            </div>
            <p
              v-if="!collaborationMemberOptions.length"
              class="text-xs text-amber-700"
            >
              {{ t('lensAdmin.wizard.noCollaborationMembers') }}
            </p>
          </div>
          <template v-if="requiresWorkspace">
            <fieldset
              ref="knowledgePicker"
              class="datasource-picker assistant-knowledge-field"
            >
              <legend class="assistant-knowledge-label">
                {{ t('lensAdmin.datasourceSelection.knowledgeRequired') }}
                <span class="text-danger-600" aria-hidden="true">*</span>
              </legend>
              <AssistantResourceAction
                v-if="mode === 'create'"
                kind="knowledge"
                v-bind="
                  resourceActionProps(
                    'knowledge',
                    knowledgeSources.some(canSelectSource)
                  )
                "
                @create="requestResource('knowledge')"
                @refresh="$emit('refresh-resource', 'knowledge')"
              />
              <div
                v-if="knowledgeSources.length > 8"
                class="assistant-knowledge-actions"
              >
                <input
                  v-model="datasourceSearch"
                  type="search"
                  class="form-input"
                  :placeholder="t('lensAdmin.datasourceSelection.search')"
                  :aria-label="t('lensAdmin.datasourceSelection.search')"
                />
              </div>
              <div
                v-if="visibleKnowledgeSources.length"
                class="assistant-knowledge-list"
              >
                <div
                  v-for="source in visibleKnowledgeSources"
                  :key="source.uuid"
                >
                  <label class="assistant-knowledge-option">
                    <input
                      type="checkbox"
                      :checked="isSourceFullySelected(source)"
                      :indeterminate="
                        hasAnySourceBinding(source) &&
                        !isSourceFullySelected(source)
                      "
                      :disabled="
                        !canSelectSource(source) && !hasAnySourceBinding(source)
                      "
                      @change="
                        selectSource(source, null, $event.target.checked)
                      "
                    />
                    <span>
                      <strong>{{ source.name }}</strong>
                      <small>{{ knowledgeSourceStatus(source) }}</small>
                    </span>
                  </label>
                  <div
                    v-if="
                      supportsSourceItemSelection(source) &&
                      hasAnySourceBinding(source) &&
                      source.items?.length > 1
                    "
                    class="assistant-knowledge-items"
                  >
                    <label v-for="item in source.items" :key="item.uuid">
                      <input
                        type="checkbox"
                        :checked="hasSource(source, item)"
                        :disabled="
                          (source.status !== 'active' ||
                            item.status !== 'active') &&
                          !hasSource(source, item)
                        "
                        @change="
                          selectSource(source, item, $event.target.checked)
                        "
                      />
                      <span>{{ item.name }}</span>
                    </label>
                  </div>
                </div>
              </div>
              <p
                v-else-if="knowledgeSources.length || mode !== 'create'"
                class="assistant-knowledge-empty"
              >
                {{
                  t(
                    formResourcesLoading
                      ? 'common.loading'
                      : knowledgeSources.length
                        ? 'lensAdmin.creation.resourceSearchEmpty'
                        : 'lensAdmin.datasourceSelection.empty'
                  )
                }}
              </p>
              <p class="assistant-knowledge-hint">
                {{ t('lensAdmin.datasourceSelection.selectedHint') }}
              </p>
              <BaseButton
                v-if="selectedDatasourceCount"
                class="assistant-knowledge-clear"
                size="sm"
                variant="outline"
                @click="clearDatasourceBindings"
              >
                {{ t('lensAdmin.datasourceSelection.clear') }}
              </BaseButton>
            </fieldset>
            <section class="assistant-knowledge-policy">
              <h4 class="assistant-knowledge-subtitle">
                {{ t('lensAdmin.fields.retrievalPolicy') }}
              </h4>
              <label class="assistant-knowledge-field">
                <span class="assistant-knowledge-label">{{
                  t('lensAdmin.fields.excludeExtensions')
                }}</span>
                <textarea
                  v-model="form.exclude_extensions_text"
                  class="form-input form-input-mono"
                  rows="1"
                  :placeholder="t('lensAdmin.placeholders.extensions')"
                />
                <span class="assistant-knowledge-hint">
                  {{ t('lensAdmin.datasourceSelection.excludeExtensionsHint') }}
                </span>
              </label>
              <label class="assistant-knowledge-field">
                <span class="assistant-knowledge-label">{{
                  t('lensAdmin.fields.excludeDirs')
                }}</span>
                <textarea
                  v-model="form.exclude_dirs_text"
                  class="form-input form-input-mono"
                  rows="1"
                  :placeholder="t('lensAdmin.placeholders.excludeDirs')"
                />
                <span class="assistant-knowledge-hint">
                  {{ t('lensAdmin.datasourceSelection.excludeDirsHint') }}
                </span>
              </label>
            </section>
            <button
              v-if="isCodeAnalysisTask"
              type="button"
              role="switch"
              class="assistant-knowledge-switch"
              :aria-checked="!!form.enable_codegraph"
              :disabled="saving"
              @click="form.enable_codegraph = !form.enable_codegraph"
            >
              <span class="assistant-switch-copy">
                <strong>{{ t('lensAdmin.fields.enableCodegraph') }}</strong
                ><br />
                <small>{{ t('lensAdmin.fields.enableCodegraphHint') }}</small>
              </span>
              <span class="assistant-switch-track" aria-hidden="true" />
            </button>
            <button
              type="button"
              role="switch"
              class="assistant-knowledge-switch assistant-citation-switch"
              :aria-checked="form.enable_citations !== false"
              :disabled="saving"
              @click="form.enable_citations = form.enable_citations === false"
            >
              <span class="assistant-switch-copy">
                <strong>{{ t('lensAdmin.fields.enableCitations') }}</strong
                ><br />
                <small>{{ t('lensAdmin.fields.enableCitationsHint') }}</small>
              </span>
              <span class="assistant-switch-track" aria-hidden="true" />
            </button>
            <section class="assistant-workspace-guide">
              <h4 class="assistant-knowledge-subtitle">
                {{ t('lensAdmin.datasourceSelection.workspaceGuide') }}
              </h4>
              <label class="assistant-knowledge-field">
                <span class="assistant-knowledge-label">{{
                  t('lensAdmin.wizard.contextLabel')
                }}</span>
                <textarea
                  v-model="form.workspace_guide_overview"
                  class="form-input form-input-mono"
                  rows="6"
                  :placeholder="t('lensAdmin.wizard.contextPlaceholder')"
                />
                <span class="assistant-knowledge-hint">{{
                  t('lensAdmin.wizard.contextHint')
                }}</span>
              </label>
            </section>
          </template>
        </div>

        <!-- Wizard Step 3 — Workspace, Skills, Environment & MCP -->
        <div
          v-else-if="activeStepKey === 'tools'"
          class="assistant-tool-fields"
        >
          <p v-if="isGeneralChatTask" class="assistant-tool-requirement">
            {{ t('lensAdmin.wizard.setupGeneralChatRequirement') }}
          </p>
          <template v-for="section in toolSections" :key="section">
            <div
              v-if="section === 'workspace'"
              class="assistant-workspace-guide"
            >
              <span class="text-sm font-medium text-ink-700">{{
                t('lensAdmin.wizard.contextLabel')
              }}</span>
              <p class="mb-2 text-xs text-ink-500">
                {{
                  t(
                    `lensAdmin.wizard.${
                      isSmartMode ? 'smartContextHint' : 'contextHint'
                    }`
                  )
                }}
              </p>
              <textarea
                v-model="form.workspace_guide_overview"
                class="form-input min-h-60"
                :placeholder="t('lensAdmin.wizard.contextPlaceholder')"
              />
            </div>
            <section
              v-else-if="section === 'skills'"
              class="assistant-tool-card assistant-tools-skills"
            >
              <AssistantToolCardHeader
                :icon="Sparkles"
                :title="t('lensAdmin.wizard.skillsSection')"
                :description="t('lensAdmin.wizard.skillsOverview')"
                :count="toolCounts.skills"
                :expanded="toolCatalogOpen('skills')"
                @toggle="toggleToolCatalog('skills')"
              />
              <AssistantResourceAction
                v-if="mode === 'create'"
                kind="skills"
                v-bind="
                  resourceActionProps(
                    'skills',
                    selectableSkills.some((skill) => skill.enabled !== false)
                  )
                "
                @create="requestResource('skills')"
                @refresh="$emit('refresh-resource', 'skills')"
              />
              <div
                v-if="selectableSkills.length"
                v-show="toolCatalogOpen('skills')"
                class="space-y-2"
              >
                <div class="relative">
                  <Search
                    :size="16"
                    class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-400"
                    aria-hidden="true"
                  />
                  <input
                    v-model="skillSearch"
                    class="form-input skill-search-input"
                    type="search"
                    :placeholder="t('lensAdmin.wizard.searchSkills')"
                    :aria-label="t('lensAdmin.wizard.searchSkills')"
                    autocomplete="off"
                  />
                </div>
                <p class="text-xs text-ink-500" aria-live="polite">
                  {{
                    t('lensAdmin.wizard.skillSearchResults', {
                      count: filteredSelectableSkills.length,
                      total: selectableSkills.length
                    })
                  }}
                </p>
                <div
                  v-if="filteredSelectableSkills.length"
                  class="max-h-96 space-y-2 overflow-y-auto rounded-md border border-line bg-surface-sunken p-2"
                  data-testid="assistant-skill-options"
                >
                  <div
                    v-for="skill in filteredSelectableSkills"
                    :key="skill.uuid"
                    data-testid="assistant-skill-option"
                    class="overflow-hidden rounded-md border bg-surface transition-colors"
                    :class="
                      isSkillSelected(skill.uuid)
                        ? 'border-primary-300 bg-primary-50/60'
                        : 'border-line hover:border-primary-200'
                    "
                  >
                    <label
                      class="group flex cursor-pointer items-start gap-3 px-3 py-2.5 transition-colors hover:bg-primary-50/40"
                    >
                      <input
                        type="checkbox"
                        :value="skill.uuid"
                        v-model="form.skill_uuids"
                        class="sr-only"
                      />
                      <span
                        class="mt-0.5 flex h-5 w-5 flex-shrink-0 items-center justify-center rounded border transition-colors"
                        :class="
                          isSkillSelected(skill.uuid)
                            ? 'border-primary-600 bg-primary-600 text-white'
                            : 'border-line bg-surface text-transparent group-hover:border-primary-300'
                        "
                      >
                        <svg
                          class="h-3.5 w-3.5"
                          fill="none"
                          stroke="currentColor"
                          viewBox="0 0 24 24"
                        >
                          <path
                            stroke-linecap="round"
                            stroke-linejoin="round"
                            stroke-width="3"
                            d="M5 13l4 4L19 7"
                          />
                        </svg>
                      </span>
                      <div class="min-w-0 flex-1 space-y-1">
                        <div
                          class="flex min-w-0 items-start justify-between gap-2"
                        >
                          <div
                            class="min-w-0 truncate text-sm font-semibold text-ink-900"
                          >
                            {{ skill.name }}
                          </div>
                        </div>
                        <div class="truncate text-xs text-ink-400">
                          {{ skill.package_name || skill.uuid }}
                        </div>
                        <p
                          v-if="skillDescription(skill)"
                          class="line-clamp-2 text-xs leading-5 text-ink-500"
                        >
                          {{ skillDescription(skill) }}
                        </p>
                      </div>
                    </label>
                    <div
                      v-if="
                        isSkillSelected(skill.uuid) &&
                        skillEnvironment(skill).length
                      "
                      class="px-3 pb-3"
                      data-testid="assistant-skill-environments"
                    >
                      <div class="ml-8 border-l border-primary-200 pl-3">
                        <div class="space-y-2.5">
                          <div
                            class="space-y-2.5 rounded-md bg-surface-sunken p-2.5"
                          >
                            <div
                              v-for="item in skillEnvironment(skill)"
                              :key="item.name"
                              class="flex items-center gap-2"
                            >
                              <label
                                class="w-40 flex-shrink-0 truncate font-mono text-[11px] font-medium text-ink-700"
                                :for="`skill-environment-${skill.uuid}-${item.name}`"
                              >
                                {{ item.name
                                }}<span
                                  v-if="item.required"
                                  class="text-danger-600"
                                  >*</span
                                >
                              </label>
                              <div class="relative min-w-0 flex-1">
                                <input
                                  :id="`skill-environment-${skill.uuid}-${item.name}`"
                                  v-model="
                                    environmentDraft(skill.uuid).values[
                                      item.name
                                    ]
                                  "
                                  class="form-input w-full pr-10 skill-environment-input font-mono"
                                  :type="
                                    isEnvironmentRevealed(skill.uuid, item.name)
                                      ? 'text'
                                      : 'password'
                                  "
                                  :placeholder="
                                    environmentInputPlaceholder(item)
                                  "
                                  :aria-label="item.name"
                                  autocomplete="off"
                                />
                                <button
                                  type="button"
                                  class="absolute right-1 top-1/2 inline-flex h-7 w-7 -translate-y-1/2 items-center justify-center rounded-md text-ink-400 transition-colors hover:bg-surface-sunken hover:text-ink-700"
                                  :aria-label="
                                    environmentRevealLabel(
                                      skill.uuid,
                                      item.name
                                    )
                                  "
                                  :title="
                                    environmentRevealLabel(
                                      skill.uuid,
                                      item.name
                                    )
                                  "
                                  @click="
                                    toggleEnvironmentReveal(
                                      skill.uuid,
                                      item.name
                                    )
                                  "
                                >
                                  <component
                                    :is="
                                      isEnvironmentRevealed(
                                        skill.uuid,
                                        item.name
                                      )
                                        ? EyeOffIcon
                                        : EyeIcon
                                    "
                                    class="h-4 w-4"
                                    aria-hidden="true"
                                  />
                                </button>
                              </div>
                            </div>
                            <p
                              v-if="
                                hasRequiredEnvironment(skill) &&
                                !skillEnvironmentConfigured(skill)
                              "
                              class="rounded-md border border-primary-200 bg-primary-50 px-3 py-2 text-[11px] leading-4 text-primary-700"
                              role="status"
                            >
                              {{
                                t(
                                  'lensAdmin.wizard.skillEnvironmentRequiredHint'
                                )
                              }}
                            </p>
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
                <div
                  v-else
                  class="rounded-md border border-line bg-surface-sunken p-3 text-sm text-ink-500"
                  role="status"
                >
                  {{ t('lensAdmin.wizard.noMatchingSkills') }}
                </div>
              </div>
              <p
                v-if="
                  !selectableSkills.length &&
                  mode !== 'create' &&
                  toolCatalogOpen('skills')
                "
                class="assistant-tool-summary"
                role="status"
              >
                {{ t('lensAdmin.wizard.noSkills') }}
              </p>
              <p
                v-if="
                  !toolCatalogOpen('skills') &&
                  (toolCounts.skills || mode !== 'create')
                "
                class="assistant-tool-summary"
              >
                {{
                  t(
                    toolCounts.skills
                      ? 'lensAdmin.wizard.toolCatalogSummary'
                      : 'lensAdmin.wizard.toolCatalogEmpty',
                    { count: toolCounts.skills }
                  )
                }}
              </p>
            </section>
            <section
              v-else-if="section === 'mcp'"
              class="assistant-tool-card assistant-tools-mcp"
            >
              <AssistantToolCardHeader
                :icon="Plug"
                :title="t('lensAdmin.wizard.mcpSection')"
                :description="t('lensAdmin.wizard.mcpOverview')"
                :count="toolCounts.mcp"
                :expanded="toolCatalogOpen('mcp')"
                @toggle="toggleToolCatalog('mcp')"
              />
              <AssistantResourceAction
                v-if="mode === 'create'"
                kind="mcp"
                v-bind="
                  resourceActionProps(
                    'mcp',
                    mcps.some((mcp) => mcp.enabled !== false)
                  )
                "
                @create="requestResource('mcp')"
                @refresh="$emit('refresh-resource', 'mcp')"
              />
              <div
                v-if="mcps.length"
                v-show="toolCatalogOpen('mcp')"
                class="space-y-2 rounded-md border border-line bg-surface-sunken p-2"
              >
                <div
                  v-for="mcp in orderedMcps"
                  :key="mcp.uuid"
                  class="overflow-hidden rounded-md border bg-surface transition-colors"
                  :class="
                    isMcpSelected(mcp.uuid)
                      ? 'border-primary-300 bg-primary-50/60'
                      : 'border-line hover:border-primary-200'
                  "
                >
                  <label
                    class="flex cursor-pointer items-center gap-3 px-3 py-2.5 transition-colors hover:bg-primary-50/40"
                  >
                    <input
                      type="checkbox"
                      :value="mcp.uuid"
                      v-model="form.mcp_uuids"
                      class="h-4 w-4 flex-shrink-0 rounded border-line text-brand-600 focus:ring-brand-500"
                    />
                    <div class="min-w-0 flex-1">
                      <div class="text-sm font-medium text-ink-900">
                        {{ mcp.name }}
                      </div>
                      <div class="truncate text-xs text-ink-400">
                        {{ mcp.transport }} · {{ mcp.endpoint || emptyValue }}
                      </div>
                    </div>
                    <StatusBadge
                      :status="mcp.enabled ? 'enabled' : 'disabled'"
                    />
                  </label>
                  <div
                    v-if="isMcpSelected(mcp.uuid) && mcpEnvironment(mcp).length"
                    class="px-3 pb-3"
                    data-testid="assistant-mcp-environments"
                  >
                    <div class="ml-7 border-l border-primary-200 pl-3">
                      <div class="flex items-center justify-between gap-3">
                        <h3 class="text-xs font-semibold text-ink-700">
                          {{ t('lensAdmin.wizard.environmentSection') }}
                        </h3>
                        <span
                          v-if="hasRequiredMcpEnvironment(mcp)"
                          class="flex-shrink-0 text-[11px] font-medium text-danger-600"
                        >
                          {{ t('lensAdmin.wizard.environmentRequired') }}
                        </span>
                      </div>
                      <p class="mt-1 text-[11px] leading-4 text-ink-500">
                        {{ t('lensAdmin.wizard.mcpEnvironmentSectionHint') }}
                      </p>
                      <div class="mt-2 space-y-2.5">
                        <p class="text-[11px] leading-4 text-ink-500">
                          {{
                            t(
                              'lensAdmin.wizard.mcpEnvironmentConfigurationHint',
                              {
                                count: mcpEnvironment(mcp).length
                              }
                            )
                          }}
                        </p>
                        <BaseSelect
                          v-model="form.mcp_environment_set_uuids[mcp.uuid]"
                          class="text-xs"
                          :aria-label="
                            t('lensAdmin.wizard.selectEnvironmentSet')
                          "
                        >
                          <option value="">
                            {{ t('lensAdmin.wizard.selectEnvironmentSet') }}
                          </option>
                          <option value="__new__">
                            {{ t('lensAdmin.wizard.createEnvironmentSet') }}
                          </option>
                          <option
                            v-for="variableSet in enabledEnvironmentVariableSets"
                            :key="variableSet.uuid"
                            :value="variableSet.uuid"
                          >
                            {{ variableSet.name }}
                          </option>
                        </BaseSelect>
                        <EnvironmentSetValues
                          v-if="
                            form.mcp_environment_set_uuids[mcp.uuid] &&
                            form.mcp_environment_set_uuids[mcp.uuid] !==
                              '__new__'
                          "
                          :variable-set="selectedMcpEnvironmentSet(mcp.uuid)"
                          :allowed-keys="
                            mcpEnvironment(mcp).map((item) => item.name)
                          "
                        />
                        <p
                          v-if="!form.mcp_environment_set_uuids[mcp.uuid]"
                          class="rounded-md border border-primary-200 bg-primary-50 px-3 py-2 text-[11px] leading-4 text-primary-700"
                          role="status"
                        >
                          {{ t('lensAdmin.wizard.environmentSetRequiredHint') }}
                        </p>
                        <div
                          v-if="
                            form.mcp_environment_set_uuids[mcp.uuid] ===
                            '__new__'
                          "
                          class="space-y-1"
                        >
                          <label class="text-[11px] font-medium text-ink-700">
                            {{ t('lensAdmin.wizard.environmentSetNameLabel') }}
                          </label>
                          <input
                            v-model="mcpEnvironmentDraft(mcp.uuid).name"
                            class="form-input skill-environment-input"
                            type="text"
                            :placeholder="
                              t('lensAdmin.wizard.environmentSetName')
                            "
                            :aria-label="
                              t('lensAdmin.wizard.environmentSetNameLabel')
                            "
                            maxlength="160"
                            autocomplete="off"
                          />
                          <p class="text-[11px] leading-4 text-ink-500">
                            {{ t('lensAdmin.wizard.environmentSetNameHint') }}
                          </p>
                        </div>
                        <div
                          v-if="form.mcp_environment_set_uuids[mcp.uuid]"
                          class="space-y-2.5 rounded-md bg-surface-sunken p-2.5"
                        >
                          <div
                            v-for="item in mcpEnvironment(mcp)"
                            :key="item.name"
                            class="space-y-1"
                          >
                            <div
                              class="flex items-center justify-between gap-3"
                            >
                              <label
                                class="font-mono text-[11px] font-medium text-ink-700"
                              >
                                {{ item.name
                                }}<span
                                  v-if="isMcpEnvironmentRequired(mcp, item)"
                                  class="text-danger-600"
                                >
                                  *</span
                                >
                              </label>
                              <span
                                v-if="mcpEnvironmentItemSaved(mcp, item)"
                                class="text-[11px] text-success-700"
                              >
                                {{
                                  t('lensAdmin.wizard.environmentConfigured')
                                }}
                              </span>
                            </div>
                            <input
                              v-model="
                                mcpEnvironmentDraft(mcp.uuid).values[item.name]
                              "
                              class="form-input skill-environment-input font-mono"
                              :type="item.secret ? 'password' : 'text'"
                              :placeholder="environmentInputPlaceholder(item)"
                              :aria-label="item.name"
                              autocomplete="off"
                            />
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
              <p
                v-if="
                  !mcps.length && mode !== 'create' && toolCatalogOpen('mcp')
                "
                class="assistant-tool-summary"
                role="status"
              >
                {{ t('lensAdmin.wizard.noMcp') }}
              </p>
              <p
                v-if="
                  !toolCatalogOpen('mcp') &&
                  (toolCounts.mcp || mode !== 'create')
                "
                class="assistant-tool-summary"
              >
                {{
                  t(
                    toolCounts.mcp
                      ? 'lensAdmin.wizard.toolCatalogSummary'
                      : 'lensAdmin.wizard.toolCatalogEmpty',
                    { count: toolCounts.mcp }
                  )
                }}
              </p>
            </section>
            <section v-else class="assistant-tool-card assistant-tools-plugins">
              <AssistantToolCardHeader
                :icon="KeyRound"
                :title="t('lensAdmin.wizard.pluginSection')"
                :description="t('lensAdmin.wizard.pluginsOverview')"
                :count="toolCounts.plugins"
                :expanded="toolCatalogOpen('plugins')"
                @toggle="toggleToolCatalog('plugins')"
              />
              <p
                v-if="missingSkillPluginRequirements.length"
                class="mb-2 text-xs leading-5 text-warning-700"
                role="status"
              >
                {{
                  t('lensAdmin.wizard.pluginRequirementsMissing', {
                    requirements: missingSkillPluginRequirements.join('; ')
                  })
                }}
              </p>
              <div
                v-if="activePluginConnections.length"
                v-show="toolCatalogOpen('plugins')"
                class="space-y-3 rounded-md border border-line bg-surface-sunken p-3"
              >
                <div
                  v-for="connection in activePluginConnections"
                  :key="connection.uuid"
                  class="rounded-md border border-line bg-surface p-3"
                >
                  <label class="flex cursor-pointer items-center gap-3">
                    <input
                      type="checkbox"
                      class="h-4 w-4 flex-shrink-0 rounded border-line text-brand-600 focus:ring-brand-500"
                      :checked="Boolean(pluginBinding(connection.uuid))"
                      :disabled="decisionSelectionLocked(connection)"
                      @change="
                        togglePluginConnection(
                          connection,
                          $event.target.checked
                        )
                      "
                    />
                    <span
                      class="flex h-9 w-9 flex-shrink-0 items-center justify-center overflow-hidden rounded-lg border border-line bg-surface-sunken"
                    >
                      <img
                        v-if="pluginIconUrl(connection.plugin_key)"
                        :src="pluginIconUrl(connection.plugin_key)"
                        :alt="pluginDisplayName(connection.plugin_key)"
                        class="h-full w-full object-cover"
                      />
                      <span
                        v-else
                        class="text-xs font-semibold uppercase text-brand-700"
                      >
                        {{ connection.plugin_key.slice(0, 2) }}
                      </span>
                    </span>
                    <span class="min-w-0 flex-1">
                      <span class="block text-sm font-medium text-ink-900">
                        {{ connection.name }}
                      </span>
                      <span class="mt-0.5 block truncate text-xs text-ink-500">
                        {{ pluginDisplayName(connection.plugin_key) }}
                      </span>
                    </span>
                  </label>
                  <div
                    v-if="
                      pluginBinding(connection.uuid) &&
                      isDecisionConnection(connection)
                    "
                    class="mt-3 space-y-3 border-t border-line pt-3"
                  >
                    <p class="text-xs font-medium text-ink-700">
                      {{ t('lensAdmin.wizard.decisionGates') }}
                    </p>
                    <p class="text-xs leading-5 text-ink-500">
                      {{ t('lensAdmin.wizard.decisionGatesHint') }}
                    </p>
                    <div class="flex items-center gap-4">
                      <label
                        class="flex items-center gap-1 text-xs text-ink-700"
                      >
                        <input
                          type="radio"
                          name="decision-mode"
                          class="h-3.5 w-3.5 border-line text-brand-600 focus:ring-brand-500"
                          :checked="decisionAuto(connection)"
                          @change="setDecisionAuto(connection, true)"
                        />
                        {{ t('lensAdmin.wizard.decisionModeAuto') }}
                      </label>
                      <label
                        class="flex items-center gap-1 text-xs text-ink-700"
                      >
                        <input
                          type="radio"
                          name="decision-mode"
                          class="h-3.5 w-3.5 border-line text-brand-600 focus:ring-brand-500"
                          :checked="!decisionAuto(connection)"
                          @change="setDecisionAuto(connection, false)"
                        />
                        {{ t('lensAdmin.wizard.decisionModeAdvanced') }}
                      </label>
                    </div>
                    <div
                      v-for="gate in decisionGatesFor(connection)"
                      v-show="!decisionAuto(connection)"
                      :key="gate.key"
                      class="space-y-2 rounded-md bg-surface-sunken p-2"
                    >
                      <label
                        class="flex items-center gap-2"
                        :class="
                          gateToggleDisabled(connection, gate.key)
                            ? 'cursor-not-allowed opacity-60'
                            : 'cursor-pointer'
                        "
                      >
                        <input
                          type="checkbox"
                          class="h-4 w-4 rounded border-line text-brand-600 focus:ring-brand-500"
                          :disabled="gateToggleDisabled(connection, gate.key)"
                          :checked="
                            Boolean(gateConfig(connection.uuid, gate.key))
                          "
                          @change="
                            toggleDecisionGate(
                              connection,
                              gate.key,
                              $event.target.checked
                            )
                          "
                        />
                        <span class="text-xs font-medium text-ink-800">
                          {{ decisionTitle(connection.plugin_key, gate) }}
                        </span>
                        <span
                          v-if="!gateIsActive(connection, gate.key)"
                          class="rounded bg-surface px-1.5 py-0.5 text-[10px] text-ink-500"
                        >
                          {{
                            t('lensAdmin.wizard.decisionGateInactive', {
                              phase: gatePhase(connection, gate.key)
                            })
                          }}
                        </span>
                      </label>
                      <p
                        v-if="decisionDescription(connection.plugin_key, gate)"
                        class="pl-6 text-[11px] leading-5 text-ink-500"
                      >
                        {{ decisionDescription(connection.plugin_key, gate) }}
                      </p>
                      <div
                        v-if="
                          gateConfig(connection.uuid, gate.key) &&
                          gate.kind !== 'choice'
                        "
                        class="grid gap-1 pl-6"
                      >
                        <label
                          class="flex items-center gap-1 text-xs text-ink-600"
                        >
                          {{ t('lensAdmin.wizard.decisionGateThreshold') }}
                          <input
                            type="number"
                            min="0"
                            max="1"
                            step="0.05"
                            class="w-20 rounded border border-line bg-surface px-2 py-1 text-xs text-ink-900"
                            :value="
                              gateConfig(connection.uuid, gate.key).threshold
                            "
                            @input="
                              updateDecisionGate(
                                connection,
                                gate.key,
                                'threshold',
                                $event.target.value
                              )
                            "
                          />
                        </label>
                        <p class="text-[11px] leading-5 text-ink-500">
                          {{ t('lensAdmin.wizard.decisionGateThresholdHint') }}
                        </p>
                        <label
                          class="flex items-center gap-1 text-xs text-ink-600"
                        >
                          {{ t('lensAdmin.wizard.decisionGateMargin') }}
                          <input
                            type="number"
                            min="0"
                            max="1"
                            step="0.01"
                            class="w-20 rounded border border-line bg-surface px-2 py-1 text-xs text-ink-900"
                            :value="
                              gateConfig(connection.uuid, gate.key).margin
                            "
                            @input="
                              updateDecisionGate(
                                connection,
                                gate.key,
                                'margin',
                                $event.target.value
                              )
                            "
                          />
                        </label>
                        <p class="text-[11px] leading-5 text-ink-500">
                          {{ t('lensAdmin.wizard.decisionGateMarginHint') }}
                        </p>
                      </div>
                    </div>
                  </div>
                  <div
                    v-if="
                      pluginBinding(connection.uuid) &&
                      isDecisionConnection(connection) &&
                      !decisionAuto(connection) &&
                      analysisDecisionsFor(connection).length
                    "
                    class="mt-3 space-y-2 border-t border-line pt-3"
                  >
                    <p class="text-xs font-medium text-ink-700">
                      {{ t('lensAdmin.wizard.decisionAnalyses') }}
                    </p>
                    <p class="text-xs leading-5 text-ink-500">
                      {{ t('lensAdmin.wizard.decisionAnalysesHint') }}
                    </p>
                    <label
                      v-for="analysis in analysisDecisionsFor(connection)"
                      :key="analysis.key"
                      class="flex cursor-pointer items-start gap-2 rounded-md bg-surface-sunken p-2"
                    >
                      <input
                        type="checkbox"
                        class="mt-0.5 h-4 w-4 rounded border-line text-brand-600 focus:ring-brand-500"
                        :checked="
                          Boolean(analysisConfig(connection.uuid, analysis.key))
                        "
                        @change="
                          toggleDecisionAnalysis(
                            connection,
                            analysis.key,
                            $event.target.checked
                          )
                        "
                      />
                      <span class="min-w-0 flex-1">
                        <span class="block text-xs font-medium text-ink-800">
                          {{ decisionTitle(connection.plugin_key, analysis) }}
                        </span>
                        <span
                          v-if="(analysis.rubric || []).length"
                          class="mt-0.5 block text-xs text-ink-500"
                        >
                          {{
                            analysis.rubric
                              .map((level) =>
                                rubricLabel(connection.plugin_key, level)
                              )
                              .join(' · ')
                          }}
                        </span>
                        <span
                          v-if="
                            decisionDescription(connection.plugin_key, analysis)
                          "
                          class="mt-0.5 block text-xs leading-5 text-ink-500"
                        >
                          {{
                            decisionDescription(connection.plugin_key, analysis)
                          }}
                        </span>
                      </span>
                    </label>
                  </div>
                </div>
              </div>
              <p
                v-else-if="toolCatalogOpen('plugins')"
                class="assistant-tool-summary"
                role="status"
              >
                {{ t('lensAdmin.wizard.pluginConnectionOptional') }}
              </p>
              <p
                v-if="!toolCatalogOpen('plugins')"
                class="assistant-tool-summary"
              >
                {{
                  t(
                    toolCounts.plugins
                      ? 'lensAdmin.wizard.toolCatalogSummary'
                      : 'lensAdmin.wizard.toolCatalogEmpty',
                    { count: toolCounts.plugins }
                  )
                }}
              </p>
            </section>
          </template>
        </div>

        <!-- Wizard Step 4 — Authorization -->
        <div
          v-else-if="activeStepKey === 'access'"
          class="assistant-access-fields"
        >
          <h4 class="assistant-access-subsection">
            {{ t('lensAdmin.wizard.assistantAudience') }}
            <small>{{ t('lensAdmin.wizard.assistantAudienceHint') }}</small>
          </h4>
          <FormRow :label="t('lensAdmin.wizard.assistantVisibilityLabel')">
            <div
              class="assistant-visibility-options grid"
              role="radiogroup"
              :aria-label="t('lensAdmin.wizard.assistantVisibilityLabel')"
            >
              <label
                v-for="opt in ['public', 'tenant', 'private']"
                :key="opt"
                class="assistant-visibility-option"
              >
                <input
                  type="radio"
                  :value="opt"
                  v-model="form.visibility"
                  name="assistant-visibility"
                />
                <div class="min-w-0">
                  <strong class="assistant-visibility-title">
                    {{ t(`lensAdmin.visibility.${opt}`) }}
                  </strong>
                  <span class="assistant-visibility-description">
                    {{ t(`lensAdmin.visibility.${opt}Desc`) }}
                  </span>
                </div>
              </label>
            </div>
            <p
              v-if="form.visibility === 'public'"
              role="status"
              class="assistant-access-warning"
            >
              <TriangleAlert :size="16" aria-hidden="true" />
              <span>
                <strong>{{ t('lensAdmin.wizard.publicWarningTitle') }}</strong>
                {{ t('lensAdmin.wizard.publicWarningDetail') }}
              </span>
            </p>
          </FormRow>

          <p
            v-if="form.visibility === 'private' && !canManageAccessGrants"
            class="text-sm text-ink-500"
          >
            {{ t('lensAdmin.access.delegatedHint') }}
          </p>
          <div
            v-if="form.visibility === 'private' && canManageAccessGrants"
            class="assistant-access-selectors"
          >
            <section
              class="assistant-access-selector"
              data-testid="authorized-groups-selector"
            >
              <h5 class="assistant-grant-heading">
                {{ t('lensAdmin.wizard.grantGroups') }}
                <span class="assistant-grant-tag">{{
                  t('lensAdmin.wizard.toolOptional')
                }}</span>
                <span
                  v-if="form.access_group_ids.length"
                  data-testid="authorized-groups-count"
                  class="assistant-grant-tag"
                >
                  {{
                    t('lensAdmin.wizard.grantCount', {
                      count: form.access_group_ids.length
                    })
                  }}
                </span>
              </h5>
              <div
                v-if="
                  unfilteredGroupTotal > GROUP_SEARCH_THRESHOLD ||
                  groupSearch ||
                  groupFailed
                "
                class="assistant-grant-search"
              >
                <input
                  v-model="groupSearch"
                  type="search"
                  class="form-input assistant-access-search"
                  data-testid="authorized-group-search"
                  :aria-label="t('lensAdmin.access.searchGroups')"
                  :placeholder="t('lensAdmin.access.searchGroupsPlaceholder')"
                />
              </div>
              <div
                v-if="orderedGroups.length"
                class="assistant-grant-list"
                @scroll.passive="maybeLoadMoreGroups"
              >
                <label
                  v-for="g in orderedGroups"
                  :key="g.id"
                  data-testid="authorized-group-option"
                  class="assistant-grant-row"
                >
                  <input
                    type="checkbox"
                    :value="g.id"
                    v-model="form.access_group_ids"
                    class="assistant-grant-check"
                  />
                  <span class="min-w-0 break-words">{{ g.name }}</span>
                </label>
                <p
                  v-if="groupLoading"
                  class="assistant-grant-message"
                  role="status"
                >
                  {{ t('lensAdmin.access.loadingGroups') }}
                </p>
              </div>
              <p
                v-if="groupLoading && !orderedGroups.length"
                class="assistant-grant-message"
                role="status"
              >
                {{ t('lensAdmin.access.loadingGroups') }}
              </p>
              <p
                v-else-if="groupFailed"
                class="assistant-grant-message text-danger-700"
                role="status"
              >
                {{ t('lensAdmin.access.groupsFailed') }}
                <button
                  type="button"
                  class="assistant-grant-retry"
                  @click="loadGroups()"
                >
                  {{ t('lensAdmin.access.retry') }}
                </button>
              </p>
              <p
                v-else-if="!groupResults.length"
                class="assistant-grant-message"
                role="status"
              >
                {{
                  groupSearch.trim()
                    ? t('lensAdmin.access.noGroupResults')
                    : t('lensAdmin.access.noGroups')
                }}
              </p>
              <p class="assistant-grant-hint">
                {{ t('lensAdmin.wizard.grantGroupsHint') }}
              </p>
            </section>
            <section
              class="assistant-access-selector assistant-access-users"
              :class="{ 'assistant-access-browse': userSearch.trim() }"
              data-testid="authorized-users-selector"
            >
              <h5 class="assistant-grant-heading">
                {{ t('lensAdmin.wizard.grantUsers') }}
                <span class="assistant-grant-tag">{{
                  t('lensAdmin.wizard.toolOptional')
                }}</span>
                <span
                  v-if="form.access_user_ids.length"
                  data-testid="authorized-users-count"
                  class="assistant-grant-tag"
                >
                  {{
                    t('lensAdmin.wizard.grantCount', {
                      count: form.access_user_ids.length
                    })
                  }}
                </span>
              </h5>
              <div class="assistant-grant-search">
                <input
                  v-model="userSearch"
                  type="search"
                  class="form-input assistant-access-search"
                  data-testid="authorized-user-search"
                  :aria-label="t('lensAdmin.access.searchUsers')"
                  :placeholder="t('lensAdmin.access.searchUsersPlaceholder')"
                />
              </div>
              <div
                v-if="orderedUsers.length"
                class="assistant-grant-list"
                @scroll.passive="maybeLoadMoreUsers"
              >
                <label
                  v-for="u in orderedUsers"
                  :key="u.id"
                  data-testid="authorized-user-option"
                  class="assistant-grant-row"
                >
                  <input
                    type="checkbox"
                    :value="u.id"
                    v-model="form.access_user_ids"
                    class="assistant-grant-check"
                  />
                  <span
                    class="flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full bg-brand-100 text-xs font-semibold text-brand-700"
                  >
                    {{ userInitial(u) }}
                  </span>
                  <div class="min-w-0 flex-1">
                    <div class="break-words text-ink-900">
                      {{ userLabel(u) }}
                    </div>
                    <div v-if="u.email" class="break-all text-xs text-ink-500">
                      {{ u.email }}
                    </div>
                  </div>
                </label>
                <p
                  v-if="userLoading"
                  class="assistant-grant-message"
                  role="status"
                >
                  {{ t('lensAdmin.access.loadingUsers') }}
                </p>
              </div>
              <p
                v-if="userLoading && !orderedUsers.length"
                class="assistant-grant-message"
                role="status"
              >
                {{ t('lensAdmin.access.loadingUsers') }}
              </p>
              <p
                v-else-if="userFailed"
                class="assistant-grant-message text-danger-700"
                role="status"
              >
                {{ t('lensAdmin.access.usersFailed') }}
                <button
                  type="button"
                  class="assistant-grant-retry"
                  @click="loadUsers()"
                >
                  {{ t('lensAdmin.access.retry') }}
                </button>
              </p>
              <p
                v-else-if="!userResults.length"
                class="assistant-grant-message"
                role="status"
              >
                {{
                  userSearch.trim()
                    ? t('lensAdmin.access.noUserResults')
                    : t('lensAdmin.access.noUsers')
                }}
              </p>
              <p class="assistant-grant-hint">
                {{ t('lensAdmin.wizard.grantUsersHint') }}
              </p>
            </section>
          </div>
          <section class="assistant-share-section">
            <h4 class="assistant-access-subsection">
              {{ t('lensAdmin.wizard.shareAudience') }}
              <small>{{ t('lensAdmin.wizard.shareAudienceHint') }}</small>
            </h4>
            <FormRow :label="t('lensAdmin.wizard.publicSharePolicyLabel')">
              <div
                class="assistant-visibility-options grid"
                role="radiogroup"
                :aria-label="t('lensAdmin.wizard.publicSharePolicyLabel')"
              >
                <label
                  v-for="policy in form.visibility === 'public'
                    ? ['public', 'login', 'inherit']
                    : ['public', 'login']"
                  :key="policy"
                  class="assistant-visibility-option assistant-share-option"
                >
                  <input
                    type="radio"
                    :value="policy"
                    name="assistant-share-policy"
                    :checked="
                      (form.visibility === 'public'
                        ? form.public_share_policy
                        : 'login') === policy
                    "
                    :disabled="form.visibility !== 'public'"
                    @change="form.public_share_policy = policy"
                  />
                  <span class="min-w-0">
                    <strong class="assistant-visibility-title">{{
                      t(sharePolicyCopy[policy].title)
                    }}</strong>
                    <span class="assistant-visibility-description">
                      {{
                        t(
                          policy === 'public' && form.visibility !== 'public'
                            ? 'lensAdmin.wizard.sharePublicUnavailable'
                            : sharePolicyCopy[policy].hint
                        )
                      }}
                    </span>
                  </span>
                </label>
              </div>
              <p class="mt-2 text-xs text-ink-500">
                {{ t('lensAdmin.wizard.publicSharePolicyHint') }}
              </p>
            </FormRow>
          </section>
        </div>

        <p
          v-if="
            activeStepKey === 'access' &&
            !canSaveAssistant &&
            !saving &&
            !formResourcesLoading
          "
          class="mt-4 text-sm text-amber-700"
        >
          {{ t('lensAdmin.creation.validationHint') }}
        </p>
      </section>
    </fieldset>

    <template #footer>
      <p
        v-if="formError"
        class="mb-2 break-words text-sm text-danger-700"
        role="alert"
      >
        {{ formError }}
      </p>
      <p v-if="typePickerOpen" class="mb-2 text-xs text-ink-500">
        {{ t('lensAdmin.creation.chooseTypeFooter') }}
      </p>
      <AdminFormActions>
        <template v-if="!typePickerOpen" #primary>
          <BaseButton
            v-if="!quickCreate && wizardStep < wizardStepCount"
            :disabled="saving || !canProceedWizard"
            @click="nextWizardStep"
          >
            {{ t('lensAdmin.wizard.next') }}
          </BaseButton>
          <BaseButton
            v-else-if="continueLabel"
            :loading="saving"
            :disabled="!canSaveAssistant"
            @click="submitAssistant(true)"
          >
            {{ continueLabel }}
          </BaseButton>
          <BaseButton
            v-else
            :loading="saving"
            :disabled="!canSaveAssistant"
            @click="submitAssistant()"
          >
            {{ t('common.save') }}
          </BaseButton>
        </template>
        <template
          v-if="!typePickerOpen && !quickCreate && wizardStep > 1"
          #back
        >
          <BaseButton
            variant="outline"
            :disabled="saving"
            @click="prevWizardStep"
          >
            {{ t('lensAdmin.wizard.back') }}
          </BaseButton>
        </template>
        <template v-if="!typePickerOpen" #secondary>
          <BaseButton
            v-if="quickCreate"
            variant="outline"
            :disabled="saving"
            @click="useStepByStep"
          >
            {{ t('lensAdmin.creation.switchToSteps') }}
          </BaseButton>
          <BaseButton
            v-if="
              continueLabel && (quickCreate || wizardStep === wizardStepCount)
            "
            variant="outline"
            :loading="saving"
            :disabled="!canSaveAssistant"
            @click="submitAssistant()"
          >
            {{ t('common.save') }}
          </BaseButton>
        </template>
        <template #cancel>
          <BaseButton
            variant="outline"
            :disabled="saving"
            @click="$emit('close')"
          >
            {{ t('common.cancel') }}
          </BaseButton>
        </template>
      </AdminFormActions>
    </template>
  </BaseDrawer>
</template>

<script setup>
import {
  Cpu,
  Database,
  MessageSquare,
  Eye as EyeIcon,
  EyeOff as EyeOffIcon,
  KeyRound,
  Plug,
  Search,
  Sparkles,
  TriangleAlert,
  Users as UsersIcon
} from '@lucide/vue'
import {
  computed,
  defineComponent,
  h,
  nextTick,
  onBeforeUnmount,
  ref,
  watch
} from 'vue'
import { useI18n } from 'vue-i18n'

import { listAssistantAccessSubjects } from '@/api/lens'
import AdminFormActions from '@/components/ui/AdminFormActions.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import AssistantResourceAction from './AssistantResourceAction.vue'
import AssistantRuntimeConnectionSelect from './AssistantRuntimeConnectionSelect.vue'
import AssistantRuntimeModelSource from './AssistantRuntimeModelSource.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { useUserStore } from '@/store/user'
import { pluginDisplayName as translatedPluginDisplayName } from '@/utils/pluginI18n'
import { generateUUID } from '@/utils/uuid'

import AssistantToolCardHeader from './components/AssistantToolCardHeader.vue'
import EnvironmentSetValues from './components/EnvironmentSetValues.vue'

import { EMPTY_VALUE, formatLLMConfigLabel } from './adminHelpers'
import {
  appendUniqueOptions,
  assignmentFirstOptions,
  createLatestRequestRunner
} from './assistantAccessSelectors'
import {
  environmentConfigurationComplete,
  mcpRequiredEnvironmentNames
} from './assistantEnvironment'
import {
  filterSelectableSkills,
  skillDescription,
  sortSkillsBySelection
} from './assistantSkills'

import { toggleBinding } from './assistantDatasources'
import { datasourceAvailabilityStatus } from './datasourceHelpers'

const props = defineProps({
  show: Boolean,
  mode: { type: String, default: 'create' },
  initialStep: { type: String, default: 'basic' },
  // Shared reactive form object owned by the parent; this drawer writes into
  // it directly so the parent's save() can read the result unchanged.
  form: { type: Object, required: true },
  assistants: { type: Array, default: () => [] },
  skills: { type: Array, default: () => [] },
  environmentVariableSets: { type: Array, default: () => [] },
  mcps: { type: Array, default: () => [] },
  pluginConnections: { type: Array, default: () => [] },
  runtimeConnections: { type: Array, default: () => [] },
  runtimeConnectionsError: Boolean,
  pluginManifests: { type: Object, default: () => ({}) },
  pluginIconUrls: { type: Object, default: () => ({}) },
  llmConfigOptions: { type: Array, default: () => [] },
  decisionCatalog: { type: Object, default: () => ({ decisions: [] }) },
  datasourceOptions: { type: Array, default: () => [] },
  formResourcesLoading: Boolean,
  canCreateResources: Boolean,
  resourceCatalogs: { type: Object, default: () => ({}) },
  resourceEditorKind: { type: String, default: '' },
  resourceEditorOpen: Boolean,
  resourceHandoff: { type: Object, default: null },
  resourcePendingKinds: { type: Array, default: () => [] },
  saving: Boolean,
  embedded: Boolean,
  continueLabel: { type: String, default: '' },
  formError: { type: String, default: '' }
})

const emit = defineEmits([
  'close',
  'save',
  'create-resource',
  'refresh-resource',
  'retry-runtime-connections',
  'model-settings-opened'
])

const { t, te } = useI18n()
const userStore = useUserStore()
const canManageAccessGrants = computed(() => !userStore.delegation)
const isAdmin = computed(() => userStore.userHasFeature('admin_console'))
const isSmartMode = computed(() => props.form.mode === 'smart')
const collaborationMemberOptions = computed(() =>
  props.assistants.filter(
    (assistant) =>
      assistant.status === 'active' &&
      assistant.is_enabled !== false &&
      (assistant.mode || assistant.routing_mode || 'direct') === 'direct' &&
      assistant.uuid !== props.form.uuid
  )
)

const activePluginConnections = computed(() =>
  props.pluginConnections.filter((connection) => {
    if (connection.status !== 'active') return false
    if (connection.plugin_key === 'typesafe') return false
    const manifest = props.pluginManifests?.[connection.plugin_key]
    if (manifest?.plugin_type === 'decision') return true
    const tools = Array.isArray(manifest?.tools) ? manifest.tools : []
    return tools.some((tool) => tool.exposure !== 'internal')
  })
)

const selectedPluginBindings = computed(() =>
  Array.isArray(props.form.plugin_bindings) ? props.form.plugin_bindings : []
)

const missingSkillPluginRequirements = computed(() => {
  const selectedSkills = props.skills.filter((skill) =>
    (props.form.skill_uuids || []).includes(skill.uuid)
  )
  const missing = []
  selectedSkills.forEach((skill) => {
    const requirements = skill.definition?.required_plugins
    if (!Array.isArray(requirements)) return
    requirements.forEach((requirement) => {
      const granted = selectedPluginCapabilities(requirement.plugin)
      const missingCapabilities = (requirement.capabilities || []).filter(
        (capability) => !granted.has(capability)
      )
      if (missingCapabilities.length) {
        missing.push(`${requirement.plugin}: ${missingCapabilities.join(', ')}`)
      }
    })
  })
  return [...new Set(missing)]
})

const emptyValue = EMPTY_VALUE
const typePickerOpen = ref(false)
const quickCreate = ref(false)
const GROUP_SEARCH_THRESHOLD = 8
const ACCESS_PAGE_SIZE = 20
const SEARCH_DELAY_MS = 250
const LOAD_MORE_THRESHOLD_PX = 96
const wizardStep = ref(1)
const initialSkillSelection = ref([])
const initialMcpSelection = ref([])

const visionModelOptions = computed(() => {
  const selected = props.form.multimodal_model_ref
  const eligible = props.llmConfigOptions.filter((config) =>
    isVisionModelEligible(config)
  )
  const historical = props.llmConfigOptions.find(
    (config) => config.uuid === selected
  )
  if (historical && !eligible.some((config) => config.uuid === selected)) {
    return [historical, ...eligible]
  }
  return eligible
})

function isVisionModelEligible(config) {
  const declared = config.config?.supports_vision ?? config.config?.vision
  return (
    config.is_active !== false &&
    (config.vision_capability === 'supported' ||
      config.supports_vision === true ||
      declared === true ||
      config.capabilities?.includes?.('vision'))
  )
}
const groupPage = ref(1)
const groupTotal = ref(0)
const unfilteredGroupTotal = ref(0)
const groupResults = ref([])
const groupOptions = ref(new Map())
const groupLoading = ref(false)
const groupFailed = ref(false)
const groupSearch = ref('')
const userPage = ref(1)
const userTotal = ref(0)
const userResults = ref([])
const userOptions = ref(new Map())
const userLoading = ref(false)
const userFailed = ref(false)
const userSearch = ref('')
const skillSearch = ref('')
const useSetupLayout = computed(() => props.embedded || props.mode === 'create')
const sharePolicyCopy = {
  public: {
    title: 'lensAdmin.wizard.publicSharePolicyPublic',
    hint: 'lensAdmin.wizard.sharePublicDetail'
  },
  login: {
    title: 'lensAdmin.wizard.publicSharePolicyLogin',
    hint: 'lensAdmin.wizard.shareLoginDetail'
  },
  inherit: {
    title: 'lensAdmin.wizard.publicSharePolicyInherit',
    hint: 'lensAdmin.wizard.shareInheritDetail'
  }
}
const toolCatalogStates = ref({})
const resourceNotices = ref({})
const toolCounts = computed(() => ({
  skills: props.form.skill_uuids?.length || 0,
  mcp: props.form.mcp_uuids?.length || 0,
  plugins: selectedPluginBindings.value.filter(
    (binding) => binding.enabled !== false
  ).length
}))

function toolCatalogOpen(kind) {
  return toolCatalogStates.value[kind] ?? toolCounts.value[kind] > 0
}

function toggleToolCatalog(kind) {
  toolCatalogStates.value[kind] = !toolCatalogOpen(kind)
}

const groupRequest = createLatestRequestRunner()
const userRequest = createLatestRequestRunner()
let groupSearchTimer = null
let userSearchTimer = null
let groupAbortController = null
let userAbortController = null
let resettingAccessSelectors = false

watch(
  () => props.show,
  (show) => {
    if (show) {
      wizardStep.value = Math.max(
        1,
        wizardStepsMeta.value.findIndex(
          (step) => step.key === props.initialStep
        ) + 1
      )
      typePickerOpen.value = props.mode === 'create' && !props.form.capability
      quickCreate.value = false
      datasourceSearch.value = ''
      skillSearch.value = ''
      toolCatalogStates.value = {}
      resourceNotices.value = {}
      initialSkillSelection.value =
        props.mode === 'edit' ? [...(props.form.skill_uuids || [])] : []
      initialMcpSelection.value =
        props.mode === 'edit' ? [...(props.form.mcp_uuids || [])] : []
      initializeAccessSelectors()
    } else {
      resetPendingAccessRequests()
    }
  }
)

watch(
  groupSearch,
  () => {
    if (!props.show || resettingAccessSelectors || !canManageAccessGrants.value)
      return
    if (groupSearchTimer) clearTimeout(groupSearchTimer)
    groupAbortController?.abort()
    groupRequest.invalidate()
    groupPage.value = 1
    groupTotal.value = 0
    groupResults.value = []
    groupFailed.value = false
    groupLoading.value = true
    const delay = groupSearch.value.trim() ? SEARCH_DELAY_MS : 0
    groupSearchTimer = setTimeout(() => {
      groupSearchTimer = null
      loadGroups(1)
    }, delay)
  },
  { flush: 'sync' }
)

watch(canManageAccessGrants, () => {
  if (props.show) initializeAccessSelectors()
})

watch(
  userSearch,
  () => {
    if (!props.show || resettingAccessSelectors || !canManageAccessGrants.value)
      return
    if (userSearchTimer) clearTimeout(userSearchTimer)
    userAbortController?.abort()
    userRequest.invalidate()
    userPage.value = 1
    userTotal.value = 0
    userResults.value = []
    userFailed.value = false
    userLoading.value = true
    const delay = userSearch.value.trim() ? SEARCH_DELAY_MS : 0
    userSearchTimer = setTimeout(() => {
      userSearchTimer = null
      loadUsers(1)
    }, delay)
  },
  { flush: 'sync' }
)

onBeforeUnmount(resetPendingAccessRequests)

const FormRow = defineComponent({
  props: {
    label: {
      type: String,
      required: true
    }
  },
  setup(rowProps, { slots }) {
    return () =>
      h('div', { class: 'assistant-form-row' }, [
        h(
          'label',
          { class: 'mb-1 block text-sm font-medium text-ink-700' },
          rowProps.label
        ),
        slots.default?.()
      ])
  }
})

const drawerTitle = computed(() =>
  props.mode === 'create'
    ? t('lensAdmin.drawer.createTitle')
    : t('lensAdmin.drawer.editTitle')
)

const drawerSubtitle = computed(() =>
  typePickerOpen.value
    ? t(
        props.mode === 'create'
          ? 'lensAdmin.creation.chooseTypeStep'
          : 'lensAdmin.creation.chooseTypeHint'
      )
    : quickCreate.value
      ? `${selectedTypeLabel.value} · ${t('lensAdmin.creation.quickCreate')}`
      : props.mode === 'create'
        ? t('lensAdmin.creation.stepSubtitle', {
            type: selectedTypeLabel.value,
            step: wizardStep.value,
            total: wizardStepCount.value
          })
        : `${selectedTypeLabel.value} · ${wizardStep.value} / ${wizardStepCount.value}`
)

const flowHeading = ref(null)

watch(
  [typePickerOpen, quickCreate, wizardStep],
  () => {
    if (useSetupLayout.value && props.show) flowHeading.value?.focus()
  },
  { flush: 'post' }
)

const slugMaxLength = 180
const slugPattern = /^[-a-zA-Z0-9_]+$/

const canonicalSlug = computed(() => String(props.form.slug ?? '').trim())

const slugLength = computed(() => canonicalSlug.value.length)

const slugLengthClass = computed(() => {
  if (slugLength.value >= slugMaxLength) {
    return 'text-danger-600'
  }
  if (slugLength.value >= slugMaxLength * 0.9) {
    return 'text-amber-600'
  }
  return 'text-ink-400'
})

const selectedType = computed(() =>
  isSmartMode.value ? 'smart' : props.form.capability
)
const assistantTypeOptions = computed(() => [
  {
    value: 'knowledge_qa',
    label: t('lensAdmin.assistantTypes.knowledgeQa'),
    icon: Database
  },
  {
    value: 'code_analysis',
    label: t('lensAdmin.assistantTypes.codeAnalysis'),
    icon: Cpu
  },
  {
    value: 'general_chat',
    label: t('lensAdmin.assistantTypes.generalChat'),
    icon: MessageSquare
  },
  { value: 'smart', label: t('lensAdmin.routingModes.smart'), icon: UsersIcon }
])
const pickerTypeOptions = computed(() =>
  assistantTypeOptions.value.map((type) => ({
    ...type,
    requirement: t(
      `lensAdmin.creation.${type.value === 'general_chat' ? 'requiresTools' : type.value === 'smart' ? 'requiresMembers' : 'requiresKnowledge'}`
    ),
    steps: [
      t('lensAdmin.wizard.step1Title'),
      ...(type.value === 'smart'
        ? [t('lensAdmin.wizard.collaborationMembers')]
        : type.value === 'general_chat'
          ? []
          : [t('lensAdmin.creation.knowledgeStep')]),
      ...(type.value === 'smart' ? [] : [t('lensAdmin.wizard.step3Title')]),
      t('lensAdmin.wizard.step4Title')
    ]
  }))
)
const selectedTypeLabel = computed(
  () =>
    assistantTypeOptions.value.find((type) => type.value === selectedType.value)
      ?.label || ''
)
const wizardStepsMeta = computed(() => {
  const steps = [
    {
      key: 'basic',
      title: t('lensAdmin.wizard.step1Title'),
      description: t('lensAdmin.wizard.step1RuntimeDesc')
    }
  ]
  if (isSmartMode.value || requiresWorkspace.value) {
    steps.push({
      key: 'execution',
      title: t(
        isSmartMode.value
          ? 'lensAdmin.wizard.collaborationMembers'
          : 'lensAdmin.creation.knowledgeStep'
      ),
      description: t(
        isSmartMode.value
          ? 'lensAdmin.wizard.step2SmartDesc'
          : 'lensAdmin.creation.knowledgeStepHint'
      )
    })
  }
  if (!isSmartMode.value && !personalSubscription.value) {
    steps.push({
      key: 'tools',
      title: t('lensAdmin.wizard.step3Title'),
      description: t('lensAdmin.wizard.step3Desc')
    })
  }
  steps.push({
    key: 'access',
    title: t('lensAdmin.wizard.step4Title'),
    description: t('lensAdmin.wizard.step4Desc')
  })
  return steps
})
const wizardStepCount = computed(() => wizardStepsMeta.value.length)
const activeStepKey = computed(
  () => wizardStepsMeta.value[wizardStep.value - 1]?.key
)
const wizardStepDescription = computed(() => {
  if (activeStepKey.value === 'access')
    return t('lensAdmin.wizard.setupAccessDescription')
  return wizardStepsMeta.value[wizardStep.value - 1]?.description
})
const toolSections = computed(() => {
  if (isSmartMode.value) return []
  const workspace = requiresWorkspace.value ? [] : ['workspace']
  return useSetupLayout.value
    ? ['skills', 'mcp', 'plugins', ...workspace]
    : [...workspace, 'plugins', 'skills', 'mcp']
})
const basicConfigurationComplete = computed(
  () =>
    !props.runtimeConnectionsError &&
    !!props.form.name?.trim() &&
    props.form.name.trim().length <= 160 &&
    slugPattern.test(canonicalSlug.value) &&
    canonicalSlug.value.length <= slugMaxLength &&
    (personalSubscription.value ||
      !props.form.agent_model_ref ||
      chatModelOptions.value.some(
        (model) => model.uuid === props.form.agent_model_ref
      ))
)
const executionConfigurationComplete = computed(() => {
  if (personalSubscription.value) {
    return !isSmartMode.value && props.form.capability === 'general_chat' &&
      props.runtimeConnections.find((item) => item.ref === props.form.runtime_connection_ref)
        ?.subscription_status === 'authorized'
  }
  if (isSmartMode.value) {
    const members = props.form.collaboration_member_uuids || []
    return (
      members.length > 0 &&
      (!quickCreate.value ||
        members.every((uuid) =>
          collaborationMemberOptions.value.some(
            (member) => member.uuid === uuid
          )
        ))
    )
  }
  if (!requiresWorkspace.value) return !!props.form.capability
  const bindings = props.form.datasource_bindings || []
  return (
    bindings.length > 0 &&
    (!quickCreate.value ||
      bindings.every((binding) =>
        props.datasourceOptions.some(
          (source) =>
            source.uuid === binding.datasource_uuid &&
            source.status === 'active'
        )
      ))
  )
})
const toolsConfigurationComplete = computed(() => {
  if (isSmartMode.value || personalSubscription.value) return true
  const selected = props.form.skill_uuids || []
  const hasGeneralChatExecutionTool =
    !isGeneralChatTask.value ||
    selected.length > 0 ||
    selectedPluginBindings.value.some((binding) => binding.enabled !== false)
  return (
    hasGeneralChatExecutionTool &&
    selectedSkillEnvironmentsConfigured() &&
    selectedMcpEnvironmentsConfigured() &&
    missingSkillPluginRequirements.value.length === 0
  )
})
const canProceedWizard = computed(() => {
  if (props.saving || props.formResourcesLoading) return false
  if (activeStepKey.value === 'basic') return basicConfigurationComplete.value
  if (activeStepKey.value === 'execution')
    return executionConfigurationComplete.value
  if (activeStepKey.value === 'tools') return toolsConfigurationComplete.value
  return true
})
const quickSkillOptions = computed(() =>
  filterSelectableSkills(props.skills, '').filter(
    (skill) =>
      skill.enabled !== false &&
      !skillEnvironment(skill).length &&
      !(skill.definition?.required_plugins || []).length
  )
)
const canSaveAssistant = computed(
  () =>
    !props.saving &&
    !props.formResourcesLoading &&
    !typePickerOpen.value &&
    basicConfigurationComplete.value &&
    executionConfigurationComplete.value &&
    toolsConfigurationComplete.value &&
    (personalSubscription.value ||
      !quickCreate.value ||
      !isGeneralChatTask.value ||
      isSmartMode.value ||
      ((props.form.skill_uuids || []).length > 0 &&
        props.form.skill_uuids.every((uuid) =>
          quickSkillOptions.value.some((skill) => skill.uuid === uuid)
        )))
)

function selectConnection(ref) {
  const connection = props.runtimeConnections.find((item) => item.ref === ref)
  const source = connection?.model_source || 'platform_managed'
  if (
    props.form.runtime_connection_ref !== ref &&
    props.form.runtime_model_mode === 'instance_managed' &&
    source === 'instance_managed'
  ) {
    props.form.subscription_model_id = ''
  }
  props.form.runtime_connection_ref = ref
  props.form.runtime_model_mode = source
}

function selectAssistantType(type, quick = false) {
  if (props.saving) return
  const previousType = selectedType.value
  props.form.mode = type === 'smart' ? 'smart' : 'direct'
  props.form.capability = type === 'smart' ? 'general_chat' : type
  if (previousType !== type) {
    wizardStep.value = 1
    props.form.collaboration_member_uuids = []
    if (type === 'general_chat' || type === 'smart') {
      props.form.datasource_bindings = []
      props.form.lensnode_uuid = ''
    }
  }
  quickCreate.value = quick && props.mode === 'create'
  typePickerOpen.value = false
  if (quickCreate.value) {
    props.form.slug ||= `assistant-${generateUUID()}`
    props.form.visibility = 'private'
    props.form.access_group_ids = []
    props.form.access_user_ids = []
    props.form.public_share_policy = 'inherit'
    props.form.lensnode_uuid = ''
    props.form.pre_prompt = ''
    props.form.post_prompt = ''
    props.form.workspace_guide_overview = ''
    props.form.skill_environment_set_uuids = {}
    props.form.skill_environment_drafts = {}
    props.form.mcp_environment_set_uuids = {}
    props.form.mcp_environment_drafts = {}
    props.form.execution_max_tokens = 0
    props.form.execution_max_agent_turns = 0
    props.form.exclude_extensions_text = ''
    props.form.exclude_dirs_text = ''
    props.form.enable_citations = true
    props.form.mcp_uuids = []
    props.form.plugin_bindings = []
    props.form.skill_uuids =
      isGeneralChatTask.value && !isSmartMode.value
        ? (props.form.skill_uuids || []).filter((uuid) =>
            quickSkillOptions.value.some((skill) => skill.uuid === uuid)
          )
        : []
    props.form.multimodal_model_ref = ''
    props.form.decision_model_ref = ''
    props.form.decision_auto = true
    props.form.decision_gates = {}
    props.form.decision_analyses = {}
  }
}

function resourceActionProps(kind, available) {
  const catalog = props.resourceCatalogs?.[kind]
  return {
    status:
      catalog?.status || (props.formResourcesLoading ? 'loading' : 'ready'),
    hasEntries: !!catalog?.hasEntries,
    available,
    canCreate: props.canCreateResources,
    busy: props.saving || Boolean(props.resourceEditorKind),
    opening: props.resourceEditorKind === kind && !props.resourceEditorOpen,
    pending: props.resourcePendingKinds?.includes(kind),
    notice: resourceNotices.value[kind]
  }
}

function requestResource(kind) {
  delete resourceNotices.value[kind]
  emit('create-resource', kind)
}

watch(
  () => props.resourceHandoff,
  async (handoff) => {
    if (!handoff || !props.show || props.mode !== 'create' || isSmartMode.value)
      return
    const { kind, ids } = handoff
    let count = 0
    let needsSetup = false
    if (ids.length && kind === 'skills') {
      const rows = selectableSkills.value.filter(
        (skill) => ids.includes(skill.uuid) && skill.enabled !== false
      )
      if (
        quickCreate.value &&
        rows.some((skill) => !quickSkillOptions.value.includes(skill))
      ) {
        quickCreate.value = false
        wizardStep.value =
          wizardStepsMeta.value.findIndex(({ key }) => key === 'tools') + 1
        needsSetup = true
      }
      props.form.skill_uuids = [
        ...new Set([
          ...(props.form.skill_uuids || []),
          ...rows.map(({ uuid }) => uuid)
        ])
      ]
      skillSearch.value = ''
      toolCatalogStates.value.skills = true
      count = rows.length
    } else if (ids.length && kind === 'mcp' && !quickCreate.value) {
      const rows = props.mcps.filter(
        (mcp) => ids.includes(mcp.uuid) && mcp.enabled !== false
      )
      props.form.mcp_uuids = [
        ...new Set([
          ...(props.form.mcp_uuids || []),
          ...rows.map(({ uuid }) => uuid)
        ])
      ]
      toolCatalogStates.value.mcp = true
      count = rows.length
    } else if (ids.length && kind === 'knowledge' && requiresWorkspace.value) {
      const rows = props.datasourceOptions.filter(
        (source) =>
          ids.includes(source.uuid) &&
          (quickCreate.value
            ? source.status === 'active'
            : canSelectSource(source))
      )
      for (const source of rows) {
        if (quickCreate.value) toggleQuickDatasource(source, true)
        else selectSource(source, null, true)
      }
      datasourceSearch.value = ''
      count = rows.length
    }
    if (ids.length) {
      const key =
        count < new Set(ids).size
          ? 'resourceSavedIneligible'
          : needsSetup
            ? 'resourceNeedsSetup'
            : 'resourceAdded'
      resourceNotices.value[kind] = t(`lensAdmin.creation.${key}`)
    }
    await nextTick()
    if (typeof document !== 'undefined' && !props.resourceEditorOpen) {
      const sections = [
        ...document.querySelectorAll(`[data-assistant-resource="${kind}"]`)
      ]
      sections.at(-1)?.focus()
    }
  }
)

function useStepByStep() {
  if (props.saving) return
  quickCreate.value = false
  wizardStep.value = 1
}

function toggleQuickDatasource(source, checked) {
  props.form.datasource_bindings = toggleBinding(
    props.form.datasource_bindings || [],
    source,
    null,
    checked
  )
}

function submitAssistant(advance = false) {
  if (canSaveAssistant.value) emit('save', advance)
}

const datasourceSearch = ref('')
const knowledgePicker = ref(null)
const selectedDatasourceCount = computed(
  () => (props.form.datasource_bindings || []).length
)
const filteredDatasourceOptions = computed(() =>
  props.datasourceOptions.filter((source) => source.status === 'active')
)
const knowledgeSources = computed(() =>
  props.datasourceOptions.filter(
    (source) => source.status === 'active' || hasAnySourceBinding(source)
  )
)
const visibleKnowledgeSources = computed(() => {
  const query =
    knowledgeSources.value.length > 8
      ? datasourceSearch.value.trim().toLowerCase()
      : ''
  return knowledgeSources.value.filter(
    (source) => !query || source.name.toLowerCase().includes(query)
  )
})

function knowledgeSourceStatus(source) {
  if (source.status !== 'active') return t('common.status.disabled')
  if (source.current_sync || source.sync_state?.last_status === 'running')
    return t('lensAdmin.table.syncRunning')
  if (source.last_error || source.sync_state?.last_status === 'failed')
    return t('lensAdmin.datasourceDetail.files.syncFailed')
  const availability = datasourceAvailabilityStatus(source.availability_status)
  if (
    source.source_type === 'managed_workspace' ||
    ['unavailable', 'error'].includes(availability)
  ) {
    return t(`lensAdmin.availability.${availability}`)
  }
  if (source.last_synced_at)
    return t('lensAdmin.datasourceDetail.files.syncSynced')
  return t('lensAdmin.table.notSynced')
}

const isGeneralChatTask = computed(
  () => props.form.capability === 'general_chat'
)

const isCodeAnalysisTask = computed(
  () => props.form.capability === 'code_analysis'
)

const requiresWorkspace = computed(() =>
  ['code_analysis', 'knowledge_qa'].includes(props.form.capability)
)
const personalSubscription = computed(
  () => Boolean(props.form.runtime_connection_ref) && props.form.runtime_model_mode === 'instance_managed'
)
const gatewayDefaultLabel = computed(() =>
  props.runtimeConnections.some(({ ref, default_model_ref }) => ref === props.form.runtime_connection_ref && default_model_ref)
    ? 'defaultConnectionModel'
    : 'defaultModel'
)

watch(
  () => props.form.mode,
  (assistantMode) => {
    if (assistantMode !== 'smart') return
    props.form.capability = 'general_chat'
    props.form.lensnode_uuid = ''
    props.form.skill_uuids = []
    props.form.mcp_uuids = []
    props.form.datasource_bindings = []
    props.form.plugin_bindings = []
    props.form.multimodal_model_ref = ''
  }
)

const chatModelOptions = computed(() =>
  props.llmConfigOptions.filter(
    (config) =>
      config.is_active !== false &&
      (!config.model_type || config.model_type === 'llm')
  )
)
const selectedRuntimeConnection = computed(() =>
  props.runtimeConnections.find(
    ({ ref }) => ref === props.form.runtime_connection_ref
  )
)
const currentModelLabel = computed(() => {
  if (personalSubscription.value) {
    const selected = (
      selectedRuntimeConnection.value?.subscription_models || []
    ).find(({ id }) => id === props.form.subscription_model_id)
    return (
      selected?.name ||
      t('lensAdmin.assistantRuntime.subscriptionDefaultModel')
    )
  }
  if (props.form.agent_model_ref) {
    const override = props.llmConfigOptions.find(
      ({ uuid }) => uuid === props.form.agent_model_ref
    )
    return override
      ? formatLLMConfigLabel(override)
      : t('lensAdmin.assistantRuntime.unavailable')
  }
  const connectionDefault = selectedRuntimeConnection.value?.default_model_ref
  if (connectionDefault) {
    const model = props.llmConfigOptions.find(
      ({ uuid }) => uuid === connectionDefault
    )
    return model
      ? formatLLMConfigLabel(model)
      : t('lensAdmin.assistantRuntime.defaultConnectionModel')
  }
  const tenantDefault =
    props.llmConfigOptions.find(
      (config) =>
        config.is_default &&
        config.is_active !== false &&
        (!config.model_type || config.model_type === 'llm')
    ) || chatModelOptions.value[0]
  return tenantDefault
    ? formatLLMConfigLabel(tenantDefault)
    : t('lensAdmin.assistantRuntime.defaultModel')
})
const modelConfigMissing = computed(
  () =>
    !props.formResourcesLoading &&
    !personalSubscription.value &&
    !chatModelOptions.value.length
)
const decisionModelOptions = computed(() =>
  props.llmConfigOptions.filter(
    (config) => config.model_type === 'decision' && config.is_active !== false
  )
)
const builtinGates = computed(() =>
  (props.decisionCatalog.decisions || []).filter(
    (decision) =>
      decision.mode === 'control' &&
      decision.applies_to.includes(props.form.capability)
  )
)
const builtinAnalyses = computed(() =>
  (props.decisionCatalog.decisions || []).filter(
    (decision) => decision.mode === 'analysis'
  )
)

function setBuiltinDecisionAuto(enabled) {
  props.form.decision_auto = enabled
  props.form.decision_gates = enabled
    ? {}
    : Object.fromEntries(
        builtinGates.value.map((gate) => [gate.key, { ...gate.defaults }])
      )
}

function toggleBuiltinDecision(field, decision, enabled) {
  const values = { ...(props.form[field] || {}) }
  if (enabled) values[decision.key] = { ...(decision.defaults || {}) }
  else delete values[decision.key]
  props.form[field] = values
}

watch(
  () => props.form.capability,
  () => {
    if (!props.decisionCatalog.decisions?.length) return
    const keys = new Set(builtinGates.value.map((gate) => gate.key))
    props.form.decision_gates = Object.fromEntries(
      Object.entries(props.form.decision_gates || {}).filter(([key]) =>
        keys.has(key)
      )
    )
  }
)

const DEFAULT_GATE_THRESHOLD = 0.5
const DEFAULT_GATE_MARGIN = 0.1

function pluginBinding(connectionUuid) {
  return selectedPluginBindings.value.find(
    (binding) => binding.connection_uuid === connectionUuid
  )
}

function isDecisionConnection(connection) {
  return (
    props.pluginManifests?.[connection.plugin_key]?.plugin_type === 'decision'
  )
}

function decisionGatesFor(connection) {
  const decisions = props.pluginManifests?.[connection.plugin_key]?.decisions
  if (!Array.isArray(decisions)) return []
  return decisions.filter(
    (decision) =>
      decision.mode === 'control' &&
      (decision.applies_to || []).includes(props.form.capability)
  )
}

function gateConfig(connectionUuid, gateKey) {
  const gates = pluginBinding(connectionUuid)?.decision_gates
  if (!gates || typeof gates !== 'object') return null
  return gates[gateKey] || null
}

function gatePhase(connection, gateKey) {
  return (
    props.pluginManifests?.[connection.plugin_key]?.gate_phases?.[gateKey] || ''
  )
}

function gateIsActive(connection, gateKey) {
  const active = props.pluginManifests?.[connection.plugin_key]?.gate_active
  if (!active || typeof active !== 'object') return true
  const value = active[gateKey]
  return value === undefined ? true : Boolean(value)
}

function updateBindingGates(connectionUuid, mutate) {
  props.form.plugin_bindings = selectedPluginBindings.value.map((binding) => {
    if (binding.connection_uuid !== connectionUuid) return binding
    return {
      ...binding,
      decision_gates: mutate({ ...(binding.decision_gates || {}) })
    }
  })
}

function decisionAuto(connection) {
  const binding = pluginBinding(connection.uuid)
  if (!binding) return true
  return binding.decision_auto !== false
}

function setDecisionAuto(connection, value) {
  props.form.plugin_bindings = selectedPluginBindings.value.map((binding) => {
    if (binding.connection_uuid !== connection.uuid) return binding
    if (value) {
      return {
        ...binding,
        decision_auto: true,
        decision_gates: {},
        decision_analyses: {}
      }
    }
    // Seed the manual config from the effective auto set so the advanced view
    // starts from the Plugin defaults, not stale stored values.
    return {
      ...binding,
      decision_auto: false,
      decision_gates: Object.fromEntries(
        decisionGatesFor(connection).map((gate) => [
          gate.key,
          gateDefaults(gate)
        ])
      ),
      decision_analyses: {}
    }
  })
}

function selectedDecisionConnectionUuid() {
  const boundUuids = selectedPluginBindings.value.map(
    (binding) => binding.connection_uuid
  )
  const selected = activePluginConnections.value.find(
    (conn) => isDecisionConnection(conn) && boundUuids.includes(conn.uuid)
  )
  return selected?.uuid || ''
}

function decisionSelectionLocked(connection) {
  if (!isDecisionConnection(connection)) return false
  if (pluginBinding(connection.uuid)) return false
  return Boolean(selectedDecisionConnectionUuid())
}

function gateDefaults(gate) {
  const defaults =
    gate && typeof gate.defaults === 'object' ? gate.defaults : {}
  if (gate?.kind === 'choice') return { ...defaults }
  return {
    threshold: defaults.threshold ?? DEFAULT_GATE_THRESHOLD,
    margin: defaults.margin ?? DEFAULT_GATE_MARGIN
  }
}

function toggleDecisionGate(connection, gateKey, checked) {
  const gate = decisionGatesFor(connection).find((item) => item.key === gateKey)
  updateBindingGates(connection.uuid, (gates) => {
    if (checked) {
      gates[gateKey] = gateDefaults(gate || {})
    } else {
      delete gates[gateKey]
    }
    return gates
  })
}

function updateDecisionGate(connection, gateKey, field, value) {
  if (value === '' || value === null) return
  const number = Number(value)
  if (!Number.isFinite(number)) return
  updateBindingGates(connection.uuid, (gates) => {
    if (!gates[gateKey]) return gates
    gates[gateKey] = { ...gates[gateKey], [field]: number }
    return gates
  })
}

function gateToggleDisabled(connection, gateKey) {
  return (
    !gateIsActive(connection, gateKey) && !gateConfig(connection.uuid, gateKey)
  )
}

function analysisDecisionsFor(connection) {
  const decisions = props.pluginManifests?.[connection.plugin_key]?.decisions
  if (!Array.isArray(decisions)) return []
  return decisions.filter(
    (decision) =>
      decision.mode === 'analysis' &&
      (decision.kind === 'score' ||
        (decision.kind === 'choice' && decision.target_option))
  )
}

function analysisConfig(connectionUuid, analysisKey) {
  const analyses = pluginBinding(connectionUuid)?.decision_analyses
  if (!analyses || typeof analyses !== 'object') return null
  return analyses[analysisKey] || null
}

function toggleDecisionAnalysis(connection, analysisKey, checked) {
  props.form.plugin_bindings = selectedPluginBindings.value.map((binding) => {
    if (binding.connection_uuid !== connection.uuid) return binding
    const analyses = { ...(binding.decision_analyses || {}) }
    if (checked) {
      analyses[analysisKey] = {}
    } else {
      delete analyses[analysisKey]
    }
    return { ...binding, decision_analyses: analyses }
  })
}

function pluginDisplayName(pluginKey) {
  return (
    translatedPluginDisplayName(props.pluginManifests?.[pluginKey], t, te) ||
    pluginKey
  )
}

function decisionTitle(pluginKey, decision) {
  const prefix = pluginKey
    ? `lensAdmin.plugins.${pluginKey}`
    : 'lensAdmin.decisionSettings'
  const key = `${prefix}.decisions.${decision?.key}.title`
  return te(key) ? t(key) : humanizeDecisionKey(decision?.key)
}

function decisionDescription(pluginKey, decision) {
  const prefix = pluginKey
    ? `lensAdmin.plugins.${pluginKey}`
    : 'lensAdmin.decisionSettings'
  const key = `${prefix}.decisions.${decision?.key}.description`
  if (te(key)) return t(key)
  return decision?.summary || ''
}

function rubricLabel(pluginKey, level) {
  const key = `lensAdmin.plugins.${pluginKey}.rubric.${level}`
  return te(key) ? t(key) : String(level || '')
}

function humanizeDecisionKey(value) {
  const text = String(value || '')
    .replace(/[_-]+/g, ' ')
    .trim()
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : ''
}

function pluginIconUrl(pluginKey) {
  return props.pluginIconUrls?.[pluginKey] || ''
}

function selectedPluginCapabilities(pluginKey) {
  const capabilities = new Set()
  selectedPluginBindings.value.forEach((binding) => {
    if (binding.enabled === false) return
    const connection = props.pluginConnections.find(
      (item) => item.uuid === binding.connection_uuid
    )
    if (connection?.plugin_key !== pluginKey) return
    const tools = props.pluginManifests?.[pluginKey]?.tools || []
    tools
      .filter((tool) => tool.exposure !== 'internal')
      .forEach((tool) => capabilities.add(tool.capability))
  })
  return capabilities
}

function togglePluginConnection(connection, checked) {
  let bindings = [...selectedPluginBindings.value]
  if (!checked) {
    props.form.plugin_bindings = bindings.filter(
      (binding) => binding.connection_uuid !== connection.uuid
    )
    return
  }
  if (pluginBinding(connection.uuid)) return
  const binding = { connection_uuid: connection.uuid, enabled: true }
  if (isDecisionConnection(connection)) {
    // One Decision Plugin per Assistant: drop any previously selected one.
    bindings = bindings.filter((existing) => {
      const conn = activePluginConnections.value.find(
        (item) => item.uuid === existing.connection_uuid
      )
      return !conn || !isDecisionConnection(conn)
    })
    binding.decision_auto = true
  }
  props.form.plugin_bindings = [...bindings, binding]
}

watch(
  () => props.form.capability,
  () => {
    props.form.plugin_bindings = selectedPluginBindings.value.map((binding) => {
      if (!binding.decision_gates) return binding
      const connection = props.pluginConnections.find(
        (item) => item.uuid === binding.connection_uuid
      )
      if (!connection) return binding
      const allowed = new Set(
        decisionGatesFor(connection).map((gate) => gate.key)
      )
      return {
        ...binding,
        decision_gates: Object.fromEntries(
          Object.entries(binding.decision_gates).filter(([key]) =>
            allowed.has(key)
          )
        )
      }
    })
  }
)

function nextWizardStep() {
  if (canProceedWizard.value && wizardStep.value < wizardStepCount.value)
    wizardStep.value++
}

function prevWizardStep() {
  if (!props.saving && wizardStep.value > 1) wizardStep.value--
}

function userLabel(user) {
  return (
    user.display_name ||
    user.name ||
    user.username ||
    user.email ||
    `#${user.id}`
  )
}

function userInitial(user) {
  return (userLabel(user).trim()[0] || '?').toUpperCase()
}

const orderedGroups = computed(() =>
  assignmentFirstOptions(
    props.form.access_group_ids,
    groupOptions.value,
    groupResults.value
  )
)

const orderedUsers = computed(() =>
  assignmentFirstOptions(
    props.form.access_user_ids,
    userOptions.value,
    userResults.value
  )
)

function cacheOptions(cache, options) {
  const next = new Map(cache.value)
  options.forEach((option) => next.set(option.id, option))
  cache.value = next
}

function seedAssignedOptions() {
  const groups = new Map()
  const users = new Map()
  for (const grant of props.form.access_grant_options || []) {
    if (grant.type === 'group') {
      groups.set(grant.id, { id: grant.id, name: grant.name })
    } else if (grant.type === 'user') {
      users.set(grant.id, {
        id: grant.id,
        name: grant.name,
        username: grant.username || grant.name,
        display_name: grant.username || grant.name,
        email: grant.email || ''
      })
    }
  }
  groupOptions.value = groups
  userOptions.value = users
}

function resetPendingAccessRequests() {
  if (groupSearchTimer) {
    clearTimeout(groupSearchTimer)
    groupSearchTimer = null
  }
  if (userSearchTimer) {
    clearTimeout(userSearchTimer)
    userSearchTimer = null
  }
  groupAbortController?.abort()
  groupAbortController = null
  groupRequest.invalidate()
  userAbortController?.abort()
  userAbortController = null
  userRequest.invalidate()
  groupLoading.value = false
  userLoading.value = false
}

function initializeAccessSelectors() {
  resetPendingAccessRequests()
  resettingAccessSelectors = true
  groupPage.value = 1
  groupTotal.value = 0
  unfilteredGroupTotal.value = 0
  groupResults.value = []
  groupFailed.value = false
  groupSearch.value = ''
  userPage.value = 1
  userTotal.value = 0
  userResults.value = []
  userFailed.value = false
  userSearch.value = ''
  resettingAccessSelectors = false
  if (!canManageAccessGrants.value) {
    groupOptions.value = new Map()
    userOptions.value = new Map()
    return
  }
  seedAssignedOptions()
  loadGroups(1)
  loadUsers(1)
}

async function loadGroups(page = groupPage.value) {
  if (!canManageAccessGrants.value) return
  groupPage.value = page
  groupLoading.value = true
  groupFailed.value = false
  if (page === 1) groupResults.value = []
  const search = groupSearch.value.trim()
  groupAbortController?.abort()
  const controller = new AbortController()
  groupAbortController = controller
  const result = await groupRequest.run(() =>
    listAssistantAccessSubjects(
      {
        page,
        page_size: ACCESS_PAGE_SIZE,
        ...(search ? { search } : {})
      },
      { signal: controller.signal }
    )
  )
  if (!result.current || !canManageAccessGrants.value) return
  if (groupAbortController === controller) groupAbortController = null
  groupLoading.value = false
  if (result.error) {
    groupFailed.value = true
    return
  }
  const payload = result.value?.groups
  const rows = payload?.results ?? []
  groupPage.value = page
  groupTotal.value = Number(payload?.count) || rows.length
  if (!search) unfilteredGroupTotal.value = groupTotal.value
  groupResults.value =
    page === 1 ? rows : appendUniqueOptions(groupResults.value, rows)
  cacheOptions(groupOptions, rows)
}

async function loadUsers(page = userPage.value) {
  if (!canManageAccessGrants.value) return
  userPage.value = page
  userLoading.value = true
  userFailed.value = false
  if (page === 1) userResults.value = []
  const search = userSearch.value.trim()
  userAbortController?.abort()
  const controller = new AbortController()
  userAbortController = controller
  const result = await userRequest.run(() =>
    listAssistantAccessSubjects(
      {
        page,
        page_size: ACCESS_PAGE_SIZE,
        ...(search ? { search } : {})
      },
      { signal: controller.signal }
    )
  )
  if (!result.current || !canManageAccessGrants.value) return
  if (userAbortController === controller) userAbortController = null
  userLoading.value = false
  if (result.error) {
    userFailed.value = true
    return
  }
  const payload = result.value?.users
  const rows = payload?.results ?? []
  userPage.value = page
  userTotal.value = Number(payload?.count) || rows.length
  userResults.value =
    page === 1 ? rows : appendUniqueOptions(userResults.value, rows)
  cacheOptions(userOptions, rows)
}

function isNearListEnd(event) {
  const list = event.currentTarget
  return (
    list.scrollHeight - list.scrollTop - list.clientHeight <=
    LOAD_MORE_THRESHOLD_PX
  )
}

function maybeLoadMoreGroups(event) {
  if (
    !groupLoading.value &&
    !groupFailed.value &&
    groupResults.value.length < groupTotal.value &&
    isNearListEnd(event)
  ) {
    loadGroups(groupPage.value + 1)
  }
}

function maybeLoadMoreUsers(event) {
  if (
    !userLoading.value &&
    !userFailed.value &&
    userResults.value.length < userTotal.value &&
    isNearListEnd(event)
  ) {
    loadUsers(userPage.value + 1)
  }
}

const selectableSkills = computed(() =>
  filterSelectableSkills(props.skills, '')
)

const orderedSkills = computed(() =>
  sortSkillsBySelection(selectableSkills.value, initialSkillSelection.value)
)

const filteredSelectableSkills = computed(() =>
  filterSelectableSkills(orderedSkills.value, skillSearch.value)
)

const orderedMcps = computed(() => {
  const selected = new Set(initialMcpSelection.value)
  return [...props.mcps].sort(
    (left, right) =>
      Number(selected.has(right.uuid)) - Number(selected.has(left.uuid))
  )
})

function isSkillSelected(uuid) {
  return (props.form.skill_uuids || []).includes(uuid)
}

function skillEnvironment(skill) {
  const environment = skill?.definition?.environment
  return Array.isArray(environment) ? environment : []
}

function hasRequiredEnvironment(skill) {
  return skillEnvironment(skill).some((item) => item.required)
}

function environmentDraft(skillUuid) {
  props.form.skill_environment_drafts ||= {}
  props.form.skill_environment_drafts[skillUuid] ||= {
    name: '',
    values: {},
    revealed: {}
  }
  const draft = props.form.skill_environment_drafts[skillUuid]
  draft.revealed ||= {}
  return draft
}

function selectedEnvironmentSet(skillUuid) {
  const selectedUuid = props.form.skill_environment_set_uuids?.[skillUuid]
  return props.environmentVariableSets.find(
    (variableSet) => variableSet.uuid === selectedUuid
  )
}

function environmentInputPlaceholder(item) {
  return item.description || item.name
}

function isEnvironmentRevealed(skillUuid, name) {
  return !!environmentDraft(skillUuid).revealed?.[name]
}

function environmentRevealLabel(skillUuid, name) {
  return isEnvironmentRevealed(skillUuid, name)
    ? t('lensAdmin.wizard.maskEnvironmentValue')
    : t('lensAdmin.wizard.revealEnvironmentValue')
}

function toggleEnvironmentReveal(skillUuid, name) {
  const draft = environmentDraft(skillUuid)
  draft.revealed[name] = !draft.revealed[name]
}

function skillEnvironmentConfigured(skill) {
  return environmentConfigurationComplete({
    selectedUuid: props.form.skill_environment_set_uuids?.[skill.uuid] || '',
    requiredNames: skillEnvironment(skill)
      .filter((item) => item.required)
      .map((item) => item.name),
    draftValues: environmentDraft(skill.uuid).values,
    savedKeys: selectedEnvironmentSet(skill.uuid)?.keys
  })
}

function selectedSkillEnvironmentsConfigured() {
  return (props.form.skill_uuids || []).every((skillUuid) => {
    const skill = props.skills.find((item) => item.uuid === skillUuid)
    if (!skill) return true
    return environmentConfigurationComplete({
      selectedUuid: props.form.skill_environment_set_uuids?.[skillUuid] || '',
      requiredNames: skillEnvironment(skill)
        .filter((item) => item.required)
        .map((item) => item.name),
      draftValues: environmentDraft(skillUuid).values,
      savedKeys: selectedEnvironmentSet(skillUuid)?.keys
    })
  })
}

function isMcpSelected(uuid) {
  return (props.form.mcp_uuids || []).includes(uuid)
}

function mcpEnvironment(mcp) {
  return Array.isArray(mcp?.environment) ? mcp.environment : []
}

function hasRequiredMcpEnvironment(mcp) {
  return mcpRequiredEnvironmentNames(mcp).length > 0
}

function isMcpEnvironmentRequired(mcp, item) {
  return mcpRequiredEnvironmentNames(mcp).includes(item.name)
}

function mcpEnvironmentDraft(mcpUuid) {
  props.form.mcp_environment_drafts ||= {}
  props.form.mcp_environment_drafts[mcpUuid] ||= {
    name: '',
    values: {}
  }
  return props.form.mcp_environment_drafts[mcpUuid]
}

function selectedMcpEnvironmentSet(mcpUuid) {
  const selectedUuid = props.form.mcp_environment_set_uuids?.[mcpUuid]
  return props.environmentVariableSets.find(
    (variableSet) => variableSet.uuid === selectedUuid
  )
}

function mcpEnvironmentItemSaved(mcp, item) {
  return (selectedMcpEnvironmentSet(mcp.uuid)?.keys || []).includes(item.name)
}

function selectedMcpEnvironmentsConfigured() {
  return (props.form.mcp_uuids || []).every((mcpUuid) => {
    const mcp = props.mcps.find((item) => item.uuid === mcpUuid)
    if (!mcp) return true
    return environmentConfigurationComplete({
      selectedUuid: props.form.mcp_environment_set_uuids?.[mcpUuid] || '',
      requiredNames: mcpRequiredEnvironmentNames(mcp),
      draftValues: mcpEnvironmentDraft(mcpUuid).values,
      savedKeys: selectedMcpEnvironmentSet(mcpUuid)?.keys
    })
  })
}

function supportsSourceItemSelection(source) {
  const datasource = props.pluginManifests[source.plugin_key]?.datasource
  return datasource?.supports_item_selection !== false
}

function hasSource(source, item = null) {
  return (props.form.datasource_bindings || []).some(
    (binding) =>
      binding.datasource_uuid === source.uuid &&
      (!supportsSourceItemSelection(source) ||
        !binding.item_uuid ||
        binding.item_uuid === item?.uuid)
  )
}

function hasAnySourceBinding(source) {
  return (props.form.datasource_bindings || []).some(
    (binding) => binding.datasource_uuid === source.uuid
  )
}

function isSourceFullySelected(source) {
  if (hasSource(source)) return true
  if (!canSelectSource(source)) return hasAnySourceBinding(source)
  if (!supportsSourceItemSelection(source)) return false
  const activeItems = (source.items || []).filter(
    (item) => item.status === 'active'
  )
  return (
    activeItems.length > 0 &&
    activeItems.every((item) => hasSource(source, item))
  )
}

function canSelectSource(source) {
  return (
    source.status === 'active' &&
    (!supportsSourceItemSelection(source) ||
      !source.items?.length ||
      source.items.some((item) => item.status === 'active'))
  )
}

function selectSource(source, item, checked) {
  const bindings = props.form.datasource_bindings || []
  const otherSources = bindings.filter(
    (binding) => binding.datasource_uuid !== source.uuid
  )
  if (
    checked &&
    (!canSelectSource(source) || (item && item.status !== 'active'))
  ) {
    return
  }
  const activeItems = (source.items || []).filter(
    (child) => child.status === 'active'
  )
  if (!item) {
    if (
      !checked ||
      !supportsSourceItemSelection(source) ||
      !source.items?.length
    ) {
      props.form.datasource_bindings = checked
        ? toggleBinding(otherSources, source, null, true)
        : otherSources
      return
    }
    props.form.datasource_bindings = activeItems.reduce(
      (rows, child) => toggleBinding(rows, source, child, true),
      bindings
    )
    return
  }
  const initialBindings = hasSource(source)
    ? activeItems.reduce(
        (rows, child) => toggleBinding(rows, source, child, true),
        otherSources
      )
    : bindings
  props.form.datasource_bindings = toggleBinding(
    initialBindings,
    source,
    item,
    checked
  )
}

async function clearDatasourceBindings() {
  if (props.saving) return
  props.form.datasource_bindings = []
  await nextTick()
  const focus = knowledgePicker.value?.querySelector(
    'input[type="search"], input[type="checkbox"]:not(:disabled)'
  )
  ;(focus || flowHeading.value)?.focus()
}
</script>

<style scoped>
.assistant-wizard-layout {
  display: grid;
  grid-template-columns: minmax(10.5rem, 13rem) minmax(0, 1fr);
  align-items: start;
  gap: 1.5rem;
}

.assistant-wizard-sidebar {
  min-width: 0;
}

.assistant-wizard-steps {
  display: grid;
  gap: 0.5rem;
}

.assistant-wizard-step {
  display: flex;
  width: 100%;
  min-height: 3.75rem;
  align-items: flex-start;
  gap: 0.75rem;
  border: 1px solid transparent;
  border-radius: 0.5rem;
  padding: 0.75rem;
  background: transparent;
  color: var(--sl-text-muted);
  text-align: left;
  transition:
    border-color 150ms ease,
    background-color 150ms ease,
    color 150ms ease;
}

.assistant-wizard-step:hover {
  border-color: var(--sl-border-default);
  background: var(--sl-bg-surface);
  color: var(--sl-text-secondary);
}

.assistant-wizard-step-active {
  border-color: var(--sl-border-default);
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
}

.assistant-wizard-step-complete {
  color: var(--sl-text-secondary);
}

.assistant-wizard-number {
  display: grid;
  width: 1.75rem;
  height: 1.75rem;
  flex: none;
  place-items: center;
  border: 1px solid var(--sl-border-default);
  border-radius: 9999px;
  color: var(--sl-text-muted);
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.75rem;
}

.assistant-wizard-step-active .assistant-wizard-number,
.assistant-wizard-step-complete .assistant-wizard-number {
  border-color: var(--sl-brand-strong);
  background: var(--sl-brand-strong);
  color: var(--sl-on-accent);
}

.assistant-wizard-step-copy {
  display: grid;
  min-width: 0;
  gap: 0.25rem;
}

.assistant-wizard-step-copy strong {
  font-size: 0.875rem;
  font-weight: 600;
}

.assistant-wizard-step-copy small {
  color: var(--sl-text-muted);
  font-size: 0.75rem;
  line-height: 1.45;
}

.assistant-wizard-sidebar-note {
  margin: 1.25rem 0.75rem 0;
  border-top: 1px solid var(--sl-border-soft);
  padding-top: 1.25rem;
  color: var(--sl-text-muted);
  font-size: 0.75rem;
  line-height: 1.55;
}

.assistant-wizard-panel {
  min-width: 0;
  border: 1px solid var(--sl-border-default);
  border-radius: 0.75rem;
  padding: 1.5rem;
  background: var(--sl-bg-surface);
}

.assistant-wizard-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 1rem;
  margin-bottom: 1.5rem;
  border-bottom: 1px solid var(--sl-border-soft);
  padding-bottom: 1.25rem;
}

.assistant-wizard-heading h3 {
  color: var(--sl-text-primary);
  font-size: 1.125rem;
  font-weight: 650;
}

.assistant-wizard-heading p {
  margin-top: 0.375rem;
  color: var(--sl-text-muted);
  font-size: 0.875rem;
  line-height: 1.5;
}

.assistant-wizard-heading > span {
  flex: none;
  color: var(--sl-text-muted);
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.75rem;
}

.form-input {
  @apply w-full min-w-0 max-w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/20;
}

.form-input-mono {
  @apply overflow-x-auto font-mono;
}

.skill-search-input {
  @apply pl-9;
}

.skill-environment-input {
  @apply py-1.5 text-xs;
}

.assistant-knowledge-field,
.assistant-knowledge-policy {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 6px;
}

.assistant-knowledge-policy {
  gap: 14px;
  padding-top: 14px;
}

.assistant-knowledge-label {
  color: var(--sl-text-secondary);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
}

.assistant-knowledge-field > legend {
  padding: 0 0 6px;
}

.assistant-knowledge-subtitle {
  margin: 0 0 10px;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  font-weight: 600;
  line-height: normal;
}

.assistant-knowledge-policy > h4 {
  margin-bottom: 12px;
}

.assistant-knowledge-field textarea.form-input.form-input-mono {
  font-size: 12px;
  line-height: 1.6;
}

.assistant-knowledge-policy textarea.form-input.form-input-mono {
  min-height: 34px;
  padding: 6px 10px;
}

.assistant-knowledge-list {
  overflow: hidden;
  margin-bottom: 12px;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
}

.assistant-knowledge-field:has(input[type='search']) .assistant-knowledge-list {
  max-height: 19rem;
  overflow-y: auto;
}

.assistant-knowledge-list > div + div {
  border-top: 1px solid var(--sl-border-soft);
}

.assistant-knowledge-option,
.assistant-knowledge-items > label,
.assistant-knowledge-switch {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 11px 14px;
  cursor: pointer;
}

.assistant-knowledge-option:has(input:checked, input:indeterminate) {
  background: var(--sl-brand-soft);
}

.assistant-knowledge-option:hover,
.assistant-knowledge-items > label:hover {
  background: var(--sl-bg-hover);
}

.assistant-knowledge-option:focus-within,
.assistant-knowledge-items > label:focus-within,
.assistant-knowledge-switch:focus-within {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}

.assistant-knowledge-option:has(input:disabled),
.assistant-knowledge-items > label:has(input:disabled) {
  cursor: not-allowed;
}

.assistant-knowledge-option > span {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  overflow-wrap: anywhere;
}

.assistant-knowledge-option strong {
  font-size: 13.5px;
  font-weight: 600;
  line-height: 1.3;
}

.assistant-knowledge-option small {
  color: var(--sl-text-muted);
  font-size: 12px;
  line-height: 1.4;
}

.assistant-knowledge-option input,
.assistant-knowledge-items input {
  width: 18px;
  height: 18px;
  flex: none;
  accent-color: var(--sl-accent);
}

.assistant-knowledge-items > label {
  padding-inline-start: 36px;
  font-size: 12px;
  overflow-wrap: anywhere;
}

.assistant-knowledge-switch {
  width: 100%;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px solid var(--sl-border-soft);
  font-size: 12.5px;
  line-height: 1.4;
  text-align: start;
}

.assistant-switch-copy {
  min-width: 0;
  flex: 1;
  overflow-wrap: anywhere;
}

.assistant-switch-copy strong {
  font-weight: 600;
}

.assistant-switch-copy small {
  color: var(--sl-text-muted);
  font-size: 13px;
}

.assistant-switch-track {
  position: relative;
  width: 34px;
  height: 20px;
  flex: none;
  border-radius: 10px;
  background: var(--sl-border-strong);
}

.assistant-switch-track::after {
  position: absolute;
  inset: 2px auto auto 2px;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: white;
  box-shadow: 0 1px 2px rgb(0 0 0 / 25%);
  content: '';
}

.assistant-knowledge-switch[aria-checked='true'] .assistant-switch-track {
  background: var(--sl-accent);
}

.assistant-knowledge-switch[aria-checked='true']
  .assistant-switch-track::after {
  transform: translateX(14px);
}

@media (forced-colors: active) {
  .assistant-switch-track {
    outline: 1px solid ButtonText;
  }

  .assistant-switch-track::after {
    border: 1px solid ButtonText;
  }
}

.assistant-knowledge-hint {
  color: var(--sl-text-muted);
  font-size: 11.5px;
  line-height: 1.5;
}

.assistant-knowledge-empty {
  padding: 12px 14px;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
  background: var(--sl-bg-hover);
  color: var(--sl-text-muted);
}

.assistant-knowledge-clear {
  align-self: flex-start;
}

@media (min-width: 821px) {
  .assistant-knowledge-option {
    padding-bottom: 12.4px;
  }
}

@media (max-width: 820px), (pointer: coarse) {
  .assistant-knowledge-policy textarea.form-input.form-input-mono {
    min-height: 44px;
  }

  .assistant-knowledge-items > label,
  .assistant-knowledge-switch {
    min-height: 44px;
  }

  :global(:root:has(.layout-admin)) .assistant-knowledge-clear[data-ui-button] {
    min-height: 44px;
  }
}

@media (max-width: 767px) {
  .assistant-wizard-layout {
    grid-template-columns: 1fr;
    gap: 1rem;
  }

  .assistant-wizard-steps {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .assistant-wizard-sidebar-note {
    display: none;
  }

  .assistant-wizard-panel {
    padding: 1rem;
  }
}
</style>
