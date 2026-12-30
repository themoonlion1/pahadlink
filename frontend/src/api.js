// Every request to the FastAPI backend goes through here.

// Local development: empty, so calls go to this app's own origin and Vite's proxy forwards
// them (see vite.config.js). Hosted: the backend's address, set at build time.
export const API_BASE = (import.meta.env.VITE_API_BASE ?? "").trim().replace(/\/+$/, "");

const UNREACHABLE = API_BASE
  ? "the PahadLink server isn't reachable. Check your connection and try again"
  : "the backend isn't reachable. Start it with: uvicorn backend.main:app --reload";
const TIMEOUT_MS = 20000;

export const CODE_NEEDED = "pahadlink:code-needed";
const CODE_KEY = "pahadlink.betaCode";

// Storage can be blocked (private browsing); the code then lasts until the page is closed.
let memoryCode = "";
function readCode() {
  try {
    return localStorage.getItem(CODE_KEY) || memoryCode;
  } catch {
    return memoryCode;
  }
}
export function saveCode(code) {
  memoryCode = code;
  try {
    localStorage.setItem(CODE_KEY, code);
  } catch { /* kept in memory */ }
}

async function request(path, init = {}, code = readCode()) {
  let resp;
  try {
    resp = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { ...init.headers, ...(code ? { "X-Beta-Code": code } : {}) },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch {
    // fetch() rejects with a bare "Failed to fetch" or a timeout; name the likely cause.
    throw new Error(UNREACHABLE);
  }
  if (resp.status === 401) window.dispatchEvent(new Event(CODE_NEEDED));
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : `request failed (${resp.status})`);
  }
  return resp.json().catch(() => {
    throw new Error("the server's reply wasn't PahadLink data. The backend address may be wrong");
  });
}

export const apiGet = (path) => request(path);

export const apiPost = (path, body) => request(path, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

// Throws if the code is wrong or the server can't be reached.
export async function tryCode(code) {
  await request("/api/data/status", {}, code);
  saveCode(code);
}
