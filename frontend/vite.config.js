import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// The frontend and the backend are two separate processes: Vite serves the UI, FastAPI
// serves the data on port 8000. Previously the browser called http://127.0.0.1:8000
// directly, which makes every request cross-origin and leaves the app one config drift
// away from a blank screen — if Vite starts on a port the backend's CORS list doesn't
// name, every fetch is blocked and each card just reports that the server is
// unreachable.
//
// Proxying instead means the browser only ever talks to its own origin: the app
// requests /api/... , Vite forwards it to FastAPI, and CORS stops being involved at all.
const BACKEND = process.env.VITE_BACKEND_ORIGIN || 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    // Fail loudly if 5173 is taken rather than quietly moving to 5174, which is how
    // the origin mismatch used to happen in the first place.
    strictPort: true,
    proxy: {
      '/api': { target: BACKEND, changeOrigin: true },
      '/health': { target: BACKEND, changeOrigin: true },
    },
  },
})
