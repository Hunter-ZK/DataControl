import axios from 'axios'

/** Only known, safe diagnostic messages; never show raw server errors or credentials. */
export function loginErrorMessage(error: unknown): string {
  if (error instanceof Error && error.message === 'LOGIN_SESSION_MISSING')
    return '密码验证已通过，但会话未建立。请使用 127.0.0.1 的正确端口，检查浏览器 Cookie。'
  if (error instanceof Error && error.message === 'LOGIN_RESPONSE_INVALID')
    return '登录接口响应格式异常，请检查后端版本及代理。'
  if (!axios.isAxiosError(error)) return '登录流程异常，请检查浏览器及服务状态。'
  const status = error.response?.status
  const detail = error.response?.data?.detail
  if (!status) return '无法连接登录服务，请检查后端 8000 端口及前端代理。'
  if (status === 401) return '账户不存在、已禁用或密码不正确（HTTP 401）。'
  if (status === 403) {
    if (detail === 'Browser origin or client header rejected') return '浏览器来源校验失败（HTTP 403）。请通过 127.0.0.1:5173 或 5174 对应入口登录。'
    if (detail === 'Management access denied') return '当前账户没有管理端权限（HTTP 403）。'
    if (detail === 'Organization access denied') return '组织账户未启用或成员资格无效（HTTP 403）。'
    return '登录请求被权限策略拒绝（HTTP 403）。'
  }
  if (status === 429) return '登录尝试过于频繁（HTTP 429），请停止重复尝试，60秒后再试。'
  if (status === 422) return '登录请求格式不符合接口要求（HTTP 422）。'
  if (status === 404) return '登录接口不存在（HTTP 404），请检查前后端版本和入口。'
  if (status >= 500) return '后端登录服务异常（HTTP ' + status + '），请查看 backend.err.log；这不是密码错误。'
  return '登录请求失败（HTTP ' + status + '）。'
}
