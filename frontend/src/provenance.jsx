import { useEffect, useState } from "react";
import { formatAge, levelColour, missingText } from "./format.js";

// How the app words uncertainty. Everything here answers one of two questions about a value
// on screen: what kind of statement is it, and is it still current?

// Keyed by data_class (see backend/provenance.py). "measured" means a person or instrument
// recorded it - weather-model output is never "measured", however recent it is.
const DATA_CLASS = {
  measured: { text: "observed", tone: "bg-emerald-50 text-emerald-700" },
  reported: { text: "reported", tone: "bg-sky-50 text-sky-700" },
  estimated: { text: "estimate", tone: "bg-violet-50 text-violet-700" },
  forecast: { text: "forecast", tone: "bg-violet-50 text-violet-700" },
  synthetic: { text: "made-up demo", tone: "bg-amber-100 text-amber-800" },
  simulated: { text: "simulated demo", tone: "bg-amber-100 text-amber-800" },
};

export function DataChip({ dataClass, ageHours, stale }) {
  const meta = DATA_CLASS[dataClass] || { text: "unlabelled", tone: "bg-slate-100 text-slate-600" };
  const age = formatAge(ageHours);
  return (
    <span className={`inline-flex items-center gap-1 text-xs font-bold px-1.5 py-0.5 rounded ${stale ? "bg-red-50 text-red-700" : meta.tone}`}>
      {stale ? `stale ${meta.text}` : meta.text}
      {age && <span className="font-normal">· {age}</span>}
    </span>
  );
}

// Shown above every screen in demo mode, so invented data can't be mistaken for the pilot.
export function DemoBanner({ apiGet }) {
  const [mode, setMode] = useState(null);
  useEffect(() => {
    apiGet("/api/data/status").then((d) => setMode(d.mode)).catch(() => setMode(null));
  }, [apiGet]);
  if (mode !== "demo") return null;
  return (
    <div className="bg-amber-400 text-amber-950 text-xs font-bold text-center px-3 py-1.5 shrink-0">
      DEMO DATA — invented for demonstration. Do not travel on it.
    </div>
  );
}

const LEVELS = ["High", "Moderate", "Low"];      // anything else means the score is not usable

// Real road shape, coloured per segment. Plain SVG: no tiles, so it also works offline.
export function RouteMap({ risk, from, to, height = 208 }) {
  const segments = risk?.segments?.filter((s) => s.line?.length > 1) || [];
  if (segments.length === 0) {
    return (
      <div style={{ height }} className="flex items-center justify-center text-xs text-slate-500 px-6 text-center">
        No mapped road geometry for {from} → {to}.
      </div>
    );
  }
  const points = segments.flatMap((s) => s.line);
  const lats = points.map((p) => p[0]);
  const lons = points.map((p) => p[1]);
  const [minLat, maxLat, minLon, maxLon] = [Math.min(...lats), Math.max(...lats), Math.min(...lons), Math.max(...lons)];
  // A degree of longitude is shorter than one of latitude; without this the road is squashed.
  const kx = Math.cos((((minLat + maxLat) / 2) * Math.PI) / 180);
  const W = 340, H = height, PAD = 26;
  const scale = Math.min((W - 2 * PAD) / ((maxLon - minLon) * kx || 1e-6), (H - 2 * PAD) / (maxLat - minLat || 1e-6));
  const ox = (W - (maxLon - minLon) * kx * scale) / 2;
  const oy = (H - (maxLat - minLat) * scale) / 2;
  const xy = ([lat, lon]) => [ox + (lon - minLon) * kx * scale, oy + (maxLat - lat) * scale];
  const ends = [[xy(points[0]), from], [xy(points[points.length - 1]), to]];
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" style={{ height }} role="img"
      aria-label={`Road from ${from} to ${to}, coloured by estimated risk`}>
      {segments.map((s) => (
        <polyline key={s.segment_index} points={s.line.map((p) => xy(p).map((v) => v.toFixed(1)).join(",")).join(" ")}
          fill="none" stroke={levelColour(s.risk_level)} strokeWidth="4" strokeLinecap="round" strokeLinejoin="round"
          strokeDasharray={s.closure_status ? "2 7" : undefined} />
      ))}
      {ends.map(([[x, y], name]) => (
        <g key={name}>
          <circle cx={x} cy={y} r="5" fill="#0f172a" stroke="white" strokeWidth="2" />
          <text x={x > W / 2 ? x - 9 : x + 9} y={y < 18 ? y + 14 : y - 8} textAnchor={x > W / 2 ? "end" : "start"}
            fontSize="11" fontWeight="700" fill="#0f172a" stroke="white" strokeWidth="3" paintOrder="stroke">{name}</text>
        </g>
      ))}
    </svg>
  );
}

export function SegmentList({ risk }) {
  const [open, setOpen] = useState(null);
  const segments = risk?.segments || [];
  if (segments.length === 0) return <p className="text-xs text-slate-500">No segment data for this road.</p>;
  return (
    <div>
      <p className="text-xs text-slate-500 mb-2.5">{risk.evidence?.disclaimer} Tap a segment for its reasons.</p>
      <div className="flex flex-col gap-1.5">
        {segments.map((s) => (
          <button key={s.segment_index} onClick={() => setOpen(open === s.segment_index ? null : s.segment_index)}
            aria-expanded={open === s.segment_index}
            className="text-left min-h-11 bg-white rounded-lg border border-slate-100 border-l-4 px-3 py-2" style={{ borderLeftColor: levelColour(s.risk_level) }}>
            <span className="flex items-center justify-between gap-2">
              <span className="text-xs font-bold text-slate-900">
                km {Math.round(s.start_km)}–{Math.round(s.start_km + s.distance_km)}
                <span className="font-normal text-slate-500">{s.road_ref ? ` · ${s.road_ref}` : ""} · {s.district || "district unknown"}</span>
              </span>
              <span className="text-xs font-bold whitespace-nowrap" style={{ color: levelColour(s.risk_level) }}>{s.risk_level}{LEVELS.includes(s.risk_level) ? ` · ${s.risk_score}` : ""}</span>
            </span>
            {open === s.segment_index && (
              <span className="block mt-2">
                {s.factors.map((f, i) => (
                  <span key={i} className="flex gap-2 text-xs text-slate-600 py-0.5">
                    <span className="w-7 shrink-0 font-bold text-slate-900">{f.counted ? `+${f.points}` : "–"}</span>
                    <span>{f.evidence} <DataChip dataClass={f.data_class} />{!f.counted && <span className="text-slate-500"> not added: a similar factor already counts</span>}</span>
                  </span>
                ))}
                {s.missing.length > 0 && (
                  <span className="block text-xs text-amber-700 mt-1">Not known: {missingText(s.missing)}.</span>
                )}
              </span>
            )}
          </button>
        ))}
      </div>
    </div>
  );
}

const STATUS_TEXT = { active: "connected", manual: "collected by hand", unavailable: "not available",
  awaiting_permission: "not connected: waiting for the owner's permission" };

export function SourceList({ apiGet }) {
  const [sources, setSources] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    apiGet("/api/data/status").then((d) => setSources(d.sources)).catch((e) => setError(e.message));
  }, [apiGet]);
  if (error) return <p className="text-xs text-red-600">Couldn't load sources — {error}</p>;
  if (!sources) return <div className="h-24 bg-slate-100 rounded-xl animate-pulse" />;
  return (
    <div className="flex flex-col gap-2.5">
      {sources.map((s) => {
        const runs = Object.values(s.last_runs);
        const newest = runs.length ? Math.min(...runs.map((r) => r.age_hours)) : null;
        const failed = runs.some((r) => r.status === "failed");
        return (
          <div key={s.key} className="border border-slate-100 rounded-xl p-3">
            <p className="text-xs font-bold text-slate-900">{s.name}</p>
            <p className="text-xs text-slate-600">{s.provides}</p>
            <p className={`text-xs mt-1 ${failed ? "text-red-600" : "text-slate-500"}`}>
              {STATUS_TEXT[s.status]}
              {newest != null && ` · last read ${formatAge(newest).replace(" old", " ago")}`}
              {failed && " · last attempt failed"}
            </p>
            {s.status === "awaiting_permission"
              ? <a href={s.url} target="_blank" rel="noreferrer" className="inline-block py-2 text-xs font-bold text-sky-700 underline">Open the official page</a>
              : <p className="text-xs text-slate-500 mt-1">{s.attribution}</p>}
          </div>
        );
      })}
    </div>
  );
}
