import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vitest/config'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue(), {
    name: 'datacontrol-portal-api-boundary',
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        let path: string
        try {
          path = decodeURIComponent(new URL(req.url || '/', 'http://127.0.0.1').pathname)
          path = new URL(path, 'http://127.0.0.1').pathname
        } catch {
          res.statusCode = 400; res.end(); return
        }
        const management = path === '/api/v1/admin' || path.startsWith('/api/v1/admin/') || path === '/api/v1/activity/audit'
        if (management || path.startsWith('/api/v1/internal/')) {
          res.statusCode = 404; res.setHeader('Content-Type','application/json'); res.end('{"detail":"API route not available on this surface"}'); return
        }
        next()
      })
    },
  }],
  define: {'import.meta.env.VITE_DATACONTROL_SURFACE': JSON.stringify('portal')},
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: false },
      '/health': 'http://127.0.0.1:8000',
    },
  },
  test: { environment: 'jsdom', include: ['src/**/*.{test,spec}.{ts,tsx,js,jsx}'] },
})
