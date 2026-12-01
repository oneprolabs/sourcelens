import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'

import { computed, ref } from 'vue'

import { requestNativeNotificationPermission } from '../src/utils/answerCompletionNotifications.js'

async function notificationSettings(component, scope, exposed) {
  const source = await readFile(
    new URL(`../src/components/settings/${component}.vue`, import.meta.url),
    'utf8'
  )
  const script = source
    .match(/<script setup>([\s\S]*?)<\/script>/)[1]
    .replace(/^import .*$/gm, '')
  return new Function(
    ...Object.keys(scope),
    `${script}\nreturn { ${exposed} }`
  )(...Object.values(scope))
}

test('changing browser notification preference waits for permission and ignores repeated activation', async () => {
  const preferences = {
    nativeBrowserNotifications: false,
    setNativeBrowserNotifications(enabled) {
      this.nativeBrowserNotifications = enabled
    }
  }
  let requests = 0
  let answer
  const browser = {
    Notification: {
      permission: 'default',
      requestPermission() {
        requests++
        return new Promise((resolve) => {
          answer = resolve
        })
      }
    }
  }
  const { toggleNativeBrowserNotifications } = await notificationSettings(
    'AnswerNotificationSettings',
    {
      ref,
      useI18n: () => ({}),
      usePreferencesStore: () => preferences,
      window: browser,
      requestNativeNotificationPermission
    },
    'toggleNativeBrowserNotifications'
  )

  const opening = toggleNativeBrowserNotifications()
  await toggleNativeBrowserNotifications()
  assert.equal(requests, 1)
  assert.equal(preferences.nativeBrowserNotifications, false)
  answer('granted')
  await opening
  assert.equal(preferences.nativeBrowserNotifications, true)

  await toggleNativeBrowserNotifications()
  assert.equal(requests, 1)
  assert.equal(preferences.nativeBrowserNotifications, false)
})

test('refresh or another toggle cannot race a pending alert subscription write', async () => {
  const rule = { uuid: 'rule-1', name: 'Published rule' }
  let reads = 0
  let writes = 0
  let commit
  const { load, toggle, subscribed } = await notificationSettings(
    'AlertSubscriptionSettings',
    {
      computed,
      ref,
      onMounted() {},
      useI18n: () => ({}),
      personalAlertsApi: {
        async rules() {
          reads++
          return [rule]
        },
        async subscriptions() {
          return []
        },
        subscribe(ruleUuid) {
          writes++
          return new Promise((resolve) => {
            commit = () =>
              resolve({ uuid: 'subscription', rule_uuid: ruleUuid })
          })
        }
      }
    },
    'load, toggle, subscribed'
  )

  await load()
  const write = toggle(rule)
  await Promise.all([load(), toggle(rule), toggle({ uuid: 'other-rule' })])
  assert.equal(reads, 1)
  assert.equal(writes, 1)
  assert.equal(subscribed(rule), undefined)
  commit()
  await write
  assert.equal(subscribed(rule).uuid, 'subscription')
})
