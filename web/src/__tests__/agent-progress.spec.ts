import { describe, expect, it } from 'vitest'
import { clarificationTurn } from '@/components/agent/clarification'
import { processSteps, journeyStages } from '@/components/agent/presentation'
import type { AgentMessage } from '@/components/agent/types'

const call = { type: 'tool_call', callId: 's1', tool: 'get_schema' }
const result = { ...call, type: 'tool_result' }

describe('tool event projection', () => {
  it.each([
    ['completed', 'done'], ['success', 'done'], ['failed', 'error'], ['error', 'error'],
    ['unknown', 'unknown'], ['other', 'unknown'], [undefined, 'unknown'],
  ])('projects %s consistently in trace and progress', (status, expected) => {
    const steps = processSteps([call, { ...result, status }])
    expect(steps[0].status).toBe(expected)
    for (const tier of ['multi', 'standard'] as const) {
      const active = journeyStages(steps, tier).filter(row => row.state !== 'idle')
      expect(active).toHaveLength(1)
      expect(active[0].state).toBe(expected)
    }
  })

  it('does not fabricate success for partial, conflicting or replayed event sets', () => {
    expect(processSteps([call], true)[0].status).toBe('running')
    expect(processSteps([call])[0].status).toBe('unknown')
    expect(processSteps([{ ...result, status: 'success' }])[0].status).toBe('unknown')
    expect(processSteps([call, { ...result, tool: 'validate_sql', status: 'completed' }])[0].status).toBe('unknown')
    const steps = processSteps([call, { ...result, status: 'failed' }, call, { ...result, status: 'success' }])
    expect(steps).toHaveLength(1)
    expect(steps[0].status).toBe('error')
  })

  it('includes SQL review and unmapped tools without hiding a failure in another group', () => {
    const steps = processSteps([
      { ...call, tool: 'review_sql' }, { ...result, tool: 'review_sql', status: 'failed' },
      { ...call, callId: 's2', tool: 'new_tool' },
    ])
    const groups = journeyStages(steps, 'standard')
    expect(groups.find(g => g.id === 'validation')?.state).toBe('error')
    expect(groups.find(g => g.id === 'other')?.state).toBe('unknown')
  })
})

function example(): AgentMessage[] {
  return [
    { role: 'user', text: '按什么地区归属？' },
    { role: 'assistant', text: '请澄清', clarification: {
      id: 'geography', question: '本次归属', selection_mode: 'single',
      options: [{ id: 'c1', label: '客户所在地', value: 'client', description: '合成示例' }],
    } },
  ]
}

describe('clarification request in the existing stream', () => {
  it('retains source question, choice and asset after reset, without assuming metric IDs', () => {
    const messages = example()
    const turn = clarificationTurn(messages, 1, { values: ['client'] }, 'A1')!
    expect(turn.display).toBe('选择口径：客户所在地')
    expect(turn.prompt).not.toContain('metric_id=')
    expect(JSON.parse(turn.prompt.split('\n')[1])).toMatchObject({
      originalQuestion: messages[0].text, assetId: 'A1', clarificationId: 'geography',
      choices: [{ id: 'c1', label: '客户所在地', value: 'client' }],
    })
    expect(messages[1].clarificationResolved).toBeFalsy()
    messages[1].clarification!.id = 'metric_choice'
    expect(clarificationTurn(messages, 1, { values: ['client'] })?.prompt).toContain('候选指标 ID')
  })

  it('rejects invented, ambiguous, disallowed and overlong choices', () => {
    const messages = example()
    for (const values of [[], ['fake'], ['client', 'client']]) {
      expect(clarificationTurn(messages, 1, { values })).toBeNull()
    }
    const item = messages[1].clarification!
    expect(clarificationTurn(messages, 1, { values: [], custom: '补充' })).toBeNull()
    item.allow_custom_input = true
    expect(clarificationTurn(messages, 1, { values: [], custom: '补充' })?.display).toBe('补充口径：补充')
    expect(clarificationTurn(messages, 1, { values: [], custom: '长'.repeat(4000) })).toBeNull()
    item.options.push({ ...item.options[0], id: 'other' })
    expect(clarificationTurn(messages, 1, { values: ['client'] })).toBeNull()
  })
})
