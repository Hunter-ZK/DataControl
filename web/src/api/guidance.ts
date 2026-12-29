import type { Comparison, Report } from './scopedReports'

export type ProfileKey = 'business'|'report'|'developer'|'governance'|'manager'|'auditor'
export interface Profile { key: ProfileKey; label: string; instruction: string; version: number; layout?: 'summary'|'checks'|'steps' }
export interface GuidanceStatus {
  available: boolean
  work: boolean
  model: boolean
  v2?: boolean
  contracts?: boolean
  associationPlans?: boolean
  composePlans?: boolean
  capabilities?: string[]
  profiles?: Profile[]
}
export interface GuidanceAnswer {
  id: string; label: string; revision: number; summary: string; state: string
  period: string; rightPeriod: string; focus?: string
  choices: Report[]; evidence: Report[]; dimensions: Comparison['dimensions']; related: Report[]; notes: string[]
  perspective?: Pick<Profile, 'key'|'label'|'version'|'layout'> & {focus: string; lines: string[]}
  assumptions?: {label: string; value: string}[]
  checks?: string[]
  hints?: {label: string; detail: string}[]
}

export function permits(status: Pick<GuidanceStatus, 'v2'|'capabilities'>, capability: string) {
  return status.v2 !== true || status.capabilities?.includes(capability) === true
}
export function sameEvidence(prior: GuidanceAnswer, next: GuidanceAnswer) {
  return next.id === prior.id && next.revision === prior.revision && next.period === prior.period
    && next.rightPeriod === prior.rightPeriod && next.state === prior.state
    && next.evidence.length === prior.evidence.length
    && next.evidence.every((row, i) => row.itemId === prior.evidence[i]?.itemId
      && row.versionId === prior.evidence[i]?.versionId)
    && prior.perspective?.key === next.perspective?.key
    && prior.perspective?.version === next.perspective?.version
}
export function guidanceText(row: GuidanceAnswer) {
  return [row.label + ' · ' + row.period, row.perspective?.label, row.summary,
    ...(row.perspective?.lines || []), ...(row.assumptions || []).map(x => x.label + ' · ' + x.value),
    ...row.notes, ...row.dimensions.map(d => [d.label, d.left || '待核', d.right || '待核'].join(' · ')),
    ...row.evidence.map(e => [e.reportCode, e.itemCode, 'v' + e.version, e.sourceTitle, e.sourceClause].filter(Boolean).join(' · ')),
    '仅依据已授权元数据，未读取业务数据，未执行 SQL。'].filter(Boolean).join('\n')
}

export const profileExamples: Record<ProfileKey, string[]> = {
  business: ['统计口径如何定义？', '归属地区如何确定？'],
  report: ['报送依据是哪一条？', '不同统计期如何比较？'],
  developer: ['取数字段如何定位？', '关联时有哪些限制？'],
  governance: ['哪些口径依据需要补充？', '有哪些同源表项？'],
  manager: ['主要口径差异是什么？', '哪些条件尚待确认？'],
  auditor: ['适用的是哪一版制度？', '勾稽关系如何核对？'],
}
