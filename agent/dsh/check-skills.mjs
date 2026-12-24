// Offline probe of both installed headless profiles and the pinned dsh provider.
// Loading a skill here proves availability, not that a model chose or used it.
import { execFileSync } from 'node:child_process'
import { readFileSync, lstatSync, readdirSync } from 'node:fs'
import { createRequire } from 'node:module'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../../', import.meta.url))
const agent = join(root, 'agent')
const skills = join(agent, '.dsh', 'skills')
const cli = join(agent, 'dsh', 'node_modules', '@deepseek-ai', 'dsh')
const read = path => JSON.parse(readFileSync(path, 'utf8'))
const version = read(join(agent, 'runtime-manifest.json')).harnessPin
const expected = read(join(agent, 'skill-catalog.json')).skills
const home = resolve(process.env.DSH_HOME || join(root, '.local', 'dsh-home-v' + version))

class PreflightError extends Error {}

function check(ok, message) {
  if (!ok) throw new PreflightError(message)
}

async function verify(profile) {
  const local = createRequire(join(cli, 'package.json'))
  const providerName = '@deepseek-ai/dsh-skill-filesystem'
  check(read(join(cli, 'package.json')).version === version &&
    local(providerName + '/package.json').version === version, 'unexpected dsh or provider version')
  check(lstatSync(join(home, 'profiles', profile, 'package.json')).isFile(), 'profile is missing')
  const dump = execFileSync(process.execPath, [join(cli, 'lib', 'bin.js'), '--profile', profile, '--dump-config'], {
    cwd: root, encoding: 'utf8', timeout: 30000, stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, DSH_HOME: home, DSH_TELEMETRY_MODE: 'DISABLED' },
  })
  // The dsh loader's schema leaves !!js expressions inert. Never evaluate profile code.
  const rows = local('js-yaml').load(dump, { schema: local('@deepseek-ai/cordis-plugin-include').entryListSchema })
  for (const id of ['skill', 'skill-filesystem', 'tool-skill']) {
    const matches = rows.filter(row => row.id === id || row.name === '@deepseek-ai/dsh-' + id)
    check(matches.length === 1 && !matches[0].disabled && matches[0].id === id &&
      matches[0].name === '@deepseek-ai/dsh-' + id, 'missing or ambiguous ' + id)
  }
  const cfg = rows.find(row => row.id === 'skill-filesystem').config
  check(cfg.includeDefaultRoots === false && cfg.watch === false && !cfg.bundledSkillDir &&
    cfg.customSkillDirs?.length === 1 &&
    cfg.customSkillDirs[0].__jsExpr === "process.cwd() + '/agent/.dsh/skills'", 'unexpected skill roots')
  const { FileSystemSkillProvider } = local(providerName)
  const host = { get: () => undefined, logger: { warn: () => { throw new Error('skill provider warning') } } }
  const provider = new FileSystemSkillProvider(host, { signal: new AbortController().signal, invalidate() {} },
    { ...cfg, customSkillDirs: [skills] })
  try {
    const entries = await provider.list({ cwd: root })
    check(Array.isArray(entries) && entries.length === expected.length, 'incomplete skill discovery')
    const found = new Set()
    for (const candidate of entries) {
      const skill = await provider.get(candidate, { cwd: root })
      check(skill?.invocation.modelInvocable && expected.includes(skill.name) && !found.has(skill.name) &&
        skill.name === candidate.name && skill.description.trim() && skill.content.trim() &&
        candidate.locator.path === join(skills, skill.name, 'SKILL.md'), 'skill catalog mismatch')
      found.add(skill.name)
    }
    console.log(JSON.stringify({ profile, version, discovered: entries.length, loaded: [...found].sort() }))
  } finally {
    await provider.dispose()
  }
}

try {
  check(expected.length > 0 && lstatSync(join(agent, '.dsh')).isDirectory() && lstatSync(skills).isDirectory() &&
    readdirSync(skills).length === expected.length, 'unexpected skill inventory')
  for (const name of expected) {
    check(/^[a-z0-9]+(-[a-z0-9]+)*$/.test(name) && lstatSync(join(skills, name)).isDirectory() &&
      lstatSync(join(skills, name, 'SKILL.md')).isFile(), 'invalid skill bundle')
  }
  for (const profile of ['dataagent-headless', 'dataagent-headless-multi']) await verify(profile)
} catch (error) {
  // Profile dumps and subprocess errors may contain private configuration.
  console.error('DataAgent skill preflight failed:', error instanceof PreflightError ? error.message : 'check profile, skills and pinned dsh installation')
  process.exitCode = 1
}
