import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const BACKEND_TARGET = 'http://127.0.0.1:8000';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: false,
    proxy: {
      '/health': { target: BACKEND_TARGET, changeOrigin: true },
      '/trending': { target: BACKEND_TARGET, changeOrigin: true },
      '/analyze': { target: BACKEND_TARGET, changeOrigin: true },
      '/research': { target: BACKEND_TARGET, changeOrigin: true },
      '/brief': { target: BACKEND_TARGET, changeOrigin: true },
      '/approve': { target: BACKEND_TARGET, changeOrigin: true },
      '/approvals': { target: BACKEND_TARGET, changeOrigin: true },
      '/query': { target: BACKEND_TARGET, changeOrigin: true },
      '/ingest': { target: BACKEND_TARGET, changeOrigin: true },
      '/search': { target: BACKEND_TARGET, changeOrigin: true },
      '/intel': { target: BACKEND_TARGET, changeOrigin: true },
      '/tone-history': { target: BACKEND_TARGET, changeOrigin: true },
      '/backtest': { target: BACKEND_TARGET, changeOrigin: true },
      '/peers': { target: BACKEND_TARGET, changeOrigin: true },
      '/chart': { target: BACKEND_TARGET, changeOrigin: true },
    },
  },
});
