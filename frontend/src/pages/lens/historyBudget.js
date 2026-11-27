export const HISTORY_BUDGET_FIELDS = [
  { key: 'pairs', min: 1, max: 20, defaultValue: 20 },
  { key: 'message_chars', min: 200, max: 20000, defaultValue: 2000 },
  { key: 'total_chars', min: 500, max: 100000, defaultValue: 32000 }
]

export function normalizeHistoryBudget(raw) {
  const budget =
    raw && typeof raw === 'object' && !Array.isArray(raw) ? { ...raw } : {}
  for (const { key, min, max, defaultValue } of HISTORY_BUDGET_FIELDS) {
    const value = Number(budget[key])
    const parsed =
      Number.isFinite(value) && value !== 0 ? Math.trunc(value) : defaultValue
    budget[key] = Math.max(min, Math.min(max, parsed))
  }
  return budget
}

export function invalidHistoryBudgetField(budget) {
  return HISTORY_BUDGET_FIELDS.find(
    ({ key, min, max }) =>
      !Number.isInteger(budget?.[key]) || budget[key] < min || budget[key] > max
  )
}
