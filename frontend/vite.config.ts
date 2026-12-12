import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  // Ports come from the same .env file the backend uses (one folder up).
  const env = loadEnv(mode, '..', ['API_PORT', 'FRONTEND_PORT'])
  return {
    plugins: [react(), tailwindcss()],
    server: {
      host: '127.0.0.1',
      port: Number(env.FRONTEND_PORT || 5173),
      strictPort: true,
      // The browser only talks to Vite, which passes /api calls on to FastAPI.
      proxy: { '/api': `http://127.0.0.1:${env.API_PORT || 8000}` },
    },
  }
})
