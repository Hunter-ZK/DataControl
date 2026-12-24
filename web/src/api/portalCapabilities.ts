import { inject, provide, ref, onMounted, onBeforeUnmount, watch, type InjectionKey, type Ref } from 'vue'
import { useRoute } from 'vue-router'
import { http } from './client'

type Capability = {available:boolean; work:boolean}
const off = () => ({available:false, work:false})
const key: InjectionKey<{access:Ref<Capability>,refresh:()=>Promise<Capability>}> = Symbol('portalAccess')
export function provideCapabilities(){
  const route=useRoute()
  const access=ref<Capability>(off())
  let epoch=0
  async function refresh(){
    const current=++epoch
    try{
      const {data}=await http.get<{data:Capability}>('/scoped/guidance/status')
      if(current===epoch)access.value={available:data.data.available===true,work:data.data.work===true}
    }catch{if(current===epoch)access.value=off()}
    return current===epoch?access.value:off()
  }
  watch(()=>route.fullPath,()=>void refresh())
  onMounted(()=>{void refresh(); window.addEventListener('focus',refresh)})
  onBeforeUnmount(()=>{++epoch;window.removeEventListener('focus',refresh)})
  provide(key,{access,refresh})
  return {access,refresh}
}
export const useCapabilities=()=>inject(key,{access:ref(off()),refresh:async()=>off()})
