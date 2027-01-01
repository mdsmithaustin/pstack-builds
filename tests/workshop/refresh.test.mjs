import assert from 'node:assert/strict'
import { execFile } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { setTimeout as delay } from 'node:timers/promises'
import { promisify } from 'node:util'
import { chromium } from 'playwright'

// Set WORKSHOP_LAUNCHER to check a Workshop prepared with the packaged editor.
const launcher = path.resolve(process.env.WORKSHOP_LAUNCHER || path.join(import.meta.dirname, '../../workshop/workshop.mjs'))
const exec = promisify(execFile)
const browser = await chromium.launch({ executablePath: process.env.CHROME })
test.after(() => browser.close())

const labels = ['/edges/0/action', '/edges/1/action', '/cases/0/steps/0/action']

async function review(t) {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'workshop-refresh-'))
  const dir = path.join(temp, 'review')
  const run = async (cmd, ...args) => {
    const { stdout } = await exec(process.execPath, [launcher, cmd, dir, ...args], { timeout: 25000 })
    return JSON.parse(stdout)
  }
  const first = await run('open', path.join(import.meta.dirname, 'example.json'))
  const page = await browser.newPage()
  t.after(async () => {
    await page.close()
    await run('close')
    fs.rmSync(temp, { recursive: true, force: true })
  })
  page.setDefaultTimeout(6500)
  const view = {
    dir, run, page, dropped: [], connections: 0,
    snapshot: () => JSON.parse(fs.readFileSync(path.join(dir, 'site/snapshot.json'))),
    async revise(action) {
      const { key } = await run('open')
      const edit = path.join(temp, 'edit.json')
      fs.writeFileSync(edit, JSON.stringify({ key, changes: labels.map(p => [p, action]), reply: 'Rename to ' + action }))
      await run('revise', edit)
    },
    async shows(action, previous) {
      const graph = page.frameLocator('#artifact').locator('.graph svg')
      await graph.getByText(action).first().waitFor()
      assert.equal(await graph.getByText(previous).count(), 0)
      assert.equal(page.url(), first.url)
      assert.equal(await page.locator('#chatInput').inputValue(), 'Unsent draft')
    },
    // Answer the next snapshot request with another response.
    async answerOnce(response) {
      let answered = false
      await page.route('**/snapshot.json', route => {
        answered = true
        return route.fulfill(response)
      }, { times: 1 })
      return () => assert.ok(answered, 'The page never requested the snapshot')
    },
    // Every snapshot the editor hands to the canvas, in order, and whether the canvas had rendered.
    async deliveries() {
      const artifact = await (await page.locator('#artifact').elementHandle()).contentFrame()
      await artifact.evaluate(() => {
        window.delivered = []
        window.addEventListener('message', ({ data }) => {
          if (data?.type === 'workshop-update') {
            const rendered = document.getElementById('app').childElementCount > 0
            window.delivered.push({ ...data.snapshot, rendered })
          }
        })
      })
      return () => artifact.evaluate(() => window.delivered)
    },
  }
  await page.routeWebSocket('**/events/**', socket => {
    view.connections++
    view.disconnect = () => socket.close()
    socket.connectToServer().onMessage(message => {
      if (!view.dropped.includes(JSON.parse(message).type)) socket.send(message)
    })
  })
  view.load = async () => {
    await page.goto(first.url)
    await page.locator('#chatInput').fill('Unsent draft')
  }
  view.ready = async () => {
    await view.load()
    await view.shows('Retry', 'Resend')
  }
  return view
}

test('ordinary revisions reach the open graph', async t => {
  const view = await review(t)
  await view.ready()
  let previous = 'Retry'
  for (const action of ['Resend', 'Reconnect', 'Recover']) {
    await view.revise(action)
    await view.shows(action, previous)
    previous = action
  }
  assert.equal(view.connections, 1)
})

test('a reconnect recovers a missed reload and reply', async t => {
  const view = await review(t)
  await view.ready()
  view.dropped = ['reload', 'agent-reply']
  await view.revise('Reconnect')
  await view.disconnect()
  await view.shows('Reconnect', 'Retry')
  assert.equal(view.connections, 2)
})

test('a reply alone recovers a missed reload', async t => {
  const view = await review(t)
  await view.ready()
  view.dropped = ['reload']
  await view.revise('Reconnect')
  await view.shows('Reconnect', 'Retry')
  assert.equal(view.connections, 1)
})

test('one 503 after a reconnect is retried', async t => {
  const view = await review(t)
  await view.ready()
  view.dropped = ['reload', 'agent-reply']
  await view.revise('Reconnect')
  const requested = await view.answerOnce({ status: 503 })
  await view.disconnect()
  await view.shows('Reconnect', 'Retry')
  requested()
})

test('a stale snapshot is ignored', async t => {
  const view = await review(t)
  // Leave one refresh per revision, so a late second one cannot take the stale response.
  view.dropped = ['reload']
  await view.ready()
  await view.revise('Resend')
  await view.shows('Resend', 'Retry')
  const stale = view.snapshot()
  await view.revise('Reconnect')
  await view.shows('Reconnect', 'Resend')
  const delivered = await view.deliveries()
  const requested = await view.answerOnce({ json: stale })
  const response = view.page.waitForResponse('**/snapshot.json')
  await view.disconnect()
  await response
  requested()
  await view.revise('Recover')
  await view.shows('Recover', 'Reconnect')
  assert.deepEqual((await delivered()).map(s => s.sequence), [view.snapshot().sequence])
})

test('a snapshot from another workspace neither renders nor hides later revisions', async t => {
  const view = await review(t)
  await view.ready()
  const delivered = await view.deliveries()
  const own = view.snapshot()
  const requested = await view.answerOnce({
    json: { ...own, workspace: crypto.randomUUID(), sequence: own.sequence + 1000 },
  })
  view.dropped = ['reload']
  await view.revise('Reconnect')
  await view.shows('Reconnect', 'Retry')
  requested()
  await view.revise('Recover')
  await view.shows('Recover', 'Reconnect')
  assert.deepEqual([...new Set((await delivered()).map(s => s.workspace))], [own.workspace])
})

test('three revisions reach the open graph after site/ is restored', async t => {
  const view = await review(t)
  await view.ready()
  fs.renameSync(path.join(view.dir, 'site'), path.join(view.dir, '../lost-site'))
  let previous = 'Retry'
  for (const action of ['Resend', 'Reconnect', 'Recover']) {
    await view.revise(action)
    await view.shows(action, previous)
    previous = action
  }
})

test('an older diagram read that finishes late does not replace a newer one', async t => {
  const view = await review(t)
  await view.ready()
  const artifact = view.page.frameLocator('#artifact')
  await artifact.getByText('Sketch a change on the whiteboard').click()
  const whiteboard = artifact.locator('.sketch iframe[title="Excalidraw whiteboard"]')
  await whiteboard.contentFrame().locator('.excalidraw canvas').first().waitFor()
  const frame = await (await whiteboard.elementHandle()).contentFrame()
  await frame.evaluate(() => {
    window.sources = []
    window.addEventListener('message', ({ data }) => {
      if (data?.type === 'lavish-whiteboard:sourceChanged') window.sources.push(data.source)
    })
  })
  const received = async count => {
    // The whiteboard is below the fold, where Chromium pauses the animation frames Playwright polls on by default.
    await frame.waitForFunction(n => window.sources.length >= n, count, { polling: 100 })
    const sources = await frame.evaluate(() => window.sources)
    return sources.map(source => ['Resend', 'Reconnect', 'Recover'].filter(action => source.includes(action)))
  }
  const started = Promise.withResolvers()
  const release = Promise.withResolvers()
  await view.page.route('**/mermaid-sources', async route => {
    const response = await route.fetch()
    started.resolve()
    await release.promise
    await route.fulfill({ response })
  }, { times: 1 })
  view.dropped = ['reload']
  await view.revise('Resend')
  await Promise.race([started.promise, delay(6500).then(() => assert.fail('The reply never requested the diagrams'))])
  await view.revise('Reconnect')
  assert.deepEqual(await received(1), [['Reconnect']])
  const late = view.page.waitForResponse('**/mermaid-sources')
  release.resolve()
  await (await late).finished()
  await view.revise('Recover')
  await view.shows('Recover', 'Reconnect')
  assert.deepEqual(await received(2), [['Reconnect'], ['Recover']])
})

test('a revision saved while the canvas loads or reloads is not lost', async t => {
  const view = await review(t)
  const { page } = view
  const reviseDuring = async (start, action, previous) => {
    const release = Promise.withResolvers()
    const blocked = page.waitForRequest('**/app.js*')
    await page.route('**/app.js*', async route => {
      await release.promise
      await route.continue()
    }, { times: 1 })
    const loading = start()
    await blocked
    const delivered = await view.deliveries()
    const response = page.waitForResponse('**/snapshot.json')
    await view.revise(action)
    await response
    release.resolve()
    await loading
    await view.shows(action, previous)
    assert.deepEqual([...new Set((await delivered()).map(s => s.rendered))], [true])
  }
  await reviseDuring(view.load, 'Reconnect', 'Retry')
  const reload = () => page.locator('#reloadArtifact').evaluate(button => button.click())
  await reviseDuring(reload, 'Recover', 'Reconnect')
  // A refused reload keeps the canvas on screen, which must still receive revisions.
  await page.route('**/artifact-loads/begin', route => route.fulfill({ status: 409, json: { status: 'superseded' } }), { times: 1 })
  await reload()
  await page.locator('#handoffBanner').waitFor()
  await view.revise('Resend')
  await view.shows('Resend', 'Recover')
})
