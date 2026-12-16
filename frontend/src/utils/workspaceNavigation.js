import { listAutomationReports } from '@/api/automations'
import {
  getArchivedAssistantLink,
  getSession,
  listAssistants,
  listMessages,
  listSessions
} from '@/api/lens'
import {
  isWorkspaceSession,
  readRecentChat,
  workspaceSessionUuid
} from '@/utils/recentChat'

const preparedEntries = new WeakMap()
const chatRoutes = ['LensSmartChat', 'LensAssistantChat']

export async function prepareWorkspaceEntry(to, from, userStore) {
  const enteringReports =
    to.name === 'LensReports' && chatRoutes.includes(from.name)
  const enteringChat =
    from.name === 'LensReports' && chatRoutes.includes(to.name)
  if ((!enteringReports && !enteringChat) || !userStore.isAuthenticated) return

  // Hand off the pending route's first reads once. Never keep the inactive
  // page mounted or retain a cache of private session or report data.
  const { user, delegation } = userStore
  const entry = { user, delegation }
  try {
    if (enteringReports) {
      await (entry.reports = listAutomationReports())
      return
    }

    const smart = to.name === 'LensSmartChat'
    const slug = to.params.slug || ''
    const archived = to.query.archived === 'true'
    const assistants = await (entry.assistants = listAssistants({
      include_disabled: true
    }))
    const assistant = assistants.find((item) => item.slug === slug)
    if (!smart && !assistant) {
      await (entry.archivedAssistant = getArchivedAssistantLink(slug))
      return
    }
    const fixedSmart = (assistant?.mode || assistant?.routing_mode) === 'smart'
    const sessions = await (entry.sessions = listSessions(slug, {
      archived,
      routingMode: smart || fixedSmart ? 'smart' : ''
    }))
    if (to.query.new === '1') return

    const requested = to.query.session || ''
    const uuid = workspaceSessionUuid(
      sessions,
      requested,
      smart ? null : readRecentChat(user),
      slug
    )
    if (!uuid) return
    if (requested && !sessions.some((session) => session.uuid === uuid)) {
      const session = await (entry.requestedSession = getSession(uuid))
      if (!isWorkspaceSession(session, { archived, smart, slug })) return
    }
    entry.messageSession = uuid
    await (entry.messages = listMessages(uuid))
  } catch {
    // The destination consumes the same rejection and shows its normal error UI.
  } finally {
    preparedEntries.set(to, entry)
  }
}

export function takeWorkspaceEntry(route, userStore) {
  const entry = preparedEntries.get(route)
  preparedEntries.delete(route)
  if (
    userStore.isAuthenticated &&
    entry?.user === userStore.user &&
    entry?.delegation === userStore.delegation
  ) {
    return entry
  }
}
