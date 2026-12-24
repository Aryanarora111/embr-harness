import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// `npm run dev` proxies to a backend started with --allow-origin http://localhost:5173
export default defineConfig({
  plugins: [react()],
  build: { target: 'es2022', chunkSizeWarningLimit: 1400 },
  server: { host: '127.0.0.1', port: 5173, strictPort: true,
    proxy: { '/api': 'http://127.0.0.1:8770', '/ws': { target: 'ws://127.0.0.1:8770', ws: true } } },
});
