import { createRouter, createWebHistory } from 'vue-router'
import { authApi } from '@/api/client'
import { currentAdmin } from './session'
import LoginView from './views/LoginView.vue'
import AdminHomeView from './views/AdminHomeView.vue'
const router=createRouter({history:createWebHistory(),routes:[
  {path:'/login',name:'login',component:LoginView},
  {path:'/',name:'workbench',component:AdminHomeView},
  {path:'/:pathMatch(.*)*',redirect:'/'},
]})
router.beforeEach(async to=>{
  if(to.name==='login') return true
  try {
    currentAdmin.value=await authApi.me()
    return true
  } catch {
    currentAdmin.value=null
    return {name:'login'}
  }
})
export default router
