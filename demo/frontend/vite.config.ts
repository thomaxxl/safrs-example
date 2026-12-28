import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { fileURLToPath } from 'node:url'

const backend = 'http://127.0.0.1:' + (process.env.API_PORT || '5656')
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      'node:fs/promises': fileURLToPath(new URL('./src/no-files.ts', import.meta.url)),
      'fs/promises': fileURLToPath(new URL('./src/no-files.ts', import.meta.url)),
      'safrs-jsonapi-client': fileURLToPath(new URL('../vendor/safrs-jsonapi-client/src/index.ts', import.meta.url)),
    },
  },
  server: { fs: { allow: ['.', '../vendor/safrs-jsonapi-client/src'] }, proxy: { '/api': backend, '/ui': backend, '/jsonapi.json': backend } },
})
