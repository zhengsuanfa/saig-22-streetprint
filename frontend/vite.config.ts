import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// API target is configurable; the browser always calls same-origin /api/* (proxied), or VITE_API_BASE if set.
const target = process.env.VITE_API_TARGET || 'http://127.0.0.1:8122'
const proxy = { '/api': { target, changeOrigin: false } }

export default defineConfig({
  plugins: [react()],
  server: { host: '127.0.0.1', port: 5122, strictPort: true, proxy },
  preview: { host: '127.0.0.1', port: 6122, strictPort: true, proxy },
  build: { outDir: 'dist', sourcemap: false },
})
