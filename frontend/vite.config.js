import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Dev server proxies /api to the local Flask backend (python -m backend.app → :5070).
// 5174 is the port already authorised for the Google OAuth client.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174,
    proxy: {
      '/api': {
        target: 'http://localhost:5070',
        changeOrigin: true,
      },
    },
  },
});
