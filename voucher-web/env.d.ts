/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** 后端基础地址，默认空串表示走 Vite 代理（/api -> http://127.0.0.1:8000） */
  readonly VITE_API_BASE_URL?: string
  /** 仅 vite.config.ts 使用：开发代理的目标后端地址 */
  readonly VITE_PROXY_TARGET?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
