import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Separate port from both the citizen PWA (5173) and this portal's own
// backend (8001), so all three can run side by side during development.
const BACKEND = process.env.GOV_PORTAL_API || 'http://127.0.0.1:8001';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174,
    proxy: {
      '/api': BACKEND,
    },
  },
  build: {
    target: 'es2020',
    chunkSizeWarningLimit: 900,
  },
});
