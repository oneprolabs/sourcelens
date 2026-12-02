<template>
  <component :is="embedded ? 'div' : AdminLayout" :class="{ hidden: embedded }">
    <div v-if="!embedded" class="connections-page" :aria-busy="loading">
      <header class="connections-header">
        <div class="admin-page-heading">
          <div class="admin-heading-copy">
            <h1>
              {{ t('lensAdmin.pages.connections.title') }}
              <span
                v-if="!loading && !listError && connections.length"
                class="admin-heading-count"
              >
                {{ connections.length }}
              </span>
            </h1>
            <p>{{ t('lensAdmin.pages.connections.description') }}</p>
          </div>
        </div>
        <div class="catalog-header-actions">
          <BaseButton
            ref="connectionRefresh"
            size="sm"
            variant="ghost"
            :loading="loading"
            :disabled="saving || deleting"
            :title="t('common.refresh')"
            @click="load"
            ><RefreshCw :size="15" aria-hidden="true" /><span class="sr-only">{{
              t('common.refresh')
            }}</span></BaseButton
          >
        </div>
        <p v-if="!loading && !listError" class="connections-market-hint">
          {{ t('lensAdmin.connections.needNewConnection') }}
          <router-link
            class="connections-market-link"
            :to="connectorMarketRoute"
          >
            {{ t('lensAdmin.connections.addFromMarketplace') }} ›
          </router-link>
        </p>
      </header>
      <ListResultState
        v-if="listError"
        error
        :error-message="listError"
        :loading="loading"
        @retry="load"
      />
      <div v-else-if="loading" class="admin-list-panel" role="status">
        <span class="sr-only">{{ t('common.loading') }}</span>
        <div
          v-for="index in 7"
          :key="index"
          class="grid grid-cols-[30px_minmax(0,1fr)] items-center gap-3.5 border-b border-line-soft px-4 py-3.5 last:border-0 motion-safe:animate-pulse sm:grid-cols-[30px_minmax(0,1fr)_80px_60px]"
          aria-hidden="true"
        >
          <span class="size-[30px] rounded-md bg-surface-hover" />
          <span class="grid gap-1.5">
            <span class="h-3 w-3/5 rounded bg-surface-hover" />
            <span class="h-[9px] w-[35%] rounded bg-surface-hover" />
          </span>
          <span class="hidden h-3.5 rounded bg-surface-hover sm:block" />
          <span class="hidden h-3.5 rounded bg-surface-hover sm:block" />
        </div>
      </div>
      <template v-else>
        <div
          v-if="manifestLoadFailed"
          class="connection-manifest-notice"
          role="status"
        >
          <span>{{ t('catalog.connectorFieldsLoadFailed') }}</span>
          <BaseButton size="sm" variant="outline" @click="load">
            {{ t('common.tryAgain') }}
          </BaseButton>
        </div>
        <div v-if="connections.length" class="connections-view-toolbar">
          <div
            class="catalog-segments"
            role="group"
            :aria-label="t('lensAdmin.connections.usage')"
          >
            <button
              v-for="tab in connectionUsageTabs"
              :key="tab.key"
              type="button"
              :aria-pressed="connectionUsageFilter === tab.key"
              @click="connectionUsageFilter = tab.key"
            >
              {{ tab.label }}<small>{{ tab.count }}</small>
            </button>
          </div>
          <button
            ref="connectionFilterToggle"
            type="button"
            class="connections-filter-toggle"
            :aria-expanded="showConnectionFilters"
            aria-controls="connection-filters"
            @click="showConnectionFilters = !showConnectionFilters"
          >
            <ListFilter :size="14" aria-hidden="true" />{{ t('common.filter') }}
          </button>
        </div>
        <div
          v-if="connections.length"
          v-show="showConnectionFilters"
          id="connection-filters"
          class="connections-toolbar"
        >
          <input
            ref="connectionSearchInput"
            v-model="connectionSearch"
            class="connection-toolbar-input"
            type="search"
            :aria-label="t('lensAdmin.connections.searchPlaceholder')"
            :placeholder="t('lensAdmin.connections.searchPlaceholder')"
          />
          <BaseSelect
            v-model="connectionPluginFilter"
            :aria-label="t('lensAdmin.connections.pluginLabel')"
          >
            <option value="all">
              {{ t('lensAdmin.connections.allPlugins') }}
            </option>
            <option
              v-for="plugin in connectionPlugins"
              :key="plugin.key"
              :value="plugin.key"
            >
              {{ pluginDisplayName(plugin.key) }}
            </option>
          </BaseSelect>
          <BaseSelect
            v-model="connectionStatusFilter"
            :aria-label="t('lensAdmin.connections.allStatuses')"
          >
            <option value="all">
              {{ t('lensAdmin.connections.allStatuses') }}
            </option>
            <option value="active">{{ t('common.status.active') }}</option>
            <option value="disabled">{{ t('common.status.disabled') }}</option>
          </BaseSelect>
        </div>
        <div
          v-if="!filteredConnections.length"
          class="connection-list-empty"
          role="status"
        >
          <span class="connection-list-empty-icon">
            <Search v-if="connections.length" :size="22" aria-hidden="true" />
            <KeyRound v-else :size="22" aria-hidden="true" />
          </span>
          <h2>
            {{
              t(
                connections.length
                  ? 'catalog.noFilterResults'
                  : 'lensAdmin.connections.noConnections'
              )
            }}
          </h2>
          <BaseButton
            v-if="connections.length"
            size="sm"
            variant="outline"
            @click="clearConnectionFilters"
          >
            {{ t('management.memberClearFilters') }}
          </BaseButton>
          <template v-else>
            <p>{{ t('lensAdmin.connections.emptyHint') }}</p>
            <router-link
              class="connections-market-link connection-empty-link"
              :to="connectorMarketRoute"
              >{{
                t('lensAdmin.connections.addConnectionFromMarketplace')
              }}
              ›</router-link
            >
          </template>
        </div>
        <ul
          v-else
          ref="connectionList"
          class="catalog-grid"
          :aria-busy="loading"
        >
          <li v-for="row in filteredConnections" :key="row.uuid">
            <button
              :id="`connection-row-${row.uuid}`"
              type="button"
              class="catalog-row connection-catalog-row"
              :aria-label="`${t(
                canEditConnection(row) ? 'common.edit' : 'common.viewDetails'
              )}: ${row.name}`"
              @click="openConnectionCard(row)"
            >
              <CatalogTile :name="row.name" />
              <span class="catalog-row-copy">
                <strong>{{ row.name }}</strong>
                <span class="catalog-row-description"
                  >{{ pluginDisplayName(row.plugin_key) }} ·
                  {{
                    row.plugin_key === 'github' && !row.secret_version_uuid
                      ? t('lensAdmin.connections.anonymous')
                      : row.has_secret
                        ? t('lensAdmin.connections.secretStored')
                        : t('lensAdmin.connections.secretMissing')
                  }}</span
                >
              </span>
              <span class="connection-row-side">
                <span
                  v-for="label in connectionUsageLabels(row)"
                  :key="label.key"
                  class="connection-use-tag"
                  >{{ label.text
                  }}<template
                    v-if="label.key === 'datasource' && row.datasource_count"
                  >
                    · {{ row.datasource_count }}</template
                  ></span
                >
                <span class="connection-row-status" :data-status="row.status">{{
                  row.status === 'active'
                    ? t('common.status.active')
                    : t('common.status.disabled')
                }}</span>
              </span>
            </button>
          </li>
        </ul>
      </template>
    </div>

    <BaseDrawer
      :show="connectionDetailOpen"
      width="2xl"
      panel-class="connection-detail-drawer"
      :title="detailConnection?.name || ''"
      :subtitle="
        detailConnection ? pluginDisplayName(detailConnection.plugin_key) : ''
      "
      @close="closeConnectionDetail"
    >
      <div v-if="detailConnection" ref="connectionDetailBody" class="space-y-4">
        <section
          class="overflow-hidden rounded-xl border border-line bg-surface"
        >
          <div
            class="flex items-center gap-3 border-b border-line bg-surface-sunken p-4"
          >
            <div
              class="flex h-12 w-12 shrink-0 items-center justify-center overflow-hidden rounded-xl border border-line bg-surface"
            >
              <img
                v-if="pluginIconUrl(detailConnection.plugin_key)"
                :src="pluginIconUrl(detailConnection.plugin_key)"
                :alt="pluginDisplayName(detailConnection.plugin_key)"
                class="h-full w-full object-cover"
              />
              <span
                v-else
                class="text-xs font-semibold uppercase text-brand-700"
                >{{ detailConnection.plugin_key.slice(0, 2) }}</span
              >
            </div>
            <div class="min-w-0 flex-1">
              <p class="font-medium text-ink-900">
                {{ pluginDisplayName(detailConnection.plugin_key) }}
              </p>
              <p class="mt-1 text-xs text-ink-500">
                {{ t('lensAdmin.connections.connectionOverview') }}
              </p>
            </div>
            <span
              class="rounded-full border px-2 py-1 text-xs font-medium"
              :class="
                detailConnection.status === 'active'
                  ? 'border-success-200 bg-success-50 text-success-700'
                  : 'border-line bg-surface text-ink-500'
              "
            >
              {{
                detailConnection.status === 'active'
                  ? t('common.status.active')
                  : t('common.status.disabled')
              }}
            </span>
          </div>
          <dl class="grid gap-px bg-line sm:grid-cols-2">
            <div class="bg-surface px-4 py-3">
              <dt class="text-xs text-ink-500">
                {{ t('lensAdmin.connections.endpoint') }}
              </dt>
              <dd class="mt-1 break-all font-mono text-sm text-ink-800">
                {{ detailConnection.endpoint || emptyValue }}
              </dd>
            </div>
            <div class="bg-surface px-4 py-3">
              <dt class="text-xs text-ink-500">
                {{ t('lensAdmin.connections.secret') }}
              </dt>
              <dd class="mt-1 font-mono text-sm text-ink-800">
                {{
                  detailConnection.secret_hint ||
                  t(
                    detailConnection.plugin_key === 'github' &&
                      !detailConnection.secret_version_uuid
                      ? 'lensAdmin.connections.anonymous'
                      : 'lensAdmin.connections.secretMissing'
                  )
                }}
              </dd>
            </div>
          </dl>
        </section>

        <section>
          <h3 class="text-sm font-semibold text-ink-900">
            {{ t('lensAdmin.connections.usage') }}
          </h3>
          <dl class="mt-2 grid gap-3 sm:grid-cols-2">
            <div
              class="rounded-xl border border-line bg-surface-sunken px-4 py-3"
            >
              <dt class="text-xs text-ink-500">
                {{ t('lensAdmin.connections.datasources') }}
              </dt>
              <dd class="mt-1 text-xl font-semibold text-ink-900">
                {{ detailConnection.datasource_count || 0 }}
              </dd>
            </div>
            <div
              class="rounded-xl border border-line bg-surface-sunken px-4 py-3"
            >
              <dt class="text-xs text-ink-500">
                {{ t('lensAdmin.connections.assistants') }}
              </dt>
              <dd class="mt-1 text-xl font-semibold text-ink-900">
                {{ detailConnection.assistant_count || 0 }}
              </dd>
            </div>
          </dl>
        </section>

        <section>
          <ManifestSchemaForm
            :schema="detailScopeSchema"
            :model-value="detailScopeModel"
            :resources="detailScopeResourceOptions"
            :read-only="true"
            :empty-resource-text="emptyValue"
            :tree-search-placeholder="
              t('lensAdmin.connections.resourceSearchPlaceholder')
            "
            :resource-search-empty-text="
              t('lensAdmin.connections.resourceSearchEmpty')
            "
            :resource-count-label="
              t('lensAdmin.connections.resourceCountLabel')
            "
            :selected-count-label="
              t('lensAdmin.connections.selectedCountLabel')
            "
          />
        </section>
        <div
          v-if="!connectionSchema(detailConnection.plugin_key)"
          class="connection-manifest-notice"
          role="status"
        >
          <span>{{ t('catalog.connectorFieldsLoadFailed') }}</span>
          <BaseButton
            size="sm"
            variant="outline"
            :loading="loading"
            @click="load"
          >
            {{ t('common.tryAgain') }}
          </BaseButton>
        </div>
        <p
          v-if="
            !detailConnection.has_secret &&
            detailConnection.plugin_key !== 'github'
          "
          class="rounded-lg border border-warning-200 bg-warning-50 px-3 py-2 text-sm text-warning-800"
        >
          {{ t('lensAdmin.connections.secretMissing') }}
        </p>
        <p
          v-if="detailValidation"
          class="rounded-lg border px-3 py-2 text-sm"
          :class="
            detailValidation.ok
              ? 'border-success-200 bg-success-50 text-success-700'
              : 'border-danger-200 bg-danger-50 text-danger-700'
          "
        >
          {{ detailValidation.message }}
        </p>
      </div>
      <template #footer>
        <div v-if="!readonly" class="flex flex-wrap justify-between gap-2">
          <BaseButton
            variant="danger"
            :disabled="!canRemoveConnection(detailConnection)"
            @click="requestRemoveRow(detailConnection)"
            >{{ t('common.delete') }}</BaseButton
          >
          <div class="flex flex-wrap gap-2">
            <BaseButton
              variant="outline"
              :loading="validatingUuid === detailConnection?.uuid"
              :disabled="
                loading ||
                saving ||
                !!validatingUuid ||
                detailConnection?.status !== 'active' ||
                !connectionSchema(detailConnection?.plugin_key)
              "
              @click="validateRow(detailConnection)"
              >{{ t('lensAdmin.connections.validate') }}</BaseButton
            >
            <BaseButton
              variant="outline"
              :class="
                detailConnection?.status === 'active'
                  ? 'text-danger-700'
                  : 'text-success-700'
              "
              :loading="saving"
              :disabled="loading || !!validatingUuid"
              @click="toggleDetailConnectionStatus"
            >
              {{
                detailConnection?.status === 'active'
                  ? t('lensAdmin.connections.pause')
                  : t('lensAdmin.connections.resume')
              }}
            </BaseButton>
            <BaseButton
              variant="primary"
              :disabled="
                loading ||
                saving ||
                !!validatingUuid ||
                !connectionSchema(detailConnection?.plugin_key)
              "
              @click="editDetailConnection"
              >{{ t('common.edit') }}</BaseButton
            >
          </div>
        </div>
        <BaseButton v-else variant="outline" @click="closeConnectionDetail">
          {{ t('common.close') }}
        </BaseButton>
      </template>
    </BaseDrawer>

    <BaseDrawer
      :show="drawerOpen && !editorSuspended"
      width="6xl"
      :panel-class="
        setupLayout
          ? 'connection-form-drawer setup-connection-drawer setup-form-drawer'
          : compactConnectionLayout
            ? 'connection-form-drawer connection-compact-drawer'
            : 'connection-form-drawer'
      "
      :title="
        marketplaceLayout
          ? t('lensAdmin.connections.connectNamedPlugin', {
              name: pluginDisplayName(form.plugin_key)
            })
          : mode === 'create'
            ? t(
                setupLayout
                  ? 'tenantSetup.addConnection'
                  : 'lensAdmin.connections.createTitle'
              )
            : connectionEditLayout
              ? t('lensAdmin.connections.editNamedTitle', { name: editingName })
              : t('lensAdmin.connections.editTitle')
      "
      :subtitle="setupLayout ? t('tenantSetup.connectionSubtitle') : ''"
      @close="cancelEditor"
    >
      <template v-if="compactConnectionLayout" #subtitle>
        {{ connectionSubtitle
        }}<span v-if="connectionVersion" class="connection-plugin-version">
          <span class="connection-version-separator"> · </span
          >{{ connectionVersion }}
        </span>
      </template>
      <template v-if="connectionEditLayout" #actions>
        <BaseButton
          class="connection-edit-details"
          variant="ghost"
          size="sm"
          :aria-label="t('common.viewDetails')"
          :title="t('common.viewDetails')"
          :disabled="loading || saving || deleting || !editedConnection"
          @click="viewEditedConnectionDetails"
        >
          <Info :size="16" aria-hidden="true" />
        </BaseButton>
      </template>
      <fieldset
        :class="[
          'min-w-0',
          setupLayout
            ? 'setup-connection-fields'
            : { 'space-y-5': !compactConnectionLayout }
        ]"
        :disabled="loading || saving || readonly"
      >
        <p v-if="setupLayout" class="setup-drawer-info">
          <Info :size="16" aria-hidden="true" />
          <span>{{ t('tenantSetup.connectionHint') }}</span>
        </p>
        <p
          v-else-if="compactConnectionLayout"
          class="connection-form-lead connection-edit-lead"
        >
          <ShieldCheck :size="15" aria-hidden="true" />
          <span>{{ t('lensAdmin.connections.editAccessHint') }}</span>
        </p>
        <div
          v-else-if="manifest"
          class="connection-form-lead flex items-start gap-4 rounded-xl border border-brand-200 bg-brand-50/70 p-4"
        >
          <span
            class="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-brand-600 text-sm font-semibold uppercase text-white shadow-sm"
            aria-hidden="true"
          >
            {{ form.plugin_key.slice(0, 2) }}
          </span>
          <div class="min-w-0">
            <p
              class="text-xs font-medium uppercase tracking-wide text-brand-700"
            >
              {{ t('lensAdmin.connections.pluginLabel') }}
            </p>
            <h3 class="mt-0.5 truncate text-base font-semibold text-ink-900">
              {{ localizedManifest.display_name }}
            </h3>
            <p
              class="mt-1 truncate text-sm leading-5 text-ink-600"
              :title="localizedManifest.description"
            >
              {{ localizedManifest.description }}
            </p>
          </div>
        </div>

        <div
          class="connection-form-layout grid gap-5 md:grid-cols-[minmax(0,1fr)_20rem] md:items-start xl:grid-cols-[minmax(0,1fr)_22rem]"
        >
          <div :class="{ 'space-y-5': !compactConnectionLayout }">
            <section
              class="connection-basic rounded-xl border border-line bg-surface p-4"
            >
              <div v-if="!setupLayout && !compactConnectionLayout" class="mb-4">
                <h3 class="text-sm font-semibold text-ink-900">
                  {{ t('lensAdmin.connections.basicSection') }}
                </h3>
                <p class="mt-1 text-xs text-ink-500">
                  {{ t('lensAdmin.connections.basicSectionHint') }}
                </p>
              </div>
              <div
                v-if="setupLayout && mode === 'create'"
                class="setup-connection-picker"
              >
                <span id="setup-connection-picker-label">
                  {{ t('tenantSetup.connectorChoice') }}
                  <span aria-hidden="true" class="text-danger-700">*</span>
                </span>
                <div
                  class="setup-drawer-choices"
                  role="radiogroup"
                  aria-labelledby="setup-connection-picker-label"
                >
                  <label v-for="plugin in setupConnectors" :key="plugin.key">
                    <input
                      type="radio"
                      name="setup-connection-plugin"
                      :value="plugin.key"
                      :checked="form.plugin_key === plugin.key"
                      class="sr-only"
                      @change="handlePluginChange(plugin.key)"
                    />
                    <span>{{ pluginDisplayName(plugin.key) }}</span>
                  </label>
                </div>
              </div>
              <div
                v-if="!setupLayout && !marketplaceLayout && mode === 'create'"
                class="mb-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-3"
              >
                <button
                  v-for="plugin in configurablePlugins"
                  :key="plugin.key"
                  type="button"
                  :disabled="saving"
                  class="flex items-center gap-3 rounded-lg border p-3 text-left transition focus:outline-none focus:ring-2 focus:ring-brand-500/20"
                  :class="
                    form.plugin_key === plugin.key
                      ? 'border-brand-300 bg-brand-50'
                      : 'border-line hover:border-brand-200 hover:bg-surface-sunken'
                  "
                  @click="handlePluginChange(plugin.key)"
                >
                  <span
                    class="flex h-9 w-9 shrink-0 items-center justify-center overflow-hidden rounded-lg border border-line bg-surface"
                  >
                    <img
                      v-if="pluginIconUrl(plugin.key)"
                      :src="pluginIconUrl(plugin.key)"
                      :alt="pluginDisplayName(plugin.key)"
                      class="h-full w-full object-cover"
                    />
                    <span
                      v-else
                      class="text-xs font-semibold uppercase text-brand-700"
                      >{{ plugin.key.slice(0, 2) }}</span
                    >
                  </span>
                  <span class="min-w-0">
                    <span
                      class="block truncate text-sm font-medium text-ink-900"
                      >{{ pluginDisplayName(plugin.key) }}</span
                    >
                    <span class="mt-0.5 block truncate text-xs text-ink-500">{{
                      plugin.version
                    }}</span>
                  </span>
                </button>
              </div>
              <div class="connection-name-row grid gap-4 md:grid-cols-2">
                <label class="block">
                  <span class="mb-1.5 block text-sm font-medium text-ink-700">
                    {{ t('lensAdmin.connections.name') }}
                    <span
                      v-if="setupLayout"
                      aria-hidden="true"
                      class="text-danger-700"
                      >*</span
                    >
                  </span>
                  <input
                    ref="connectionNameInput"
                    v-model="form.name"
                    class="connection-form-input"
                    required
                  />
                </label>
                <div
                  v-if="mode === 'edit' && !compactConnectionLayout"
                  class="block"
                >
                  <span class="mb-1.5 block text-sm font-medium text-ink-700">
                    {{ t('lensAdmin.connections.pluginLabel') }}
                  </span>
                  <div
                    class="flex h-10 items-center gap-2 rounded-lg border border-line bg-surface-sunken px-3 text-sm text-ink-700"
                  >
                    <img
                      v-if="pluginIconUrl(form.plugin_key)"
                      :src="pluginIconUrl(form.plugin_key)"
                      :alt="pluginDisplayName(form.plugin_key)"
                      class="h-6 w-6 rounded-md"
                    />
                    <span>{{ pluginDisplayName(form.plugin_key) }}</span>
                  </div>
                </div>
              </div>
            </section>

            <section
              class="connection-access rounded-xl border border-line bg-surface p-4"
            >
              <div v-if="!setupLayout && !compactConnectionLayout" class="mb-4">
                <h3 class="text-sm font-semibold text-ink-900">
                  {{ t('lensAdmin.connections.accessSection') }}
                </h3>
                <p class="mt-1 text-xs text-ink-500">
                  {{ t('lensAdmin.connections.accessSectionHint') }}
                </p>
              </div>
              <ManifestSchemaForm
                v-if="manifest?.connection_schema"
                class="connection-manifest-fields"
                :model-value="form"
                :normalize-custom-resource="
                  form.plugin_key === 'github'
                    ? normalizeGitHubRepositoryAddress
                    : undefined
                "
                :custom-resource-label="
                  t('lensAdmin.connections.repositoryAddress')
                "
                :add-array-item-label="t('common.add')"
                :schema="
                  localizedManifest.connection_schema ||
                  manifest.connection_schema
                "
                :resources="connectionResourceOptions"
                control-class="connection-form-input"
                :compact-resource-scope="compactConnectionLayout"
                :password-placeholder="storedSecretPlaceholder"
                :empty-resource-text="
                  t('lensAdmin.connections.resourceTreeEmpty')
                "
                :tree-search-placeholder="
                  t('lensAdmin.connections.resourceSearchPlaceholder')
                "
                :resource-search-empty-text="
                  t('lensAdmin.connections.resourceSearchEmpty')
                "
                :resource-count-label="
                  t('lensAdmin.connections.resourceCountLabel')
                "
                :selected-count-label="
                  t('lensAdmin.connections.selectedCountLabel')
                "
                :private-resource-label="
                  t('lensAdmin.connections.privateResource')
                "
                :allow-all-label="allowAllLabel"
                :allow-all-hint="allowAllHint"
                :select-option-label="t('lensAdmin.pluginForm.selectOption')"
                :loading-options-label="
                  t('lensAdmin.pluginForm.loadingOptions')
                "
                @update:model-value="updateConnectionForm"
              >
                <template #[connectionResourceActions]="{ field }">
                  <BaseButton
                    v-if="field.key === connectionResourceField?.[0]"
                    class="connection-discover-resources"
                    size="sm"
                    variant="outline"
                    :loading="discoveringResources"
                    :disabled="!canDiscoverConnectionResources"
                    @click.prevent="discoverConnectionResources"
                  >
                    {{ t('lensAdmin.connections.discoverResourcesAction') }}
                  </BaseButton>
                </template>
              </ManifestSchemaForm>
              <p
                v-if="
                  mode === 'edit' &&
                  (!compactConnectionLayout || hasStoredSecret)
                "
                class="mt-3 rounded-lg bg-surface-sunken px-3 py-2 text-xs leading-5 text-ink-600"
              >
                {{ t('lensAdmin.connections.tokenEditHint') }}
              </p>
            </section>
          </div>

          <template v-if="editedConnection">
            <div class="connection-edit-validation">
              <p
                v-if="editedValidation"
                class="connection-validation-banner"
                :class="{ 'is-success': editedValidation.ok }"
                role="status"
              >
                <component
                  :is="editedValidation.ok ? CircleCheck : Info"
                  :size="16"
                  aria-hidden="true"
                />
                <span>{{ editedValidation.message }}</span>
              </p>
              <BaseButton
                v-if="editedConnection.status === 'active'"
                variant="outline"
                size="sm"
                :loading="validatingUuid === editedConnection.uuid"
                :disabled="loading || saving || !!validatingUuid"
                @click="validateRow(editedConnection)"
              >
                {{ t('lensAdmin.connections.validateSaved') }}
              </BaseButton>
            </div>

            <section class="connection-edit-usage">
              <h3
                ref="connectionUsageHeading"
                class="connection-edit-section-title"
                tabindex="-1"
              >
                {{ t('catalog.usage') }}
              </h3>
              <dl>
                <div v-for="group in editedUsageGroups" :key="group.key">
                  <dt>{{ group.label }}</dt>
                  <dd>{{ group.total }}</dd>
                  <dd v-if="group.items.length" class="connection-usage-items">
                    <ul>
                      <li
                        v-for="item in group.items"
                        :key="item.uuid"
                        data-connected-name
                      >
                        {{ item.name }}
                      </li>
                      <li v-if="group.total > group.items.length">
                        {{
                          t('lensAdmin.connections.usageMore', {
                            count: group.total - group.items.length
                          })
                        }}
                      </li>
                    </ul>
                  </dd>
                </div>
              </dl>
              <div
                v-if="connectionUsageError"
                class="connection-edit-validation"
              >
                <p role="status">
                  {{ t('lensAdmin.connections.usageLoadFailed') }}
                </p>
                <BaseButton
                  variant="outline"
                  size="sm"
                  @click="retryConnectionUsage"
                >
                  {{ t('common.tryAgain') }}
                </BaseButton>
              </div>
            </section>
          </template>

          <component
            :is="setupLayout || connectionEditLayout ? 'details' : 'div'"
            v-if="
              ['feishu', 'github', 'gitlab', 'jira'].includes(form.plugin_key)
            "
            :class="[
              setupLayout || connectionEditLayout
                ? 'setup-connection-guide'
                : 'contents',
              { 'connection-edit-guide': connectionEditLayout }
            ]"
          >
            <summary v-if="setupLayout || connectionEditLayout">
              {{
                t(
                  connectionEditLayout
                    ? 'lensAdmin.connections.credentialGuideTitle'
                    : 'tenantSetup.connectionGuide'
                )
              }}
            </summary>
            <FeishuConnectionGuide v-if="form.plugin_key === 'feishu'" />
            <GitHubConnectionGuide v-if="form.plugin_key === 'github'" />
            <GitLabConnectionGuide v-if="form.plugin_key === 'gitlab'" />
            <JiraConnectionGuide v-if="form.plugin_key === 'jira'" />
          </component>
        </div>

        <p v-if="anonymousAllScope" class="text-sm text-ink-600">
          {{ t('lensAdmin.connections.publicAccessHint') }}
        </p>
        <p
          v-if="formError && !compactConnectionLayout"
          role="alert"
          class="text-sm text-danger-700"
        >
          {{ formError }}
        </p>
      </fieldset>
      <template #footer>
        <p
          v-if="formError && compactConnectionLayout"
          ref="connectionFormErrorAlert"
          role="alert"
          tabindex="-1"
          class="connection-edit-error"
        >
          {{ formError }}
        </p>
        <div
          class="connection-form-actions flex flex-wrap justify-end gap-2"
          :class="{ 'connection-edit-actions': connectionEditLayout }"
        >
          <BaseButton
            v-if="!compactConnectionLayout"
            variant="outline"
            :disabled="saving"
            @click="cancelEditor"
          >
            {{ t('common.cancel') }}
          </BaseButton>
          <BaseButton
            :variant="continueLabel ? 'outline' : 'primary'"
            :loading="saving"
            :disabled="!canSave || (connectionEditLayout && !!validatingUuid)"
            @click="save()"
          >
            {{
              embedded && form.status === 'active'
                ? t('lensAdmin.connections.saveAndValidate')
                : t('common.save')
            }}
          </BaseButton>
          <BaseButton
            v-if="continueLabel"
            :loading="saving"
            :disabled="!canSave"
            @click="save(true)"
          >
            {{ continueLabel }}
          </BaseButton>
          <BaseButton
            v-if="connectionEditLayout"
            variant="danger-outline"
            :disabled="!canRemoveConnection(editedConnection)"
            @click="requestRemoveRow(editedConnection)"
          >
            {{ t('common.delete') }}
          </BaseButton>
          <BaseButton
            v-if="compactConnectionLayout"
            variant="outline"
            :disabled="saving"
            @click="cancelEditor"
          >
            {{ t('common.cancel') }}
          </BaseButton>
        </div>
      </template>
    </BaseDrawer>

    <ConfirmDeleteModal
      :show="Boolean(deleteTarget)"
      :title="t('lensAdmin.connections.deleteConfirm')"
      :name="deleteTarget?.name"
      :message="t('lensAdmin.connections.deleteConfirmMessage')"
      :loading="deleting"
      @confirm="confirmRemoveRow"
      @cancel="deleteTarget = null"
    />
  </component>
</template>

<script setup>
import {
  CircleCheck,
  Info,
  KeyRound,
  ListFilter,
  RefreshCw,
  Search,
  ShieldCheck
} from '@lucide/vue'
import CatalogTile from './components/CatalogTile.vue'
import ListResultState from './components/ListResultState.vue'
import { normalizeGitHubRepositoryAddress } from '@/utils/githubRepository'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import AdminLayout from '@/admin/layout/AdminLayout.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import ConfirmDeleteModal from '@/components/ui/ConfirmDeleteModal.vue'
import FeishuConnectionGuide from '@/components/lens/FeishuConnectionGuide.vue'
import GitHubConnectionGuide from '@/components/lens/GitHubConnectionGuide.vue'
import GitLabConnectionGuide from '@/components/lens/GitLabConnectionGuide.vue'
import JiraConnectionGuide from '@/components/lens/JiraConnectionGuide.vue'
import ManifestSchemaForm from '@/components/lens/ManifestSchemaForm.vue'
import {
  createConnection,
  deleteConnection,
  getConnectionResourceCandidates,
  getConnectionResources,
  getConnectionUsage,
  getPluginIcon,
  getPluginManifest,
  listConnections,
  listPlugins,
  previewConnectionResources,
  updateConnection,
  validateConnection
} from '@/api/lens'
import { useToast } from '@/composables/useToast'
import { useUserStore } from '@/store/user'
import { lensRequestErrorCode } from '@/utils/lensNodeErrors'
import {
  localizePluginManifest,
  pluginDisplayName as translatedPluginDisplayName
} from '@/utils/pluginI18n'
import { EMPTY_VALUE as emptyValue } from './adminHelpers'
import { datasourceAccessMessage } from './datasourceHelpers'

const props = defineProps({
  embedded: Boolean,
  setupLayout: Boolean,
  marketplaceLayout: Boolean,
  initialPluginKey: { type: String, default: '' },
  initialConnectionUuid: { type: String, default: '' },
  continueLabel: { type: String, default: '' }
})
const emit = defineEmits(['saved', 'close'])

const { t, te } = useI18n()
const { showError, showSuccess } = useToast()
const userStore = useUserStore()
const readonly = computed(() => userStore.delegation?.mode === 'readonly')
const connections = ref([])
const plugins = ref([])
const connectionPlugins = computed(() =>
  plugins.value.filter((plugin) => plugin.key !== 'file_upload')
)
const pluginManifests = ref({})
const configurablePlugins = computed(() =>
  connectionPlugins.value.filter((plugin) => connectionSchema(plugin.key))
)
const setupConnectors = computed(() => {
  const order = ['github', 'gitlab', 'feishu']
  const rank = (key) =>
    order.includes(key) ? order.indexOf(key) : order.length
  return [...configurablePlugins.value].sort(
    (a, b) => rank(a.key) - rank(b.key)
  )
})
const manifestLoadFailed = ref(false)
const loading = ref(true)
const listFailed = ref(false)
const listError = computed(() =>
  listFailed.value ? t('lensAdmin.connections.loadFailed') : ''
)
const saving = ref(false)
const validatingUuid = ref('')
const validationResults = ref({})
const drawerOpen = ref(false)
const editorSuspended = ref(false)
const connectionNameInput = ref(null)
const mode = ref('create')
const formFailure = ref(null)
const formError = computed(() => formFailure.value?.() || '')
const connectionFormErrorAlert = ref(null)
const editingName = ref('')
const connectionEditLayout = computed(
  () => !props.embedded && !props.setupLayout && mode.value === 'edit'
)
const compactConnectionLayout = computed(
  () => props.marketplaceLayout || connectionEditLayout.value
)
const connectionResourceActions = computed(() =>
  compactConnectionLayout.value ? 'resource-actions' : 'field-actions'
)
const form = ref(defaultForm())
const editedConnection = computed(() =>
  connectionEditLayout.value
    ? connections.value.find((row) => row.uuid === form.value.uuid)
    : null
)
const editedValidation = computed(() =>
  connectionValidation(editedConnection.value)
)
const connectionUsage = ref(null)
const connectionUsageError = ref(false)
const connectionUsageRetry = ref(0)
const connectionUsageHeading = ref(null)
const editedUsageGroups = computed(() =>
  [
    ['datasources', editedConnection.value?.datasource_count ?? 0],
    ['assistants', editedConnection.value?.assistant_count ?? 0]
  ].map(([key, total]) => ({
    key,
    label: t(`lensAdmin.connections.${key}`),
    total,
    items: [],
    ...connectionUsage.value?.[key]
  }))
)
watch(
  [
    () => (drawerOpen.value && editedConnection.value?.uuid) || null,
    connectionUsageRetry
  ],
  async ([uuid], _, onCleanup) => {
    connectionUsage.value = null
    connectionUsageError.value = false
    if (!uuid) return
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    try {
      const usage = await getConnectionUsage(uuid, controller.signal)
      if (!controller.signal.aborted) connectionUsage.value = usage
    } catch {
      if (!controller.signal.aborted) connectionUsageError.value = true
    }
  }
)
function retryConnectionUsage() {
  connectionUsageHeading.value?.focus()
  connectionUsageRetry.value++
}
const discoveringResources = ref(false)
const connectionResourceCandidates = ref([])
const connectionSearch = ref('')
const connectionPluginFilter = ref('all')
const connectionStatusFilter = ref('all')
const connectionUsageFilter = ref('all')
const showConnectionFilters = ref(false)
const connectionFilterToggle = ref(null)
const connectionSearchInput = ref(null)
const connectionList = ref(null)
const connectionRefresh = ref(null)
const connectorMarketRoute = {
  path: '/management/lens/resources/marketplace',
  query: { kind: 'connector' }
}
const pluginIconUrls = ref({})
const connectionDetailOpen = ref(false)
const detailConnection = ref(null)
const detailValidation = computed(() =>
  connectionValidation(detailConnection.value)
)
const connectionDetailBody = ref(null)
const deleteTarget = ref(null)
const deleting = ref(false)
const connectionResourceOptions = computed(() => ({
  [connectionResourceField.value?.[1]?.resource || '']: {
    items: connectionResourceCandidates.value
  }
}))

const connectionUsageTabs = computed(() => [
  { key: 'all', label: t('catalog.all'), count: connections.value.length },
  {
    key: 'datasource',
    label: t('lensAdmin.connections.forKnowledge'),
    count: usageCount(connectionHasDatasource, (key) =>
      Boolean(pluginMetadata(key))
    )
  },
  {
    key: 'assistant',
    label: t('lensAdmin.connections.forAssistant'),
    count: usageCount(
      connectionHasAssistantTools,
      (key) =>
        Boolean(pluginManifests.value[key]) || connectionHasAssistantTools(key)
    )
  }
])

const filteredConnections = computed(() => {
  const keyword = connectionSearch.value.trim().toLowerCase()
  return connections.value.filter((row) => {
    const matchesKeyword =
      !keyword ||
      [row.name, row.plugin_key, row.endpoint]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(keyword))
    const matchesPlugin =
      connectionPluginFilter.value === 'all' ||
      row.plugin_key === connectionPluginFilter.value
    const matchesStatus =
      connectionStatusFilter.value === 'all' ||
      row.status === connectionStatusFilter.value
    const matchesUsage =
      connectionUsageFilter.value === 'all' ||
      (connectionUsageFilter.value === 'datasource'
        ? connectionHasDatasource(row.plugin_key)
        : connectionHasAssistantTools(row.plugin_key))
    return matchesKeyword && matchesPlugin && matchesStatus && matchesUsage
  })
})

async function clearConnectionFilters() {
  connectionSearch.value = ''
  connectionPluginFilter.value = 'all'
  connectionStatusFilter.value = 'all'
  connectionUsageFilter.value = 'all'
  await nextTick()
  if (showConnectionFilters.value) connectionSearchInput.value?.focus()
  else connectionFilterToggle.value?.focus()
}

const detailScopeValues = computed(() =>
  detailConnection.value ? scopeValues(detailConnection.value) : []
)
const detailScopeSchema = computed(() => ({
  type: 'object',
  properties: {
    scope: {
      type: 'array',
      format: 'provider-resource',
      resource: 'detail-scope',
      title: t('lensAdmin.connections.scope')
    }
  }
}))
const detailScopeModel = computed(() => ({ scope: detailScopeValues.value }))
const detailScopeResourceOptions = computed(() => ({
  'detail-scope': { items: detailScopeValues.value }
}))

const manifest = computed(
  () => pluginManifests.value[form.value.plugin_key] || null
)
const localizedManifest = computed(() =>
  localizePluginManifest(manifest.value, t, te)
)
const connectionSubtitle = computed(() => {
  const schema = localizedManifest.value?.connection_schema
  const fields = Object.entries(schema?.properties || {}).filter(
    ([, field]) => field.format === 'password'
  )
  const [key, field] = fields[0] || []
  const credential =
    fields.length === 1
      ? schema.required?.includes(key)
        ? field.title
        : t('lensAdmin.connections.optionalField', {
            field: field.title || key
          })
      : ''
  return [pluginDisplayName(form.value.plugin_key), credential]
    .filter(Boolean)
    .join(' · ')
})
const connectionVersion = computed(() => {
  const version = !props.marketplaceLayout && manifest.value?.version
  return version ? t('lensAdmin.connections.pluginVersion', { version }) : ''
})
const connectionResourceField = computed(() =>
  Object.entries(manifest.value?.connection_schema?.properties || {}).find(
    ([, field]) =>
      field.type === 'array' && field.format === 'provider-resource'
  )
)

const hasStoredSecret = computed(
  () => mode.value === 'edit' && Boolean(form.value.has_secret)
)
const allowAllLabel = computed(() =>
  form.value.plugin_key === 'github' && !canDiscoverConnectionResources.value
    ? t('lensAdmin.connections.allowAllPublicRepositories')
    : t(
        form.value.plugin_key === 'gitlab'
          ? 'lensAdmin.connections.allowAllProjects'
          : 'lensAdmin.connections.allowAllRepositories'
      )
)
const allowAllHint = computed(() =>
  form.value.plugin_key === 'github' && !canDiscoverConnectionResources.value
    ? t('lensAdmin.connections.allowAllPublicRepositoriesHint')
    : t(
        form.value.plugin_key === 'gitlab'
          ? 'lensAdmin.connections.allowAllProjectsHint'
          : 'lensAdmin.connections.allowAllRepositoriesHint'
      )
)
const canDiscoverConnectionResources = computed(
  () => hasFieldValue(form.value.secret_value) || hasStoredSecret.value
)
const storedSecretPlaceholder = computed(() => {
  if (!hasStoredSecret.value) return ''
  return form.value.secret_hint || t('lensAdmin.connections.secretConfigured')
})

const anonymousAllScope = computed(() => {
  const scope = form.value[connectionResourceField.value?.[0]]
  return (
    props.embedded &&
    ['github', 'gitlab'].includes(form.value.plugin_key) &&
    !hasFieldValue(form.value.secret_value) &&
    !hasStoredSecret.value &&
    Array.isArray(scope) &&
    scope.length === 1 &&
    scope[0] === '*'
  )
})

const canSave = computed(() => {
  if (readonly.value || loading.value || anonymousAllScope.value) return false
  const schema = connectionSchema(form.value.plugin_key)
  if (!form.value.name.trim() || !schema) return false
  const required = schema.required || []
  return required.every((key) => {
    const field = schema.properties[key]
    if (mode.value === 'edit' && field?.format === 'password') return true
    return hasFieldValue(form.value[key])
  })
})

function defaultForm() {
  const choices = props.setupLayout
    ? setupConnectors.value
    : configurablePlugins.value
  const pluginKey = props.initialPluginKey || choices[0]?.key || ''
  return {
    uuid: '',
    name: '',
    plugin_key: pluginKey,
    status: 'active',
    has_secret: false,
    secret_hint: '',
    ...manifestDefaults(pluginKey)
  }
}

function hasFieldValue(value) {
  if (Array.isArray(value)) return value.length > 0
  return String(value ?? '').trim().length > 0
}

function scopeValues(row) {
  const scope = row.allowed_scope || {}
  const primary = ['repositories', 'projects']
    .map((key) => scope[key])
    .find((value) => Array.isArray(value))
  if (primary) {
    if (primary.length === 1 && primary[0] === '*') {
      return [
        t(
          row.plugin_key === 'gitlab'
            ? 'lensAdmin.connections.allProjects'
            : 'lensAdmin.connections.allRepositories'
        )
      ]
    }
    return primary
  }
  return Object.entries(scope).flatMap(([key, value]) => {
    if (Array.isArray(value)) return value
    if (value === undefined || value === null || value === '') return []
    return [`${key}: ${value}`]
  })
}

function pluginIconUrl(pluginKey) {
  return pluginIconUrls.value[pluginKey] || ''
}

function pluginMetadata(pluginKey) {
  return (
    pluginManifests.value[pluginKey] ||
    plugins.value.find((item) => item.key === pluginKey)
  )
}

function pluginDisplayName(pluginKey) {
  return (
    translatedPluginDisplayName(pluginMetadata(pluginKey), t, te) ||
    pluginKey ||
    t('lensAdmin.connections.unknownPlugin')
  )
}

function connectionHasDatasource(pluginKey) {
  const manifest = pluginMetadata(pluginKey) || {}
  return (
    Boolean(manifest.datasource) || Boolean(manifest.datasource_source_type)
  )
}

function connectionHasAssistantTools(pluginKey) {
  const manifest = pluginMetadata(pluginKey) || {}
  return (
    manifest.plugin_type === 'decision' ||
    (Array.isArray(manifest.tools) &&
      manifest.tools.some((tool) => tool.exposure !== 'internal'))
  )
}

function connectionUsageLabels(row) {
  const manifest = pluginMetadata(row.plugin_key) || {}
  const labels = []
  const hasDatasource = connectionHasDatasource(row.plugin_key)
  const isDecision = manifest.plugin_type === 'decision'
  const modelTools = Array.isArray(manifest.tools)
    ? manifest.tools.filter((tool) => tool.exposure !== 'internal')
    : []
  if (hasDatasource) {
    labels.push({
      key: 'datasource',
      text: t('lensAdmin.connections.datasourceLabel'),
      className: 'border-amber-200 bg-amber-50 text-amber-700'
    })
  }
  if (isDecision) {
    labels.push({
      key: 'decision',
      text: t('lensAdmin.connections.decisionLabel'),
      className: 'border-violet-200 bg-violet-50 text-violet-700'
    })
  } else if (modelTools.length > 0) {
    labels.push({
      key: 'tool',
      text: t('lensAdmin.connections.toolLabel'),
      className: 'border-brand-200 bg-brand-50 text-brand-700'
    })
  }
  return labels
}

function usageCount(matches, isKnown) {
  if (connections.value.some((row) => !isKnown(row.plugin_key)))
    return emptyValue
  return connections.value.filter((row) => matches(row.plugin_key)).length
}

function connectionSchema(pluginKey) {
  const schema = pluginManifests.value[pluginKey]?.connection_schema
  return schema?.type === 'object' &&
    schema.properties &&
    typeof schema.properties === 'object' &&
    !Array.isArray(schema.properties)
    ? schema
    : null
}

let loadRequestId = 0
async function load() {
  const requestId = ++loadRequestId
  loading.value = true
  try {
    const [connectionRows, installedPlugins] = await Promise.all([
      listConnections(),
      listPlugins().catch(() => null)
    ])
    if (requestId !== loadRequestId) return false
    const supportedPlugins = (installedPlugins || []).filter(
      (plugin) => plugin.key !== 'file_upload'
    )
    const manifests = await Promise.allSettled(
      supportedPlugins.map(async ({ key }) => {
        const item = await getPluginManifest(key)
        if (item?.key !== key) throw new Error('Plugin manifest key mismatch')
        return [key, item]
      })
    )
    if (requestId !== loadRequestId) return false
    connections.value = connectionRows
    plugins.value = installedPlugins || []
    pluginManifests.value = Object.fromEntries(
      manifests.flatMap((result) =>
        result.status === 'fulfilled' ? [result.value] : []
      )
    )
    manifestLoadFailed.value =
      !installedPlugins ||
      manifests.some((result) => result.status === 'rejected') ||
      connectionRows.some((row) => !connectionSchema(row.plugin_key))
    if (drawerOpen.value && !connectionSchema(form.value.plugin_key))
      closeDrawer()
    if (connectionDetailOpen.value) {
      const current = connectionRows.find(
        (row) => row.uuid === detailConnection.value?.uuid
      )
      if (current) detailConnection.value = current
      else closeConnectionDetail()
    }
    listFailed.value = false
    void loadPluginIcons(supportedPlugins, requestId)
    return true
  } catch {
    if (requestId !== loadRequestId) return false
    connections.value = []
    plugins.value = []
    pluginManifests.value = {}
    manifestLoadFailed.value = false
    closeConnectionDetail()
    if (drawerOpen.value) closeDrawer()
    listFailed.value = true
    if (props.embedded) showError(() => t('lensAdmin.connections.loadFailed'))
    return false
  } finally {
    if (requestId === loadRequestId) loading.value = false
  }
}

async function loadPluginIcons(installedPlugins, requestId) {
  const entries = await Promise.all(
    installedPlugins.map(async (plugin) => {
      if (!plugin.icon_url) return [plugin.key, '']
      try {
        const blob = await getPluginIcon(plugin.key)
        return [plugin.key, URL.createObjectURL(blob)]
      } catch {
        return [plugin.key, '']
      }
    })
  )
  const icons = Object.fromEntries(entries)
  if (requestId !== loadRequestId) {
    revokePluginIconUrls(icons)
    return
  }
  revokePluginIconUrls(pluginIconUrls.value)
  pluginIconUrls.value = icons
}

function revokePluginIconUrls(icons) {
  Object.values(icons).forEach((url) => {
    if (url) URL.revokeObjectURL(url)
  })
}

function openConnectionDetail(row) {
  detailConnection.value = row
  connectionDetailOpen.value = true
  nextTick(() => {
    connectionDetailBody.value
      ?.closest('[data-drawer-panel]')
      ?.querySelector('[data-drawer-header] > button')
      ?.focus()
  })
}

function canEditConnection(row) {
  return !readonly.value && Boolean(connectionSchema(row.plugin_key))
}

function openConnectionCard(row) {
  if (!startEdit(row)) openConnectionDetail(row)
}

async function viewEditedConnectionDetails() {
  const row = editedConnection.value
  if (
    !row ||
    !drawerOpen.value ||
    loading.value ||
    saving.value ||
    deleting.value
  )
    return
  editorSuspended.value = true
  await nextTick()
  // Let the editor restore focus to the card before opening another drawer.
  await nextTick()
  if (drawerOpen.value && editorSuspended.value) openConnectionDetail(row)
}

function closeConnectionDetail() {
  connectionDetailOpen.value = false
  detailConnection.value = null
  if (editorSuspended.value) {
    nextTick(async () => {
      editorSuspended.value = false
      await nextTick()
      connectionNameInput.value?.focus()
    })
  }
}

function connectionRow(uuid) {
  return connectionList.value?.querySelector(`#connection-row-${uuid}`)
}

async function editDetailConnection() {
  if (readonly.value || loading.value || saving.value || validatingUuid.value)
    return
  const row = detailConnection.value
  if (!row || !connectionSchema(row.plugin_key)) return
  const resume = editorSuspended.value && drawerOpen.value
  closeConnectionDetail()
  if (resume) return
  await nextTick()
  connectionRow(row.uuid)?.focus()
  startEdit(row)
}

function canRemoveConnection(row) {
  return (
    !!row &&
    !readonly.value &&
    !loading.value &&
    !saving.value &&
    !deleting.value &&
    !validatingUuid.value &&
    !(row.datasource_count > 0 || row.assistant_count > 0)
  )
}

function startCreate() {
  if (readonly.value || loading.value) return false
  const nextForm = defaultForm()
  if (!connectionSchema(nextForm.plugin_key)) return false
  mode.value = 'create'
  form.value = nextForm
  formFailure.value = null
  drawerOpen.value = true
  return true
}

function startEdit(row) {
  if (loading.value || saving.value || !canEditConnection(row)) return false
  const schema = connectionSchema(row.plugin_key)
  mode.value = 'edit'
  editingName.value = row.name
  const nextForm = {
    uuid: row.uuid,
    name: row.name,
    plugin_key: row.plugin_key,
    status: row.status,
    has_secret: row.has_secret,
    secret_hint: row.secret_hint
  }
  Object.entries(schema.properties).forEach(([key, field]) => {
    nextForm[key] =
      field.format === 'password'
        ? ''
        : readConnectionField(row, field.write_to)
  })
  form.value = nextForm
  formFailure.value = null
  drawerOpen.value = true
  return true
}

function closeDrawer() {
  clearSecretFields()
  drawerOpen.value = false
  editorSuspended.value = false
  formFailure.value = null
  connectionResourceCandidates.value = []
}

async function cancelEditor() {
  if (saving.value || deleting.value) return
  const uuid = connectionEditLayout.value ? form.value.uuid : ''
  closeDrawer()
  if (uuid) {
    await nextTick()
    const trigger = connectionRow(uuid) || connectionRefresh.value?.$el
    trigger?.focus()
  }
}

function updateConnectionForm(nextForm) {
  const secretChanged = nextForm.secret_value !== form.value.secret_value
  if (secretChanged) {
    connectionResourceCandidates.value = []
    const resourceKey = connectionResourceField.value?.[0]
    if (resourceKey) nextForm[resourceKey] = []
  }
  form.value = nextForm
}

async function discoverConnectionResources() {
  if (readonly.value || !connectionResourceField.value) return
  discoveringResources.value = true
  try {
    const [key, field] = connectionResourceField.value
    const result = hasFieldValue(form.value.secret_value)
      ? await previewConnectionResources({
          plugin_key: form.value.plugin_key,
          secret_value: form.value.secret_value,
          endpoint: form.value.endpoint,
          config: buildConnectionPayload().config,
          limit: 50
        })
      : await getConnectionResourceCandidates(form.value.uuid, { limit: 50 })
    connectionResourceCandidates.value =
      result.resources?.[field.resource]?.items || []
    if (!Array.isArray(form.value[key])) form.value[key] = []
  } catch (error) {
    const code = lensRequestErrorCode(error)
    const plugin = form.value.plugin_key
    showError(() =>
      datasourceAccessMessage(
        code,
        plugin,
        t,
        t('lensAdmin.connections.discoveryFailed')
      )
    )
  } finally {
    discoveringResources.value = false
  }
}

async function save(advance = false) {
  if (saving.value || !canSave.value) return
  const restoreRow = connectionEditLayout.value
  saving.value = true
  formFailure.value = null
  let validating = false
  let savedRowId = ''
  try {
    const payload = buildConnectionPayload()
    const saved =
      mode.value === 'create'
        ? await createConnection(payload)
        : await updateConnection(form.value.uuid, payload)
    Object.assign(form.value, {
      uuid: saved.uuid,
      has_secret: saved.has_secret,
      secret_hint: saved.secret_hint || ''
    })
    mode.value = 'edit'
    clearSecretFields()
    if (props.embedded && form.value.status === 'active') {
      validating = true
      await validateConnection(form.value.uuid)
    }
    showSuccess(t('lensAdmin.connections.saveSuccess'))
    if (props.embedded)
      emit('saved', {
        uuid: form.value.uuid,
        plugin_key: form.value.plugin_key,
        advance
      })
    closeDrawer()
    if (!props.embedded) {
      await load()
      if (restoreRow) savedRowId = saved.uuid
    }
  } catch (error) {
    clearSecretFields()
    const code = lensRequestErrorCode(error)
    const plugin = form.value.plugin_key
    const message = () =>
      validating
        ? t('lensAdmin.connections.validationFailedAfterSave', {
            error: datasourceAccessMessage(code, plugin, t)
          })
        : datasourceAccessMessage(
            code,
            plugin,
            t,
            t('lensAdmin.connections.saveFailed')
          )
    formFailure.value = message
    if (compactConnectionLayout.value) {
      await nextTick()
      connectionFormErrorAlert.value?.focus()
    } else showError(message)
  } finally {
    saving.value = false
    if (savedRowId) {
      await nextTick()
      const trigger = connectionRow(savedRowId) || connectionRefresh.value?.$el
      trigger?.focus()
    }
  }
}

async function toggleDetailConnectionStatus() {
  const row = detailConnection.value
  if (
    readonly.value ||
    loading.value ||
    saving.value ||
    validatingUuid.value ||
    !row
  )
    return
  saving.value = true
  try {
    const nextStatus = row.status === 'active' ? 'disabled' : 'active'
    await updateConnection(row.uuid, {
      status: nextStatus
    })
    showSuccess(
      row.status === 'active'
        ? t('lensAdmin.connections.paused')
        : t('lensAdmin.connections.resumed')
    )
    row.status = nextStatus
    if (drawerOpen.value && form.value.uuid === row.uuid)
      form.value.status = nextStatus
    await load()
  } catch (error) {
    const code = lensRequestErrorCode(error)
    showError(() =>
      datasourceAccessMessage(
        code,
        row.plugin_key,
        t,
        t('lensAdmin.connections.saveFailed')
      )
    )
  } finally {
    saving.value = false
  }
}

async function validateRow(row) {
  if (
    readonly.value ||
    loading.value ||
    saving.value ||
    validatingUuid.value ||
    row?.status !== 'active' ||
    !connectionSchema(row.plugin_key)
  )
    return
  const updatedAt = row.updated_at
  validatingUuid.value = row.uuid
  try {
    await validateConnection(row.uuid)
    const hasDatasource = connectionHasDatasource(row.plugin_key)
    const count = hasDatasource
      ? resourceItemCount((await getConnectionResources(row.uuid)).resources)
      : 0
    validationResults.value[row.uuid] = {
      ok: true,
      updatedAt,
      hasDatasource,
      count
    }
  } catch (error) {
    validationResults.value[row.uuid] = {
      ok: false,
      updatedAt,
      failure: lensRequestErrorCode(error)
    }
  } finally {
    validatingUuid.value = ''
  }
}

function connectionValidation(row) {
  const result = validationResults.value[row?.uuid]
  if (
    row?.status !== 'active' ||
    !result ||
    result.updatedAt !== row.updated_at
  )
    return null

  const message = result.ok
    ? t(
        result.hasDatasource
          ? 'lensAdmin.connections.validationSuccess'
          : 'lensAdmin.connections.validationSuccessNoResources',
        { count: result.count }
      )
    : datasourceAccessMessage(result.failure, row.plugin_key, t)
  return { ok: result.ok, message }
}

function handlePluginChange(pluginKey) {
  if (!connectionSchema(pluginKey)) return
  form.value = {
    uuid: form.value.uuid,
    name: form.value.name,
    plugin_key: pluginKey,
    status: form.value.status,
    has_secret: false,
    secret_hint: '',
    ...manifestDefaults(pluginKey)
  }
}

function manifestDefaults(pluginKey) {
  const schema = pluginManifests.value[pluginKey]?.connection_schema
  return Object.fromEntries(
    Object.entries(schema?.properties || {}).map(([key, field]) => [
      key,
      field.default ?? (field.type === 'array' ? [] : '')
    ])
  )
}

function readConnectionField(row, writeTo) {
  if (!writeTo) return ''
  return writeTo.split('.').reduce((value, key) => value?.[key], row) ?? ''
}

function buildConnectionPayload() {
  const payload = {
    name: form.value.name.trim(),
    plugin_key: form.value.plugin_key,
    config: {},
    allowed_scope: {},
    status: form.value.status
  }
  const fields = manifest.value?.connection_schema?.properties || {}
  Object.entries(fields).forEach(([key, field]) => {
    const value = form.value[key]
    if (field.format === 'password' && !hasFieldValue(value)) return
    writeConnectionField(payload, field.write_to, value)
  })
  return payload
}

function clearSecretFields() {
  const fields = manifest.value?.connection_schema?.properties || {}
  Object.entries(fields).forEach(([key, field]) => {
    if (field.format === 'password') form.value[key] = ''
  })
}

function writeConnectionField(payload, writeTo, value) {
  if (!writeTo) return
  const [section, key] = writeTo.split('.')
  if (key) payload[section][key] = value
  else payload[section] = value
}

function resourceItemCount(resources) {
  return Object.values(resources || {}).reduce(
    (total, collection) =>
      total + (Array.isArray(collection?.items) ? collection.items.length : 0),
    0
  )
}

function requestRemoveRow(row) {
  if (canRemoveConnection(row)) deleteTarget.value = row
}

async function confirmRemoveRow() {
  const row = deleteTarget.value
  if (readonly.value || deleting.value || !row) return
  deleting.value = true
  try {
    await deleteConnection(row.uuid)
    showSuccess(t('lensAdmin.connections.deleteSuccess'))
    if (drawerOpen.value && form.value.uuid === row.uuid) closeDrawer()
    if (detailConnection.value?.uuid === row.uuid) closeConnectionDetail()
    deleteTarget.value = null
    await load()
  } catch (error) {
    const code = lensRequestErrorCode(error)
    showError(() =>
      datasourceAccessMessage(
        code,
        row.plugin_key,
        t,
        t('lensAdmin.connections.deleteFailed')
      )
    )
  } finally {
    deleting.value = false
  }
  if (!deleteTarget.value) {
    await nextTick()
    connectionRefresh.value?.$el?.focus()
  }
}

watch(drawerOpen, (visible, previous) => {
  if (props.embedded && previous && !visible) {
    emit(
      'close',
      props.marketplaceLayout && form.value.uuid ? { saved: true } : undefined
    )
  }
})
onMounted(async () => {
  const loaded = await load()
  if (props.embedded) {
    if (!loaded || readonly.value) return emit('close')
    if (props.initialConnectionUuid) {
      const row = connections.value.find(
        (connection) => connection.uuid === props.initialConnectionUuid
      )
      if (!row) {
        showError(t('lensAdmin.connections.loadFailed'))
        return emit('close')
      }
      if (startEdit(row)) return
    } else if (startCreate()) return
    showError(t('catalog.connectorFieldsLoadFailed'))
    emit('close')
  }
})
onBeforeUnmount(() => {
  loadRequestId++
  revokePluginIconUrls(pluginIconUrls.value)
})
</script>

<style scoped>
.connections-header {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 12px;
}
.connections-header > .admin-page-heading {
  grid-area: 1 / 1;
}
.connections-header > .catalog-header-actions {
  position: static;
  display: flex;
  grid-area: 1 / 2;
  height: 0;
  align-items: center;
  align-self: center;
}
.connections-header:has(.connections-market-hint) > .admin-page-heading {
  grid-column: 1 / -1;
}
.connections-header:has(.connections-market-hint) > .catalog-header-actions {
  grid-row: 2;
}
.connections-header .catalog-header-actions > button {
  width: 34px;
  height: 34px;
  min-width: 34px;
  padding: 0;
}
.connections-view-toolbar .catalog-segments button {
  gap: 10px;
  padding-inline: 14px;
}
.connections-view-toolbar .catalog-segments small {
  font-family: monospace;
}
.connections-page > .catalog-grid {
  margin-top: 18px;
}
.connections-market-link {
  text-decoration: underline;
  text-underline-offset: 2px;
}
.connections-market-hint {
  grid-area: 2 / 1;
  color: var(--sl-text-subtle);
  font-size: 11.5px;
  line-height: 1.5;
}
.connections-header .connections-market-link {
  font: inherit;
}
.connection-catalog-row .connection-row-side {
  gap: 6px 8px;
}
.connection-catalog-row .connection-use-tag {
  display: inline-flex;
  align-items: center;
  min-height: 22px;
  padding: 2px 10px;
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.25;
}
.connection-catalog-row .connection-row-status {
  gap: 6px;
  color: var(--sl-text-secondary);
  font-size: 13.5px;
  font-weight: 500;
  line-height: 1;
}
.connection-catalog-row .connection-row-status::before {
  flex: none;
  width: 7px;
  height: 7px;
}
.connections-toolbar > * {
  min-width: 0;
}
.connection-manifest-notice {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  margin-bottom: 12px;
  border: 1px solid var(--sl-border-default);
  border-radius: 10px;
  padding: 8px 12px;
  color: var(--sl-text-muted);
  font-size: 12.5px;
}
.connection-list-empty {
  display: flex;
  align-items: center;
  flex-direction: column;
  gap: 11px;
  padding: 28px 16px;
  text-align: center;
}
.connection-list-empty-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 50%;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-subtle);
}
.connection-list-empty h2 {
  color: var(--sl-text-primary);
  font-size: 15px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -0.015em;
}
.connection-list-empty p {
  max-width: 70ch;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
}
.connection-empty-link {
  display: inline-flex;
  align-items: center;
  margin-top: 4px;
  line-height: 1.57;
}
.connections-header + .connection-list-empty {
  margin-top: 16px;
}
@media (min-width: 821px) {
  .connections-header + .connections-view-toolbar {
    margin-top: 10px;
  }
  .connections-header > .admin-page-heading {
    min-height: 26px;
  }
}
@media (max-width: 520px), (min-width: 821px) and (max-width: 1100px) {
  .connection-catalog-row {
    display: grid;
    grid-template-columns: 46px minmax(0, 1fr);
    gap: 6px 14px;
  }
  .connection-row-side {
    grid-column: 2;
    justify-content: flex-start;
    margin-left: 0;
  }
}
@media (max-width: 520px), (min-width: 1024px) and (max-width: 1100px) {
  .connection-catalog-row {
    row-gap: 3px;
    padding-block: 10px;
  }
  .connection-catalog-row .connection-use-tag {
    min-height: 20px;
    padding-inline: 8px;
    font-size: 11.5px;
  }
}
@media (min-width: 821px) and (max-width: 1100px) {
  .connection-row-side {
    grid-column: 1 / -1;
  }
}
@media (min-width: 521px) and (max-width: 820px) {
  .connection-catalog-row {
    flex-wrap: nowrap;
  }
  .connection-row-side {
    max-width: 42%;
    margin-left: 0;
  }
}
@media (max-width: 820px) {
  .connections-page > .catalog-grid {
    margin-top: -4px;
  }
  .connections-header + :is(.connections-view-toolbar, .connection-list-empty) {
    margin-top: -8px;
  }
  .connections-toolbar {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .connection-toolbar-input {
    grid-column: 1 / -1;
  }
}
@media (max-width: 820px), (pointer: coarse) {
  .connections-header .catalog-header-actions > button {
    width: 44px;
    height: 44px;
    min-width: 44px;
  }
  .connections-page .connections-market-link,
  .connection-list-empty > button {
    display: inline-flex;
    min-height: 44px;
    align-items: center;
  }
  .connections-view-toolbar
    :is(.catalog-segments button, .connections-filter-toggle) {
    min-height: 44px;
  }
}
@media (max-width: 390px) {
  .connections-view-toolbar .catalog-segments button {
    gap: 6px;
    padding-inline: 10px;
  }
}
</style>

<style>
.connection-form-input {
  @apply w-full rounded-lg border border-line bg-surface px-3 py-2.5 text-sm
    text-ink-900 shadow-sm transition-colors placeholder:text-ink-400
    hover:border-ink-300 focus:border-brand-500 focus:outline-none
    focus:ring-2 focus:ring-brand-500/20 disabled:cursor-not-allowed
    disabled:bg-surface-sunken disabled:text-ink-500;
}

.connection-toolbar-input {
  @apply w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm
    text-ink-900 shadow-sm transition-colors placeholder:text-ink-400
    hover:border-ink-300 focus:border-brand-500 focus:outline-none
    focus:ring-2 focus:ring-brand-500/20;
  height: var(--sl-dropdown-height);
  padding-block: 0;
}

.connection-compact-drawer[data-drawer-panel] {
  --sl-form-bg: var(--sl-bg-surface);
  max-width: 860px;
  border-radius: 0;
}
.connection-compact-drawer [data-drawer-header] {
  align-items: flex-start;
  gap: 10px;
  padding: 14px 18px;
}
.connection-compact-drawer [data-drawer-header] h2 {
  color: var(--sl-text-primary);
  font-size: 16px;
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: -0.015em;
}
.connection-compact-drawer [data-drawer-header] :is(h2, p) {
  overflow-wrap: anywhere;
  white-space: normal;
}
.connection-compact-drawer [data-drawer-header] p {
  margin-top: 4px;
  color: var(--sl-text-subtle);
  font:
    400 11px/1.3 ui-monospace,
    monospace;
}
.connection-compact-drawer [data-drawer-header] button {
  display: grid;
  width: 30px;
  height: 30px;
  margin-left: 0;
  padding: 0;
  place-items: center;
}
.connection-compact-drawer [data-drawer-header] button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}
.connection-compact-drawer [data-drawer-header] .connection-edit-details {
  width: 34px;
  height: 34px;
  min-width: 34px;
}
.connection-compact-drawer [data-drawer-body] {
  padding: 16px 18px;
}
.connection-compact-drawer .connection-form-lead.connection-edit-lead {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid rgb(var(--sl-connection-info-rgb) / 0.22);
  border-radius: 8px;
  background: #e8f0fd;
  color: rgb(var(--sl-connection-info-rgb));
  font-size: 12.5px;
  line-height: 1.55;
  --sl-connection-info-rgb: 59 120 216;
}
:root[data-theme='dark']
  .connection-compact-drawer
  .connection-form-lead.connection-edit-lead {
  --sl-connection-info-rgb: 127 176 245;
  background: rgb(var(--sl-connection-info-rgb) / 0.14);
}
.connection-edit-lead svg {
  margin-top: 2px;
  flex: none;
}
.connection-compact-drawer .connection-form-layout {
  grid-template-columns: minmax(0, 1fr);
  margin-top: 16px;
}
.connection-compact-drawer .connection-form-layout aside {
  position: static;
  max-height: none;
}
.connection-compact-drawer :is(.connection-basic, .connection-access) {
  padding: 0;
  border: 0;
  background: transparent;
}
.connection-compact-drawer .connection-access {
  margin-top: 14px;
}
.connection-compact-drawer .connection-name-row {
  grid-template-columns: minmax(0, 1fr);
}
.connection-compact-drawer
  :is(
    .connection-name-row label > span,
    .connection-manifest-fields > div > label
  ) {
  color: var(--sl-text-secondary);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
}
.connection-compact-drawer
  .connection-manifest-fields
  > div.space-y-1
  > label
  + * {
  margin-top: 6px;
}
.connection-compact-drawer .connection-form-input {
  height: 34px;
  min-width: 0;
  padding: 0 10px;
  border-color: var(--sl-border-strong);
  background: var(--sl-form-bg);
  font-size: 13px;
}
.connection-compact-drawer .connection-form-input:focus-visible {
  border-color: var(--sl-accent);
}
.connection-compact-drawer .manifest-resource-entry {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
}
.connection-compact-drawer .manifest-resource-entry > * {
  grid-area: 1 / 1;
}
.connection-compact-drawer .manifest-resource-entry input {
  align-self: center;
  padding-inline-end: var(--sl-dropdown-height);
}
.connection-compact-drawer .manifest-resource-entry button {
  z-index: 1;
  display: grid;
  width: var(--sl-dropdown-height);
  height: var(--sl-dropdown-height);
  place-items: center;
  align-self: center;
  justify-self: end;
  padding: 0;
  border-color: transparent;
  color: var(--sl-text-secondary);
}
.connection-compact-drawer
  .manifest-resource-entry
  button:not(:disabled):hover {
  color: var(--sl-accent);
}
.connection-compact-drawer .manifest-resource-entry button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -3px;
}
.connection-compact-drawer .manifest-resource-search {
  height: var(--sl-dropdown-height);
  padding-block: 0;
}
.connection-compact-drawer .manifest-field-description {
  font-size: 11.5px;
  line-height: 1.5;
}
.connection-compact-drawer .connection-discover-resources {
  height: var(--sl-dropdown-height);
  min-height: var(--sl-dropdown-height);
}
.connection-edit-validation {
  display: flex;
  min-width: 0;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.connection-compact-drawer[data-drawer-panel]
  .connection-edit-validation
  [data-ui-button] {
  min-height: var(--sl-dropdown-height);
}
.connection-validation-banner {
  --connection-validation-color: rgb(var(--sl-error-rgb, 220 38 38));
  display: flex;
  width: 100%;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid
    color-mix(in srgb, var(--connection-validation-color) 22%, transparent);
  border-radius: 8px;
  background: color-mix(
    in srgb,
    var(--connection-validation-color) 12%,
    transparent
  );
  color: color-mix(
    in srgb,
    var(--connection-validation-color) 72%,
    var(--sl-text-primary)
  );
  font-size: 12.5px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}
.connection-validation-banner.is-success {
  --connection-validation-color: var(--sl-success);
}
.connection-validation-banner svg {
  margin-top: 2px;
  flex: none;
}
.connection-edit-section-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  color: var(--sl-text-subtle);
  font: 600 10px / 1 var(--sl-font-mono, monospace);
  letter-spacing: 0.09em;
  text-transform: uppercase;
}
.connection-edit-section-title::after {
  height: 1px;
  flex: 1;
  background: var(--sl-border-default);
  content: '';
}
.connection-edit-usage {
  color: var(--sl-text-secondary);
  font-size: 12px;
}
.connection-edit-usage dl > div {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: baseline;
  gap: 6px 8px;
  padding: 10px 0;
}
.connection-edit-usage dl > div + div {
  border-top: 1px solid var(--sl-border-default);
}
.connection-edit-usage dt {
  font-weight: 600;
}
.connection-usage-items {
  grid-column: 1 / -1;
}
.connection-usage-items ul {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.connection-usage-items li {
  max-width: 100%;
  padding: 3px 8px;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
  overflow-wrap: anywhere;
}
.connection-edit-guide > summary {
  min-height: var(--sl-dropdown-height);
  line-height: 1.3;
}
.connection-edit-guide > summary:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}
.connection-compact-drawer [data-drawer-footer] {
  padding: 12px 18px;
  background: var(--sl-bg-surface);
}
.connection-compact-drawer .connection-form-actions {
  justify-content: space-between;
}
.connection-compact-drawer .connection-edit-actions {
  justify-content: flex-start;
}
.connection-compact-drawer .connection-edit-actions [data-variant='primary'] {
  min-width: 92.5px;
}
.connection-compact-drawer .connection-form-actions [data-ui-button] {
  height: 34px;
  min-height: 34px;
  padding-inline: 14px;
  border-radius: 8px;
  font-size: 12.5px;
}
.connection-edit-error {
  margin-bottom: 8px;
  color: rgb(var(--sl-error-rgb));
  font-size: 12.5px;
  overflow-wrap: anywhere;
}
@media (min-width: 821px) {
  .connection-compact-drawer[data-drawer-panel] {
    border-inline-start: 1px solid var(--sl-border-default);
  }
}
@media (max-width: 820px) {
  .connection-compact-drawer [data-drawer-header] {
    padding: 12px;
  }
  .connection-compact-drawer [data-drawer-body] {
    padding: 14px 12px;
  }
  .connection-compact-drawer [data-drawer-body]::-webkit-scrollbar {
    width: 8px;
  }
  .connection-compact-drawer [data-drawer-body]::-webkit-scrollbar-thumb {
    border-radius: 4px;
    background: var(--sl-border-strong);
  }
  .connection-compact-drawer [data-drawer-footer] {
    padding: 5px 12px;
  }
  .connection-compact-drawer .connection-form-input {
    height: 42px;
  }
  .connection-compact-drawer .manifest-resource-entry button {
    margin-block: -1px;
  }
  .connection-compact-drawer .connection-form-actions [data-ui-button] {
    flex: 1;
  }
  .connection-compact-drawer .connection-edit-actions [data-ui-button] {
    min-width: 0;
  }
}
@media (max-width: 400px) {
  .connection-compact-drawer .connection-plugin-version {
    display: block;
  }
  .connection-compact-drawer .connection-version-separator {
    display: none;
  }
}
@media (max-width: 820px), (pointer: coarse) {
  .connection-compact-drawer
    [data-drawer-header]
    :is(button, .connection-edit-details) {
    width: 44px;
    height: 44px;
    min-width: 44px;
  }
  .connection-compact-drawer
    [data-drawer-header]
    > :is(button, div:has(.connection-edit-details)) {
    margin-block: -3px;
  }
  .connection-compact-drawer .connection-form-actions [data-ui-button] {
    min-height: 44px;
  }
}
</style>
