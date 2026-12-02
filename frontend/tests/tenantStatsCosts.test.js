import assert from 'node:assert/strict'
import test from 'node:test'

import { sumTenantCosts } from '../src/admin/pages/Platform/tenantStatsCosts.js'

test('tenant statistics sum matching currencies without mixing currencies or inventing costs', () => {
  const rows = [
    { costs: { USD: 4.25, EUR: 2 } },
    { costs: { USD: 3, CNY: 7 } },
    { costs: {} },
    {}
  ]
  assert.deepEqual(sumTenantCosts(rows), { USD: 7.25, EUR: 2, CNY: 7 })
  assert.deepEqual(sumTenantCosts([]), {})
})
