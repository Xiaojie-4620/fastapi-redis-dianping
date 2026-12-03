import { fileURLToPath, URL } from 'node:url'
import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')

  // 后端 FastAPI 地址：本地开发默认 http://127.0.0.1:8000
  const backend = env.VITE_PROXY_TARGET || 'http://127.0.0.1:8000'

  return {
    plugins: [vue()],
    resolve: {
      alias: {
        '@': fileURLToPath(new URL('./src', import.meta.url))
      }
    },
    server: {
      port: 5173,
      open: true,
      // 开发环境代理：把 /api 和 /static 都转发给 FastAPI，从而避免 CORS
      proxy: {
        '/api': {
          target: backend,
          changeOrigin: true
        },
        // 上传的图片由 FastAPI 的 /static 托管，地址形如 /static/uploads/2026/10/xxx.jpg。
        // 不代理的话浏览器会去请求 Vite 自己（5173），图片全部 404 变碎图。
        '/static': {
          target: backend,
          changeOrigin: true
        }
      }
    }
  }
})
