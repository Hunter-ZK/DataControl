import { inject, provide, ref, onMounted, onBeforeUnmount, watch, type InjectionKey, type Ref } from 'vue'
import { useRoute } from 'vue-router'
import { http } from './client'
import type { GuidanceStatus } from './guidance'
import { usePageRecheck } from '@/composables/usePageRecheck'

type Capability = Omit<GuidanceStatus,'model'>
const off = ():Capability => ({available:false, work:false})
export type AccessState = 'checking' | 'ready' | 'error'
const key: InjectionKey<{access:Ref<Capability>,state:Ref<AccessState>,refresh:()=>Promise<Capability>}> = Symbol('portalAccess')
export function provideCapabilities(){
  const route=useRoute()
  const access=ref<Capability>(off())
  const state=ref<AccessState>('checking')
  let epoch=0
  async function refresh(){
    const current=++epoch
    try{
      const {data}=await http.get<{data:Capability}>('/scoped/guidance/status')
      if(current===epoch){
        access.value={...data.data,available:data.data.available===true,work:data.data.work===true}
        state.value='ready'
      }
    }catch{
      if(current===epoch){access.value=off();state.value='error'}
    }
    return current===epoch?access.value:off()
  }
  watch(()=>route.fullPath,()=>void refresh())
  onMounted(()=>{void refresh()})
  usePageRecheck(async()=>{await refresh()})
  onBeforeUnmount(()=>{++epoch})
  provide(key,{access,refresh,state})
  return {access,refresh,state}
}
export const useCapabilities=()=>inject(key,{state:ref<AccessState>('checking'),access:ref(off()),refresh:async()=>off()})
