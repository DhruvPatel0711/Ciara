import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: { host: '127.0.0.1', port: 5180, strictPort: true, proxy: { '/api': process.env.CIARA_API ?? 'http://127.0.0.1:8010' } },
  test: { environment: 'jsdom', setupFiles: ['src/test-setup.ts'], exclude: ['e2e/**', 'node_modules/**'] },
})
