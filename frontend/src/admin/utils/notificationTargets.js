/** Shared labels for notification configuration, destinations and delivery history. */
import { readApiErrorDetail } from '../../utils/api.js'
import { parseStatisticsCount } from './statisticsState.js'

export const nativeTargetTypes = ['feishu', 'wecom', 'dingtalk']

export function notificationTestFailureKey(error) {
  switch (readApiErrorDetail(error) || error?.error_code) {
    case 'NOTIFICATION_TARGET_DISABLED':
      return 'testTargetDisabled'
    case 'NOTIFICATION_FEISHU_APP_REQUIRED':
      return 'testFeishuAppRequired'
    default:
      return 'validateFailed'
  }
}

const labelKeys = {
  feishu: 'typeFeishu',
  wecom: 'typeWecom',
  wechat: 'typeWecom',
  dingtalk: 'typeDingtalk',
  email: 'typeEmail',
  webhook: 'typeWebhook'
}

export function notificationTargetLabel(type, t) {
  if (!type) return '–'
  const key = Object.hasOwn(labelKeys, type) ? labelKeys[type] : 'typeUnknown'
  return t(`notificationManagement.channels.${key}`)
}

export function notificationChannelStats(rows) {
  const counts = new Map(
    [...nativeTargetTypes, 'email', 'webhook'].map((type) => [type, 0])
  )
  for (const row of Array.isArray(rows) ? rows : []) {
    if (typeof row?.provider_type !== 'string' || !row.provider_type) continue
    const type = row.provider_type === 'wechat' ? 'wecom' : row.provider_type
    const current = counts.get(type) ?? 0
    const count = parseStatisticsCount(row.count)
    counts.set(
      type,
      count === null || counts.get(type) === null
        ? null
        : parseStatisticsCount(current + count)
    )
  }
  const values = [...counts.values()]
  const total = values.includes(null)
    ? null
    : parseStatisticsCount(values.reduce((sum, count) => sum + count, 0))
  return [...counts]
    .map(([provider_type, count]) => ({
      provider_type,
      count,
      percent:
        total === null
          ? null
          : total > 0
            ? Math.round((count / total) * 100)
            : 0
    }))
    .sort((a, b) => (b.count ?? -1) - (a.count ?? -1))
}
