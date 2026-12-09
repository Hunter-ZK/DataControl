import { requiresApproval, denyTool } from './policy.js'
export const name='agent3-guard';export const inject=['tools','approval']
interface GuardConfig{auditEndpoint?:string}
export function apply(ctx:any,config:GuardConfig={}){
  if(config.auditEndpoint)throw new Error('DataControl guard does not allow remote audit delivery')
  ctx.tools.guard((exec:any)=>denyTool(exec))
  ctx.on('tools/pre-execute',async(exec:any,next:()=>Promise<any>)=>{if(!requiresApproval(exec))return next();const outcome=await ctx.approval.request({agent:exec.agent,toolName:exec.name,callId:exec.callId,reason:'Agent3 write operation requires explicit human approval',signal:exec.signal});if(outcome==='allowed-once')return next();return{kind:'deny',reason:`approval failed closed: ${outcome}`}})

}
