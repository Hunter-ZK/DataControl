import test from 'node:test';import assert from 'node:assert/strict';import {requiresApproval,sanitizeArguments,touchesProdDb,denyTool} from './policy.js'
test('blocks production db shell hints',()=>{assert.equal(touchesProdDb({name:'bash',arguments:{cmd:'psql prod_db'}}),true);assert.equal(touchesProdDb({name:'mcp__agent3__validate_sql',arguments:{sql:'select 1'}}),false)})
test('approval is narrow and redaction is fail-safe',()=>{assert.equal(requiresApproval({name:'mcp__agent3__submit_ddl'}),true);assert.deepEqual(sanitizeArguments({apiKey:'secret',sql:'select 1'}),{apiKey:'[REDACTED]',sql:{length:8,retained:false}})})

test('default-deny tool catalog',()=>{for(const name of ['bash','pwsh','read_file','web_search','mcp__other__search','mcp__agent3__submit_ddl','mcp__agent3__unknown'])assert.ok(denyTool({name}));for(const name of ['mcp__agent3__get_schema','mcp__agent3__validate_sql','todo_write','subagent'])assert.equal(denyTool({name}),undefined)})

test('only known asset tools are allowed', () => {
  assert.equal(denyTool({name:'mcp__asset__compare_definitions'}), undefined)
  for (const name of ['mcp__asset__publish','mcp__asset__run_sql','mcp__asset__get_schema','mcp__other__read_evidence'])
    assert.ok(denyTool({name}))
})
