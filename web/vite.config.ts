import vue from '@vitejs/plugin-vue';
import { resolve } from 'node:path';
import { defineConfig } from 'vite';

import { cyApiPlugin } from './vite/api/plugin';
import { webRoot } from './vite/api/paths';

export default defineConfig({
  plugins: [vue(), cyApiPlugin()],
  resolve: {
    alias: {
      '@': resolve(webRoot, 'src')
    }
  },
  server: {
    port: 5173
  }
});
