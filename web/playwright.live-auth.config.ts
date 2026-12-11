import {defineConfig} from '@playwright/test'
import {fileURLToPath} from 'node:url'
const root=fileURLToPath(new URL('..',import.meta.url))
const admin=fileURLToPath(new URL('../admin-web',import.meta.url))
export default defineConfig({
  testDir:'./tests/live-auth',
  timeout:60000,
  workers:1,
  retries:0,
  use:{baseURL:'http://127.0.0.1:5173',trace:'off',screenshot:'off',video:'off'},
  webServer:[
    {command:'python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000',cwd:root,url:'http://127.0.0.1:8000/health',reuseExistingServer:false,timeout:60000},
    {command:'npm run dev',url:'http://127.0.0.1:5173',reuseExistingServer:false,timeout:60000},
    {command:'npm run dev',cwd:admin,url:'http://127.0.0.1:5174',reuseExistingServer:false,timeout:60000},
  ],
})
