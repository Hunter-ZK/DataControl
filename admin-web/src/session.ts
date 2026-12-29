import { ref } from 'vue'
export const currentAdmin = ref<{id:number;username:string;displayName:string;role:string;tenantId?:string|null;mustChangePassword?:boolean;scopedPilot?:boolean;orgManage?:boolean;knowledgeManage?:boolean;correctionManage?:boolean}|null>(null)
