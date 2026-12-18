/**
 * Resolve a virtual output link to a file published with this reply.
 * Undefined means an ordinary link; null means an unresolved output link.
 */
export function resolveDeliverableLink(href, files) {
  const match = /^(?:\/|\.\/)?deliverables\/(.*)$/.exec(href)
  if (!match) return undefined

  let filename
  try {
    filename = decodeURIComponent(match[1])
  } catch {
    return null
  }
  // Output metadata exposes a filename, not its virtual directory.
  if (!filename || /[\/\\]/.test(filename) || /[?#]/.test(match[1])) {
    return null
  }
  const matches = files.filter(
    (file) => file.filename === filename && file.url && file.uuid
  )
  return matches.length === 1 ? matches[0] : null
}
