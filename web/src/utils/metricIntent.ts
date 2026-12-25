import type { MetricFrequency, ReuseRequest } from '@/api/metricLibrary'

export type ReuseGoal = Partial<Pick<ReuseRequest,'dimensions'|'geography'|'unit'>> & {
  frequency?: MetricFrequency | ''
}

// Suggestions only. No network access, no implicit query, no binding by name.
const datePattern = /(?<!\d)(\d{4})(?:年(?:第?([一二三四1-4])季度?|(\d{1,2})月(?:(\d{1,2})日?)?)?|[-/](\d{1,2})(?:[-/](\d{1,2}))?|[qQ]([1-4]))(?:末|底)?(?!\d)/g
function readDate(match: RegExpMatchArray) {
  const [, y, q, m, d, month, day, qNum] = match
  const quarter = q || qNum
  const index = quarter && (Number(quarter) || '一二三四'.indexOf(quarter) + 1)
  const yearNumber = Number(y), monthNumber = index ? 3 * index : Number(m || month || 12)
  const date = d || day
    ? new Date(Date.UTC(yearNumber, monthNumber - 1, Number(d || day)))
    : new Date(Date.UTC(yearNumber, monthNumber, 0))
  if (date.getUTCFullYear() !== yearNumber || date.getUTCMonth() !== monthNumber - 1) return
  const frequency:MetricFrequency|undefined = quarter ? 'QUARTER' : d || day ? undefined :
    m || month ? 'MONTH' : 'YEAR'
  return {period:date.toISOString().slice(0,10), frequency}
}
const frequencyWords: [RegExp,MetricFrequency][] = [
  [/按日|日度|每日|日报/,'DAY'], [/按月|月度|每月|月报|月末/,'MONTH'],
  [/按季|季度|每季|季报|季末/,'QUARTER'], [/按年|年度|每年|年报|年末/,'YEAR'],
]
const location = /(?:客户|机构|贷款投向|借款人|企业|项目|经办机构|开户机构|贷款发放机构)(?:所在地|注册地|经营地|归属地)|资金投向地/g
const units = /亿元|万元|美元|欧元|元|万户|户(?!所在|注册|经营|归属|数)|笔(?!数)|百分点|%/g
const dimensionWords = /绿色分类|行业分类|客户类型|产品类型|贷款用途|币种|期限|地区|地市|市县|区县|省份|机构|行业|网点|产品|客户|支行|分行/g
const unique = (values:string[])=>[...new Set(values)]
function keyword(text:string) {
  const names = text.replace(datePattern,' ').replace(location,' ')
    .replace(/按(?:照)?(?:日|月|季|年)?|分(?:别)?按|帮我查一下|帮我查|请问|我要|我想要|需要|查询|查找|统计|核对|截至|能否|可以|是否|结果|复用|请查|关于|月末|季度末|的|及|和|还是|或者|比较|多少|[各每]|查看|看/g,' ')
    .replace(/(?:各)?(?:地市|区县|省份|行业|机构|网点|绿色分类)(?=绿色|贷款|存款|各项)/g,' ')
  const explicit = [...text.matchAll(/[“「"]([^"”」]{1,64})[”」"]/g)].map(match=>match[1])
  const codes = names.match(/\b[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+\b/g) || []
  const nouns = names.match(/[\u4e00-\u9fff]{1,24}?(?:余额|占比|比率|利率|户数|笔数|增速|金额|发生额|增长率|收入|支出|利润|不良率)/g) || []
  const options = unique([...explicit, ...codes, ...nouns.filter(n=>!explicit.includes(n))])
  return options.length === 1 ? options[0] : ''
}
export function metricIntent(raw:string) {
  const text = raw.slice(0,500).replace(/\s+/g,'')
  const warnings:string[] = []
  const goal:ReuseGoal = {}
  const dates = [...text.matchAll(datePattern)]
  const multiple = dates.length > 1 || /第?[一二三四1-4]季度?|\d{1,2}月|\d{1,2}日|[Qq][1-4]\b|上个月|去年|上月|本月|上季度|上季/.test(text.replace(datePattern,' '))
  const date = dates.length === 1 && !multiple ? readDate(dates[0]) : undefined
  if (!date) warnings.push(multiple && dates.length ? '涉及多个统计日，请选择其中一天。' : '请确认完整的统计日期。')
  const frequencies = new Set(frequencyWords.filter(([pattern])=>pattern.test(text)).map(([,f])=>f))
  if (date?.frequency) frequencies.add(date.frequency)
  if (frequencies.size > 1) {
    goal.frequency = ''
    warnings.push('存在多个频度，请在复用判断中选定一个。')
  } else if (frequencies.size) goal.frequency = [...frequencies][0]
  const geographies = unique(text.match(location) || [])
  const stripped = text.replace(location,' ')
  const measures = unique(stripped.replace(/客户|账户|农户|开户|储户|用户/g,' ').match(units) || [])
  if (geographies.length) goal.geography = geographies.length > 1 ? '' : geographies[0]
  if (measures.length) goal.unit = measures.length > 1 ? '' : measures[0]
  if (geographies.length > 1) warnings.push('存在多种地区归属，请在复用判断中填写一种。')
  if (measures.length > 1) warnings.push('存在多个计量单位，请在复用判断中填写一种。')
  const dims = unique(stripped.replace(/地区归属|归属地区/g,' ').match(dimensionWords) || [])
  const total = /全部合计|不分维度|全行合计/.test(text)
  if ((dims.length && total) || /不按|而非|排除|不要|还是|或者/.test(text)) {
    warnings.push('有排除条件或多个方案，请逐项确认维度和归属。')
    goal.geography = ''
  } else if (dims.length || total) goal.dimensions = dims
  return {keyword:keyword(text), period:date?.period || '', goal, warnings}
}
