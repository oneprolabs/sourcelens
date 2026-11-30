import assert from 'node:assert/strict'
import test from 'node:test'
import { notificationTargetLabel } from '../src/admin/utils/notificationTargets.js'
import {
  alertRulePayload,
  alertApiError,
  alertDeliveryErrorMessage,
  alertEventErrorMessage,
  alertPublicationError,
  alertEventTypeLabel,
  alertEventTitle,
  alertEventSource,
  alertSubjectLabel,
  alertEvaluationModeLabel,
  alertDiagnosisModeLabel,
  alertNotificationLanguageLabel,
  alertMetricValue,
  eventsForSubject,
  defaultEventsForSubject,
  toggleAlertChannel
} from '../src/admin/pages/Alerts/alertOptions.js'

test('legacy alert metadata is localized without rendering unexpected values', () => {
  const t = (key) =>
    ({
      'alertManagement.unified.subjects.sync': 'Sincronización',
      'alertManagement.unified.terminal': 'Al finalizar',
      'alertManagement.unified.running': 'Durante la respuesta',
      'alertManagement.diagnosis.modes.direct': 'Enviar directamente',
      'alertManagement.diagnosis.modes.diagnose_first': 'Diagnosticar primero',
      'common.status.unknown': 'Desconocido'
    })[key] ?? key
  assert.equal(alertSubjectLabel('sync', t), 'Sincronización')
  assert.equal(alertEvaluationModeLabel('running', t), 'Durante la respuesta')
  assert.equal(alertEvaluationModeLabel('', t), 'Al finalizar')
  assert.equal(
    alertDiagnosisModeLabel('diagnose_first', t),
    'Diagnosticar primero'
  )
  assert.equal(alertDiagnosisModeLabel(null, t), 'Enviar directamente')
  assert.equal(alertNotificationLanguageLabel('es', t), 'Español')
  for (const value of ['PRIVATE_ALERT_URL=fixture-only', '__proto__']) {
    for (const label of [
      alertSubjectLabel,
      alertEvaluationModeLabel,
      alertDiagnosisModeLabel,
      alertNotificationLanguageLabel
    ]) {
      assert.equal(label(value, t), 'Desconocido')
    }
    assert.equal(alertMetricValue(value), null)
  }
  assert.equal(alertMetricValue(null), null)
  assert.equal(alertMetricValue(false), null)
  assert.equal(alertMetricValue([12]), null)
  assert.equal(alertMetricValue('13.25'), 13.25)
  assert.equal(alertMetricValue(0), 0)
})

test('notification titles identify business content and fall back to named resources for older records', () => {
  const t = (key) =>
    ({
      'alertManagement.unified.events.run_failed': '问答失败',
      'alertManagement.unified.events.sync_failed': '同步失败',
      'alertManagement.unified.events.message_published': '消息已发布'
    })[key]
  assert.equal(
    alertEventTitle(
      {
        subject: 'run',
        event_type: 'run_failed',
        detail: {
          question: '  请分析\n昨天的告警  ',
          assistant_name: '运维助手'
        }
      },
      t
    ),
    '请分析 昨天的告警'
  )
  assert.equal(
    alertEventTitle(
      {
        subject: 'message',
        event_type: 'message_published',
        detail: { title: '版本发布完成' }
      },
      t
    ),
    '版本发布完成'
  )
  assert.equal(
    alertEventTitle(
      {
        subject: 'sync',
        event_type: 'sync_failed',
        detail: { datasource_name: '工程知识库' }
      },
      t
    ),
    '工程知识库 · 同步失败'
  )
  assert.equal(
    alertEventTitle(
      {
        subject: 'run',
        event_type: 'run_failed',
        detail: { assistant_name: '运维助手' }
      },
      t
    ),
    '运维助手 · 问答失败'
  )
  assert.equal(alertEventTitle({ event_type: 'run_failed' }, t), '问答失败')
})

test('unknown alert identifiers never become visible labels or translation keys', () => {
  const t = (key) => {
    const labels = {
      'alertManagement.unified.events.sync_failed': 'Error de sincronización',
      'alertManagement.events.eventType': 'Tipo de evento'
    }
    assert.ok(Object.hasOwn(labels, key), `Unexpected translation key: ${key}`)
    return labels[key]
  }
  const raw = 'PRIVATE_CONNECTOR_TOKEN=fixture-value at /private/config'
  assert.equal(alertEventTypeLabel(raw, t), 'Tipo de evento')
  assert.equal(alertEventTypeLabel(raw, t, ''), '')
  assert.equal(alertEventTypeLabel('sync_failed', t), 'Error de sincronización')
  assert.equal(alertEventTitle({ event_type: raw }, t), 'Tipo de evento')
})

test('running reminders exclude terminal failures and budget termination', () => {
  const catalog = {
    run: ['run_failed', 'token_exceeded', 'run_token_limit', 'run_slow']
  }
  assert.deepEqual(eventsForSubject(catalog, 'run', 'running'), [
    'token_exceeded',
    'run_slow'
  ])
})

test('event choices follow the prototype order without dropping supported events', () => {
  const catalog = {
    run: [
      'rounds_exceeded',
      'run_partial',
      'run_timeout',
      'run_failed',
      'token_exceeded',
      'run_slow'
    ]
  }
  assert.deepEqual(eventsForSubject(catalog, 'run', 'terminal'), [
    'run_failed',
    'run_timeout',
    'token_exceeded',
    'rounds_exceeded',
    'run_slow',
    'run_partial'
  ])
})

test('switching to a message source selects its supported publication event', () => {
  assert.deepEqual(defaultEventsForSubject('message', ['message_published']), [
    'message_published'
  ])
  assert.deepEqual(defaultEventsForSubject('message', []), [])
  assert.deepEqual(
    defaultEventsForSubject('sync', [
      'sync_failed',
      'sync_partial',
      'sync_timeout'
    ]),
    ['sync_failed', 'sync_partial', 'sync_timeout']
  )
})

test('changing a subject never submits incompatible scopes or thresholds', () => {
  const body = alertRulePayload({
    subject: 'sync',
    events: ['sync_failed'],
    assistants: ['private'],
    datasources: ['source'],
    lensnodes: [],
    subscriptions: [],
    token_threshold: 200,
    rounds_threshold: 5
  })
  assert.deepEqual(body.assistants, [])
  assert.deepEqual(body.datasources, ['source'])
  assert.equal(body.token_threshold, null)
})

test('destination identities survive edits and recipients are normalized', () => {
  const body = alertRulePayload({
    subject: 'run',
    events: ['run_failed'],
    subscriptions: [
      {
        uuid: 'destination',
        channel_uuid: 'email',
        email_recipients: 'a@example.com, b@example.com\na@example.com',
        users: [1],
        groups: [2]
      }
    ]
  })
  assert.equal(body.subscriptions[0].uuid, 'destination')
  assert.deepEqual(body.subscriptions[0].email_recipients, [
    'a@example.com',
    'b@example.com'
  ])
})

test('channel cards restore destination identities and settings when reselected', () => {
  const rows = [
    {
      uuid: 'first',
      channel_uuid: 'email',
      enabled: true,
      email_recipients: 'a@example.test'
    },
    {
      uuid: 'second',
      channel_uuid: 'email',
      enabled: false,
      email_recipients: 'b@example.test'
    },
    { uuid: 'other', channel_uuid: 'webhook', enabled: true }
  ]
  const disabled = toggleAlertChannel(rows, 'email', 'zh-CN')
  assert.deepEqual(
    disabled.map((row) => row.uuid),
    ['other']
  )
  const restored = toggleAlertChannel(disabled, 'email', 'zh-CN', [
    { index: 0, row: rows[0] },
    { index: 1, row: rows[1] }
  ])
  assert.deepEqual(restored, rows)
  assert.equal(rows[0].enabled, true)
})

test('channel cards reuse a blank destination and add distinct channels without erasing settings', () => {
  const first = toggleAlertChannel(
    [{ channel_uuid: '', enabled: true, language: 'es' }],
    'email',
    'zh-CN'
  )
  assert.equal(first.length, 1)
  assert.equal(first[0].language, 'es')
  const second = toggleAlertChannel(first, 'webhook', 'zh-CN')
  assert.deepEqual(
    second.map((row) => row.channel_uuid),
    ['email', 'webhook']
  )
  assert.equal(second[1].language, 'zh-CN')
})

test('an untouched blank destination does not block a personal-only subscription', () => {
  const body = alertRulePayload({
    subject: 'run',
    events: ['run_failed'],
    personal_subscription_enabled: true,
    personal_channel_uuid: 'email',
    subscriptions: [{ channel_uuid: '', enabled: true }]
  })
  assert.deepEqual(body.subscriptions, [])
  const existing = alertRulePayload({
    subject: 'run',
    events: ['run_failed'],
    subscriptions: [{ uuid: 'existing', channel_uuid: '', enabled: false }]
  })
  assert.equal(existing.subscriptions[0].uuid, 'existing')
})

test('message topic subscriptions clear execution scopes and retain personal opt-in', () => {
  const body = alertRulePayload({
    subject: 'message',
    topic: 'release.ready',
    events: ['message_published'],
    assistants: ['assistant'],
    datasources: ['source'],
    lensnodes: ['node'],
    personal_subscription_enabled: true,
    personal_channel_uuid: 'email'
  })
  assert.equal(body.topic, 'release.ready')
  assert.deepEqual(
    [body.assistants, body.datasources, body.lensnodes],
    [[], [], []]
  )
  assert.equal(body.personal_subscription_enabled, true)
})

test('publication conflicts give local guidance without using the server message', () => {
  const error = {
    response: {
      status: 409,
      data: { detail: 'Conflict for PRIVATE_CONFIGURATION_KEY' }
    }
  }
  assert.equal(
    alertPublicationError(error, (key) => key),
    'alertManagement.messages.publishConflict'
  )
})

test('alert details map known reasons and hide unknown configuration and provider errors', () => {
  const t = (key) => key
  assert.equal(
    alertEventErrorMessage('MCP_ENVIRONMENT_REQUIRED:INTERNAL_API_KEY', t),
    'lensNodeErrors.mcpEnvironmentRequired'
  )
  assert.equal(
    alertEventErrorMessage('DATASOURCE_UNAVAILABLE:/private/workspace', t),
    'lensNodeErrors.datasourceUploadRequired'
  )
  assert.equal(
    alertEventErrorMessage('UNKNOWN_INTERNAL_ERROR:PROVIDER_ENDPOINT', t),
    'alertManagement.events.errorUnavailable'
  )
  assert.equal(
    alertDeliveryErrorMessage(
      { status: 'failed', error_message: 'Webhook rejected PRIVATE_TOKEN' },
      t
    ),
    'alertManagement.events.deliveryError'
  )
  assert.equal(
    alertDeliveryErrorMessage(
      { status: 'suppressed', destination: { deduplicated_by: 'original' } },
      t
    ),
    'alertManagement.events.deliverySkippedDuplicate'
  )
  assert.equal(
    alertApiError(new Error('INTERNAL_HOOK_URL is unset'), t),
    'alertManagement.loadFailed'
  )
})

test('diagnosis budgets and managed destination languages survive an edit', () => {
  const body = alertRulePayload({
    subject: 'processing',
    events: ['processing_failed'],
    diagnosis_mode: 'diagnose_first',
    diagnosis_timeout_seconds: '30',
    diagnosis_max_tokens: '1024',
    subscriptions: [
      {
        language: 'es',
        channel_uuid: 'email',
        email_recipients: ['a@example.test']
      }
    ]
  })
  assert.equal(body.diagnosis_mode, 'diagnose_first')
  assert.equal(body.diagnosis_timeout_seconds, 30)
  assert.equal(body.diagnosis_max_tokens, 1024)
  assert.equal(body.subscriptions[0].language, 'es')
})

test('message and running rules always use direct notification', () => {
  for (const form of [
    { subject: 'message' },
    { subject: 'run', evaluation_mode: 'running' }
  ]) {
    assert.equal(
      alertRulePayload({
        ...form,
        events: [],
        diagnosis_mode: 'diagnose_first'
      }).diagnosis_mode,
      'direct'
    )
  }
})

test('switching to an ineligible source repairs invalid hidden diagnosis fields', () => {
  for (const form of [
    { subject: 'message' },
    { subject: 'run', evaluation_mode: 'running' }
  ]) {
    const payload = alertRulePayload({
      ...form,
      events: [],
      diagnosis_timeout_seconds: '4',
      diagnosis_max_tokens: '',
      cooldown_seconds: '-1'
    })
    assert.equal(payload.cooldown_seconds, 0)
    assert.equal(payload.diagnosis_timeout_seconds, 60)
    assert.equal(payload.diagnosis_max_tokens, 2048)
  }
  const valid = alertRulePayload({
    subject: 'message',
    events: [],
    diagnosis_timeout_seconds: '42',
    diagnosis_max_tokens: '1000'
  })
  assert.equal(valid.diagnosis_timeout_seconds, 42)
  assert.equal(valid.diagnosis_max_tokens, 1000)
})

test('new exception subscriptions start with failure events and a visible channel selector', async () => {
  const { createAlertRuleForm } = await import(
    '../src/admin/pages/Alerts/alertOptions.js'
  )
  const form = createAlertRuleForm(null, 'zh-CN')
  assert.deepEqual(form.events, ['run_failed', 'run_partial', 'run_timeout'])
  assert.equal(form.personal_subscription_enabled, false)
  assert.equal(form.subscriptions.length, 1)
  assert.equal(form.subscriptions[0].channel_uuid, '')
  assert.equal(form.subscriptions[0].language, 'zh-CN')
})

test('simplified subscription edits preserve advanced settings, identities and languages', async () => {
  const { createAlertRuleForm } = await import(
    '../src/admin/pages/Alerts/alertOptions.js'
  )
  const existing = {
    uuid: 'existing-rule',
    subject: 'run',
    events: ['run_token_limit'],
    diagnosis_mode: 'notify_then_diagnose',
    personal_subscription_enabled: true,
    personal_channel_uuid: 'personal-mail',
    subscriptions: [
      {
        uuid: 'destination',
        channel_uuid: 'feishu',
        language: 'es',
        email_recipients: []
      }
    ]
  }
  const form = createAlertRuleForm(existing, 'zh-CN')
  form.events.push('run_failed')
  assert.deepEqual(existing.events, ['run_token_limit'])
  const payload = alertRulePayload(form)
  assert.equal(payload.diagnosis_mode, 'notify_then_diagnose')
  assert.equal(payload.personal_subscription_enabled, true)
  assert.equal(payload.subscriptions[0].uuid, 'destination')
  assert.equal(payload.subscriptions[0].language, 'es')
})

test('selecting search results keeps hidden selections and avoids duplicates', async () => {
  const { setAlertSelection } = await import(
    '../src/admin/pages/Alerts/alertOptions.js'
  )
  assert.deepEqual(
    setAlertSelection(['hidden', 'visible'], ['visible', 'second'], true),
    ['hidden', 'visible', 'second']
  )
  assert.deepEqual(
    setAlertSelection(
      ['hidden', 'visible', 'second'],
      ['visible', 'second'],
      false
    ),
    ['hidden']
  )
  assert.deepEqual(setAlertSelection(['hidden'], [], true), ['hidden'])
})

test('notification sources identify the initiating user and preserve publisher and legacy fallbacks', () => {
  const t = (key) =>
    ({
      'alertManagement.events.systemSource': '系统任务',
      'alertManagement.events.unknownUser': '未知用户'
    })[key]
  assert.equal(
    alertEventSource(
      {
        subject: 'run',
        detail: {
          user_display_name: '张三',
          username: 'zhangsan',
          assistant_name: '运维助手'
        }
      },
      t
    ),
    '张三'
  )
  assert.equal(
    alertEventSource({ subject: 'run', detail: { username: 'alice' } }, t),
    'alice'
  )
  assert.equal(
    alertEventSource(
      { subject: 'message', detail: { publisher_name: 'operator' } },
      t
    ),
    'operator'
  )
  for (const subject of ['sync', 'processing']) {
    assert.equal(alertEventSource({ subject }, t), '系统任务')
  }
  assert.equal(
    alertEventSource(
      { subject: 'run', detail: { assistant_name: '运维助手' } },
      t
    ),
    '未知用户'
  )
})

test('alert statuses and diagnostic content use a safe fallback for unrecognized records', async () => {
  const { alertStatusLabel, alertDiagnosisStatusLabel, alertDiagnosisResult } =
    await import('../src/admin/pages/Alerts/alertOptions.js')
  const t = (key) =>
    ({
      'alertManagement.unified.statuses.sent': '已受理',
      'alertManagement.unified.statuses.unknown': '状态未知',
      'alertManagement.events.compactStatuses.diagnosing': '诊断中',
      'alertManagement.diagnosis.statuses.completed': '分析完成',
      'alertManagement.diagnosis.statuses.unknown': '诊断状态未知'
    })[key] ?? key
  const internal = 'MISSING_PROVIDER_CONFIG: INTERNAL_ALERT_URL'
  const report = { summary: 'Validated diagnosis' }
  assert.equal(alertStatusLabel('sent', t), '已受理')
  assert.equal(alertStatusLabel('diagnosing', t, true), '诊断中')
  assert.equal(alertStatusLabel(internal, t, true), '状态未知')
  assert.equal(alertDiagnosisStatusLabel('completed', t), '分析完成')
  assert.equal(alertDiagnosisStatusLabel(internal, t), '诊断状态未知')
  assert.equal(
    alertDiagnosisResult({ status: 'completed', result: report }),
    report
  )
  for (const status of ['failed', 'timed_out', internal]) {
    assert.equal(
      alertDiagnosisResult({ status, result: { summary: internal } }),
      null
    )
  }
})

test('notification channel names do not display internal provider identifiers', () => {
  const t = (key) =>
    ({
      'notificationManagement.channels.typeEmail': 'Correo',
      'notificationManagement.channels.typeWecom': 'WeCom',
      'notificationManagement.channels.typeUnknown': 'Tipo de canal desconocido'
    })[key] ?? key
  assert.equal(notificationTargetLabel('email', t), 'Correo')
  assert.equal(notificationTargetLabel('wechat', t), 'WeCom')
  assert.equal(notificationTargetLabel('', t), '–')
  for (const type of ['PRIVATE_PROVIDER_URL', '__proto__']) {
    assert.equal(notificationTargetLabel(type, t), 'Tipo de canal desconocido')
  }
})
