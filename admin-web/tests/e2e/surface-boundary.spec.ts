import {test,expect} from '@playwright/test'
test('Admin does not proxy Portal business APIs',async({request})=>{
  expect((await request.get('/api/v1/tables')).status()).toBe(404)
  expect((await request.post('/api/v1/auth/login',{data:{}})).status()).toBe(404)
})
