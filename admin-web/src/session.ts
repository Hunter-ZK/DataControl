import { ref } from 'vue'
export const currentAdmin = ref<{id:number;username:string;displayName:string;role:string}|null>(null)
