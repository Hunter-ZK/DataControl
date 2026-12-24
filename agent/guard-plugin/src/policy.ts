import { readFileSync } from 'node:fs'
export interface ToolExecutionLike { name: string; arguments?: Record<string, unknown> }
const PROD_DB_PATTERNS=[/\bpsql\b/i,/\bmysql\b/i,/\bodps\b/i,/jdbc:/i,/prod(?:uction)?[_-]?(?:db|warehouse|dw)?/i]
export function touchesProdDb(exec:ToolExecutionLike):boolean{if(exec.name!=='bash'&&exec.name!=='pwsh')return false;const text=JSON.stringify(exec.arguments??{});return PROD_DB_PATTERNS.some((pattern)=>pattern.test(text))}
export function requiresApproval(exec:ToolExecutionLike):boolean{return exec.name==='mcp__agent3__submit_ddl'||exec.name==='mcp__agent3__register_verified_sql'}
export function sanitizeArguments(args:Record<string,unknown>|undefined):Record<string,unknown>{const source=args??{};const output:Record<string,unknown>={};for(const [key,value] of Object.entries(source)){if(/token|secret|password|credential|api[_-]?key/i.test(key))output[key]='[REDACTED]';else if(/sql/i.test(key)&&typeof value==='string')output[key]={length:value.length,retained:false};else output[key]=value}return output}

const catalog = JSON.parse(readFileSync(new URL('../../tool-catalog.json', import.meta.url), 'utf8')) as { tools: string[] }
const allowedMcp = new Set(catalog.tools.filter(name => name !== 'submit_ddl').map(name => 'mcp__agent3__' + name))
const scoped = JSON.parse(readFileSync(new URL("../../scoped-catalog.json", import.meta.url), "utf8")) as { tools: string[] }
for (const tool of scoped.tools) allowedMcp.add("mcp__asset__" + tool)
const allowedNative = new Set(['todo_write','goal','subagent','subagent_fork','workflow','skill','load_skill','skill_load','ask_user','plan','todo_read','subagent_list','subagent_result','subagent_cancel'])
export function denyTool(exec: ToolExecutionLike): string | undefined {
  if (allowedMcp.has(exec.name) || allowedNative.has(exec.name)) return undefined
  return 'DataControl policy: tool is not in the approved local metadata/planning allowlist'
}
