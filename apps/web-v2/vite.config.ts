import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { fileURLToPath, URL } from 'node:url';

const apiTarget = process.env.VITE_API_URL || 'http://127.0.0.1:8000';

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  resolve: {
    dedupe: ['react', 'react-dom'],
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
      '@hina/motion-core': fileURLToPath(new URL('../../packages/motion-core/src', import.meta.url)),
    },
  },
  server: {
    host: process.env.VITE_HOST || '::',
    port: 5174,
    strictPort: true,
    fs: { allow: ['../..'] },
    proxy: {
      '/api': { target: apiTarget, changeOrigin: false, ws: true, timeout: 600000, proxyTimeout: 600000 },
      '/v1': { target: apiTarget, changeOrigin: false, ws: true, timeout: 600000, proxyTimeout: 600000 },
      '/mcp': { target: apiTarget, changeOrigin: false },
      '/ws': { target: apiTarget, changeOrigin: false, ws: true },
      '/p': { target: apiTarget, changeOrigin: false },
      '/health': { target: apiTarget, changeOrigin: false },
    },
  },
  optimizeDeps: {
    include: ['lucide-react'],
  },
});
