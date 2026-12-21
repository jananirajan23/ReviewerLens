import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import { resolve } from 'path'

const backend = { target: 'http://127.0.0.1:8000', changeOrigin: true }

export default defineConfig({
  root: resolve(__dirname, 'portal'),
  base: '/',
  // Separate pre-bundle cache so this can run next to the standalone tool's dev server.
  cacheDir: resolve(__dirname, 'node_modules/.vite-portal'),
  plugins: [react()],
  resolve: {
    alias: { '@': resolve(__dirname, 'src') },
  },
  server: {
    port: 5174,
    strictPort: true,
    fs: { allow: [__dirname] },
    proxy: { '/api': backend, '/health': backend },
  },
  build: {
    outDir: resolve(__dirname, 'portal/dist'),
    emptyOutDir: true,
  },
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: [resolve(__dirname, 'src/test-setup.ts')],
  },
})
