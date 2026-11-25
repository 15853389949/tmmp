import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  server: {
    port: 5173,
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
  build: {
    outDir: 'dist',
    // 不清空旧资源：浏览器若缓存了旧版 index.html，其引用的旧哈希 JS 仍可访问，
    // 避免首次加载 404 白屏。磁盘代价极小（每次构建几十 KB）。
    emptyOutDir: false,
  },
})
