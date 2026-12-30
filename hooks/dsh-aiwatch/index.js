import { createBridge } from './bridge.js'

const SUCCESSFUL_TURN_END = 'completed'
const USER_FACING_ORIGINS = new Set(['side', 'rewind'])

/**
 * DSH distinguishes a subagent from a user session by durable header fields.
 * `parentSession` alone is not a subagent marker: side conversations, rewind
 * children and historical forks can carry it too.
 */
function belongsToTrackedSession(session) {
  if (session === null || typeof session !== 'object') return false
  if (typeof session.id !== 'string' || session.id.length === 0) return false

  const header = session.header
  if (header === null || typeof header !== 'object') return false
  if (header.origin === 'subagent') return false
  if (header.origin === undefined) {
    // An ordinary top-level or fork session.
  } else if (!USER_FACING_ORIGINS.has(header.origin)) {
    return false
  }

  if (typeof header.delegationDepth === 'number' && header.delegationDepth > 0) return false
  return true
}

function isSuccessfulEnd(reasonKind) {
  // TurnEndReason is merge-extensible. Only this exact kind is a successful
  // completion: blocked, aborted, error, max-tokens, interrupted, forked and
  // unknown plugin extensions are not completion notices.
  return reasonKind === SUCCESSFUL_TURN_END
}

function hostLogger(ctx) {
  try {
    if (ctx.logger && typeof ctx.logger.warn === 'function') {
      return { warn: (...args) => ctx.logger.warn(...args) }
    }
  } catch {
    // Fall through to the console; diagnostics must never affect DSH.
  }
  return console
}

/**
 * Host-only Cordis entry point. It performs no I/O on startup and never awaits
 * a network request in the session event callback.
 */
export function apply(ctx, config = {}) {
  const options = config && typeof config === 'object' && !Array.isArray(config) ? config : {}
  if (options.enabled === false) return

  const bridge = createBridge(options, { logger: hostLogger(ctx) })

  ctx.on('session/event', (session, event) => {
    try {
      if (!belongsToTrackedSession(session)) return
      if (!event || typeof event !== 'object') return

      const data = event.data
      if (!data || typeof data !== 'object') return
      const turn = data.turn
      if (turn == null) return

      const sessionId = session.id
      if (event.type === 'turn/start') {
        bridge.start(sessionId, turn)
        return
      }
      if (event.type !== 'turn/end') return

      if (!isSuccessfulEnd(data.reason?.kind)) {
        bridge.closeWithoutNotification(sessionId, turn)
        return
      }
      bridge.complete(sessionId, turn)
    } catch (error) {
      bridge.warnSafely(error)
    }
  })

  ctx.effect(() => () => bridge.dispose())
}
