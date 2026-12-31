#!/usr/bin/env node
import fs from 'node:fs'
import path from 'node:path'
import os from 'node:os'
import { createHash } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { executable, hostEnv } from './app/host.mjs'
import { pathToFileURL } from 'node:url'

process.umask(0o077)

function buildPlan() {
  const source = path.join(import.meta.dirname, 'app')
  const hash = createHash('sha256').update(process.platform + process.arch + process.versions.modules)
  const grilling = fs.readFileSync(path.join(import.meta.dirname, 'grilling.md'))
  hash.update(grilling)
  const files = fs
    .readdirSync(source)
    .filter((f) => /\.(jsx|css|mjs|json|txt)$/.test(f))
    .sort()
  for (const file of files) hash.update(file).update(fs.readFileSync(path.join(source, file)))
  const base = process.env.XDG_CACHE_HOME || path.join(os.homedir(), '.cache')
  if (!path.isAbsolute(base)) throw Error('Use an absolute path for XDG_CACHE_HOME.')
  const root = path.join(base, 'pstack', 'workshop')
  const key = hash.digest('hex').slice(0, 24)
  const modules = files.filter((file) => file.endsWith('.mjs'))
  return { source, files, grilling, root, required: modules, target: path.join(root, key) }
}

function cacheStat(file) {
  const stat = fs.lstatSync(file, { throwIfNoEntry: false })
  if (!stat) return
  if (stat.isSymbolicLink() || (process.getuid && (stat.uid !== process.getuid() || (stat.mode & 0o022))))
    throw Error(`Use a private cache. Check ownership, permissions and symlinks at ${file}.`)
  return stat
}

function inspectCache({ required, target }) {
  const root = path.dirname(target)
  const suite = path.dirname(root)
  for (const dir of [path.dirname(suite), suite, root, target]) {
    const stat = cacheStat(dir)
    if (!stat) return { status: 'not-prepared' }
    if (!stat.isDirectory()) throw Error(`Expected a private cache directory at ${dir}.`)
  }
  const missing = [
    ...required,
    'grilling.md',
    'assets/app.js',
    'assets/mermaid.min.js',
    'assets/NOTICE.txt',
    'editor/dist/cli.mjs',
    'editor/dist/client.mjs',
    'editor/dist/server.mjs',
    'editor/dist/chrome-client.js',
    'editor/dist/chrome.css',
    'node_modules/@toon-format/toon/dist/index.mjs',
    'node_modules/jsep/dist/jsep.js',
    'node_modules/zod/v4/index.js',
  ].filter((file) => {
    const parts = file.split('/')
    const name = parts.pop()
    let dir = target
    for (const part of parts) {
      dir = path.join(dir, part)
      if (!cacheStat(dir)?.isDirectory()) return true
    }
    const stat = cacheStat(path.join(dir, name))
    return !stat?.isFile() || !stat.size
  })
  return missing.length ? { status: 'incomplete', missing } : { status: 'ready' }
}

function readiness() {
  const plan = buildPlan()
  return {
    ...inspectCache(plan), cache: plan.target, node: process.version,
    mise: Boolean(executable('mise')), npm: Boolean(executable('npm')),
  }
}

function checkedCache(plan) {
  const result = inspectCache(plan)
  if (result.status === 'incomplete')
    throw Error(`Workshop cache incomplete at ${plan.target}. Check ${result.missing.join(', ')}.`)
  return result.status === 'ready'
}

function preparedCache() {
  const plan = buildPlan()
  if (!checkedCache(plan)) throw Error('Run workshop.mjs prepare before starting a visual workshop.')
  return plan.target
}

function buildSource({ source, files, grilling }, tmp) {
  for (const file of files) fs.copyFileSync(path.join(source, file), path.join(tmp, file))
  fs.writeFileSync(path.join(tmp, 'grilling.md'), grilling)
  const opts = { cwd: tmp, stdio: ['ignore', 2, 2], env: hostEnv() }
  const mise = executable('mise')
  const installer = mise || executable('npm')
  if (!installer) throw Error('Preparation needs npm on PATH or available through mise.')
  const args = ['ci', '--ignore-scripts', '--prefer-offline', '--no-fund', '--no-audit']
  if (mise) args.unshift('exec', '--', 'npm')
  execFileSync(installer, args, {
    ...opts,
    env: {
      ...hostEnv('MISE_DATA_DIR', 'MISE_CONFIG_DIR', 'MISE_CACHE_DIR', 'NPM_CONFIG_CACHE', 'npm_config_cache'),
      MISE_AUTO_INSTALL: '0', MISE_EXEC_AUTO_INSTALL: '0',
    },
  })
  execFileSync(process.execPath, ['build.mjs'], opts)
}

function prepare() {
  const plan = buildPlan()
  if (checkedCache(plan)) return plan.target
  const { root, target } = plan
  fs.mkdirSync(root, { recursive: true })
  const tmp = fs.mkdtempSync(path.join(root, 'build-'))
  try {
    buildSource(plan, tmp)
    if (!checkedCache({ ...plan, target: tmp })) throw Error('Workshop build directory disappeared')
    try {
      fs.renameSync(tmp, target)
    } catch (err) {
      if (!checkedCache(plan)) throw err
    }
    return target
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true })
  }
}

const [cmd, folder, ...args] = process.argv.slice(2)
try {
  const [major, minor] = process.versions.node.split('.').map(Number)
  if (major < 24 || (major === 24 && minor < 11)) throw Error('Workshop needs Node 24.11.0 or later')
  if (cmd === 'readiness' && folder === undefined) console.log(JSON.stringify(readiness()))
  else if (cmd === 'prepare' && folder === undefined) console.log(prepare())
  else if (
    folder &&
    [
      'open',
      'reopen',
      'signal',
      'watch',
      'resolve',
      'ack',
      'pause',
      'next',
      'reply',
      'preview',
      'revise',
      'close',
      'status',
      'sync',
      'refresh',
      'export',
      'exchange',
    ].includes(cmd)
  ) {
    const { dispatch } = await import(pathToFileURL(path.join(preparedCache(), 'cli.mjs')))
    await dispatch(cmd, folder, args)
  } else
    throw Error(
      'Usage: node workshop.mjs readiness | prepare | open DIR [design.json] [--illustrate] [--investigation FILE] [--figma Q1=URL ...] [--watch-figma SECONDS] [--harness NAME --provider NAME --model ID --effort LEVEL] | signal|watch DIR [seconds] | resolve DIR finding.json | ack DIR receipt.json | pause DIR | next DIR [seconds] | preview|reply|revise DIR response.json | sync DIR [frame.json | --figma Q1=URL ...] | refresh DIR captures.json | export DIR DEST | exchange DIR [seconds] | status|reopen|close DIR',
    )
} catch (error) {
  console.error('Workshop: ' + error.message)
  process.exitCode = 1
}
