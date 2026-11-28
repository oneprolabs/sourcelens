export function buildModelCostTrend(rows, buckets, selectedCurrency) {
  const visibleBuckets = new Set(buckets)
  const modelsByCurrency = new Map()

  for (const { model, bucket, cost_totals } of rows) {
    if (!visibleBuckets.has(bucket)) continue
    for (const [currency, amount] of Object.entries(cost_totals ?? {})) {
      if (!Number.isFinite(amount)) continue
      if (!modelsByCurrency.has(currency)) {
        modelsByCurrency.set(currency, new Map())
      }
      const models = modelsByCurrency.get(currency)
      if (!models.has(model)) models.set(model, new Map())
      models.get(model).set(bucket, amount)
    }
  }

  const currencies = [...modelsByCurrency.keys()].sort()
  if (modelsByCurrency.has('USD')) {
    currencies.splice(currencies.indexOf('USD'), 1)
    currencies.unshift('USD')
  }
  const currency = modelsByCurrency.has(selectedCurrency)
    ? selectedCurrency
    : (currencies[0] ?? null)
  const series = Array.from(
    modelsByCurrency.get(currency) ?? [],
    ([model, amounts]) => ({
      model,
      values: buckets.map((bucket) => amounts.get(bucket) ?? null)
    })
  )
  return { currency, currencies, series }
}
