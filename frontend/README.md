# PahadLink — React frontend

The mobile-shaped app for GO / KNOW / HELP. React 19 + Vite + Tailwind CSS v4, all screens
in `src/App.jsx`. Next to it: `api.js` (requests, retries), `location.js` (GPS), `i18n.js` (Hindi),
`About.jsx` (beta notice, feedback) and `ui.jsx` (shared buttons).

## Running it

This is one of **two** processes. The frontend has no data of its own — every number it
shows comes from the FastAPI backend, so the backend has to be running or every card will
show "the backend isn't reachable".

Terminal 1, from the repository root:

```bash
uvicorn backend.main:app --reload      # http://127.0.0.1:8000
```

Terminal 2, from this folder (Node 22.18 or newer in the 22 line, or Node 24):

```bash
npm install
npm run dev                            # http://localhost:5173
```

Open http://localhost:5173.

## How the two processes talk

The app fetches **relative** URLs (`/api/transit/board`, not `http://127.0.0.1:8000/api/...`).
Vite's dev server proxies anything starting with `/api` or `/health` to the backend
(see `vite.config.js`).

That indirection is deliberate. When the browser calls the backend's origin directly,
every request is cross-origin and depends on the backend's CORS list naming the exact port
the frontend happens to be on. If Vite ever started on 5174 instead of 5173, the browser
would block every request and the app would render perfectly while showing no data at all
— which looks like a broken app rather than a config mismatch. With the proxy, the browser
only ever talks to its own origin and CORS is not involved.

Two follow-on details:

- `server.strictPort: true` makes Vite fail loudly if 5173 is taken instead of quietly
  moving to another port.
- The backend still sets permissive CORS for any `localhost` port, so calling it directly
  also works if you prefer that.

For the hosted beta the app calls the backend directly at `VITE_API_BASE`, set when it is built
(`npm run build:hosted` refuses to build without it). See [`docs/DEPLOYMENT.md`](../docs/DEPLOYMENT.md).

If your backend is not on port 8000, set `VITE_BACKEND_ORIGIN` (see `.env.example`).

## "The UI loads but there's no data"

Work through these in order:

1. **Is the backend up?** `curl http://127.0.0.1:8000/health` should return JSON. If it
   does not, start uvicorn.
2. **Does the database have anything in it?** A fresh clone has an empty database. From
   the repository root:
   ```bash
   python -m backend.init_db
   python -m scripts.ingest setup                     # needs internet
   ```
3. **Are cards empty rather than errored?** An empty card with an explanation ("no
   observations recorded for this corridor yet") is the app being honest, not a bug. The
   pilot corridor Almora→Dwarahat deliberately carries only real data, and real weather
   arrives only once you import it:
   ```bash
   python -m scripts.ingest refresh                   # needs internet
   ```
   No internet, or you just want something on screen? Insert clearly-labelled simulated
   readings instead:
   ```bash
   python scripts/repair_demo_db.py --apply --seed-demo-weather
   ```
   Those rows are written with `source='simulated'` and the UI marks them as simulated.
   `--purge-demo-weather` removes them again.
4. **Browser console.** A CORS error means something is bypassing the proxy — check that
   `VITE_API_BASE` is empty.

## Provenance

Values that could be mistaken for live measurements carry a small chip saying where they
came from: *observed* (someone recorded it), *reported* (an authority or person stated it), *estimate* and
*forecast* (weather is always one of these: it is model output, never a reading), or *made-up demo*
and *simulated demo*. The chip turns red and says *stale* when the data is too old. A value with no
label says *unlabelled*.

## Other commands

```bash
npm run build      # production bundle into dist/
npm run preview    # serve that bundle
npm run lint
```

A production build has no dev-server proxy, so serve `dist/` behind something that
forwards `/api` to the backend, or set `VITE_API_BASE` at build time.
