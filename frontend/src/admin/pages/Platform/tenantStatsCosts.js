export function sumTenantCosts(rows) {
  return rows.reduce((totals, row) => {
    for (const [currency, value] of Object.entries(row.costs || {})) {
      totals[currency] = (totals[currency] || 0) + value
    }
    return totals
  }, {})
}
