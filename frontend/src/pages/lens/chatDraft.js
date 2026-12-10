export function chatDraftOwner(user, delegation) {
  const id = user?.uuid ?? user?.id ?? user?.pk
  if (id == null) return null
  return JSON.stringify([id, user.tenant?.uuid, delegation?.delegation_id])
}

export function chatDraftKey(owner, assistant, session) {
  if (!owner || !assistant) return null
  return `sourcelens:chat-draft:${JSON.stringify([owner, assistant, session])}`
}

export function readChatDraft(key, storage) {
  if (!key) return ''
  try {
    return (storage ?? window.sessionStorage).getItem(key) ?? ''
  } catch {
    return ''
  }
}

export function writeChatDraft(key, text, storage) {
  if (!key) return
  try {
    storage ??= window.sessionStorage
    if (text) storage.setItem(key, text)
    else storage.removeItem(key)
  } catch {
    // Disabled or full storage must not interrupt composing.
  }
}

export function clearSentChatDraft(key, text, storage) {
  if (!key || !text || readChatDraft(key, storage) !== text) return false
  writeChatDraft(key, '', storage)
  return true
}
