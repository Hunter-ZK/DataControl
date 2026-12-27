// Early warning only. The server remains the authority, including on replay.
const sensitive=/(?:密码|密钥|口令|secret|api[_-]?key|token|password|bearer)\s*[:=： ]|(?:真实|脱敏|实际)(?:样本|金额|明细|汇总值|数据值)|客户明细|样本值|(?:手机号|身份证号|银行卡号)\s*[:=： ]|(?<![\da-f-])\d{11,}(?![\da-f-])|\b[\w.+-]+@[\w.-]+\.[a-z]+\b/i
export const metadataWarning='仅可输入元数据描述。请移除客户资料、业务值、样本和凭据后重试。'
export function containsSensitiveInput(...values:string[]) {
  return values.some(value=>sensitive.test(value))
}
