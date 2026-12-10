import assert from 'node:assert/strict'
import test from 'node:test'
import {
  chatDraftOwner,
  chatDraftKey,
  readChatDraft,
  writeChatDraft,
  clearSentChatDraft
} from '../src/pages/lens/chatDraft.js'

function makeStorage() {
  const values = new Map()
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
    removeItem: (key) => values.delete(key)
  }
}

test('drafts reopen only for the same account, tenant, assistant and session', () => {
  const storage = makeStorage()
  const keyFor = (id, tenant, assistant = 'assistant', session = 'session') =>
    chatDraftKey(
      chatDraftOwner({ id, tenant: { uuid: tenant } }),
      assistant,
      session
    )
  const key = keyFor(1, 'tenant')
  writeChatDraft(key, 'first line\nsecond line', storage)
  assert.equal(
    readChatDraft(keyFor(1, 'tenant'), storage),
    'first line\nsecond line'
  )
  for (const otherKey of [
    keyFor(2, 'tenant'),
    keyFor(1, 'other-tenant'),
    keyFor(1, 'tenant', 'other-assistant'),
    keyFor(1, 'tenant', 'assistant', 'other-session'),
    keyFor(1, 'tenant', 'assistant', ''),
    chatDraftKey(
      chatDraftOwner(
        { id: 1, tenant: { uuid: 'tenant' } },
        { delegation_id: 'delegation' }
      ),
      'assistant',
      'session'
    ),
    chatDraftKey(chatDraftOwner({}), 'assistant', 'session')
  ]) {
    assert.equal(readChatDraft(otherKey, storage), '')
  }
})

test('a delayed send acknowledgement cannot clear a replacement draft', () => {
  const storage = makeStorage()
  const key = chatDraftKey(chatDraftOwner({ id: 1 }), 'assistant', 'session')
  writeChatDraft(key, 'submitted', storage)
  writeChatDraft(key, 'new text', storage)
  assert.equal(clearSentChatDraft(key, 'submitted', storage), false)
  assert.equal(readChatDraft(key, storage), 'new text')
  assert.equal(clearSentChatDraft(key, 'new text', storage), true)
  assert.equal(readChatDraft(key, storage), '')
})
