import { http } from './client'

export interface OverviewRange { from:string; to:string; catalog?:string }
export type ChangeKind = 'active' | 'added' | 'changed' | 'missing'
export interface OverviewSelection extends OverviewRange {kind?: ChangeKind; offset?: number; history?: import('./inventoryHistory').HistorySelection}
interface CatalogActivity {
  code:string; name:string; pending:boolean; tables:number; fields:number
  added:number; changed:number; active:number; changes:number; missing:number; unknown:number
}
interface TableActivity {
  assetId:string; tableName:string; bizName:string; catalog:string; layer:string
  registered:string|null; firstChange:string|null; changes:number; lastDate:string|null; lastType:string|null
}
export interface AssetOverview {
  matrix?:{catalog:string;layer:string;tables:number;fields:number}[]
  catalogs:CatalogActivity[]
  layers:{code:string;total:number}[]
  trend:{day:string;added:number;changed:number}[]
  lastKnown:string|null
  items:TableActivity[]
  total:number
}
export const pageSize=10
export async function fetchOverview(range:OverviewRange, kind:ChangeKind, offset:number, signal:AbortSignal){
  return (await http.get<{data:AssetOverview}>('/scoped/overview',{
    params:{...range,kind,offset,limit:pageSize},signal
  })).data.data
}

// Business dates are inclusive in UTC+8, independent of the browser's time zone.
const dayMs=86400000
const iso=(time:number)=>new Date(time).toISOString().slice(0,10)
const days=(day:string)=>Date.parse(day+'T00:00:00Z')/dayMs
export function calendarRange(preset:7|30|'month'|'last',now=Date.now()):OverviewRange {
  const today=iso(now+8*3600000)
  const first=today.slice(0,8)+'01'
  if(preset==='month')return {from:first,to:today}
  if(preset==='last'){
    const to=iso((days(first)-1)*dayMs)
    return {from:to.slice(0,8)+'01',to}
  }
  return {from:iso((days(today)-preset+1)*dayMs),to:today}
}

// Count each table at most once in each series for the entire range, and
// retain zero periods so the horizontal scale never compresses quiet days.
export function chartBuckets(range:OverviewRange, trend:AssetOverview['trend']){
  const start=days(range.from), end=days(range.to)
  const length=end-start+1, step=Math.ceil(length/16)
  if(!Number.isFinite(step) || length<=0)return []
  const buckets=Array.from({length:Math.ceil(length/step)},(_,i)=>({
    from:iso((start+i*step)*dayMs), to:iso(Math.min(end,start+(i+1)*step-1)*dayMs),
    added:0, changed:0,
  }))
  for(const point of trend){
    const bucket=buckets[Math.floor((days(point.day)-start)/step)]
    if(bucket){bucket.added+=point.added;bucket.changed+=point.changed}
  }
  return buckets
}
