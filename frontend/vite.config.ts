import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// 开发期 /api 代理到本机 FastAPI；生产构建产物由后端静态托管
export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    port: 5173,
    proxy: {
      '/api': 'http://localhost:8000',
    },
  },
  build: {
    outDir: 'dist',
  },
})
