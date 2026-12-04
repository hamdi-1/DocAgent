import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: '127.0.0.1',
    proxy: {
      '/v1': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        headers: { origin: 'http://127.0.0.1:8000' },
      },
      '/__docagent_token': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        rewrite: () => '/',
        headers: { origin: 'http://127.0.0.1:8000' },
      },
    },
  },
})
