import assert from 'node:assert/strict'
import { performance } from 'node:perf_hooks'
import { rm, writeFile } from 'node:fs/promises'
import path from 'node:path'
import test from 'node:test'
import {
  DEFAULT_TIMEOUT_MS,
  DONE_SUMMARY,
  createBridge,
  loadConnection,
} from '../../hooks/dsh-aiwatch/bridge.js'
import {
  TEST_AGENT_ID,
  TEST_PLUGIN_TOKEN,
  TEST_SIGNAL_TOKEN,
  delay,
  startReceiver,
  temporaryDirectory,
  waitFor,
  writeConfig,
  writeJson,
} from './helpers.mjs'

test('loadConnection reads the actual config shape and strips explicit plaintext prefix', async (t) => {
  const dir = await temporaryDirectory(t)
  const configPath = await writeConfig(dir, {
    signal: { port: 18081, token: `plain:${TEST_SIGNAL_TOKEN}` },
  })

  const connection = await loadConnection({ configPath, agentId: TEST_AGENT_ID })

  assert.deepEqual(connection, {
    ok: true,
    port: 18081,
    token: TEST_SIGNAL_TOKEN,
    source: 'signal.token',
    warnings: [],
  })
  assert.equal(DEFAULT_TIMEOUT_MS, 1200)
})

test('encrypted signal.token uses explicit plaintext fallback and never returns ciphertext', async (t) => {
  const dir = await temporaryDirectory(t)
  const configPath = await writeConfig(dir, {
    signal: {
      port: 18082,
      token: 'dpapi:FAKE_CIPHERTEXT_MUST_NOT_LEAVE_CONFIG',
      plugin_token: TEST_PLUGIN_TOKEN,
    },
  })

  const fromSameConfig = await loadConnection({ configPath, agentId: TEST_AGENT_ID })
  assert.deepEqual(fromSameConfig, {
    ok: true,
    port: 18082,
    token: TEST_PLUGIN_TOKEN,
    source: 'signal.plugin_token',
    warnings: ['signal_token_encrypted_fallback'],
  })
  assert.ok(!fromSameConfig.token.includes('dpapi'))

  // Without an alternate field in config.json, the adjacent connection file
  // is the second supported plaintext source.
  const encryptedConfigPath = await writeConfig(dir, {
    signal: { port: 18082, token: 'dpapi:FAKE_CIPHERTEXT_MUST_NOT_LEAVE_CONFIG' },
  })
  const connectionPath = await writeJson(path.join(dir, 'plugin.json'), {
    http_enabled: true,
    port: 18083,
    token: `plain:${TEST_PLUGIN_TOKEN}`,
  })

  const fromConnectionFile = await loadConnection({
    configPath: encryptedConfigPath,
    agentId: TEST_AGENT_ID,
  })
  assert.deepEqual(fromConnectionFile, {
    ok: true,
    port: 18083,
    token: TEST_PLUGIN_TOKEN,
    source: 'plugin.json',
    warnings: ['signal_token_encrypted_fallback'],
  })

  await rm(connectionPath)
  const unavailable = await loadConnection({
    configPath: encryptedConfigPath,
    agentId: TEST_AGENT_ID,
  })
  assert.deepEqual(unavailable, { ok: false, code: 'token_encrypted' })
  assert.ok(!('token' in unavailable))
  assert.ok(!JSON.stringify(unavailable).includes('dpapi:'))
})

test('disabled HTTP, invalid ports, missing config, and unconfigured agents fail closed', async (t) => {
  const dir = await temporaryDirectory(t)
  const configPath = path.join(dir, 'config.json')

  // A leftover plugin.json cannot re-enable an explicitly disabled receiver.
  await writeConfig(dir, { signal: { port: 18084, http_enabled: false } })
  const connectionPath = await writeJson(path.join(dir, 'plugin.json'), {
    http_enabled: true,
    port: 18084,
    token: TEST_PLUGIN_TOKEN,
  })
  assert.deepEqual(
    await loadConnection({ configPath, agentId: TEST_AGENT_ID }),
    { ok: false, code: 'http_disabled' },
  )
  await rm(connectionPath)

  await writeConfig(dir, { signal: { port: 0, token: TEST_SIGNAL_TOKEN } })
  assert.deepEqual(
    await loadConnection({ configPath, agentId: TEST_AGENT_ID }),
    { ok: false, code: 'port_invalid' },
  )

  await writeConfig(dir, {
    signal: { port: 18085, token: TEST_SIGNAL_TOKEN },
    root: { agents: [{ id: 'some-other-agent', enabled: true }] },
  })
  assert.deepEqual(
    await loadConnection({ configPath, agentId: TEST_AGENT_ID }),
    { ok: false, code: 'agent_not_configured' },
  )

  await writeConfig(dir, {
    signal: { port: 18085, token: TEST_SIGNAL_TOKEN },
    root: { agents: [{ id: TEST_AGENT_ID, enabled: false }] },
  })
  assert.deepEqual(
    await loadConnection({ configPath, agentId: TEST_AGENT_ID }),
    { ok: false, code: 'agent_disabled' },
  )

  await writeFile(configPath, '{not-json', 'utf8')
  assert.deepEqual(
    await loadConnection({ configPath, agentId: TEST_AGENT_ID }),
    { ok: false, code: 'config_invalid' },
  )

  await rm(configPath)
  assert.deepEqual(
    await loadConnection({ configPath, agentId: TEST_AGENT_ID }),
    { ok: false, code: 'config_missing' },
  )
  assert.deepEqual(await loadConnection({}), { ok: false, code: 'config_path_missing' })
})

test('POST /event uses loopback, Bearer auth, and exactly the allow-listed payload', async (t) => {
  const receiver = await startReceiver()
  const dir = await temporaryDirectory(t)
  const configPath = await writeConfig(dir, {
    signal: { port: receiver.port, token: TEST_SIGNAL_TOKEN },
  })
  const bridge = createBridge({ configPath, agentId: TEST_AGENT_ID, timeoutMs: 1200 })
  t.after(async () => {
    bridge.dispose()
    await receiver.close()
  })

  const privatePromptMarker = 'PRIVATE_USER_PROMPT_9f5a1_august'
  assert.equal(bridge.start('session-main', 7), true)
  // The bridge API has no prompt/parameter for private text. These locals
  // demonstrate that nothing in delivery depends on either value.
  void privatePromptMarker
  assert.equal(bridge.complete('session-main', 7), true)
  await waitFor(() => receiver.requests.length === 2, { message: 'two lifecycle requests' })

  const [start, done] = receiver.requests
  for (const request of receiver.requests) {
    assert.equal(request.method, 'POST')
    assert.equal(request.url, '/event')
    assert.equal(request.headers.host, `127.0.0.1:${receiver.port}`)
    assert.equal(request.headers.authorization, `Bearer ${TEST_SIGNAL_TOKEN}`)
    assert.match(request.headers['content-type'], /^application\/json\b/i)
    assert.ok(!request.bodyText.includes(privatePromptMarker))
    assert.ok(!request.bodyText.includes(TEST_SIGNAL_TOKEN))
  }

  assert.deepEqual(start.body, {
    source: 'dsh_plugin',
    agent_id: TEST_AGENT_ID,
    kind: 'start',
    session_id: 'dsh:session-main',
    turn_id: '7',
    summary: '',
  })
  assert.deepEqual(done.body, {
    source: 'dsh_plugin',
    agent_id: TEST_AGENT_ID,
    kind: 'done',
    session_id: 'dsh:session-main',
    turn_id: '7',
    summary: DONE_SUMMARY,
  })
  for (const request of receiver.requests) {
    assert.deepEqual(Object.keys(request.body).sort(), [
      'agent_id', 'kind', 'session_id', 'source', 'summary', 'turn_id',
    ])
  }
  assert.deepEqual(Object.keys(bridge._sessions.get('session-main')).sort(), ['latestTurn', 'phase'])
})

test('one bounded retry recovers from a transient failure', async (t) => {
  const receiver = await startReceiver({ statuses: [503, 200] })
  const dir = await temporaryDirectory(t)
  const configPath = await writeConfig(dir, {
    signal: { port: receiver.port, token: TEST_SIGNAL_TOKEN },
  })
  const bridge = createBridge({ configPath, agentId: TEST_AGENT_ID })
  t.after(async () => {
    bridge.dispose()
    await receiver.close()
  })

  assert.equal(bridge.start('recoverable', 1), true)
  await waitFor(() => receiver.requests.length === 2, { message: 'retry' })
  await delay(50)
  assert.equal(receiver.requests.length, 2)
  assert.deepEqual(receiver.requests.map((request) => request.body.kind), ['start', 'start'])
  assert.equal(bridge.pendingCount, 0)
})

test('two failed attempts are final for the burst, but a later event retries', async (t) => {
  const receiver = await startReceiver({ statuses: [503, 503, 200] })
  const dir = await temporaryDirectory(t)
  const configPath = await writeConfig(dir, {
    signal: { port: receiver.port, token: TEST_SIGNAL_TOKEN },
  })
  const bridge = createBridge({
    configPath,
    agentId: TEST_AGENT_ID,
    timeoutMs: 1200,
  })
  t.after(async () => {
    bridge.dispose()
    await receiver.close()
  })

  bridge.start('session-main', 1)
  bridge.complete('session-main', 1)
  await waitFor(() => bridge._lastLoggedAt.has('http_503'), { message: 'final HTTP failure' })
  await delay(80)
  assert.equal(receiver.requests.length, 2, 'done in the failed burst must not be replayed')

  // A genuinely new event opens a new delivery attempt with fresh config;
  // the previously failed start/done burst is gone.
  bridge.start('session-main', 2)
  await waitFor(() => receiver.requests.length === 3, { message: 'later event' })
  assert.equal(receiver.requests[2].body.kind, 'start')
  assert.equal(receiver.requests[2].body.turn_id, '2')
  assert.equal(receiver.requests.filter((request) => request.body.kind === 'done').length, 0)
})

test('an authentication rejection is not retried', async (t) => {
  const receiver = await startReceiver({ statuses: [401, 200] })
  const dir = await temporaryDirectory(t)
  const configPath = await writeConfig(dir, {
    signal: { port: receiver.port, token: TEST_SIGNAL_TOKEN },
  })
  const bridge = createBridge({ configPath, agentId: TEST_AGENT_ID })
  t.after(async () => {
    bridge.dispose()
    await receiver.close()
  })

  bridge.start('session-main', 3)
  await waitFor(() => bridge._lastLoggedAt.has('http_401'), { message: 'HTTP 401 diagnostic' })
  await delay(80)
  assert.equal(receiver.requests.length, 1)
  for (const warning of Object.keys(bridge._lastLoggedAt)) {
    assert.ok(!warning.includes(TEST_SIGNAL_TOKEN))
  }
})

test('the default timeout is 1200 ms, with one retry and bounded total duration', async (t) => {
  const receiver = await startReceiver({ neverRespond: true })
  const dir = await temporaryDirectory(t)
  const configPath = await writeConfig(dir, {
    signal: { port: receiver.port, token: TEST_SIGNAL_TOKEN },
  })
  const bridge = createBridge({ configPath, agentId: TEST_AGENT_ID })
  t.after(async () => {
    bridge.dispose()
    await receiver.close()
  })

  const startedAt = performance.now()
  bridge.start('session-main', 11)
  await waitFor(() => bridge._lastLoggedAt.has('timeout'), {
    timeout: 5000,
    message: 'timeout diagnostic',
  })
  const elapsed = performance.now() - startedAt

  assert.equal(receiver.requests.length, 2)
  assert.ok(elapsed >= 2300, `two 1200 ms attempts should take about 2400 ms, took ${elapsed}`)
  assert.ok(elapsed < 4500, `timeouts must stop after one retry, took ${elapsed}`)
  assert.equal(bridge.pendingCount, 0)
})

test('pending queue is bounded and drops a whole oldest pending turn', async (t) => {
  const dir = await temporaryDirectory(t)
  const configPath = await writeConfig(dir, {
    signal: { port: 18088, token: TEST_SIGNAL_TOKEN },
  })
  const calls = []
  const fetchThatWaitsForAbort = (url, init) => new Promise((resolve, reject) => {
    calls.push(url)
    init.signal.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')), {
      once: true,
    })
  })
  const bridge = createBridge(
    { configPath, agentId: TEST_AGENT_ID, maxQueue: 2, timeoutMs: 5000 },
    { fetch: fetchThatWaitsForAbort },
  )
  t.after(() => bridge.dispose())

  // Separate sessions keep all queued starts independently relevant while the
  // active request waits, so the queue cap itself is what removes items.
  for (let turn = 1; turn <= 6; turn += 1) assert.equal(bridge.start(`queue-${turn}`, 1), true)
  await waitFor(() => calls.length === 1, { message: 'first active request' })
  assert.equal(bridge.pendingCount, 2, 'one active plus at most maxQueue pending items')
  assert.ok(bridge._lastLoggedAt.has('queue_overflow'))
  assert.deepEqual(
    bridge._queue.map((item) => [item.sessionId, item.kind]),
    [['queue-5', 'start'], ['queue-6', 'start']],
  )

  bridge.dispose()
  await delay(20)
  assert.equal(bridge.pendingCount, 0)
  assert.equal(bridge.disposed, true)
  assert.equal(bridge.start('session-main', 7), false)
  assert.equal(bridge.complete('session-main', 7), false)
})

test('dispose aborts the active request, clears pending work and retained credentials', async (t) => {
  const dir = await temporaryDirectory(t)
  const configPath = await writeConfig(dir, {
    signal: { port: 18089, token: TEST_SIGNAL_TOKEN },
  })
  const calls = []
  const fetchThatWaitsForAbort = (url, init) => new Promise((resolve, reject) => {
    calls.push(url)
    init.signal.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')), {
      once: true,
    })
  })
  const bridge = createBridge(
    { configPath, agentId: TEST_AGENT_ID, timeoutMs: 5000 },
    { fetch: fetchThatWaitsForAbort },
  )
  t.after(() => bridge.dispose())

  bridge.start('session-main', 1)
  await waitFor(() => calls.length === 1, { message: 'active request' })
  assert.ok(bridge._connectionCache)
  bridge.start('session-main', 2)
  assert.equal(bridge.pendingCount, 1)

  bridge.dispose()
  await delay(20)
  assert.equal(bridge.disposed, true)
  assert.equal(bridge._activeController, null)
  assert.equal(bridge.pendingCount, 0)
  assert.equal(bridge._sessions.size, 0)
  assert.equal(bridge._connectionCache, null)
  assert.equal(bridge._lastLoggedAt.size, 0)
  assert.equal(bridge.start('session-main', 3), false)
  assert.equal(bridge.complete('session-main', 3), false)
  assert.equal(bridge.closeWithoutNotification('session-main', 3), false)
  assert.equal(bridge.warnSafely(new Error('after dispose')), undefined)
  assert.doesNotThrow(() => bridge.dispose(), 'dispose is idempotent')
  assert.equal(calls.length, 1)
})
