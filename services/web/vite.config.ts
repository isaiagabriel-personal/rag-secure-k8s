// Configurația Vite: unealta care pornește interfața pe Mac în timpul
// dezvoltării (npm run dev) și o împachetează în fișiere fixe (npm run build).
import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    // @/ în importuri înseamnă folderul src.
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  server: {
    // Doar pe calculatorul local, nu și pe rețeaua din jur.
    host: '127.0.0.1',
    port: 5173,
    // Cererile /api merg mai departe la clusterul k3d, prin Traefik. Browserul
    // vede o singură adresă, ca în cluster, deci cookie-ul de reîmprospătare
    // merge fără setări în plus.
    proxy: { '/api': 'http://127.0.0.1:8080' },
  },
})
