import assert from 'node:assert/strict'
import path from 'node:path'
import test from 'node:test'
import { apply } from '../../hooks/dsh-aiwatch/index.js'
import {
  TEST_AGENT_ID,
  TEST_PLUGIN_TOKEN,
  TEST_SIGNAL_TOKEN,
  delay,
  mainSession,
  mockCtx,
  startReceiver,
  temporaryDirectory,
  turnEnd,
  turnStart,
  unusedPort,
  waitFor,
  writeConfig,
  writeJson,
} from './helpers.mjs'

async function install(t, { receiverOptions, appOptions, configOverrides } = {}) {
  const receiver = await startReceiver(receiverOptions)
  const dir = await temporaryDirectory(t)
  const configPath = await writeConfig(dir, {
    signal: { port: receiver.port, token: TEST_SIGNAL_TOKEN },
    ...(configOverrides ?? {}),
  })
  const host = mockCtx()
  apply(host.ctx, { configPath, agentId: TEST_AGENT_ID, timeoutMs: 1200, ...(appOptions ?? {}) })
  t.after(async () => {
    host.dispose()
    await receiver.close()
  })
  return { receiver, dir, configPath, host }
}

test('real apply sends start then one successful done, suppresses duplicates and stale turns', async (t) => {
  const { receiver, host } = await install(t)
  const session = mainSession('session-main')
  const privatePrompt = 'PRIVATE_USER_PROMPT never send this text 7e3b'
  const privateAnswer = 'PRIVATE_ASSISTANT_ANSWER never send this text c92a'

  assert.doesNotThrow(() => {
    host.emit(session, {
      type: 'turn/start',
      data: { turn: 1, prompt: privatePrompt, input: privatePrompt },
    })
    host.emit(session, {
      type: 'turn/end',
      data: {
        turn: 1,
        reason: { kind: 'completed', message: privateAnswer },
        result: privateAnswer,
      },
    })
  })
  await waitFor(() => receiver.requests.length === 2, { message: 'start and done of turn 1' })

  assert.equal(host.warnings.length, 0)
  assert.deepEqual(receiver.requests.map((request) => request.body), [
    {
      source: 'dsh_plugin',
      agent_id: 'dsh-main',
      kind: 'start',
      session_id: 'dsh:session-main',
      turn_id: '1',
      summary: '',
    },
    {
      source: 'dsh_plugin',
      agent_id: 'dsh-main',
      kind: 'done',
      session_id: 'dsh:session-main',
      turn_id: '1',
      summary: 'DeepSeek Harness 本轮任务已完成',
    },
  ])
  for (const request of receiver.requests) {
    assert.ok(!request.bodyText.includes(privatePrompt))
    assert.ok(!request.bodyText.includes(privateAnswer))
    assert.ok(!request.bodyText.includes(TEST_SIGNAL_TOKEN))
    assert.ok(!request.bodyText.includes('api_key'))
    assert.equal(request.method, 'POST')
    assert.equal(request.url, '/event')
    assert.equal(request.headers.authorization, `Bearer ${TEST_SIGNAL_TOKEN}`)
  }

  // Same-turn duplicates and a late start for an already-ended turn do nothing.
  host.emit(session, turnStart(1))
  host.emit(session, turnEnd(1))
  host.emit(session, turnEnd(1))
  await delay(100)
  assert.equal(receiver.requests.length, 2)

  // A real next turn is delivered exactly once.
  host.emit(session, turnStart(2))
  host.emit(session, turnEnd(2))
  await waitFor(() => receiver.requests.length === 4, { message: 'turn 2' })
  host.emit(session, turnEnd(1)) // stale relative to turn 2
  host.emit(session, turnEnd(2)) // duplicate current
  host.emit(session, turnStart(2)) // duplicate start for completed current turn
  await delay(100)
  assert.equal(receiver.requests.length, 4)
  assert.deepEqual(
    receiver.requests.map((request) => [request.body.turn_id, request.body.kind]),
    [['1', 'start'], ['1', 'done'], ['2', 'start'], ['2', 'done']],
  )
})

test('cancelled, error, interrupted and other non-successful ends never notify done', async (t) => {
  const { receiver, host } = await install(t)
  const session = mainSession('session-failures')
  const privateFailure = 'PRIVATE_FAILURE_DETAILS_do_not_send_6d1f'
  const nonSuccess = [
    ['aborted', { cancelCause: { kind: 'user' }, message: privateFailure }],
    ['error', { error: { message: privateFailure, code: 'E_PRIVATE' } }],
    ['interrupted', { message: privateFailure }],
    ['blocked', { message: privateFailure }],
    ['max-tokens', { message: privateFailure }],
    ['forked', { message: privateFailure }],
    ['COMPLETED', {}],
    ['future-plugin-extension', { detail: privateFailure }],
  ]

  let turn = 0
  for (const [kind, extra] of nonSuccess) {
    turn += 1
    assert.doesNotThrow(() => {
      host.emit(session, {
        type: 'turn/start',
        data: { turn, prompt: privateFailure, message: privateFailure },
      })
      host.emit(session, {
        type: 'turn/end',
        data: { turn, reason: { kind, ...extra }, message: privateFailure },
      })
    })
  }
  // Also cover missing reason or missing reason.kind, which are not proof of success.
  turn += 1
  host.emit(session, turnStart(turn))
  host.emit(session, { type: 'turn/end', data: { turn, reason: {} } })
  turn += 1
  host.emit(session, turnStart(turn))
  host.emit(session, { type: 'turn/end', data: { turn } })

  await delay(150)
  assert.equal(receiver.requests.length, 0, 'failed/cancelled starts and ends were all suppressed')

  // A later real successful turn works; no old suppressed events are replayed.
  const successfulTurn = turn + 1
  host.emit(session, turnStart(successfulTurn))
  host.emit(session, turnEnd(successfulTurn))
  await waitFor(() => receiver.requests.length === 2, { message: 'later successful turn' })
  await delay(50)
  assert.equal(receiver.requests.length, 2)
  assert.deepEqual(
    receiver.requests.map((request) => [request.body.turn_id, request.body.kind]),
    [[String(successfulTurn), 'start'], [String(successfulTurn), 'done']],
  )
  assert.ok(receiver.requests.every((request) => !request.bodyText.includes(privateFailure)))
  assert.equal(host.warnings.length, 0)
})

test('subagent headers are ignored while ordinary, side, and rewind user sessions are tracked', async (t) => {
  const { receiver, host } = await install(t)
  const ignored = [
    mainSession('subagent-parent', { parentSession: 'parent', origin: 'subagent', delegationDepth: 1 }),
    mainSession('subagent-no-depth', { parentSession: 'parent', origin: 'subagent' }),
    mainSession('child-depth-only', { parentSession: 'parent', delegationDepth: 1 }),
    mainSession('unknown-future-origin', { origin: 'background-future', delegationDepth: 0 }),
  ]
  for (const session of ignored) {
    host.emit(session, turnStart(1))
    host.emit(session, turnEnd(1))
  }
  await delay(120)
  assert.equal(receiver.requests.length, 0)

  const tracked = [
    mainSession('ordinary-dsh-session'),
    mainSession('side-session', { parentSession: 'ordinary-dsh-session', origin: 'side' }),
    mainSession('rewind-session', {
      parentSession: 'ordinary-dsh-session',
      origin: 'rewind',
      delegationDepth: 0,
    }),
  ]
  for (const session of tracked) {
    host.emit(session, turnStart(1))
    host.emit(session, turnEnd(1))
  }
  await waitFor(() => receiver.requests.length === 6, { message: 'user-facing sessions' })
  assert.deepEqual(
    receiver.requests.map((request) => [request.body.session_id, request.body.kind]),
    [
      ['dsh:ordinary-dsh-session', 'start'],
      ['dsh:ordinary-dsh-session', 'done'],
      ['dsh:side-session', 'start'],
      ['dsh:side-session', 'done'],
      ['dsh:rewind-session', 'start'],
      ['dsh:rewind-session', 'done'],
    ],
  )
  assert.ok(receiver.requests.every((request) => !request.body.session_id.includes('subagent')))
  assert.equal(host.warnings.length, 0)
})

test('AIWatch offline is swallowed, creates no unhandled rejection, and later events recover', async (t) => {
  const port = await unusedPort()
  const dir = await temporaryDirectory(t)
  const configPath = await writeConfig(dir, {
    signal: { port, token: TEST_SIGNAL_TOKEN },
  })
  const host = mockCtx()
  apply(host.ctx, { configPath, agentId: TEST_AGENT_ID, timeoutMs: 300 })
  t.after(() => host.dispose())

  const unhandled = []
  const onUnhandled = (error) => unhandled.push(error)
  process.on('unhandledRejection', onUnhandled)
  t.after(() => process.off('unhandledRejection', onUnhandled))

  const session = mainSession('session-offline')
  assert.doesNotThrow(() => {
    host.emit(session, turnStart(1))
    host.emit(session, turnEnd(1))
  })
  await waitFor(() => host.warnings.some((warning) => warning.includes('无法连接 AIWatch')), {
    message: 'safe offline diagnostic',
  })
  await delay(100)
  assert.deepEqual(unhandled, [])
  assert.equal(host.warnings.length, 1)
  assert.ok(!host.warnings.join('\n').includes(TEST_SIGNAL_TOKEN))

  // The same AIWatch endpoint coming online later accepts genuinely new turns.
  const receiver = await startReceiver({ port })
  t.after(() => receiver.close())
  host.emit(session, turnStart(2))
  host.emit(session, turnEnd(2))
  await waitFor(() => receiver.requests.length === 2, { message: 'recovery on next turn' })
  assert.deepEqual(
    receiver.requests.map((request) => [request.body.turn_id, request.body.kind]),
    [['2', 'start'], ['2', 'done']],
  )
  await delay(50)
  assert.deepEqual(unhandled, [])
  assert.equal(receiver.requests.some((request) => request.body.turn_id === '1'), false)
})

test('disposing the real registration aborts pending HTTP work and prevents timer leaks', async (t) => {
  const { receiver, host } = await install(t, {
    receiverOptions: { neverRespond: true },
    appOptions: { timeoutMs: 100 },
  })
  const session = mainSession('session-dispose')
  host.emit(session, turnStart(1))
  host.emit(session, turnEnd(1))
  await waitFor(() => receiver.requests.length === 1, { message: 'active start request' })

  host.dispose()
  // Without dispose, a 100 ms timeout would fire, retry, and log by now.
  await delay(300)
  assert.equal(receiver.requests.length, 1)
  assert.deepEqual(host.warnings, [])
  assert.doesNotThrow(() => host.emit(session, turnEnd(1)))
  assert.equal(receiver.requests.length, 1)
})

test('apply reads adjacent plugin.json when signal.token is encrypted, and enabled:false disables it', async (t) => {
  const receiver = await startReceiver()
  const dir = await temporaryDirectory(t)
  const signalPort = await unusedPort()
  const configPath = await writeConfig(dir, {
    signal: {
      port: signalPort,
      token: 'dpapi:FAKE_CIPHERTEXT_MUST_NOT_BE_SENT',
    },
  })
  const connectionPath = await writeJson(path.join(dir, 'plugin.json'), {
    http_enabled: true,
    port: receiver.port,
    token: TEST_PLUGIN_TOKEN,
  })
  const host = mockCtx()
  apply(host.ctx, { configPath, agentId: TEST_AGENT_ID, timeoutMs: 1200 })
  t.after(async () => {
    host.dispose()
    await receiver.close()
  })

  const session = mainSession('session-connection')
  host.emit(session, turnStart(1))
  host.emit(session, turnEnd(1))
  await waitFor(() => receiver.requests.length === 2, { message: 'connection-file delivery' })
  for (const request of receiver.requests) {
    assert.equal(request.headers.authorization, `Bearer ${TEST_PLUGIN_TOKEN}`)
    assert.ok(!request.bodyText.includes('dpapi:'))
    assert.ok(!request.bodyText.includes(TEST_PLUGIN_TOKEN))
  }
  assert.ok(host.warnings.some((warning) => warning.includes('加密值')))
  assert.ok(!host.warnings.join('\n').includes('FAKE_CIPHERTEXT'))
  assert.ok(!host.warnings.join('\n').includes(TEST_PLUGIN_TOKEN))
  assert.equal(connectionPath, path.join(dir, 'plugin.json'))

  // Explicit plugin configuration can disable all callbacks without I/O.
  const disabledHost = mockCtx()
  apply(disabledHost.ctx, {
    enabled: false,
    configPath,
    agentId: TEST_AGENT_ID,
    timeoutMs: 100,
  })
  t.after(() => disabledHost.dispose())
  disabledHost.emit(mainSession('disabled-session'), turnStart(1))
  disabledHost.emit(mainSession('disabled-session'), turnEnd(1))
  await delay(100)
  assert.equal(receiver.requests.length, 2)
  assert.deepEqual(disabledHost.warnings, [])
})
