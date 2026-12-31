import fs from 'node:fs'
import path from 'node:path'
import { checkPort, run } from './session.mjs'
import { route, listener, launch, pause, checkHost } from './responder.mjs'

export async function dispatch(cmd, folder, args, methodPath) {
  const { arg, target, figma, investigation } = route(args)
  let plan
  if (investigation) {
    if (cmd !== 'open' || !arg || !target)
      throw Error('Use --investigation FILE when starting a new live workshop.')
    const { prepareInvestigation } = await import('./investigation.mjs')
    plan = prepareInvestigation(JSON.parse(fs.readFileSync(investigation, 'utf8')), target)
    checkHost(plan.target)
  }
  if (figma && !(cmd === 'open' && arg) && cmd !== 'sync')
    throw Error('Use --figma with a new workshop or sync')
  if (cmd === 'sync' && arg && figma) throw Error('Use sync DIR frame.json or sync DIR --figma Q1=URL')
  const dir = path.resolve(folder)
  const opening = cmd === 'open' || cmd === 'reopen'
  if (target && !opening) throw Error('Select the harness when opening the workshop')
  if (listener(dir)) {
    // With a live listener, open and reopen only read status. They must not wait for its poll to release the lock.
    if (opening) await checkPort(dir, cmd)
    else if (cmd === 'close') await run('owner', dir, cmd)
  }
  if (['close', 'pause'].includes(cmd)) await pause(dir)
  const live = listener(dir)
  const supervision = ['signal', 'watch', 'resolve', 'ack'].includes(cmd)
  if (live && cmd !== 'status' && !supervision) {
    if (!opening || arg) throw Error('Pause the listener before taking over this session')
    if (target && Object.keys(target).some((key) => target[key] !== live[key]))
      throw Error('Pause the current listener before switching routes')
  }
  if (opening && target && !live) checkHost(target)
  const result = await run(
    cmd === 'pause' || (live && !supervision) ? 'status' : cmd,
    dir,
    arg,
    figma,
    plan,
  )
  if (cmd === 'signal') {
    if (result.event !== 'waiting') console.log('Workshop · ' + result.event)
    process.exit(0)
  }
  if (target?.watchFigma && !result.figma) throw Error('Link a Figma frame before watching')
  result.listener = live || (opening && target ? await launch(dir, target, result.investigator, methodPath) : null)
  console.log(JSON.stringify(result))
}
