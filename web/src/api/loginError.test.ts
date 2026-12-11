import {describe,it,expect} from 'vitest'
import {AxiosError} from 'axios'
import {loginErrorMessage} from './loginError'
function failure(status:number,detail:string) {
  const error=new AxiosError('request failed')
  Object.assign(error,{response:{status,data:{detail}}})
  return error
}
describe('login diagnostics',()=>{
  it('distinguishes actual authentication failure from proxy and server failure',()=>{
    expect(loginErrorMessage(failure(401,''))).toContain('401')
    expect(loginErrorMessage(failure(403,'Browser origin or client header rejected'))).toContain('来源校验')
    expect(loginErrorMessage(failure(403,'Management access denied'))).toContain('管理端权限')
    expect(loginErrorMessage(failure(429,''))).toContain('429')
    expect(loginErrorMessage(failure(500,'private traceback'))).not.toContain('private traceback')
    expect(loginErrorMessage(failure(500,''))).toContain('500')
    expect(loginErrorMessage(new Error('LOGIN_SESSION_MISSING'))).toContain('密码验证已通过')
  })
})
