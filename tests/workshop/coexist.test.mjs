import assert from 'node:assert/strict'
import { execFile, execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { once } from 'node:events'
import fs from 'node:fs'
import { createServer as createHttp } from 'node:http'
import { connect, createServer as createTcp } from 'node:net'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { promisify } from 'node:util'
import { chromium } from 'playwright'

const launcher = path.resolve(import.meta.dirname, '../../workshop/workshop.mjs')
const run = (args, env) => execFileSync(process.execPath, args, { env, stdio: 'pipe', encoding: 'utf8' })

test('Workshop and stock Lavish reuse a port without sharing Conversation settings', async t => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'workshop-coexist-'))
  const dir = path.join(home, 'review')
  t.after(() => fs.rmSync(home, { recursive: true, force: true }))
  const env = { ...process.env, XDG_CACHE_HOME: home }
  const { cache } = JSON.parse(run([launcher, 'readiness'], env))
  const workshop = (cmd, ...args) => JSON.parse(run([launcher, cmd, dir, ...args], env))
  run([launcher, 'prepare'], env)
  const browser = await chromium.launch({ executablePath: process.env.CHROME })
  t.after(() => browser.close())
  const page = await browser.newPage()
  const toggle = page.locator('#sidebarToggle')
  const { url } = workshop('open', path.join(import.meta.dirname, 'press.json'))
  const { port } = new URL(url)
  try {
    await page.goto(url)
    await toggle.click()
    assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
  } finally {
    workshop('close')
  }

  const stock = (...args) => run([path.join(cache, 'node_modules/lavish-axi/dist/cli.mjs'), ...args], {
    HOME: home, PATH: process.env.PATH,
    LAVISH_AXI_PORT: port, LAVISH_AXI_HOST: '127.0.0.1', LAVISH_AXI_LINK_HOST: '127.0.0.1',
    LAVISH_AXI_STATE_DIR: path.join(home, 'stock [review]'), LAVISH_AXI_TELEMETRY: '0',
  })
  const file = path.join(home, 'draft.html')
  fs.writeFileSync(file, '<h1>Stock draft</h1>')
  const opened = stock(file, '--no-open', '--no-gate')
  try {
    // MC-1 "Force a port collision and require a safe retry or clear refusal."
    for (const cmd of ['reopen', 'close']) {
      assert.throws(() => workshop(cmd), error => {
        assert.equal(error.status, 1)
        assert.equal(error.stderr.trim(),
          `Workshop: Port ${port} is in use by another installation. Retry ${cmd} when the port is free.`)
        return true
      })
    }

    // MC-2 "Send distinct feedback to each, close and reopen them in both orders and verify neither reads, redirects or modifies the other's drafts, settings or processes."
    const [link] = opened.match(/http:\/\/127\.0\.0\.1:\d+\/session\/[a-f0-9]+/)
    await page.goto(link + '?no-gate=1')
    await toggle.waitFor()
    assert.equal(await toggle.getAttribute('aria-expanded'), 'true')
    await toggle.click()
    await toggle.click()
    assert.equal(await toggle.getAttribute('aria-expanded'), 'true')
  } finally {
    stock('stop', '--port', port)
  }

  try {
    assert.equal(workshop('reopen').url, url)
    await page.goto(url)
    await toggle.waitFor()
    assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
  } finally {
    workshop('close')
  }
})

test('An occupied saved port leaves the review and the occupant unchanged', async t => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'workshop-occupied-'))
  const dir = path.join(home, 'review')
  const { cache } = JSON.parse(run([launcher, 'readiness']))
  const editor = path.join(cache, 'editor/dist/cli.mjs')
  const stockCli = path.join(cache, 'node_modules/lavish-axi/dist/cli.mjs')
  const workshop = (cmd, folder = dir, ...args) => JSON.parse(run([launcher, cmd, folder, ...args]))
  const lavish = (cli, folder, port, ...args) => run([cli, ...args], {
    HOME: home, PATH: process.env.PATH,
    LAVISH_AXI_PORT: String(port), LAVISH_AXI_HOST: '127.0.0.1', LAVISH_AXI_LINK_HOST: '127.0.0.1',
    LAVISH_AXI_STATE_DIR: folder, LAVISH_AXI_TELEMETRY: '0',
  })
  const stopEditor = (folder, port) => lavish(editor, folder + '/runtime', port, 'stop', '--port', String(port))
  const state = (folder = dir) => JSON.parse(fs.readFileSync(folder + '/state.json'))

  const first = workshop('open', dir, path.join(import.meta.dirname, 'example.json'))
  const { port } = state()
  t.after(() => {
    stopEditor(dir, port)
    fs.rmSync(home, { recursive: true, force: true })
  })
  const edit = path.join(home, 'edit.json')
  fs.writeFileSync(edit, JSON.stringify({ key: first.key, changes: [['/title', 'Saved title']], reply: 'Review this.' }))
  const { key } = workshop('revise', dir, edit)

  const get = async (address = '/health') => {
    const response = await fetch(`http://127.0.0.1:${port}${address}`, {
      headers: { connection: 'close' }, signal: AbortSignal.timeout(3000),
    })
    return response.text()
  }
  const editorId = async () => {
    const { process_id: id } = JSON.parse(await get())
    assert.ok(id)
    return id
  }
  const listen = async (server, ...address) => {
    server.listen(port, ...address)
    await once(server, 'listening')
    return () => new Promise(done => server.close(done))
  }
  const files = (folder = dir) => Object.fromEntries(
    fs.readdirSync(folder, { recursive: true, withFileTypes: true }).filter(entry => entry.isFile())
      .map(entry => path.join(entry.parentPath, entry.name)).sort()
      .map(file => [path.relative(folder, file), createHash('sha256').update(fs.readFileSync(file)).digest('hex')]))

  // The occupant can live in this process, so commands must not block it.
  async function refuse(cmd, args = [launcher, cmd, dir]) {
    const before = files()
    const { code = 0, stderr } = await promisify(execFile)(process.execPath, args, { timeout: 30000 })
      .catch(error => error)
    assert.deepEqual(files(), before, `${cmd} changed the review`)
    assert.equal(code, 1, `${cmd} exited ${code}. ${stderr}`)
    assert.match(stderr, new RegExp(`^Workshop: Port ${port} is in use by .+\\. Retry ${cmd} when the port is free`))
  }

  // The archives run this launcher beside runtime/ and session/.
  const packaged = path.join(home, 'packaged')
  fs.mkdirSync(packaged)
  fs.copyFileSync(path.resolve(import.meta.dirname, '../../tools/workshop/workshop.mjs'), packaged + '/workshop.mjs')
  fs.symlinkSync(cache, packaged + '/runtime')
  fs.symlinkSync(dir, packaged + '/session')

  const other = path.join(home, 'other')
  const draft = path.join(home, 'draft.html')
  fs.writeFileSync(draft, '<h1>Stock draft</h1>')
  const occupants = {
    'plain HTTP': async () => {
      const stop = await listen(createHttp((req, res) => res.end('unrelated service')), '127.0.0.1')
      return { stop, identity: get }
    },
    'wildcard TCP': async () => {
      const stop = await listen(createTcp(socket => socket.on('error', () => {}).resume().end('220 ready\r\n')), '0.0.0.0')
      const identity = async () => {
        const [banner] = await once(connect(port, '127.0.0.1'), 'data')
        return String(banner)
      }
      return { stop, identity }
    },
    'second Workshop': async () => {
      if (!fs.existsSync(other)) {
        workshop('open', other, path.join(import.meta.dirname, 'press.json'))
        const saved = state(other)
        workshop('close', other)
        fs.writeFileSync(other + '/state.json', JSON.stringify({ ...saved, port }))
      }
      const { url } = workshop('reopen', other)
      assert.equal(new URL(url).port, String(port))
      const review = files(other)
      const identity = async () => {
        assert.deepEqual(files(other), review)
        return editorId()
      }
      return { stop: () => workshop('close', other), identity }
    },
    'stock Lavish': async () => {
      lavish(stockCli, home + '/stock', port, draft, '--no-open', '--no-gate')
      return {
        stop: () => lavish(stockCli, home + '/stock', port, 'stop', '--port', String(port)),
        identity: editorId,
      }
    },
  }

  const page = dir + '/site/index.html'
  for (const [name, occupy] of Object.entries(occupants)) {
    await t.test(name, async () => {
      if (state().ended) workshop('reopen')
      stopEditor(dir, port)
      const { stop, identity } = await occupy()
      try {
        const occupant = await identity()
        for (const cmd of ['open', 'reopen', 'close']) await refuse(cmd)
        for (const cmd of ['reopen', 'close']) await refuse(cmd, [packaged + '/workshop.mjs', cmd])

        // A live listener turns open and reopen into status and is paused before close.
        fs.writeFileSync(dir + '/listener.json', JSON.stringify({ pid: process.pid }))
        try {
          for (const cmd of ['open', 'reopen', 'close']) await refuse(cmd)
        } finally {
          fs.rmSync(dir + '/listener.json')
        }

        fs.rmSync(page)
        for (const cmd of ['open', 'reopen', 'close']) await refuse(cmd)
        assert.equal(await identity(), occupant)
      } finally {
        await stop()
      }

      const resumed = workshop('open')
      assert.deepEqual([resumed.url, resumed.key, resumed.proposal], [first.url, key, true])
      assert.equal(JSON.parse(fs.readFileSync(resumed.design)).title, 'Saved title')
      assert.match(await get(new URL(first.url).pathname), /<html/)
      assert.equal(fs.existsSync(page), true)
      assert.equal(workshop('close').ended, true)

      const again = await occupy()
      try {
        const occupant = await again.identity()
        for (const cmd of ['open', 'reopen', 'close']) await refuse(cmd)
        assert.equal(state().ended, true)
        assert.equal(await again.identity(), occupant)
      } finally {
        await again.stop()
      }
      const reopened = workshop('reopen')
      assert.deepEqual([reopened.url, reopened.key, reopened.proposal], [first.url, key, true])
    })
  }

  await t.test('unresponsive and stopped editors', async () => {
    workshop(state().ended ? 'reopen' : 'open')
    const pid = Number(execFileSync('pgrep', ['-f', `server\\.mjs server --port ${port}$`], { encoding: 'utf8' }))
    const id = await editorId()
    process.kill(pid, 'SIGSTOP')
    try {
      for (const cmd of ['open', 'reopen', 'close']) await refuse(cmd)
    } finally {
      process.kill(pid, 'SIGCONT')
    }
    assert.equal(await editorId(), id)
    assert.equal(workshop('open').url, first.url)
    assert.equal(await editorId(), id)

    process.kill(pid, 'SIGKILL')
    await assert.rejects(async () => { for (;;) await get() })
    assert.equal(workshop('close').ended, true)
    assert.equal(workshop('close').ended, true)
  })
})
