import process from 'node:process'
import { defineConfig, loadEnv } from 'vite'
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

// Without a backend address a hosted build still succeeds and looks fine, but every request
// goes to the static site and fails. Stop the deploy instead.
function requireHostedBackend(mode) {
  const address = (loadEnv(mode, process.cwd(), 'VITE_').VITE_API_BASE ?? '').trim()
  const url = URL.canParse(address) ? new URL(address) : null
  // Comparing with the parsed origin rules out paths, queries and embedded passwords.
  const exact = url?.protocol === 'https:' && url.origin === address.replace(/\/$/, '').toLowerCase()
  if (!exact || /^(localhost|127\.|\[|0\.0\.0\.0)/.test(url.hostname)) {
    throw new Error('Set VITE_API_BASE to the backend address, e.g. https://example.onrender.com (https, no path).')
  }
}

export default defineConfig(({ mode }) => {
  if (mode === 'hosted') requireHostedBackend(mode)
  return {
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
  }
})
