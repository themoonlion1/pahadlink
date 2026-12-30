// Every request to the FastAPI backend goes through here.

// Local development: empty, so calls go to this app's own origin and Vite's proxy forwards
// them (see vite.config.js). Hosted: the backend's address, set at build time.
export const API_BASE = (import.meta.env.VITE_API_BASE ?? "").trim().replace(/\/+$/, "");

const UNREACHABLE = API_BASE
  ? "the PahadLink server isn't reachable. Check your connection and try again"
  : "the backend isn't reachable. Start it with: uvicorn backend.main:app --reload";
const OFFLINE = "your phone is offline";
const UNCONFIRMED = "the connection dropped, so we can't tell whether it was saved. Send it again only if you need to";

const READ_TIMEOUT_MS = 20000;
const WRITE_TIMEOUT_MS = 45000;
const RETRY_AFTER_MS = [1500, 4000];     // reads only
const SLOW_AFTER_MS = 4000;

export const CODE_NEEDED = "pahadlink:code-needed";
export const SLOW = "pahadlink:slow";     // detail: true while a request is taking long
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

const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

let slowRequests = 0;
function countSlow(change) {
  slowRequests += change;
  window.dispatchEvent(new CustomEvent(SLOW, { detail: slowRequests > 0 }));
}

// One attempt. Rejects when there was no complete reply. (AbortSignal.timeout() would be shorter,
// but older phones don't have it.)
async function attempt(path, init, code, timeout) {
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), timeout);
  try {
    const resp = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { ...init.headers, ...(code ? { "X-Beta-Code": code } : {}) },
      signal: stop.signal,
    });
    const text = await resp.text();
    let body;
    try {
      body = JSON.parse(text);
    } catch { /* not ours: a proxy's error page, for example */ }
    return { status: resp.status, ok: resp.ok, body };
  } finally {
    clearTimeout(timer);
  }
}

async function request(path, init = {}, code = readCode()) {
  // Reading twice is harmless. Sending twice could save a help request or report twice, so a
  // failed POST is never repeated: the person decides.
  const reading = !init.method;
  const retries = reading ? RETRY_AFTER_MS : [];
  let slow = false;
  const slowTimer = setTimeout(() => { slow = true; countSlow(1); }, SLOW_AFTER_MS);
  try {
    for (let n = 0; ; n++) {
      if (navigator.onLine === false) throw new Error(OFFLINE);
      let reply = null;
      try {
        reply = await attempt(path, init, code, reading ? READ_TIMEOUT_MS : WRITE_TIMEOUT_MS);
      } catch { /* no reply: decided below */ }
      if ((!reply || [502, 503, 504].includes(reply.status)) && n < retries.length) {
        await pause(retries[n]);
        continue;
      }
      if (!reply) throw new Error(reading ? UNREACHABLE : UNCONFIRMED);
      if (reply.status === 401) window.dispatchEvent(new Event(CODE_NEEDED));
      if (!reply.ok) {
        const detail = reply.body?.detail;
        throw new Error(typeof detail === "string" ? detail
          : reply.status === 429 ? "too many requests. Wait a few minutes and try again"
            : `request failed (${reply.status})`);
      }
      if (reply.body === undefined) {
        throw new Error("the server's reply wasn't PahadLink data. The backend address may be wrong");
      }
      return reply.body;
    }
  } finally {
    clearTimeout(slowTimer);
    if (slow) countSlow(-1);
  }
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
