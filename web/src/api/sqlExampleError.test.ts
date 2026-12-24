import { describe, expect, it } from 'vitest'
import { AxiosError } from 'axios'
import { sqlExampleError } from './sqlExampleError'

function failure(detail: unknown) {
  const error = new AxiosError('Request failed with status code 422')
  Object.assign(error, { response: { status: 422, data: { detail } } })
  return sqlExampleError(error)
}

describe('synthetic SQL reference 422 diagnostics', () => {
  it('identifies the precise form controls instead of presenting a generic error', () => {
    const result = failure([
      { loc:['body','sql_code'], type:'string_pattern_mismatch', input:'bad-code' },
      { loc:['body','question'], type:'string_too_short' },
      { loc:['body','dialect'], type:'literal_error' },
    ])
    expect(result).toContain('案例编码：格式不正确')
    expect(result).toContain('适用问题：内容过短')
    expect(result).toContain('方言：选项无效')
    expect(result).not.toContain('bad-code')
  })
  it('distinguishes a missing full table name from an unbound metric', () => {
    expect(failure({
      message:'SQL must reference existing, uniquely resolved full table names', tables:['loan'],
    })).toContain('完整表名：loan')
    expect(failure({
      message:'Metric references must exist and belong to an analyzed source', metrics:['UNKNOWN'],
    })).toContain('关联指标不存在或不属于 SQL 来源表：UNKNOWN')
  })
})
