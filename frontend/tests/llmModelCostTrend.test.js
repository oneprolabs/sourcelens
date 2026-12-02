import assert from 'node:assert/strict'
import test from 'node:test'

import { buildModelCostTrend } from '../src/admin/utils/llmModelCostTrend.js'

const buckets = ['09:00', '10:00', '11:00', '12:00']
const rows = [
  { model: 'atlas', bucket: '09:00', cost_totals: { USD: 0, EUR: 0.0275 } },
  {
    model: 'atlas',
    bucket: '10:00',
    cost_status: 'unavailable',
    total_cost: 0,
    cost_totals: {}
  },
  { model: 'atlas', bucket: '11:00', cost_totals: { USD: 0.0031 } },
  { model: 'harbor', bucket: '11:00', cost_totals: { EUR: 0.0251 } }
]

test('cost trends keep currencies separate and distinguish known free calls from missing prices', () => {
  const usd = buildModelCostTrend(rows, buckets)
  assert.deepEqual(usd, {
    currency: 'USD',
    currencies: ['USD', 'EUR'],
    series: [{ model: 'atlas', values: [0, null, 0.0031, null] }]
  })

  const eur = buildModelCostTrend(rows, buckets, 'EUR')
  assert.deepEqual(eur.series, [
    { model: 'atlas', values: [0.0275, null, null, null] },
    { model: 'harbor', values: [null, null, 0.0251, null] }
  ])
  assert.equal(eur.currency, 'EUR')
})

test('a filter can remove the selected currency or all recorded costs', () => {
  assert.deepEqual(buildModelCostTrend(rows.slice(-1), buckets, 'USD'), {
    currency: 'EUR',
    currencies: ['EUR'],
    series: [{ model: 'harbor', values: [null, null, 0.0251, null] }]
  })

  assert.deepEqual(buildModelCostTrend([rows[1]], buckets), {
    currency: null,
    currencies: [],
    series: []
  })

  assert.deepEqual(buildModelCostTrend(rows, []), {
    currency: null,
    currencies: [],
    series: []
  })
})
