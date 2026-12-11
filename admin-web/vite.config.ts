import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vitest/config'
import vue from '@vitejs/plugin-vue'
export default defineConfig({
  plugins: [vue(), {
    name: 'datacontrol-admin-api-boundary',
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        let path: string
        try {
          path = decodeURIComponent(new URL(req.url || '/', 'http://127.0.0.1').pathname)
          path = new URL(path, 'http://127.0.0.1').pathname
        } catch {
          res.statusCode = 400; res.end(); return
        }
        const api = path === '/api' || path.startsWith('/api/')
        if (api && !path.startsWith('/api/v1/admin/')) {
          res.statusCode = 404; res.setHeader('Content-Type','application/json'); res.end('{"detail":"API route not available on this surface"}'); return
        }
        next()
      })
    },
  }],
  define: {'import.meta.env.VITE_DATACONTROL_SURFACE': JSON.stringify('admin')},
  resolve: {alias:{'@':fileURLToPath(new URL('../web/src',import.meta.url))},dedupe:['vue','vue-router','axios','element-plus']},
  server: {host:'127.0.0.1',port:5174,strictPort:true,fs:{allow:[fileURLToPath(new URL('.',import.meta.url)),fileURLToPath(new URL('../web/src',import.meta.url))],deny:['.env','.env.*','*.{crt,pem,key}','**/.git/**','**/.local/**','**/*.db','**/*.sqlite*']},proxy:{
    '/api/v1/admin':{target:'http://127.0.0.1:8000',changeOrigin:false},
  }},
  test:{environment:'jsdom',include:['src/**/*.{test,spec}.{ts,tsx,js,jsx}'],passWithNoTests:true},
})
