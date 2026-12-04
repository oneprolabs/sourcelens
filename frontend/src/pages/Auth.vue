<template>
  <div class="auth-page">
    <div class="auth-language"><LanguageSwitcher /></div>
    <div class="auth-shell">
      <aside class="auth-side" aria-labelledby="auth-side-title">
        <img
          class="auth-brand"
          src="/brand/logo_with_text_dark_transparent.png"
          alt="SourceLens"
        />
        <div>
          <h2 id="auth-side-title">{{ t('auth.hero.title') }}</h2>
          <p>{{ t('auth.hero.description') }}</p>
        </div>
        <ul class="auth-features">
          <li v-for="feature in authFeatures" :key="feature">
            <component
              :is="featureIcon(feature)"
              class="auth-feature-icon"
              aria-hidden="true"
            />
            <span>{{ t(`auth.hero.features.${feature}`) }}</span>
          </li>
        </ul>
      </aside>
      <main class="auth-main" :class="{ 'auth-main-forgot': forgotMode }">
        <div class="auth-card">
          <h1 v-if="!forgotMode">
            {{
              t(
                mode === 'register'
                  ? 'auth.registration.title'
                  : 'auth.welcomeBack'
              )
            }}
          </h1>
          <div
            v-if="oauthFailed && !forgotMode"
            class="auth-login-error"
            role="alert"
          >
            {{ t('auth.oauth.signInFailed') }}
          </div>
          <div
            v-else-if="sessionExpired && !forgotMode"
            class="auth-session-expired"
            role="status"
          >
            <Clock3 :size="16" aria-hidden="true" />
            <span
              ><strong>{{ t('auth.sessionExpiredTitle') }}</strong
              >{{
                t(
                  safeLoginTarget(route.query.next)
                    ? 'auth.sessionExpiredDetail'
                    : 'auth.sessionExpiredNoTargetDetail'
                )
              }}</span
            >
          </div>
          <ForgotPasswordForm
            v-if="recoveryEntry"
            page-layout
            @back="router.replace('/login')"
          />
          <LoginForm
            v-else
            page-layout
            :registration-mode="registrationMode"
            @success="redirectAfterLogin"
            @mode-change="mode = $event"
          />
        </div>
      </main>
    </div>
  </div>
</template>

<script setup>
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { computed, onMounted, ref } from 'vue'
import { Activity, Clock3, Database, Shield } from '@lucide/vue'
import { useUserStore } from '@/store/user'
import { authApi } from '@/api/auth'
import LanguageSwitcher from '@/components/ui/LanguageSwitcher.vue'
import ForgotPasswordForm from '@/components/auth/ForgotPasswordForm.vue'
import LoginForm from '@/components/auth/LoginForm.vue'
import { safeLoginTarget } from '@/utils/authRedirect'

const authFeatures = ['evidence', 'integrations', 'observable']
const featureIcons = {
  evidence: Shield,
  integrations: Database,
  observable: Activity
}
const featureIcon = (feature) => featureIcons[feature]

const { t } = useI18n()
const router = useRouter()
const route = useRoute()
const userStore = useUserStore()
const oauthFailed = computed(() => route.query.oauthFailed === '1')
const sessionExpired = computed(() => route.query.expired === '1')
const mode = ref('password')
const registrationMode = ref(null)
onMounted(async () => {
  try {
    registrationMode.value = await authApi.getRegistrationMode()
  } catch {
    registrationMode.value = null
  }
})
const recoveryEntry = computed(() => route.query.recover === '1')
const forgotMode = computed(
  () => recoveryEntry.value || mode.value === 'forgot'
)

const redirectAfterLogin = async () => {
  const next = route.query.next
  const safeTarget = safeLoginTarget(next)
  if (safeTarget) {
    await navigate(safeTarget)
    return
  }
  // Every authenticated user lands on '/', where Home resolves a default
  // assistant and enters chat (or shows a role-aware empty state).
  await navigate(userStore.getUserLandingPath())
}

const navigate = async (target) => {
  try {
    await router.replace(target)
  } catch (navigationError) {
    console.error('Navigation error:', navigationError)
  }
}
</script>

<style scoped>
.auth-page {
  --auth-form-surface: #fff;
  --auth-form-border: #dcdce1;
  --auth-form-text: #17181c;
  --auth-form-secondary: #43454c;
  --auth-form-muted: #6b6e77;
  --auth-form-error: #d4503f;
  --auth-form-accent: #6384f4;
  --auth-form-link: #4a68d8;
  --auth-form-accent-fill: linear-gradient(180deg, #7c99f8 0%, #6384f4 100%);
  --auth-form-on-accent: #fff;
  --auth-form-button-shadow: 0 1px 2px rgb(99 132 244 / 25%);
  position: relative;
  min-height: 100vh;
  background: #f3f3f5;
  color: var(--auth-form-text);
}
.auth-language {
  position: absolute;
  top: 16px;
  right: 20px;
  z-index: 2;
}
.auth-shell {
  display: grid;
  min-height: 100vh;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
}
.auth-side {
  display: flex;
  position: relative;
  flex-direction: column;
  justify-content: space-between;
  overflow: hidden;
  padding: 40px 48px;
  background: #1f2b6b;
  color: #fff;
}
.auth-side::before {
  content: '';
  position: absolute;
  top: -140px;
  right: -180px;
  width: 520px;
  height: 520px;
  border-radius: 50%;
  background: radial-gradient(circle, rgb(43 78 230 / 70%), transparent 65%);
}
.auth-brand {
  position: relative;
  width: 123px;
  height: auto;
  z-index: 1;
}
.auth-side h2,
.auth-side p,
.auth-features {
  position: relative;
  z-index: 1;
}
.auth-side h2 {
  max-width: 14ch;
  margin: 0 0 14px;
  font-size: 34px;
  font-weight: 700;
  line-height: 1.25;
  letter-spacing: -0.035em;
}
.auth-side p {
  max-width: 44ch;
  margin: 0;
  color: #b9d1ff;
  font-size: 14px;
  line-height: 1.8;
}
.auth-features {
  display: grid;
  gap: 12px;
  margin: 0;
  padding: 0;
  color: #d9e7ff;
  font-size: 13px;
  font-weight: 500;
  list-style: none;
}
.auth-features li {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}
.auth-feature-icon {
  width: 15px;
  height: 15px;
  flex: none;
  color: #93b4ff;
}
.auth-main {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 32px 24px;
}
.auth-card {
  display: flex;
  width: 100%;
  max-width: 380px;
  flex-direction: column;
  gap: 16px;
}
.auth-main:not(.auth-main-forgot) .auth-card {
  font-family:
    Inter,
    'SF Pro Text',
    -apple-system,
    BlinkMacSystemFont,
    'PingFang SC',
    'HarmonyOS Sans SC',
    'Microsoft YaHei UI',
    'Microsoft YaHei',
    'Noto Sans SC',
    system-ui,
    sans-serif;
}
.auth-card h1 {
  margin: 0;
  font-size: 24px;
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: -0.028em;
}
:deep(.auth-mode-tabs) {
  display: flex;
  height: 36px;
  overflow: hidden;
  border-radius: 999px;
  background: #ececf0;
}
:deep(.auth-mode-tabs button) {
  display: grid;
  min-width: 0;
  flex: 1 1 0;
  place-items: center;
  border: 3px solid transparent;
  border-radius: 999px;
  color: var(--auth-form-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
}
:deep(.auth-mode-tabs button:first-child) {
  border-inline-end-width: 1px;
}
:deep(.auth-mode-tabs button:last-child) {
  border-inline-start-width: 1px;
}
:deep(.auth-mode-tabs button.active) {
  background: var(--auth-form-accent-fill) padding-box;
  color: var(--auth-form-on-accent);
  font-weight: 600;
}
:deep(.auth-mode-tabs button:focus-visible),
:deep(.auth-password-toggle:focus-visible),
:deep(.auth-page-footer button:focus-visible) {
  outline: 2px solid #6384f4;
  outline-offset: -2px;
}
:global([data-theme='dark'] .auth-mode-tabs) {
  background: #2c2e35;
}
.auth-login-error,
:deep(.auth-login-error) {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid rgb(212 80 63 / 22%);
  border-radius: 14px;
  background: #fdeceb;
  color: #d4503f;
  font-size: 12.5px;
  line-height: 1.55;
}
.auth-session-expired {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid rgb(59 120 216 / 22%);
  border-radius: 14px;
  background: #e8f0fd;
  color: #3b78d8;
  font-size: 12.5px;
  line-height: 19.375px;
}
.auth-session-expired svg {
  flex: none;
  margin-top: 2px;
}
.auth-session-expired strong {
  font-weight: 600;
}
:global([data-theme='dark'] .auth-session-expired) {
  border-color: rgb(127 176 245 / 22%);
  background: rgb(127 176 245 / 14%);
  color: #7fb0f5;
}
:deep(.auth-login-error svg) {
  flex: none;
  margin-top: 2px;
}
:deep(.auth-login-error:has(button)) {
  align-items: center;
}
:deep(.auth-login-error:has(button) svg) {
  margin-top: 0;
}
:deep(.auth-login-error span) {
  min-width: 0;
  flex: 1;
}
:deep(.auth-login-error button) {
  flex: none;
  color: inherit;
  font-weight: 600;
  text-decoration: underline;
  text-underline-offset: 2px;
}
:global([data-theme='dark'] .auth-login-error) {
  border-color: rgb(242 128 111 / 22%);
  background: rgb(242 128 111 / 14%);
  color: #f2806f;
}
:deep(.auth-password-toggle) {
  position: absolute;
  inset-inline-end: 4px;
  display: grid;
  width: 28px;
  height: 28px;
  place-items: center;
  border-radius: 5px;
  color: var(--auth-form-muted);
  pointer-events: auto;
}
:deep(.auth-page-form [data-ui-button][data-variant='primary']) {
  min-height: 46px;
  padding-inline: 22px;
  border: 1px solid transparent;
  border-radius: 999px;
  background: var(--auth-form-accent-fill);
  color: var(--auth-form-on-accent);
  font-weight: 600;
  line-height: 1;
  box-shadow: var(--auth-form-button-shadow);
}
:deep(.auth-code-page) {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
:deep(:is(.auth-password-form, .auth-code-page) label) {
  color: var(--auth-form-secondary);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
}
:deep(:is(.auth-password-form, .auth-code-page) label span) {
  display: none;
}
:deep(:is(.auth-password-form, .auth-code-page) label + .relative) {
  margin-top: 6px;
}
:deep(:is(.auth-password-form, .auth-code-page) input) {
  --sl-form-bg: var(--auth-form-surface);
  --sl-form-text: var(--auth-form-text);
  min-height: 34px;
  padding: 0 10px;
  border-color: var(--auth-form-border);
  border-radius: 12px;
  font-size: 13px;
  line-height: 1;
}
:deep(.auth-password-field input) {
  padding-inline-end: 36px;
}
:deep(:is(.auth-password-form, .auth-code-page) input:not(:focus)) {
  box-shadow: none;
}
:deep(:is(.auth-password-form, .auth-code-page) input:focus) {
  border-color: var(--auth-form-accent);
}
:deep(:is(.auth-password-form, .auth-code-page) input[aria-invalid='true']) {
  border-color: var(--auth-form-error);
}
:deep(.auth-code-page input[name='one-time-code']) {
  font-family: var(--sl-font-mono, ui-monospace, monospace);
  font-size: 12px;
}
:deep(.auth-code-fields) {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: end;
  gap: 6px 8px;
}
:deep(.auth-code-resend) {
  min-height: 34px;
  padding: 0 12px;
  border: 1px solid var(--auth-form-border);
  border-radius: 999px;
  background: var(--auth-form-surface);
  color: var(--auth-form-secondary);
  font-size: 12.5px;
  line-height: 1;
}
:deep(.auth-code-resend:disabled) {
  color: var(--auth-form-muted);
}
:deep(.auth-code-resend:focus-visible) {
  outline: 2px solid #6384f4;
  outline-offset: 2px;
}
:deep(.auth-code-recheck:focus-visible) {
  outline: 2px solid #6384f4;
  outline-offset: 4px;
  border-radius: 6px;
}
:deep(.auth-code-hint) {
  grid-column: 1 / -1;
  color: var(--auth-form-muted);
  font-size: 11.5px;
  line-height: 1.5;
}
:deep(.auth-forgot-page .auth-forgot-title) {
  margin: 0;
  color: #17181c;
  font-size: 24px;
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: -0.028em;
}
:deep(.auth-forgot-page .auth-forgot-description) {
  margin-top: 8px;
  color: #6b6e77;
  font-size: 13px;
  line-height: 1.5;
}
:deep(.auth-forgot-page label) {
  color: #43454c;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
}
:deep(.auth-forgot-page label + .relative) {
  margin-top: 6px;
}
:deep(.auth-forgot-page label span) {
  display: none;
}
:deep(.auth-forgot-page input) {
  --sl-form-bg: #fff;
  --sl-form-text: #17181c;
  height: 34px;
  padding: 0 10px;
  border-color: #dcdce1;
  border-radius: 12px;
  background: #fff;
  color: #17181c;
  font-size: 13px;
  line-height: 1;
}
:deep(.auth-forgot-page input:not(:focus)) {
  box-shadow: none;
}
:deep(.auth-forgot-page [data-ui-button][data-variant='primary']) {
  min-height: 46px;
  padding: 0 22px;
  border: 0;
  border-radius: 999px;
  background: linear-gradient(#7c99f8, #6384f4);
  color: #fff;
  font-weight: 600;
  line-height: 1;
  box-shadow: 0 1px 2px rgb(99 132 244 / 25%);
}
:deep(.auth-forgot-page .auth-forgot-back) {
  min-height: 36px;
  padding: 0 18px;
  color: #4a68d8;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
}
:deep(.auth-forgot-page .auth-forgot-back:focus-visible) {
  outline: 2px solid #6384f4;
  outline-offset: -2px;
}
:deep(.auth-forgot-sent) {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 11px;
  padding: 8px 0;
  text-align: center;
}
:deep(.auth-forgot-sent-icon) {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 50%;
  background: #eff3ff;
  color: #4a68d8;
}
:deep(.auth-forgot-sent h1) {
  color: #17181c;
  font-size: 15px;
  font-weight: 700;
  line-height: 21px;
  letter-spacing: -0.015em;
}
:deep(.auth-forgot-sent p) {
  max-width: 46ch;
  color: #6b6e77;
  font-size: 12.5px;
  line-height: 1.65;
}
:deep(.auth-forgot-page .auth-forgot-sent-back) {
  min-height: 46px;
  border: 1px solid #dcdce1;
  border-radius: 999px;
  background: #fff;
  color: #43454c;
  font-size: 14px;
}
:global([data-theme='dark'] .auth-forgot-page .auth-forgot-title) {
  color: #ececef;
}
:global([data-theme='dark'] .auth-forgot-page .auth-forgot-description) {
  color: #9c9fa9;
}
:global([data-theme='dark'] .auth-forgot-page label) {
  color: #c6c8cf;
}
:global([data-theme='dark'] .auth-forgot-page input) {
  --sl-form-bg: #222328;
  --sl-form-text: #ececef;
  border-color: #3a3c44;
  background: #222328;
  color: #ececef;
}
:deep(.auth-forgot-page input[aria-invalid='true']) {
  border-color: #d4503f;
}
:global([data-theme='dark'] .auth-forgot-page input[aria-invalid='true']) {
  border-color: #f2806f;
}
:global([data-theme='dark'] .auth-forgot-page .auth-forgot-back) {
  color: #aebdfb;
}
:global([data-theme='dark'] .auth-forgot-sent h1) {
  color: #ececef;
}
:global([data-theme='dark'] .auth-forgot-sent p) {
  color: #9c9fa9;
}
:global([data-theme='dark'] .auth-forgot-sent-icon) {
  background: rgb(132 157 247 / 15%);
  color: #aebdfb;
}
:global([data-theme='dark'] .auth-forgot-page .auth-forgot-sent-back) {
  border-color: #3a3c44;
  background: #222328;
  color: #c6c8cf;
}
:global([data-theme='dark'] .auth-page) {
  --auth-form-surface: #222328;
  --auth-form-border: #3a3c44;
  --auth-form-text: #ececef;
  --auth-form-secondary: #c6c8cf;
  --auth-form-muted: #9c9fa9;
  --auth-form-error: #f2806f;
  --auth-form-accent: #849df7;
  --auth-form-link: #aebdfb;
  --auth-form-accent-fill: #849df7;
  --auth-form-on-accent: #0f1530;
  --auth-form-button-shadow: none;
  background: #1b1c20;
}
:global(
  [data-theme='dark'] .auth-forgot-page [data-ui-button][data-variant='primary']
) {
  background: #849df7;
  color: #0f1530;
  box-shadow: none;
}
:deep(.auth-page-footer) {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: var(--auth-form-muted);
  font-size: 12px;
}
:deep(.auth-page-footer button) {
  min-height: 30px;
  color: var(--auth-form-link);
  font-weight: 600;
}
:deep(.auth-page-footer button:hover) {
  text-decoration: underline;
}
@media (max-width: 820px) {
  .auth-language {
    top: 12px;
    right: 12px;
  }
  .auth-shell {
    grid-template-columns: 1fr;
  }
  .auth-side {
    display: none;
  }
  .auth-main {
    align-items: flex-start;
    padding: 28px 18px;
  }
  :deep(.auth-forgot-page .auth-forgot-description) {
    font-size: 12.5px;
  }
  :deep(.auth-forgot-page input) {
    font-size: 15px;
  }
}
@media (max-width: 510px) {
  .auth-card > h1 {
    max-inline-size: calc(100% - 46px);
  }
}
@media (max-width: 480px) {
  :deep(.auth-forgot-title) {
    max-width: calc(100% - 66px);
  }
}
@media (max-width: 820px), (pointer: coarse) {
  :deep(.auth-mode-tabs) {
    height: 44px;
  }
  :deep(.auth-password-form input),
  :deep(.auth-code-page input),
  :deep(.auth-code-resend),
  :deep(.auth-forgot-page input),
  :deep(.auth-forgot-page .auth-forgot-back:not(.auth-forgot-sent-back)),
  :deep(.auth-page-footer button) {
    min-height: 44px;
  }
  :deep(:is(.auth-password-form, .auth-code-page) input[type='email']),
  :deep(.auth-password-form input[name='password']) {
    font-size: 15px;
  }
  :deep(.auth-password-toggle) {
    inset-inline-end: 0;
    width: 44px;
    height: 44px;
  }
  :deep(.auth-password-field input) {
    padding-inline-end: 50px;
  }
}
@media (max-width: 820px) and (max-height: 400px) {
  .auth-main:not(.auth-main-forgot) .auth-card {
    gap: 4px;
  }
  :deep(:is(.auth-password-form, .auth-code-page)) {
    margin-top: 4px;
  }
  :deep(.auth-password-form > :not([hidden]) ~ :not([hidden])) {
    margin-top: 4px;
  }
  :deep(.auth-code-page) {
    gap: 6px;
  }
}
</style>
