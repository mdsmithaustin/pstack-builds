import assert from 'node:assert/strict'
import { spawnSync, execFileSync } from 'node:child_process'
import { once } from 'node:events'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { setTimeout as delay } from 'node:timers/promises'

const launcher = path.resolve(import.meta.dirname, '../../workshop/workshop.mjs')
const build = execFileSync(process.execPath, [launcher, 'prepare'], { encoding: 'utf8' }).trim()
const { run } = await import(build + '/session.mjs')
const first = 'What happens if delivery fails?'
const second = 'Which action retries delivery?'
const pixel = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64')

async function review(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'workshop-interrupted-'))
  const dir = root + '/session'
  const at = name => dir + '/' + name
  const json = name => JSON.parse(fs.readFileSync(at(name)))
  const session = (cmd, arg) => run(cmd, dir, arg)
  const opened = await session('open', path.join(import.meta.dirname, 'example.json'))
  const { origin, pathname } = new URL(opened.url)
  const id = pathname.split('/').at(-1)
  const { port } = new URL(origin)
  const editor = (...args) => execFileSync(process.execPath, [build + '/editor/dist/cli.mjs', ...args], {
    stdio: 'ignore',
    env: {
      PATH: process.env.PATH, HOME: dir + '/home', LAVISH_AXI_STATE_DIR: dir + '/runtime',
      LAVISH_AXI_PORT: port, LAVISH_AXI_NO_OPEN: '1', LAVISH_AXI_TELEMETRY: '0',
    },
  })
  const stop = () => editor('stop', '--port', port)
  t.after(() => {
    stop()
    fs.rmSync(root, { recursive: true, force: true })
  })
  return {
    root, dir, at, json, session, opened, editor, stop,
    // The Conversation box posts the same request.
    async send(prompt, { endSession, ...item } = {}) {
      const response = await fetch(`${origin}/api/${id}/prompts`, {
        method: 'POST',
        headers: { origin, 'content-type': 'application/json' },
        body: JSON.stringify({ prompts: [{ prompt, tag: 'message', ...item }], endSession }),
      })
      assert.equal(response.status, 200)
    },
    // An open review tab keeps the editor running after Send & End.
    async visit() {
      const tab = new WebSocket(origin.replace('http', 'ws') + '/events/' + id, { headers: { origin } })
      await once(tab, 'message')
      return () => tab.close()
    },
    async attach() {
      const response = await fetch(`${origin}/api/${id}/attachments`, {
        method: 'POST', headers: { origin, 'content-type': 'image/png' }, body: pixel,
      })
      assert.equal(response.status, 200)
      return (await response.json()).attachment
    },
    editorStatus: () => json('runtime/state.json').sessions[id].status,
    replies: text => json('runtime/state.json').sessions[id].chat
      .filter(entry => entry.role === 'agent' && entry.text.includes(text)).length,
    saved: n => json(`feedback-${n}.json`).map(item => item.prompt),
    block: name => fs.mkdirSync(at(name)),
    unblock: name => fs.rmdirSync(at(name)),
    cli: (cmd, arg, env = {}, preload = []) => spawnSync(process.execPath,
      [...preload, launcher, cmd, dir, ...(arg ? [].concat(arg) : [])],
      { encoding: 'utf8', timeout: 30000, env: { ...process.env, ...env } }),
  }
}
const proposal = key => ({ key, changes: [['/title', 'A new proposal']], reply: 'Consider this proposal.' })
const answer = key => ({ key, changes: [], reply: 'Delivery can be retried.' })
const messages = ({ pending }) => pending?.map(item => item.prompt)

test('a retry returns the saved message before the next one', async t => {
  const { json, session, send, saved, block, unblock, replies, at } = await review(t)
  await send(first)
  block('pending.json')
  await assert.rejects(session('next', '2'), /EISDIR/)
  unblock('pending.json')
  const bytes = fs.readFileSync(at('feedback-1.json'))

  await send(second)
  const recovered = await session('next', '1')
  assert.deepEqual(messages(recovered), [first])
  assert.deepEqual(fs.readFileSync(at('feedback-1.json')), bytes)
  assert.equal((await session('next', '1')).key, recovered.key)

  await session('reply', answer(recovered.key))
  assert.deepEqual(messages(await session('next', '2')), [second])
  assert.deepEqual([saved(1), saved(2)], [[first], [second]])
  assert.equal(json('state.json').rounds.length, 1)
  assert.equal(replies('Delivery can be retried.'), 1)
})

function killAtFeedback(root, when) {
  const kill = root + '/kill.mjs'
  fs.writeFileSync(kill, `import fs from 'node:fs'
import { syncBuiltinESMExports } from 'node:module'
const [name, file, index] = '${when}' === 'staged'
  ? ['writeFileSync', '/feedback-1.json.new', 0] : ['renameSync', '/feedback-1.json', 1]
const write = fs[name]
fs[name] = (...args) => {
  write(...args)
  if (String(args[index]).endsWith(file)) process.kill(process.pid, 'SIGKILL')
}
syncBuiltinESMExports()
`)
  return ['--import', kill]
}

test('a kill after the feedback write keeps the message through every other command', async t => {
  const { root, at, json, session, opened, send, saved, cli } = await review(t)
  await send(first)
  assert.equal(cli('next', '2', {}, killAtFeedback(root, 'committed')).signal, 'SIGKILL')
  const state = fs.readFileSync(at('state.json'))

  const edit = root + '/edit.json'
  fs.writeFileSync(edit, JSON.stringify(proposal(opened.key)))
  const refused = cli('revise', edit)
  assert.equal(refused.status, 1, 'revise accepted a change before the saved message')
  assert.match(refused.stderr, /run next DIR/)
  const save = { action: 'save', key: opened.key, brief: 'Another brief.', notes: [] }
  for (const [cmd, arg] of [['revise', proposal(opened.key)], ['reply', answer(opened.key)],
    ['preview', proposal(opened.key)], ['writeBrief', save], ['close']])
    await assert.rejects(session(cmd, arg), /run next DIR/, cmd)
  assert.deepEqual(fs.readFileSync(at('state.json')), state)
  assert.match((await session('status')).savedFeedback, /run next DIR/)

  assert.equal((await session('open')).url, opened.url)
  await send(second)
  const recovered = await session('next', '1')
  assert.deepEqual(messages(recovered), [first])
  assert.equal(recovered.savedFeedback, undefined)
  await session('reply', answer(recovered.key))
  assert.deepEqual(messages(await session('next', '2')), [second])
  assert.deepEqual([saved(1), saved(2)], [[first], [second]])
  assert.equal(json('state.json').rounds.length, 1)
})

function killHalfway(root, target) {
  const kill = root + '/kill.mjs'
  fs.writeFileSync(kill, `import fs from 'node:fs'
import { syncBuiltinESMExports } from 'node:module'
const write = fs.writeFileSync
fs.writeFileSync = (file, body, ...rest) => {
  if (!${target}.test(file)) return write(file, body, ...rest)
  write(file, body.slice(0, body.length / 2), ...rest)
  process.kill(process.pid, 'SIGKILL')
}
syncBuiltinESMExports()
`)
  return ['--import', kill]
}

test('an experiment cut short by a kill is written whole on retry', async t => {
  const { root, at, json, session, opened, send, cli, replies } = await review(t)
  const experiment = JSON.parse(fs.readFileSync(path.join(import.meta.dirname, 'experiment.json')))
  const data = { key: opened.key, command: 'module', module: experiment }
  await send('Workshop / Reuse experiment\n\nContext data:\n' + JSON.stringify(data), { tag: 'button' })
  const before = fs.readdirSync(at('modules'))
  assert.equal(cli('next', '2', {}, killHalfway(root, /\/session\/modules\//)).signal, 'SIGKILL')
  const [partial] = fs.readdirSync(at('modules')).filter(name => !before.includes(name))
  const [name] = partial.match(/^[a-f0-9]{64}\.json/)
  if (partial !== name) fs.copyFileSync(at('modules/' + partial), at('modules/' + name))
  assert.throws(() => json('modules/' + name), SyntaxError)

  await session('next', '1')
  const { key } = await session('status')
  await session('revise', proposal(key))
  const { title, experiments } = json('current.json')
  assert.equal(title, 'A new proposal')
  assert.deepEqual(experiments.find(item => item.id === experiment.id), experiment)
  assert.equal(replies('Updated the proposal.'), 1)
})

// Answers the Codex requests Workshop makes to read one Figma frame.
function fakeFigma(root) {
  fs.writeFileSync(root + '/codex', `#!/usr/bin/env node
if (process.argv[2] === 'mcp') {
  console.log(JSON.stringify([{ enabled: true, name: 'Figma', transport: { url: 'https://mcp.figma.com/mcp' } }]))
} else require('node:readline').createInterface({ input: process.stdin }).on('line', line => {
  const { id, method, params } = JSON.parse(line)
  if (id == null) return
  const content = {
    get_metadata: { type: 'text', text: '<frame id="1:5" name="Return" width="100" height="80" />' },
    get_screenshot: { type: 'image', mimeType: 'image/png', data: '${pixel.toString('base64')}' },
  }
  const result = {
    'thread/start': { thread: { id: 'test' } },
    'mcpServerStatus/list': { data: [{ name: 'Figma', tools: { get_metadata: {}, get_screenshot: {} } }] },
    'mcpServer/tool/call': { content: [content[params?.tool]] },
  }[method] ?? {}
  console.log(JSON.stringify({ id, result }))
})
`, { mode: 0o700 })
  return { PATH: root + path.delimiter + process.env.PATH }
}

test('a Figma frame cut short by a kill is recovered once with its image whole', async t => {
  const { root, at, json, send, saved, cli, replies } = await review(t)
  const env = fakeFigma(root)
  const link = 'https://www.figma.com/design/ABC/Returns?node-id=1-5'
  await send(link)
  const targets = [/\/session\/references\/.+\.json/, /\/session\/references\/.+\.png/, /\/site\/references\/.+\.png/]
  for (const target of targets) {
    const { signal, stdout } = cli('next', '2', env, killHalfway(root, target))
    assert.equal(signal, 'SIGKILL', `${target} was not reached: ${stdout}`)
    assert.deepEqual(saved(1), [link])
  }

  for (let n = 0; n < 2; n++) {
    const { status, stderr } = cli('next', '1', env)
    assert.equal(status, 0, stderr)
  }
  const { draft, rounds } = json('state.json')
  assert.equal(draft.sources?.length, 1)
  const image = draft.sources[0].reference.snapshot.sha256 + '.png'
  for (const folder of ['references/', 'site/references/'])
    assert.deepEqual(fs.readFileSync(at(folder + image)), pixel, folder)
  assert.equal(rounds.length, 1)
  assert.equal(replies('Review the Figma frame'), 1)
})

test('a message saved as the review ends survives reopening', async t => {
  const { json, at, session, send } = await review(t)
  await send(first)
  await session('next', '2')
  // A kill between the feedback write and the state write leaves the older state.
  const { pending, ...state } = json('state.json')
  fs.writeFileSync(at('state.json'), JSON.stringify({ ...state, ended: true }))
  await assert.rejects(session('close'), /run next DIR/)
  await session('reopen')
  assert.deepEqual(messages(await session('next', '1')), [first])
  fs.writeFileSync(at('state.json'), JSON.stringify({ ...state, ended: true }))
  assert.deepEqual(messages(await session('next', '1')), [first])
})

for (const [name, ending] of [['a final message', first], ['a final answer', 'Q1: B']]) {
  test(`${name} sent with Send & End survives a failed state write`, async t => {
    const { at, json, session, send, saved, visit, block, unblock } = await review(t)
    const leave = await visit()
    await send(ending, { endSession: true })
    block('state.json.new')
    await assert.rejects(session('next', '2'), /EISDIR/)
    unblock('state.json.new')
    leave()
    assert.deepEqual(saved(1), [ending])
    assert.ok(!json('state.json').ended)

    // The editor rewrites its own state in place, so recovery can meet a partial file.
    const editor = fs.readFileSync(at('runtime/state.json'))
    fs.writeFileSync(at('runtime/state.json'), '')
    const recovered = await session('next', '1')
    fs.writeFileSync(at('runtime/state.json'), editor)
    assert.equal(recovered.ended, true)
    if (ending === first) {
      assert.deepEqual(messages(recovered), [first])
      await session('reply', answer(recovered.key))
    } else assert.equal(json('current.json').questions[0].answer, 1)
    const { ended, receipt, rounds } = json('state.json')
    assert.deepEqual([ended, receipt, rounds.length], [true, undefined, 1])
    assert.equal((await session('next', '1')).ended, true)
  })
}

for (const when of ['staged', 'committed']) {
  test(`a kill once the final message is ${when} keeps the review ended`, async t => {
    const { root, at, json, session, send, visit, cli, replies } = await review(t)
    const leave = await visit()
    await send(first, { endSession: true })
    assert.equal(cli('next', '2', {}, killAtFeedback(root, when)).signal, 'SIGKILL')
    const file = at('feedback-1.json')
    if (when === 'staged') {
      await assert.rejects(session('next', '1'), error => error.message.includes(file + '.new'))
      fs.renameSync(file + '.new', file)
    }
    await session('open')
    const recovered = await session('next', '1')
    assert.deepEqual(messages(recovered), [first])
    assert.equal(recovered.ended, true)
    await session('reply', answer(recovered.key))
    assert.equal(json('state.json').receipt, undefined)
    assert.equal(replies('Delivery can be retried.'), 0)
    leave()
  })
}

test('a final message is saved when the ended state cannot be written', async t => {
  const { json, session, send, saved, visit, block, unblock, replies } = await review(t)
  const leave = await visit()
  await send(first, { endSession: true })
  block('review-ended')
  await assert.rejects(session('next', '2'), /EISDIR/)
  unblock('review-ended')
  assert.deepEqual(saved(1), [first])
  const recovered = await session('next', '1')
  assert.deepEqual(messages(recovered), [first])
  assert.equal(recovered.ended, true)
  await session('reply', answer(recovered.key))
  assert.equal(json('state.json').receipt, undefined)
  assert.equal(replies('Delivery can be retried.'), 0)
  leave()
})

test('an ended review does not end a message saved after the editor reopened', async t => {
  const { root, at, session, send, visit, editor, cli, replies } = await review(t)
  const leave = await visit()
  await send(first, { endSession: true })
  assert.equal(cli('next', '2', {}, killAtFeedback(root, 'committed')).signal, 'SIGKILL')
  fs.renameSync(at('feedback-1.json'), root + '/kept.json')
  // Workshop's own reopen can be interrupted after the editor has reopened.
  editor(at('site/index.html'), '--reopen')
  await send(second)
  assert.equal(cli('next', '2', {}, killAtFeedback(root, 'staged')).signal, 'SIGKILL')
  fs.renameSync(at('feedback-1.json.new'), at('feedback-1.json'))
  const recovered = await session('next', '1')
  assert.deepEqual(messages(recovered), [second])
  assert.ok(!recovered.ended)
  await session('reply', answer(recovered.key))
  assert.equal(replies('Delivery can be retried.'), 1)
  leave()
})

test('a saved final message is recovered after a refused reply and an editor shutdown', async t => {
  const { json, session, send, visit, stop, block, unblock, replies } = await review(t)
  await send(first)
  const { key } = await session('next', '2')
  const leave = await visit()
  await send(second, { endSession: true })
  assert.match((await session('reply', answer(key))).replyPending, /Reply not sent because the review ended/)
  block('state.json.new')
  await assert.rejects(session('next', '1'), /EISDIR/)
  unblock('state.json.new')
  leave()
  stop()
  const recovered = await session('next', '1')
  assert.deepEqual(messages(recovered), [second])
  assert.equal(recovered.ended, true)
  await session('reply', answer(recovered.key))
  assert.match(json('state.json').receipt, /Delivery can be retried/)
  assert.equal(replies('Delivery can be retried.'), 0)
  await session('reopen')
  await session('next', '1')
  assert.equal(replies('Delivery can be retried.'), 1)
})

test('reopening continues a review whose final message was saved', async t => {
  const { session, send, visit, block, unblock, replies } = await review(t)
  const leave = await visit()
  await send(first, { endSession: true })
  block('state.json.new')
  await assert.rejects(session('next', '2'), /EISDIR/)
  unblock('state.json.new')
  await session('reopen')
  const recovered = await session('next', '1')
  assert.deepEqual(messages(recovered), [first])
  assert.ok(!recovered.ended)
  await session('reply', answer(recovered.key))
  assert.equal(replies('Delivery can be retried.'), 1)
  leave()
})

for (const [name, opening, blocked, text] of [
  ['a message that needs a reply', first, 'pending.json', 'Delivery can be retried.'],
  ['a locally handled answer', 'Q1: B', 'site/walkthrough.html.new', 'Q1'],
]) {
  test(`a later Send & End is collected after ${name}`, async t => {
    const { json, session, send, visit, block, unblock, replies, editorStatus } = await review(t)
    await send(opening)
    block(blocked)
    await assert.rejects(session('next', '2'), /EISDIR/)
    unblock(blocked)
    const leave = await visit()
    await send(second, { endSession: true })

    let recovered = await session('next', '1')
    if (opening === first) {
      assert.deepEqual(messages(recovered), [first])
      recovered = await session('reply', answer(recovered.key))
    }
    assert.match(recovered.replyPending, /Reply not sent because the review ended.*next DIR to collect/)
    assert.equal(json('state.json').rounds.length, 1)

    const final = await session('next', '1')
    assert.deepEqual(messages(final), [second])
    assert.equal(final.ended, true)
    assert.match(final.replyPending, /Review ended.*reopen DIR/)
    await session('reply', answer(final.key))
    assert.equal((await session('next', '1')).ended, true)
    assert.equal(editorStatus(), 'ended')
    assert.equal(replies(text), 0)

    await session('reopen')
    assert.equal((await session('next', '1')).replyPending, undefined)
    assert.equal(replies(text), 1)
    leave()
  })
}

test('an unsent reply still stops the next poll when the editor is unavailable', async t => {
  const { json, session, opened, stop, block, unblock } = await review(t)
  block('current.json.new')
  await assert.rejects(session('revise', proposal(opened.key)), /EISDIR/)
  unblock('current.json.new')
  stop()
  await assert.rejects(session('next', '1'), /server connection failed/)
  assert.match(json('state.json').receipt, /Consider this proposal/)
  assert.match((await session('status')).replyPending, /Reply unconfirmed/)
})

test('an older refused reply does not end a saved message after reopening', async t => {
  const { session, send, saved, visit, block, unblock, replies } = await review(t)
  const third = 'Who approves the retry?'
  await send(first)
  const { key } = await session('next', '2')
  const leave = await visit()
  await send(second, { endSession: true })
  assert.match((await session('reply', answer(key))).replyPending, /Reply not sent because the review ended/)
  block('state.json.new')
  await assert.rejects(session('next', '1'), /EISDIR/)
  unblock('state.json.new')

  await session('reopen')
  await send(third, { endSession: true })
  const recovered = await session('next', '1')
  assert.deepEqual(messages(recovered), [second])
  assert.ok(!recovered.ended)
  await session('reply', answer(recovered.key))
  const final = await session('next', '1')
  assert.deepEqual(messages(final), [third])
  assert.equal(final.ended, true)
  assert.deepEqual([saved(1), saved(2), saved(3)], [[first], [second], [third]])
  assert.equal(replies('Delivery can be retried.'), 0)

  await session('reopen')
  await session('next', '1')
  assert.equal(replies('Delivery can be retried.'), 1)
  leave()
})

test('an image without text is recovered and an empty message is never saved', async t => {
  const { at, json, session, send, attach, block, unblock } = await review(t)
  await send('')
  await send('\n\nCanvas focus: {}')
  assert.equal((await session('next', '1')).pending, undefined)
  assert.equal(fs.existsSync(at('feedback-1.json')), false)

  const { id } = await attach()
  await send('', { uid: ' ', tag: '', attachments: [{ id, name: 'failure.png' }] })
  block('pending.json')
  await assert.rejects(session('next', '2'), /EISDIR/)
  unblock('pending.json')
  const [{ attachments: [{ path: file }] }] = json('feedback-1.json')
  fs.renameSync(file, file + '.kept')
  for (const damage of [() => {}, () => fs.writeFileSync(file, ''), () => fs.mkdirSync(file)]) {
    damage()
    await assert.rejects(session('next', '1'), error => error.message.includes(at('feedback-1.json')))
    fs.rmSync(file, { recursive: true, force: true })
  }
  fs.renameSync(file + '.kept', file)
  const { key, pending } = await session('next', '1')
  assert.deepEqual(pending.map(item => item.attachments.map(image => [image.id, image.name])), [[[id, 'failure.png']]])
  assert.equal(json('feedback-1.json').length, 1)

  await session('reply', answer(key))
  await send(first, { attachments: [{ id }] })
  block('pending.json')
  await assert.rejects(session('next', '2'), /EISDIR/)
  unblock('pending.json')
  fs.rmSync(file)
  assert.deepEqual(messages(await session('next', '1')), [first])
})

test('conflicting or incomplete feedback is kept for reconciliation', async t => {
  const { root, dir, at, session, opened, send, cli } = await review(t)
  await send(first)
  const file = at('feedback-1.json')
  const batch = (text, item) => JSON.stringify([
    { uid: 'item-0', prompt: text, selector: '', tag: 'message', text: 'Freeform message', ...item }])
  const cases = {
    'a leftover temporary copy': { '.new': batch(first) },
    'two copies': { '': batch(first), '.new': batch(second) },
    'truncated JSON': { '': batch(first).slice(0, -9) },
    'an empty batch': { '': '[]' },
    'another shape': { '': JSON.stringify([{ uid: 'item-0', text: first }]) },
    'no text or image': { '': batch('') },
    'only the canvas focus': { '': batch('\n\nCanvas focus: {}') },
    'a blank identifier': { '': batch(first, { uid: ' ' }) },
    'a selector of another type': { '': batch(first, { selector: 1 }) },
    'an unusable image': { '': batch('', { attachments: [{}] }) },
    'an image without its details': { '': batch(first, { attachments: [{ id: 'a.png', path: root, mime: 'image/png' }] }) },
    'repeated items': { '': JSON.stringify([...JSON.parse(batch(first)), ...JSON.parse(batch(second))]) },
  }
  for (const [name, copies] of Object.entries(cases)) {
    const entries = Object.entries(copies).map(([suffix, text]) => [file + suffix, text])
    for (const [copy, text] of entries) fs.writeFileSync(copy, text)
    for (const cmd of ['next', 'listen', 'close'])
      await assert.rejects(session(cmd, cmd === 'close' ? undefined : '1'), error => {
        for (const [copy] of entries) assert.ok(error.message.includes(copy), `${name}: ${error.message}`)
        return true
      }, name)
    for (const [copy] of entries) assert.ok((await session('status')).savedFeedback.includes(copy), name)
    for (const [copy, text] of entries) assert.equal(fs.readFileSync(copy, 'utf8'), text, name)
    if (name === 'two copies') {
      const { status, stderr } = cli('next', '1')
      assert.equal(status, 1)
      assert.ok(stderr.includes(file) && stderr.includes(file + '.new'))
    }
    for (const [copy] of entries) fs.rmSync(copy)
  }

  // A background listener has no output, so status has to explain why it stopped.
  fs.writeFileSync(file, '[')
  fs.writeFileSync(root + '/codex', '#!/bin/sh\nexit 1\n', { mode: 0o700 })
  const env = { PATH: root + path.delimiter + process.env.PATH, CODEX_HOME: root }
  const live = cli('open', ['--harness', 'codex'], env)
  assert.equal(live.status, 0, live.stderr)
  for (let n = 0; n < 100 && fs.existsSync(dir + '/listener.json'); n++) await delay(100)
  const status = JSON.parse(cli('status').stdout)
  assert.equal(status.listener, null)
  assert.ok(status.savedFeedback.includes(file))

  fs.rmSync(file)
  assert.equal((await session('status')).key, opened.key)
  assert.deepEqual(messages(await session('next', '2')), [first])
})

test('publication finishes before an interrupted reply is sent', async t => {
  const { at, json, session, opened, replies, block, unblock } = await review(t)
  let { key } = opened
  // These are the writes from state.json to site/index.html.
  for (const name of ['current.json', 'handoff.md', 'proposal.md', 'site/snapshot.json', 'site/index.html']) {
    const title = 'Proposal for ' + name
    const reply = 'Consider ' + name
    block(name + '.new')
    await assert.rejects(session('revise', { key, changes: [['/title', title]], reply }), /EISDIR/)
    const status = await session('status')
    assert.match(status.replyPending ?? '', /Pause an active listener.*Conversation.*next DIR/, name)
    assert.equal(JSON.parse(fs.readFileSync(at('state.json'))).draft.title, title)
    await assert.rejects(session('next', '1'), /EISDIR/, name)
    assert.ok(json('state.json').receipt, name)
    assert.equal(replies(reply), 0, name)

    unblock(name + '.new')
    const next = await session('next', '1')
    assert.equal(json('current.json').title, title)
    assert.equal(json('site/snapshot.json').draft.title, title)
    for (const file of ['proposal.md', 'site/index.html'])
      assert.ok(fs.readFileSync(at(file), 'utf8').includes(title), name + ' left ' + file)
    assert.equal(replies(reply), 1, name)
    assert.equal(next.replyPending, undefined)
    key = next.key
  }
  const page = fs.statSync(at('site/index.html')).mtimeMs
  await session('next', '1')
  assert.equal(fs.statSync(at('site/index.html')).mtimeMs, page, 'an idle poll republished the page')

  block('current.json.new')
  await assert.rejects(session('revise', proposal(key)), /EISDIR/)
  unblock('current.json.new')
  const closed = await session('close')
  assert.equal(json('current.json').title, 'A new proposal')
  assert.match(closed.replyPending, /Review ended.*reopen DIR.*next DIR/)
  assert.equal(replies('Consider this proposal.'), 0)
  await session('reopen')
  await session('next', '1')
  assert.equal(replies('Consider this proposal.'), 1)
})

test('an altered handoff is still refused after an interrupted publication', async t => {
  const { root, at, session, opened, block, unblock } = await review(t)
  block('current.json.new')
  await assert.rejects(session('writeBrief', { action: 'poteto', key: opened.key }), /EISDIR/)
  unblock('current.json.new')
  const page = fs.readFileSync(at('site/index.html'))
  await session('illustrate', { key: 'an older revision' })
  assert.deepEqual(fs.readFileSync(at('site/index.html')), page)

  const { key, digest, evidence } = await session('watch', '1')
  const file = root + '/ack.json'
  fs.writeFileSync(file, JSON.stringify(
    { key, digest, evidence, role: 'alignment', by: 'Alignment', readback: 'Retry delivery.' }))
  for (const name of ['brief.md', 'poteto.md']) {
    const text = fs.readFileSync(at(name), 'utf8')
    fs.writeFileSync(at(name), text + 'Altered.')
    await assert.rejects(session('ack', file), /Stale or altered handoff/, name)
    assert.equal(fs.readFileSync(at(name), 'utf8'), text + 'Altered.')
    fs.writeFileSync(at(name), text)
  }
  assert.equal((await session('ack', file)).acknowledgments.length, 1)
})

test('exchange recovers a saved message once', async t => {
  const { json, session, send, block, unblock } = await review(t)
  await send(first)
  block('pending.json')
  await assert.rejects(session('exchange', '1'), /EISDIR/)
  unblock('pending.json')
  const request = await session('exchange', '1')
  assert.deepEqual(messages(request), [first])
  await session('reply', answer(request.key))
  assert.equal((await session('exchange', '1')).pending, undefined)
  assert.equal(json('state.json').rounds.length, 1)
})

test('an interrupted brief save or file reply resumes on the next poll', async t => {
  const { at, json, session, opened, send, block, unblock } = await review(t)
  block('current.json.new')
  await assert.rejects(
    session('writeBrief', { action: 'save', key: opened.key, brief: 'New brief.', notes: [] }), /EISDIR/)
  unblock('current.json.new')
  await session('next', '1')
  assert.equal(json('site/snapshot.json').brief, 'New brief.')

  await send(first)
  const { key } = await session('exchange', '1')
  assert.equal(json('request.json').key, key)
  block('current.json.new')
  await assert.rejects(session('reply', answer(key)), /EISDIR/)
  unblock('current.json.new')
  await send(second)
  const request = await session('exchange', '1')
  assert.deepEqual(messages(request), [second])
  assert.equal(json('request.json').key, request.key)
})

for (const [name, blocked] of [['before', 'site/walkthrough.html.new'], ['after', 'current.json.new']]) {
  test(`a locally handled answer is applied once when interrupted ${name} the state write`, async t => {
    const { json, session, send, replies, block, unblock } = await review(t)
    await send('Q1: B')
    block(blocked)
    await assert.rejects(session('next', '2'), /EISDIR/)
    unblock(blocked)
    await session('next', '1')
    await session('next', '1')
    const { draft, rounds, log } = json('state.json')
    assert.deepEqual([draft.questions[0].answer, rounds.length, log.length], [1, 1, 1])
    assert.equal(json('current.json').questions[0].answer, 1)
    assert.equal(json('site/snapshot.json').draft.questions[0].answer, 1)
    assert.equal(replies('Q1'), 1)
  })
}
