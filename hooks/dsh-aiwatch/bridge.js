import { promises as fsPromises } from 'node:fs'
import path from 'node:path'

export const DONE_SUMMARY = 'DeepSeek Harness 本轮任务已完成'
export const DEFAULT_TIMEOUT_MS = 1200

const MAX_TIMEOUT_MS = 60000
const DEFAULT_MAX_QUEUE = 64
const MAX_QUEUE_CAP = 1024
const MAX_TRACKED_SESSIONS = 512
const MAX_SESSION_ID_LENGTH = 512
const MAX_AGENT_ID_LENGTH = 64
const DEFAULT_CONNECTION_TTL_MS = 1000
const DIAGNOSTIC_COOLDOWN_MS = 30000
const MAX_ATTEMPTS = 2

const DIAGNOSTICS = Object.freeze({
  config_path_missing: '未配置 configPath，AIWatch 通知保持关闭。',
  agent_id_invalid: 'agentId 必须是非空且不超过 64 字符的逻辑 ID；AIWatch 通知保持关闭。',
  config_missing: '未找到 AIWatch 配置，本次通知已丢弃。',
  config_unreadable: '无法读取 AIWatch 配置，本次通知已丢弃。',
  config_invalid: 'AIWatch 配置不是有效的 JSON 对象，本次通知已丢弃。',
  signal_missing: 'AIWatch 配置缺少 signal 对象，本次通知已丢弃。',
  http_disabled: 'AIWatch 的本地 HTTP 接收已关闭，本次通知已丢弃。',
  http_enabled_invalid: 'AIWatch 的 signal.http_enabled 不是布尔值 true，本次通知已丢弃。',
  port_invalid: 'AIWatch 的 signal.port 不是有效端口，本次通知已丢弃。',
  token_missing: 'AIWatch 没有可用的明文连接 Token，本次通知已丢弃。',
  token_invalid: 'AIWatch 的明文连接 Token 格式无效，本次通知已丢弃。',
  token_encrypted: 'AIWatch 的 signal.token 为加密值，不能作为 Bearer Token；请提供 signal.plugin_token 或同目录 plugin.json。本次通知已丢弃。',
  agents_invalid: 'AIWatch 配置的 agents 不是数组，本次通知已丢弃。',
  agent_not_configured: 'AIWatch 配置中没有指定的逻辑 agentId，本次通知已丢弃。',
  agent_disabled: 'AIWatch 中指定的逻辑 agentId 已禁用，本次通知已丢弃。',
  signal_token_encrypted_fallback: 'AIWatch 的 signal.token 为加密值；正在使用独立的明文连接回退配置，不输出任何 Token。',
  queue_overflow: 'AIWatch 通知队列已满，已丢弃最旧的待发送轮次。',
  timeout: 'AIWatch 请求在限定时间内未完成，已停止重试；不影响 DSH。',
  network: '无法连接 AIWatch，已停止重试；不影响 DSH。',
  fetch_unavailable: '当前 Node 环境不支持 fetch，无法发送 AIWatch 通知；不影响 DSH。',
  handler_error: 'DSH 事件处理出现异常，已安全忽略；不影响 DSH。',
  internal_error: 'AIWatch 通知后台任务出现异常，已安全忽略；不影响 DSH。',
})

function isRecord(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function isPort(value) {
  return Number.isInteger(value) && value >= 1 && value <= 65535
}

function isTurn(value) {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0
}

function boundedInteger(value, fallback, max) {
  return Number.isInteger(value) && value >= 1 && value <= max ? value : fallback
}

function normalizeAgentId(value) {
  if (typeof value !== 'string') return null
  const trimmed = value.trim()
  if (!trimmed || trimmed.length > MAX_AGENT_ID_LENGTH || /\s/.test(trimmed)) return null
  return trimmed
}

/**
 * A stored token is usable only when it is a non-empty, visible-ASCII string.
 * `plain:` is the application's explicit plaintext prefix. `dpapi:` blobs are
 * deliberately rejected: ciphertext is never sent as a bearer credential.
 */
function normalizeToken(value) {
  if (value == null) return { ok: false, code: 'token_missing' }
  if (typeof value !== 'string') return { ok: false, code: 'token_invalid' }
  let token = value.trim()
  if (!token) return { ok: false, code: 'token_missing' }
  if (token.toLowerCase().startsWith('dpapi:')) return { ok: false, code: 'token_encrypted' }
  if (token.startsWith('plain:')) token = token.slice('plain:'.length).trim()
  if (!token) return { ok: false, code: 'token_missing' }
  if (!/^[\x21-\x7e]+$/.test(token)) return { ok: false, code: 'token_invalid' }
  return { ok: true, value: token }
}

async function readJsonFile(filePath, readFile) {
  let text
  try {
    text = await readFile(filePath, 'utf8')
  } catch (error) {
    return { ok: false, code: error?.code === 'ENOENT' ? 'missing' : 'unreadable' }
  }
  try {
    const value = JSON.parse(String(text).replace(/^\uFEFF/, ''))
    return isRecord(value) ? { ok: true, value } : { ok: false, code: 'invalid' }
  } catch {
    return { ok: false, code: 'invalid' }
  }
}

function validateConfiguredAgent(config, agentId) {
  if (!config || config.agents === undefined) return { ok: true }
  if (!Array.isArray(config.agents)) return { ok: false, code: 'agents_invalid' }
  const agent = config.agents.find((entry) => isRecord(entry) && entry.id === agentId)
  if (!agent) return { ok: false, code: 'agent_not_configured' }
  if (agent.enabled === false) return { ok: false, code: 'agent_disabled' }
  return { ok: true }
}

/**
 * Resolve the loopback connection without ever returning a token to a caller
 * that logs its result. The preferred source is the real AIWatch config.json;
 * plaintext fallbacks exist for configurations whose signal.token is encrypted.
 *
 * @param {{configPath?: string, connectionPath?: string, agentId?: string}} options
 * @param {typeof fsPromises.readFile} [readFile]
 */
export async function loadConnection(options = {}, readFile = fsPromises.readFile) {
  const configPath = typeof options.configPath === 'string' ? options.configPath.trim() : ''
  if (!configPath) return { ok: false, code: 'config_path_missing' }
  const agentId = normalizeAgentId(options.agentId ?? 'dsh-main') ?? ''

  const configRead = await readJsonFile(configPath, readFile)
  const config = configRead.ok ? configRead.value : null
  const signal = config && isRecord(config.signal) ? config.signal : null
  const configCode = configRead.ok ? null : `config_${configRead.code}`

  // An explicit disable always wins, including over a leftover plugin.json.
  if (signal && signal.http_enabled === false) return { ok: false, code: 'http_disabled' }

  let primaryReason = null
  const signalPort = signal && isPort(signal.port) ? signal.port : null
  const primaryIsEnabled = Boolean(signal && signal.http_enabled === true)
  if (primaryIsEnabled && signalPort) {
    const primary = normalizeToken(signal.token)
    if (primary.ok) {
      const agent = validateConfiguredAgent(config, agentId)
      if (!agent.ok) return { ok: false, code: agent.code }
      return { ok: true, port: signalPort, token: primary.value, source: 'signal.token', warnings: [] }
    }
    primaryReason = primary.code
  } else if (config && !signal) {
    primaryReason = 'signal_missing'
  } else if (primaryIsEnabled) {
    primaryReason = 'port_invalid'
  } else if (signal) {
    primaryReason = 'http_enabled_invalid'
  }

  // An explicit plaintext bearer field in the same config.json. It must not
  // replace the port or bypass the configured logical agent ID.
  if (primaryIsEnabled && signalPort) {
    const alternate = normalizeToken(signal.plugin_token)
    if (alternate.ok) {
      const agent = validateConfiguredAgent(config, agentId)
      if (!agent.ok) return { ok: false, code: agent.code }
      return {
        ok: true,
        port: signalPort,
        token: alternate.value,
        source: 'signal.plugin_token',
        warnings: primaryReason === 'token_encrypted' ? ['signal_token_encrypted_fallback'] : [],
      }
    }
  }

  const connectionPath = typeof options.connectionPath === 'string' && options.connectionPath.trim()
    ? options.connectionPath.trim()
    : path.join(path.dirname(configPath), 'plugin.json')
  const connectionRead = await readJsonFile(connectionPath, readFile)
  if (connectionRead.ok) {
    const connection = connectionRead.value
    if (connection.http_enabled === true) {
      const port = isPort(connection.port) ? connection.port : signalPort
      if (port) {
        const token = normalizeToken(connection.token)
        if (token.ok) {
          const agent = validateConfiguredAgent(config, agentId)
          if (!agent.ok) return { ok: false, code: agent.code }
          return {
            ok: true,
            port,
            token: token.value,
            source: 'plugin.json',
            warnings: primaryReason === 'token_encrypted' ? ['signal_token_encrypted_fallback'] : [],
          }
        }
        if (!primaryReason) primaryReason = token.code
      } else if (!primaryReason) {
        primaryReason = 'port_invalid'
      }
    } else if (connection.http_enabled !== false && !primaryReason) {
      primaryReason = 'http_enabled_invalid'
    }
  }

  return { ok: false, code: primaryReason ?? configCode ?? 'config_missing' }
}

function diagnosticText(code) {
  if (Object.hasOwn(DIAGNOSTICS, code)) return DIAGNOSTICS[code]
  const match = /^http_(\d{3})$/.exec(code)
  if (match) {
    const status = Number(match[1])
    const detail = status === 401 || status === 403
      ? '鉴权失败，已停止重试'
      : '请求被拒绝或服务不可用，已停止重试'
    return `AIWatch 返回 HTTP ${status}（${detail}）；不影响 DSH。`
  }
  return 'AIWatch 通知失败；不影响 DSH。'
}

class AiWatchBridge {
  constructor(config = {}, deps = {}) {
    this._configEnabled = config.enabled !== false
    this._agentId = normalizeAgentId(config.agentId ?? 'dsh-main')
    this._configPath = typeof config.configPath === 'string' ? config.configPath.trim() : ''
    this._connectionPath = typeof config.connectionPath === 'string' ? config.connectionPath.trim() : undefined
    this._timeoutMs = boundedInteger(config.timeoutMs, DEFAULT_TIMEOUT_MS, MAX_TIMEOUT_MS)
    this._maxQueue = boundedInteger(config.maxQueue, DEFAULT_MAX_QUEUE, MAX_QUEUE_CAP)
    this._connectionTtlMs = Number.isInteger(deps.connectionTtlMs) && deps.connectionTtlMs >= 0
      ? deps.connectionTtlMs
      : DEFAULT_CONNECTION_TTL_MS
    this._readFile = typeof deps.readFile === 'function' ? deps.readFile : fsPromises.readFile
    this._fetch = deps.fetch ?? globalThis.fetch
    this._logger = deps.logger ?? console
    this._now = typeof deps.now === 'function' ? deps.now : Date.now

    this._disposed = false
    this._draining = false
    this._queue = []
    this._sessions = new Map()
    this._activeController = null
    this._connectionCache = null
    this._lastLoggedAt = new Map()
  }

  get pendingCount() {
    return this._queue.length
  }

  get disposed() {
    return this._disposed
  }

  /** Send only an allow-listed lifecycle payload; never the prompt or answer. */
  start(sessionId, turn) {
    if (!this._acceptsInput(sessionId, turn)) return false
    const existing = this._sessions.get(sessionId)
    if (existing) {
      if (turn <= existing.latestTurn) return false
      this._pruneSession(sessionId, turn)
      existing.latestTurn = turn
      existing.phase = 'started'
    } else {
      this._newSession(sessionId, turn, 'started')
    }
    return this._enqueue(sessionId, turn, 'start')
  }

  /** A repeated or older successful end cannot emit a second done. */
  complete(sessionId, turn) {
    if (!this._acceptsInput(sessionId, turn)) return false
    const existing = this._sessions.get(sessionId)
    if (existing) {
      if (turn < existing.latestTurn) return false
      if (turn > existing.latestTurn) {
        this._pruneSession(sessionId, turn)
        existing.latestTurn = turn
        existing.phase = 'done'
      } else if (existing.phase === 'done' || existing.phase === 'cancelled') {
        return false
      } else {
        existing.phase = 'done'
      }
    } else {
      // Attaching during a live turn can miss its start; a real successful end
      // remains a valid completion. A later start for that turn is ignored.
      this._newSession(sessionId, turn, 'done')
    }
    return this._enqueue(sessionId, turn, 'done')
  }

  /** Failure, cancellation, interruption and fork markers close without done. */
  closeWithoutNotification(sessionId, turn) {
    if (this._disposed || !this._configEnabled) return false
    if (typeof sessionId !== 'string' || !sessionId || sessionId.length > MAX_SESSION_ID_LENGTH) return false
    if (!isTurn(turn)) return false
    const existing = this._sessions.get(sessionId)
    if (existing) {
      if (turn < existing.latestTurn) return false
      if (turn > existing.latestTurn) {
        this._pruneSession(sessionId, turn)
        existing.latestTurn = turn
        existing.phase = 'cancelled'
      } else if (existing.phase === 'started') {
        existing.phase = 'cancelled'
      }
    } else {
      this._newSession(sessionId, turn, 'cancelled')
    }
    return true
  }

  warnSafely(_error) {
    // Deliberately ignore arbitrary error text: it can contain local details.
    this._report('handler_error')
  }

  dispose() {
    if (this._disposed) return
    this._disposed = true
    this._queue.length = 0
    this._sessions.clear()
    this._lastLoggedAt.clear()
    this._connectionCache = null
    const controller = this._activeController
    this._activeController = null
    if (controller) {
      try {
        controller.abort()
      } catch {
        // Aborting is best effort; dispose must remain idempotent.
      }
    }
  }

  _staticProblem() {
    if (!this._configEnabled) return 'http_disabled'
    if (!this._agentId) return 'agent_id_invalid'
    if (!this._configPath) return 'config_path_missing'
    return null
  }

  _acceptsInput(sessionId, turn) {
    if (this._disposed || !this._configEnabled) return false
    const problem = this._staticProblem()
    if (problem) {
      this._report(problem)
      return false
    }
    return typeof sessionId === 'string' && sessionId.length > 0 &&
      sessionId.length <= MAX_SESSION_ID_LENGTH && isTurn(turn)
  }

  _newSession(sessionId, turn, phase) {
    if (!this._sessions.has(sessionId) && this._sessions.size >= MAX_TRACKED_SESSIONS) {
      const oldest = this._sessions.keys().next().value
      this._sessions.delete(oldest)
    }
    const state = { latestTurn: turn, phase }
    this._sessions.set(sessionId, state)
    return state
  }

  _pruneSession(sessionId, belowTurn) {
    this._queue = this._queue.filter((item) => !(item.sessionId === sessionId && item.turn < belowTurn))
  }

  _enqueue(sessionId, turn, kind) {
    const item = {
      sessionId,
      turn,
      kind,
      payload: {
        source: 'dsh_plugin',
        agent_id: this._agentId,
        kind,
        session_id: `dsh:${sessionId}`,
        turn_id: String(turn),
        summary: kind === 'done' ? DONE_SUMMARY : '',
      },
    }

    // Drop a complete oldest pending turn, not an orphaned start or done.
    while (this._queue.length >= this._maxQueue) {
      const oldest = this._queue[0]
      this._queue = this._queue.filter(
        (queued) => !(queued.sessionId === oldest.sessionId && queued.turn === oldest.turn),
      )
      this._report('queue_overflow')
    }
    this._queue.push(item)
    this._startDrain()
    return true
  }

  _isRelevant(item) {
    const state = this._sessions.get(item.sessionId)
    if (!state || state.latestTurn !== item.turn) return false
    if (item.kind === 'start') return state.phase === 'started' || state.phase === 'done'
    return state.phase === 'done'
  }

  _invalidateConnection() {
    this._connectionCache = null
  }

  async _connection() {
    const now = this._now()
    if (this._connectionCache && now - this._connectionCache.at < this._connectionTtlMs) {
      return this._connectionCache.value
    }
    const value = await loadConnection({
      configPath: this._configPath,
      connectionPath: this._connectionPath,
      agentId: this._agentId,
    }, this._readFile)
    if (!value.ok) {
      this._invalidateConnection()
      return value
    }
    if (!this._disposed) this._connectionCache = { at: this._now(), value }
    return value
  }

  _startDrain() {
    if (this._draining || this._disposed || this._queue.length === 0) return
    this._draining = true
    void this._drain()
      .catch(() => {
        this._queue.length = 0
        this._report('internal_error')
      })
      .finally(() => {
        this._draining = false
        if (!this._disposed && this._queue.length > 0) this._startDrain()
      })
  }

  async _drain() {
    while (!this._disposed && this._queue.length > 0) {
      const item = this._queue.shift()
      if (!this._isRelevant(item)) continue

      const loaded = await this._connection()
      if (this._disposed) return
      if (!this._isRelevant(item)) continue
      if (!loaded.ok) {
        this._queue.length = 0
        this._report(loaded.code)
        return
      }
      for (const warning of loaded.warnings) this._report(warning)

      const outcome = await this._deliver(item, loaded)
      if (this._disposed) return
      if (outcome.ok) continue
      if (outcome.stale) continue

      // Discard the whole burst after a definitive failure (offline, bad
      // credentials, or a closed receiver). New events retry with fresh
      // config instead of replaying a backlog when AIWatch returns.
      this._queue.length = 0
      this._invalidateConnection()
      this._report(outcome.code)
      return
    }
  }

  async _deliver(item, connection) {
    for (let attempt = 0; attempt < MAX_ATTEMPTS; attempt += 1) {
      if (this._disposed) return { ok: false, stale: true }
      if (attempt > 0 && !this._isRelevant(item)) return { ok: false, stale: true }

      const result = await this._attempt(item.payload, connection)
      if (result.ok) return { ok: true }
      if (this._disposed || result.aborted) return { ok: false, stale: true }
      if (attempt === 0 && result.retryable) continue
      return { ok: false, code: result.code }
    }
    return { ok: false, code: 'network' }
  }

  async _discardBody(response) {
    try {
      if (response?.body && typeof response.body.cancel === 'function') await response.body.cancel()
    } catch {
      // The body is irrelevant to a lifecycle notification.
    }
  }

  async _attempt(payload, connection) {
    if (typeof this._fetch !== 'function') {
      return { ok: false, code: 'fetch_unavailable', retryable: false }
    }

    const controller = new AbortController()
    this._activeController = controller
    let timedOut = false
    const timer = setTimeout(() => {
      timedOut = true
      controller.abort()
    }, this._timeoutMs)
    if (typeof timer.unref === 'function') timer.unref()

    try {
      const response = await this._fetch(`http://127.0.0.1:${connection.port}/event`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${connection.token}`,
        },
        body: JSON.stringify(payload),
        signal: controller.signal,
        redirect: 'error',
      })
      if (this._disposed || controller.signal.aborted && !timedOut) {
        await this._discardBody(response)
        return { ok: false, aborted: true, retryable: false }
      }
      if (timedOut) {
        await this._discardBody(response)
        return { ok: false, code: 'timeout', retryable: true }
      }

      const status = Number.isInteger(response?.status) ? response.status : 0
      const ok = status >= 200 && status < 300
      await this._discardBody(response)
      if (ok) return { ok: true, status }

      return {
        ok: false,
        code: status ? `http_${status}` : 'network',
        retryable: status === 408 || status === 429 || status >= 500 && status <= 599,
      }
    } catch {
      if (this._disposed || controller.signal.aborted && !timedOut) {
        return { ok: false, aborted: true, retryable: false }
      }
      return timedOut
        ? { ok: false, code: 'timeout', retryable: true }
        : { ok: false, code: 'network', retryable: true }
    } finally {
      clearTimeout(timer)
      if (this._activeController === controller) this._activeController = null
    }
  }

  _report(code) {
    const now = this._now()
    const last = this._lastLoggedAt.get(code)
    if (last !== undefined && now - last < DIAGNOSTIC_COOLDOWN_MS) return
    this._lastLoggedAt.set(code, now)
    try {
      const logger = this._logger && typeof this._logger.warn === 'function' ? this._logger : console
      logger.warn(`[aiwatch-dsh] ${diagnosticText(code)}`)
    } catch {
      // Logging is best effort and must not escape into the host.
    }
  }
}

export function createBridge(config = {}, deps = {}) {
  return new AiWatchBridge(isRecord(config) ? config : {}, isRecord(deps) ? deps : {})
}
