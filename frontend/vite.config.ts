import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// `vite --mode testnet` reads .env.testnet and talks to the testnet API instead.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', '')
  return {
    plugins: [react(), tailwindcss()],
    // The licences of the packages in the bundle, which ask to travel with it.
    build: { license: { fileName: 'licenses.txt' } },
    server: {
      port: Number(env.SENTIPEGGIO_WEB_PORT ?? 5173),
      proxy: { '/api': env.SENTIPEGGIO_API ?? 'http://127.0.0.1:8000' },
    },
  }
})
