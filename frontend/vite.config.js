import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const API_TARGET = process.env.VITE_API_TARGET || 'http://127.0.0.1:8080';

export default defineConfig({
  root: HERE,
  base: '/',
  plugins: [vue()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: API_TARGET,
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: resolve(HERE, 'dist'),
    emptyOutDir: true,
    assetsDir: 'assets',
  },
});
