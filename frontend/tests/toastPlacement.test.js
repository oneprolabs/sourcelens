import assert from 'node:assert/strict'
import test from 'node:test'
import { watch } from 'vue'
import { useToast } from '../src/composables/useToast.js'

test(
  'a queued creation notice switches placement without moving ordinary notices',
  { timeout: 2000 },
  async (context) => {
    const { hide, showError, showInfo, showSuccess, state } = useToast()
    context.after(hide)

    const waitForToast = (message) =>
      new Promise((resolve) => {
        const stop = watch(
          () => state.show && state.message,
          (current) => {
            if (current === message) {
              stop()
              resolve()
            }
          }
        )
      })

    showInfo('Existing notice')
    const created = waitForToast('Tenant created')
    showSuccess('Tenant created', undefined, { placement: 'bottom' })
    await created
    assert.equal(state.placement, 'bottom')

    const failed = waitForToast('Could not send invitation')
    showError('Could not send invitation')
    await failed
    assert.equal(state.placement, 'top')
  }
)
