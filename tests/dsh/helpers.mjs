import assert from 'node:assert/strict'
import { mkdtemp, rm, writeFile } from 'node:fs/promises'
import http from 'node:http'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'

export const TEST_AGENT_ID = 'dsh-main'
export const TEST_SIGNAL_TOKEN = 'test-signal-token-not-a-real-credential'
export const TEST_PLUGIN_TOKEN = 'test-plugin-token-not-a-real-credential'

export function mainSession(id = 'session-main', extraHeader = {}) {
  return {
    id,
    header: {
      id,
      createdAt: 1700000000000,
      cwd: 'C:\\test\\workspace',
      ...extraHeader,
    },
  }
}

export function turnStart(turn) {
  return { type: 'turn/start', data: { turn } }
}

export function turnEnd(turn, kind = 'completed', extra = {}) {
  return {
    type: 'turn/end',
    data: { turn, reason: { kind, ...extra } },
  }
}

export function mockCtx() {
  const listeners = new Map()
  const cleanup = []
  const warnings = []
  const ctx = {
    logger: { warn: (message) => warnings.push(String(message)) },
    on(name, listener) {
      if (!listeners.has(name)) listeners.set(name, [])
      listeners.get(name).push(listener)
    },
    effect(setup) {
      const dispose = setup()
      if (typeof dispose === 'function') cleanup.push(dispose)
    },
  }
  return {
    ctx,
    warnings,
    emit(session, event) {
      for (const listener of listeners.get('session/event') ?? []) listener(session, event)
    },
    dispose() {
      for (const dispose of cleanup.splice(0).reverse()) dispose()
    },
  }
}

export async function temporaryDirectory(t) {
  const dir = await mkdtemp(path.join(tmpdir(), 'aiwatch-dsh-test-'))
  t.after(() => rm(dir, { recursive: true, force: true }))
  return dir
}

export async function writeJson(file, value) {
  await writeFile(file, JSON.stringify(value, null, 2), 'utf8')
  return file
}

export async function writeConfig(dir, overrides = {}) {
  const config = {
    version: 2,
    signal: {
      http_enabled: true,
      port: 17823,
      token: TEST_SIGNAL_TOKEN,
      ...(overrides.signal ?? {}),
    },
    agents: [
      { id: TEST_AGENT_ID, name: 'DSH test agent', enabled: true },
    ],
    ...overrides.root,
  }
  if (overrides.removeSignal) delete config.signal
  return writeJson(path.join(dir, 'config.json'), config)
}

/**
 * Loopback-only test receiver. `neverRespond` leaves the socket open until the
 * client aborts; no timer can outlive a test. A status entry can be a number
 * (delay 0) or `{ status, delayMs }`.
 */
export async function startReceiver({ port = 0, statuses = [200], neverRespond = false } = {}) {
  const requests = []
  const server = http.createServer((req, res) => {
    const chunks = []
    req.on('data', (chunk) => chunks.push(chunk))
    req.on('end', () => {
      const bodyText = Buffer.concat(chunks).toString('utf8')
      const index = requests.length
      let body = null
      try {
        body = JSON.parse(bodyText)
      } catch {
        body = null
      }
      requests.push({
        method: req.method,
        url: req.url,
        headers: req.headers,
        bodyText,
        body,
      })
      if (neverRespond) return
      const plan = statuses[Math.min(index, statuses.length - 1)]
      const status = typeof plan === 'number' ? plan : plan.status
      const delayMs = typeof plan === 'number' ? 0 : (plan.delayMs ?? 0)
      const finish = () => {
        if (res.destroyed || res.writableEnded) return
        res.writeHead(status, { 'Content-Type': 'application/json' })
        res.end(status >= 200 && status < 300 ? '{"ok":true}' : '{"ok":false}')
      }
      if (delayMs > 0) {
        const timer = setTimeout(finish, delayMs)
        timer.unref()
        res.on('close', () => clearTimeout(timer))
      } else {
        finish()
      }
    })
  })
  await new Promise((resolve, reject) => {
    server.once('error', reject)
    server.listen(port, '127.0.0.1', resolve)
  })
  const address = server.address()
  return {
    port: address.port,
    requests,
    async close() {
      server.closeAllConnections()
      await new Promise((resolve) => server.close(resolve))
    },
  }
}

export async function unusedPort() {
  const probe = await startReceiver()
  const port = probe.port
  await probe.close()
  return port
}

export async function waitFor(predicate, { timeout = 3000, message = 'condition' } = {}) {
  const deadline = Date.now() + timeout
  while (!predicate()) {
    if (Date.now() >= deadline) assert.fail(`Timed out waiting for ${message}`)
    await delay(5)
  }
}

export { delay }
