import { useState, useRef, useEffect } from "react";
import {
  MapPin, CloudRain, Cloud, AlertTriangle, Wifi,
  Phone, Navigation, Wrench, Fuel, BatteryWarning,
  CarFront, HeartPulse, Construction, MessageCircle, ShieldAlert, TrendingUp,
  Radio, Mountain,
  Bus, Home as HomeIcon, Map as MapIcon,
  ArrowLeftRight, Circle, CheckCircle2, Info, Loader2
} from "lucide-react";
import { DataChip, DemoBanner, RouteMap, SegmentList, SourceList } from "./provenance.jsx";
import { apiGet, apiPost, CODE_NEEDED, SLOW, tryCode } from "./api.js";
import { AboutScreen, BetaNotice, BetaStrip } from "./About.jsx";
import { missingText } from "./format.js";
import { Language, savedLanguage, saveLanguage, useText } from "./i18n.js";
import { accuracyText, getLocation } from "./location.js";
import { BackButton, EmergencyNumbers, ErrorNote, LanguageButton, LightHeader } from "./ui.jsx";

// Loads one address. Each card loads on its own, so one failure doesn't blank the others, and a
// reply for the previous road is never shown under the new road's name.
function useLoad(path) {
  const [state, setState] = useState({ path: null });
  useEffect(() => {
    let cancelled = false;
    apiGet(path).then(
      (data) => { if (!cancelled) setState({ path, data }); },
      (err) => { if (!cancelled) setState({ path, error: err.message }); },
    );
    return () => { cancelled = true; };
  }, [path]);
  return state.path === path ? { data: state.data, error: state.error, loading: false } : { loading: true };
}

const pairQuery = (journey) => `origin=${encodeURIComponent(journey.from)}&destination=${encodeURIComponent(journey.to)}`;

function timeAgo(iso) {
  if (!iso) return "";
  // The API sends naive Indian time; without an offset the browser would assume its own zone.
  const stamp = /(Z|[+-]\d\d:\d\d)$/.test(iso) ? iso : `${iso}+05:30`;
  const mins = Math.round((Date.now() - new Date(stamp).getTime()) / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const hrs = Math.round(mins / 60);
  if (hrs < 24) return `${hrs} hr ago`;
  const days = Math.round(hrs / 24);
  return `${days} day${days > 1 ? "s" : ""} ago`;
}

function riskLevelFromStatus(status) {
  if (!status) return null;
  return status.replace(" Risk", "");
}

// "Insufficient data" and "Partial check" still carry a number, but not from every input. Showing it would suggest
// a judgement nobody has made.
const isScored = (status) => / Risk$/.test(status ?? "");
const UNSCORED = {
  "Partial check": "Weather and terrain only: no danger found in those",
  "Insufficient data": "Too little current data to score",
};

// A corridor can have more than one road (the pilot corridor has a 32 km mountain route
// and a 36.8 km valley route under the same origin/destination). Picking whichever the
// backend happened to return first is arbitrary, and on a safety screen arbitrary is the
// wrong default — so surface the worst of them and say how many there were.
// A timetable departure is still real information when there's no delay history to
// build a window from. Showing it beats showing a dash.
function clockLabel(iso) {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function pickCorridorRisk(rows, from, to) {
  const matches = (rows || []).filter((r) => r.origin === from && r.destination === to);
  if (matches.length === 0) return null;
  const worst = matches.reduce((a, b) => ((b.risk_score ?? 0) > (a.risk_score ?? 0) ? b : a));
  return { ...worst, variant_count: matches.length };
}

// ---------------------------------------------------------------------------
// Small shared bits
// ---------------------------------------------------------------------------

function RiskPill({ level }) {
  if (!level) return null;
  const map = {
    Low: "bg-emerald-50 text-emerald-700",
    Moderate: "bg-amber-50 text-amber-700",
    High: "bg-red-50 text-red-600",
  };
  return (
    <span className={`text-xs font-bold px-2.5 py-1 rounded-full whitespace-nowrap ${map[level] || "bg-slate-100 text-slate-500"}`}>
      {map[level] ? `${level} Risk` : level}
    </span>
  );
}

function JourneyPicker({ journey, setJourney, routes }) {
  const origins = [...new Set(routes.map((r) => r.origin))].sort();
  const destinationsFrom = (o) => [...new Set(routes.filter((r) => r.origin === o).map((r) => r.destination))].sort();
  const withCurrent = (list, value) => (list.includes(value) ? list : [value, ...list]);
  const changeOrigin = (from) => {
    const options = destinationsFrom(from);
    setJourney({ from, to: options.includes(journey.to) ? journey.to : options[0] });
  };
  const box = "w-full min-h-11 text-base font-bold text-slate-900 bg-transparent -ml-1";
  return (
    <div className="flex-1 min-w-0">
      <div className="flex items-center gap-2 pb-1 mb-1 border-b border-slate-100">
        <MapPin className="w-4 h-4 text-emerald-500 shrink-0" />
        <label className="flex-1 min-w-0 text-xs text-slate-500">From
          <select className={box} value={journey.from} onChange={(e) => changeOrigin(e.target.value)}>
            {withCurrent(origins, journey.from).map((o) => <option key={o}>{o}</option>)}
          </select>
        </label>
      </div>
      <div className="flex items-center gap-2">
        <MapPin className="w-4 h-4 text-red-500 shrink-0" />
        <label className="flex-1 min-w-0 text-xs text-slate-500">To
          <select className={box} value={journey.to} onChange={(e) => setJourney({ ...journey, to: e.target.value })}>
            {withCurrent(destinationsFrom(journey.from), journey.to).map((d) => <option key={d}>{d}</option>)}
          </select>
        </label>
      </div>
    </div>
  );
}

// For a feed we have no permission to use yet. Says so plainly and points to the official page.
function NotConnected({ what, url }) {
  return (
    <p className="text-xs text-amber-900 bg-amber-50 rounded-lg px-3 py-2">
      <span className="font-bold">{what} are not connected to PahadLink yet.</span> There may be some in force.{" "}
      <a href={url} target="_blank" rel="noreferrer" className="inline-block py-2 font-bold underline">Check the official page</a>
    </p>
  );
}

function WarningList({ load }) {
  if (load.loading) return <p className="text-xs text-slate-500">Checking official warnings…</p>;
  if (load.error) {
    return (
      <p className="text-xs text-red-700 bg-red-50 rounded-lg px-3 py-2">Official warnings couldn't be loaded. There may be some in force.</p>
    );
  }
  const feed = load.data;
  if (!feed.connected) return <NotConnected what="Official warnings" url={feed.official_url} />;
  return (
    <div className="flex flex-col gap-2">
      {feed.warnings.map((w) => (
        <div key={w.id} className="bg-amber-50 border-l-4 border-amber-500 rounded-xl p-3">
          <p className="text-xs font-bold text-amber-900">{w.event} · {w.severity} <span className="font-normal">({w.districts.join(", ")})</span></p>
          <p className="text-xs text-amber-900 mt-0.5">{w.headline}</p>
          <p className="text-xs text-amber-800 mt-1">{w.sender} · until {clockLabel(w.expires_at)}, {new Date(w.expires_at).toLocaleDateString()}</p>
        </div>
      ))}
      {feed.incomplete && (
        <p className="text-xs text-amber-800 bg-amber-50 rounded-lg px-3 py-2">Some official alerts couldn't be read at the last check, so this list may be missing one.</p>
      )}
      {feed.stale ? (
        <p className="text-xs text-red-700 bg-red-50 rounded-lg px-3 py-2">
          Official warnings {feed.last_checked ? `were last checked ${timeAgo(feed.last_checked)}` : "have never been checked"}. There may be newer ones.
        </p>
      ) : feed.warnings.length === 0 && !feed.incomplete && (
        <p className="text-xs text-slate-500">No official warning in force for these districts (checked {timeAgo(feed.last_checked)}).</p>
      )}
    </div>
  );
}

function ConfidenceRing({ pct, size = 56, label = "Confidence" }) {
  const r = 20;
  const c = 2 * Math.PI * r;
  const safePct = Math.max(0, Math.min(100, pct ?? 0));
  const off = c - (safePct / 100) * c;
  return (
    <div className="flex flex-col items-center" style={{ width: size }}>
      <svg width={size} height={size} viewBox="0 0 48 48" className="-rotate-90">
        <circle cx="24" cy="24" r={r} fill="none" stroke="#E2E8F0" strokeWidth="4" />
        <circle
          cx="24" cy="24" r={r} fill="none" stroke="#16A34A" strokeWidth="4"
          strokeDasharray={c} strokeDashoffset={off} strokeLinecap="round"
        />
      </svg>
      <span className="text-sm font-bold text-slate-900 -mt-8">{pct != null ? `${safePct}%` : "—"}</span>
      <span className="text-xs text-slate-500 mt-6 text-center leading-tight">{label}</span>
    </div>
  );
}

function BottomNav({ active, onChange }) {
  const t = useText();
  const items = [
    { id: "home", label: "Home", icon: HomeIcon },
    { id: "map", label: "Map", icon: MapIcon },
    { id: "help", label: "Help", icon: HeartPulse },
    { id: "about", label: "About", icon: Info },
  ];
  return (
    <nav className="flex border-t border-slate-100 bg-white shrink-0">
      {items.map((it) => {
        const isActive = active === it.id;
        const Icon = it.icon;
        return (
          <button key={it.id} onClick={() => onChange(it.id)} aria-current={isActive ? "page" : undefined}
            className="flex-1 min-h-14 flex flex-col items-center justify-center gap-0.5">
            <Icon className={`w-5 h-5 ${isActive ? "text-emerald-700" : "text-slate-500"}`} strokeWidth={isActive ? 2.5 : 2} />
            <span className={`text-xs font-medium ${isActive ? "text-emerald-700" : "text-slate-600"}`}>{t(it.label)}</span>
          </button>
        );
      })}
    </nav>
  );
}

function SectionHeader({ title, onViewAll }) {
  return (
    <div className="flex items-center justify-between mb-2.5">
      <h2 className="text-[15px] font-bold text-slate-900">{title}</h2>
      {onViewAll && <button onClick={onViewAll} className="text-xs font-semibold text-emerald-700">View All</button>}
    </div>
  );
}

function ActionTile({ icon: Icon, label, sub, tone, badge, onClick }) {
  const tones = { emerald: "bg-emerald-50 text-emerald-700", sky: "bg-sky-50 text-sky-600", red: "bg-red-50 text-red-600" };
  const labelTone = { emerald: "text-emerald-700", sky: "text-sky-700", red: "text-red-700" };
  return (
    <button onClick={onClick} className={`relative flex-1 min-w-0 rounded-2xl px-2 py-3.5 flex flex-col items-center gap-1.5 ${tones[tone]}`}>
      {badge && (
        <span className="absolute top-2 right-2 bg-red-500 text-white text-xs font-bold px-1.5 py-0.5 rounded-full">{badge}</span>
      )}
      <Icon className="w-5 h-5" strokeWidth={2.2} />
      <span className={`text-sm font-bold ${labelTone[tone]}`}>{label}</span>
      <span className="text-xs text-slate-600">{sub}</span>
    </button>
  );
}

// ---------------------------------------------------------------------------
// Onboarding screen (no backend data needed)
// ---------------------------------------------------------------------------

function OnboardingScreen({ onStart }) {
  const t = useText();
  return (
    <div className="relative flex-1 min-h-0 flex flex-col overflow-hidden bg-slate-950">
      <svg className="absolute inset-0 w-full h-full" viewBox="0 0 400 850" preserveAspectRatio="xMidYMid slice">
        <defs>
          <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#0b1220" />
            <stop offset="55%" stopColor="#12303a" />
            <stop offset="100%" stopColor="#173d34" />
          </linearGradient>
        </defs>
        <rect width="400" height="850" fill="url(#sky)" />
        <polygon points="0,520 90,380 160,470 230,340 320,460 400,400 400,850 0,850" fill="#0f2b28" opacity="0.9" />
        <polygon points="0,620 110,500 200,600 300,480 400,560 400,850 0,850" fill="#123a33" />
        <polygon points="0,700 130,610 260,690 400,630 400,850 0,850" fill="#15473d" />
        <path d="M60,850 C120,720 40,650 130,560 C210,480 150,430 220,360" fill="none" stroke="#2a3441" strokeWidth="22" strokeLinecap="round" />
        <path d="M60,850 C120,720 40,650 130,560 C210,480 150,430 220,360" fill="none" stroke="#4b5563" strokeWidth="2" strokeDasharray="10 10" />
      </svg>
      <div className="absolute inset-0 bg-gradient-to-t from-slate-950 via-slate-950/40 to-transparent" />

      <div className="relative flex-1 min-h-0 overflow-y-auto flex flex-col">
        <div className="flex justify-end px-4 pt-3"><LanguageButton dark /></div>
        <div className="flex-1 flex flex-col items-center justify-center px-8 py-5 text-center">
          <div className="w-20 h-20 rounded-full bg-white/10 flex items-center justify-center mb-4 ring-1 ring-white/20">
            <Mountain className="w-10 h-10 text-emerald-400" strokeWidth={2.2} />
          </div>
          <h1 className="text-4xl font-extrabold text-white tracking-tight">PahadLink</h1>
          <p className="text-slate-300 text-sm mt-2 italic">{t("Know your mountain road")}</p>
        </div>
        <div className="px-5 pb-3 flex flex-col gap-3">
          <BetaNotice />
          <button onClick={onStart} className="w-full bg-emerald-500 hover:bg-emerald-600 text-slate-950 font-bold py-3.5 rounded-full shadow-lg shadow-emerald-900/40 transition-colors">
            {t("Get Started")}
          </button>
        </div>
        <div className="grid grid-cols-3 gap-2 px-5 pb-6 pt-2">
          {[
            { icon: CloudRain, label: "Weather on the road" },
            { icon: MapIcon, label: "Road map and risk" },
            { icon: HeartPulse, label: "Listed help nearby" },
          ].map((it) => (
            <div key={it.label} className="flex flex-col items-center gap-1.5 text-center">
              <it.icon className="w-5 h-5 text-emerald-400" />
              <span className="text-xs text-slate-300 leading-tight">{t(it.label)}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Home screen — /api/transit/board, /api/weather/latest, /api/risk-map-data,
// /api/routes, /api/connectivity/status
// ---------------------------------------------------------------------------

function HomeScreen({ onOpen, onReload, journey, setJourney }) {
  // Risk is asked for every road from here, because "Roads from here" needs it too.
  const transit = useLoad(`/api/transit/board?${pairQuery(journey)}`);
  const weatherLoad = useLoad(`/api/weather/latest?${pairQuery(journey)}`);
  const warnings = useLoad(`/api/warnings?${pairQuery(journey)}`);
  const risk = useLoad(`/api/risk-map-data?origin=${encodeURIComponent(journey.from)}`);
  const routes = useLoad("/api/routes");
  const conn = useLoad("/api/connectivity/status");

  const weather = weatherLoad.data;
  const connectivity = conn.data;
  const transitData = transit.data;
  const riskData = risk.data?.routes || [];
  const routesData = routes.data?.routes || [];
  const failed = transit.error || weatherLoad.error || warnings.error || risk.error || routes.error;

  const currentRisk = pickCorridorRisk(riskData, journey.from, journey.to);
  const riskLevel = currentRisk ? riskLevelFromStatus(currentRisk.status) : null;

  // Several roads can join the same two towns: each pair is listed once, with its worst road.
  const roadsFromHere = [...new Set(riskData.filter((r) => r.origin === journey.from).map((r) => r.destination))]
    .slice(0, 3).map((to) => pickCorridorRisk(riskData, journey.from, to));

  const connMeta = (() => {
    if (conn.loading) return { label: "Checking…" };
    if (!connectivity) return { label: "Not known" };
    const map = { ONLINE: "Good", LIMITED: "Limited", OFFLINE: "Offline", RELAY_AVAILABLE: "Relay Only", NO_RELAY: "Offline", UNKNOWN: "Not measured" };
    return { label: map[connectivity.state] || connectivity.state };
  })();

  const best = transitData?.services?.find((s) => s.route_type === "scheduled") || transitData?.services?.find((s) => s.route_type === "semi_scheduled");

  return (
    <div className="flex-1 min-h-0 overflow-y-auto bg-slate-50">
      <div className="bg-slate-900 pb-14 px-4 pt-1 rounded-b-[28px]">
        <div className="flex items-center justify-between py-1">
          <span className="text-white font-bold text-base">PahadLink <span className="text-xs font-semibold text-amber-300">beta</span></span>
          <LanguageButton dark />
        </div>
        <div className="mt-2">
          <h1 className="text-white text-xl font-bold">Namaste 👋</h1>
          <p className="text-slate-300 text-sm mt-0.5">Where do you want to go today?</p>
        </div>
      </div>

      <div className="px-4 -mt-10">
        <div className="bg-white rounded-2xl shadow-md shadow-slate-200 p-4 flex items-center gap-3">
          <JourneyPicker journey={journey} setJourney={setJourney} routes={routesData} />
          <button onClick={() => setJourney({ from: journey.to, to: journey.from })} aria-label="Swap direction" className="w-11 h-11 rounded-full bg-emerald-600 flex items-center justify-center shrink-0">
            <ArrowLeftRight className="w-4 h-4 text-white" />
          </button>
        </div>
        <BetaStrip onOpen={() => onOpen("about")} />
        {failed && <ErrorNote message={failed} onRetry={onReload} />}

        <div className="flex gap-2.5 mt-3">
          <ActionTile icon={Navigation} label="GO" sub="Buses, taxis" tone="emerald" onClick={() => onOpen("transit")} />
          <ActionTile icon={Cloud} label="KNOW" sub="Road map" tone="sky" onClick={() => onOpen("map")} />
          <ActionTile icon={ShieldAlert} label="HELP" sub="Find help" tone="red" onClick={() => onOpen("help")} />
        </div>

        <div className="mt-5">
          <SectionHeader title="On This Road" />
          <div className="grid grid-cols-2 gap-2.5">
            <div className="bg-white rounded-xl p-3 shadow-sm shadow-slate-200">
              <CloudRain className="w-4 h-4 text-sky-500 mb-2" />
              <p className="text-xs text-slate-500">Weather</p>
              {weather?.available ? (
                <>
                  <p className="text-base font-bold text-slate-900">{weather.temperature_c == null ? "—" : `${Math.round(weather.temperature_c)}°C`}</p>
                  <p className="text-xs text-slate-600">
                    {weather.rainfall_mm > 0 ? `${weather.rainfall_mm.toFixed(1)}mm rain` : weather.snow_flag ? "Snow" : "No rain indicated"}
                  </p>
                  {weather.along_route && <p className="text-xs text-slate-500">worst point on the road</p>}
                  {/* Never let a simulated or 5-day-old value pass for a live reading. */}
                  <div className="mt-1">
                    <DataChip dataClass={weather.data_class} ageHours={weather.age_hours} stale={weather.stale} />
                  </div>
                </>
              ) : (
                <>
                  <p className="text-xs text-slate-600 mt-1">{weatherLoad.loading ? "Loading…" : weatherLoad.error ? "Couldn't load" : "No reading yet"}</p>
                  {/* Why there is nothing: the difference between an empty state and an apparent bug. */}
                  {weather?.reason && <p className="text-xs text-slate-500 mt-1 leading-tight">{weather.reason}</p>}
                </>
              )}
            </div>
            <div className="bg-white rounded-xl p-3 shadow-sm shadow-slate-200">
              <AlertTriangle className="w-4 h-4 text-amber-500 mb-2" />
              <p className="text-xs text-slate-500">Road risk estimate</p>
              {currentRisk ? (
                <>
                  <p className={`text-base font-bold leading-tight ${riskLevel === "High" ? "text-red-600" : riskLevel === "Moderate" ? "text-amber-700" : riskLevel === "Low" ? "text-emerald-700" : "text-slate-700"}`}>
                    {currentRisk.status}
                  </p>
                  <p className="text-xs text-slate-600">
                    {isScored(currentRisk.status) ? `Score ${Math.round(currentRisk.risk_score)}/100` : UNSCORED[currentRisk.status] || "Not scored"}
                    {currentRisk.variant_count > 1 && ` · worst of ${currentRisk.variant_count} routes`}
                  </p>
                  {currentRisk.evidence?.missing.length > 0 && (
                    <p className="text-xs text-amber-800 leading-tight mt-1">Not known: {missingText(currentRisk.evidence.missing)}</p>
                  )}
                </>
              ) : (
                <p className="text-xs text-slate-600 mt-1">{risk.loading ? "Loading…" : risk.error ? "Couldn't load" : "No data for this road"}</p>
              )}
            </div>
            <div className="col-span-2 bg-white rounded-xl px-3 py-2.5 shadow-sm shadow-slate-200 flex items-center gap-2.5">
              <Wifi className="w-4 h-4 text-slate-500 shrink-0" />
              <p className="text-xs text-slate-600">Phone signal on this road: <span className="font-bold text-slate-700">{connMeta.label}</span>
                {connectivity?.simulated && " (simulated, not your phone's signal)"}</p>
            </div>
          </div>
          <div className="mt-2.5"><WarningList load={warnings} /></div>
          <p className="text-xs text-slate-500 mt-2">Weather: <a className="underline" href="https://open-meteo.com/" target="_blank" rel="noreferrer">Open-Meteo.com</a> (CC BY 4.0)</p>
        </div>

        <div className="mt-5">
          <SectionHeader title="Upcoming Transport" />
          {transit.loading ? (
            <div className="bg-white rounded-2xl p-4 shadow-sm shadow-slate-200 animate-pulse">
              <div className="h-4 bg-slate-200 rounded w-3/4 mb-3" />
              <div className="h-3 bg-slate-200 rounded w-1/2 mb-2" />
              <div className="h-8 bg-slate-200 rounded w-full" />
            </div>
          ) : transit.error ? (
            <ErrorNote message={transit.error} onRetry={onReload} />
          ) : best ? (
            <button onClick={() => onOpen("transit")} className="w-full text-left bg-white rounded-2xl p-4 shadow-sm shadow-slate-200">
              <div className="flex items-center gap-2 mb-3">
                <Bus className="w-4 h-4 text-slate-700" />
                <span className="text-sm font-bold text-slate-900 flex-1">{best.service_name}</span>
                <span className="text-xs font-bold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full">
                  {best.route_type === "scheduled" ? "SCHEDULED" : "SHARED"}
                </span>
              </div>
              {best.route_type === "scheduled" ? (
                <div className="flex items-center justify-between">
                  <div>
                    <p className="text-xs text-slate-500">Expected Window</p>
                    <p className="text-xl font-bold text-slate-900">
                      {best.window_label || clockLabel(best.scheduled_departure) || "No service found"}
                    </p>
                    <p className="text-xs text-slate-500">
                      {best.reliability?.sample_count
                        ? `from ${best.reliability.sample_count} past trips` +
                          (best.reliability.lookback_days
                            ? ` (last ${best.reliability.lookback_days} days)`
                            : " (all recorded history)")
                        : "timetable only — no trips observed yet"}
                    </p>
                    {best.evidence_status === "insufficient" && <p className="text-xs text-amber-700">too few to predict a delay</p>}
                    <DataChip dataClass={best.data_class} />
                  </div>
                  <ConfidenceRing pct={best.confidence == null ? null : Math.round(best.confidence * 100)} />
                </div>
              ) : (
                <div className="flex items-center justify-between">
                  <div>
                    <p className="text-xs text-slate-500">Availability (next 20 min)</p>
                    <TaxiAvailability service={best} size="text-xl" />
                    <DataChip dataClass={best.data_class} />
                  </div>
                </div>
              )}
            </button>
          ) : (
            <p className="text-xs text-slate-500 bg-white rounded-2xl p-4 shadow-sm shadow-slate-200">
              {transitData?.data_gap || `No transit services found for ${journey.from} → ${journey.to}.`}
            </p>
          )}
        </div>


        <div className="mt-5 bg-slate-900 rounded-2xl p-4">
          <h2 className="text-white font-bold text-[15px] mb-3">Why PahadLink?</h2>
          <div className="grid grid-cols-2 gap-3.5">
            {[
              { icon: TrendingUp, tone: "text-emerald-400", title: "Transport Estimates", body: "Bus and taxi estimates from recorded trips, only once there are enough." },
              { icon: ShieldAlert, tone: "text-sky-400", title: "Road Information", body: "Weather model data now, with its age. Official warnings and closures are planned." },
              { icon: HeartPulse, tone: "text-red-400", title: "Help When Needed", body: "Find mapped hospitals, fuel, mechanics and police nearby." },
              { icon: Radio, tone: "text-violet-400", title: "Offline Relay", body: "Prototype: message relay is simulated for now." },
            ].map((f, i) => (
              <div key={i}>
                <f.icon className={`w-4 h-4 mb-1.5 ${f.tone}`} />
                <p className="text-xs font-bold text-white leading-tight">{f.title}</p>
                <p className="text-xs text-slate-300 leading-snug mt-0.5">{f.body}</p>
              </div>
            ))}
          </div>
        </div>


        <div className="mt-5">
          <SectionHeader title={`Roads from ${journey.from}`} />
          <div className="bg-white rounded-2xl shadow-sm shadow-slate-200 divide-y divide-slate-100">
            {roadsFromHere.length === 0 ? (
              <p className="text-xs text-slate-600 px-4 py-3">{risk.loading ? "Loading…" : risk.error ? "Couldn't load the roads." : `No roads found from ${journey.from} yet.`}</p>
            ) : (
              roadsFromHere.map((row) => {
                const km = row.distance_km ?? routesData.find((x) => x.origin === row.origin && x.destination === row.destination)?.distance_km;
                return (
                  <div key={row.destination} className="flex items-center justify-between gap-2 px-4 py-3">
                    <div>
                      <p className="text-sm font-bold text-slate-900">{row.origin} → {row.destination}</p>
                      <p className="text-xs text-slate-500">{km ? `${km} km` : "distance unknown"}</p>
                    </div>
                    <RiskPill level={riskLevelFromStatus(row.status)} />
                  </div>
                );
              })
            )}
          </div>
        </div>

        <button onClick={() => onOpen("sos")} className="w-full mt-5 mb-6 bg-slate-900 rounded-2xl p-5 flex flex-col items-center text-center">
          <span className="relative w-16 h-16 rounded-full bg-red-600 flex items-center justify-center text-white font-extrabold text-sm">SOS</span>
          <span className="text-white text-sm font-bold mt-3">Emergency</span>
          <span className="text-slate-300 text-xs mt-0.5">Opens the 112 and 108 call buttons</span>
        </button>
      </div>
    </div>
  );
}


function TaxiAvailability({ service, size }) {
  const p = service.availability_probability;
  const range = service.availability_interval;
  return (
    <>
      <p className={`${size} font-bold text-slate-900`}>{p == null ? "Not enough data" : `${Math.round(p * 100)}%`}</p>
      {range && <p className="text-xs text-slate-500">likely between {Math.round(range[0] * 100)}% and {Math.round(range[1] * 100)}%</p>}
      {service.median_wait_minutes != null && <p className="text-xs text-slate-500">typical wait {Math.round(service.median_wait_minutes)} min</p>}
      <p className="text-xs text-slate-500">{service.reliability?.note}</p>
    </>
  );
}

// ---------------------------------------------------------------------------
// Live Map screen — /api/community-reports, /api/risk-map-data
// ---------------------------------------------------------------------------

const REPORT_META = {
  landslide: { icon: Mountain, tone: "red", label: "Landslide Reported" },
  fog: { icon: CloudRain, tone: "amber", label: "Fog" },
  road_blocked: { icon: Construction, tone: "red", label: "Road Blocked" },
  no_service: { icon: AlertTriangle, tone: "amber", label: "No Service Reported" },
  taxi_seen: { icon: Bus, tone: "sky", label: "Taxi Sighting" },
  bus_seen: { icon: Bus, tone: "sky", label: "Bus Sighting" },
  other: { icon: MessageCircle, tone: "slate", label: "Other Report" },
};

function severityLabel(sev) {
  if (sev == null) return null;
  if (sev >= 4) return "High";
  if (sev >= 2) return "Moderate";
  return null;
}

function LiveMapScreen({ onBack, onReload, onOpenTransit, journey }) {
  const [tab, setTab] = useState("Map");
  const pair = pairQuery(journey);
  const reports = useLoad(`/api/community-reports?${pair}&limit=6`);
  const riskLoad = useLoad(`/api/risk-map-data?${pair}`);
  const closures = useLoad(`/api/closures?${pair}&include_open=true&limit=12`);
  const warnings = useLoad(`/api/warnings?${pair}`);
  // Same corridor can have several roads; colour the map for the worst one.
  const risk = pickCorridorRisk(riskLoad.data?.routes, journey.from, journey.to);

  return (
    <div className="flex-1 min-h-0 flex flex-col bg-white overflow-hidden">
      <LightHeader title={`${journey.from} → ${journey.to}`} onBack={onBack} />
      <div className="flex px-2 border-b border-slate-100 shrink-0">
        {["Map", "Hazards", "Closures", "Sources"].map((name) => (
          <button key={name} onClick={() => setTab(name)} aria-pressed={tab === name}
            className={`flex-1 min-h-11 text-sm font-semibold border-b-2 ${tab === name ? "text-emerald-700 border-emerald-600" : "text-slate-600 border-transparent"}`}>
            {name}
          </button>
        ))}
      </div>

      <div className="flex-1 overflow-y-auto">
        {tab !== "Map" && (
          <div className="px-4 py-4">
            {tab === "Hazards" && (riskLoad.loading ? <div className="h-24 bg-slate-100 rounded-xl animate-pulse" />
              : riskLoad.error ? <ErrorNote message={riskLoad.error} onRetry={onReload} /> : <SegmentList risk={risk} />)}
            {tab === "Closures" && (closures.error ? <ErrorNote message={closures.error} onRetry={onReload} /> : <ClosureList load={closures} />)}
            {tab === "Sources" && <SourceList apiGet={apiGet} />}
          </div>
        )}
        {tab === "Map" && (<>
        <div className="relative bg-emerald-50 m-4 mb-3 rounded-2xl overflow-hidden">
          {riskLoad.loading ? <div className="h-52 animate-pulse bg-slate-100" />
            : riskLoad.error ? <div className="p-4"><ErrorNote message={riskLoad.error} onRetry={onReload} /></div>
              : <RouteMap risk={risk} from={journey.from} to={journey.to} />}
          {risk && (
            <div className="flex items-end justify-between gap-2 bg-white/90 px-3 py-2">
              <div>
                <p className="text-sm font-bold text-slate-900">{risk.status}{isScored(risk.status) ? ` · ${Math.round(risk.risk_score)}/100` : ""}
                  <span className="text-xs font-normal text-slate-600">{risk.distance_km ? ` · ${risk.distance_km} km` : ""}{risk.variant_count > 1 ? ` · worst of ${risk.variant_count} roads` : ""}</span>
                </p>
                {risk.worst_segment && <p className="text-xs text-slate-600">Highest near km {Math.round(risk.worst_segment.start_km)}, {risk.worst_segment.district}: {risk.reasons[0]}</p>}
                {risk.evidence?.missing.length > 0 && <p className="text-xs text-amber-800">Not known: {missingText(risk.evidence.missing)}</p>}
              </div>
              <button onClick={onOpenTransit} aria-label="Transit details" className="w-11 h-11 rounded-full bg-slate-900 flex items-center justify-center shrink-0">
                <Bus className="w-4 h-4 text-white" />
              </button>
            </div>
          )}
        </div>
        <p className="px-4 text-xs text-slate-600">Colours: red high, amber moderate, green low, grey not fully checked, dotted closure reported somewhere on this stretch. Road ©{" "}
          <a className="underline" href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap contributors</a>.</p>
        <div className="px-4 mt-4"><SectionHeader title="Official Warnings" /><WarningList load={warnings} /></div>

        <div className="px-4 mt-4 pb-6">
          <SectionHeader title="Traveller Reports" />
          {reports.loading ? (
            <div className="flex flex-col gap-2.5">
              {[0, 1].map((i) => <div key={i} className="h-16 bg-slate-100 rounded-xl animate-pulse" />)}
            </div>
          ) : reports.error ? (
            <ErrorNote message={reports.error} onRetry={onReload} />
          ) : !reports.data.reports?.length ? (
            <p className="text-xs text-slate-600 bg-slate-50 rounded-xl p-3.5">No community reports for {journey.from} → {journey.to} yet. That does not mean the road is clear.</p>
          ) : (
            <div className="flex flex-col gap-2.5">
              {reports.data.reports.map((r) => {
                const meta = REPORT_META[r.report_type] || { icon: Info, tone: "slate", label: r.report_type };
                return (
                  <AlertRow
                    key={r.id}
                    tone={meta.tone}
                    icon={meta.icon}
                    title={meta.label}
                    time={timeAgo(r.created_at)}
                    body={r.description}
                    riskLevel={severityLabel(r.severity)}
                    note={r.verification_status === "verified" ? "verified" : "unverified report"}
                  />
                );
              })}
            </div>
          )}
        </div>
        </>)}
      </div>
    </div>
  );
}

const CLOSURE_TONE = { closed: ["Closed", "text-red-600"], partial: ["Partly open", "text-amber-700"], open: ["Reopened", "text-emerald-700"] };

function ClosureList({ load }) {
  if (load.loading) return <div className="h-24 bg-slate-100 rounded-xl animate-pulse" />;
  const feed = load.data;
  if (!feed.connected) return <NotConnected what="Road closures" url={feed.official_url} />;
  return (
    <div className="flex flex-col gap-2.5">
      <p className={`text-xs rounded-lg px-3 py-2 ${feed.stale ? "bg-red-50 text-red-700" : "bg-slate-50 text-slate-600"}`}>
        {feed.last_checked ? `PWD dashboard last checked ${timeAgo(feed.last_checked)}.` : "The PWD dashboard has never been checked."}
        {feed.stale && " This list may be out of date."}
        {" "}Roads are matched to this corridor by the place names in them, so check the location yourself.
      </p>
      {feed.closures.length === 0 && <p className="text-xs text-slate-500">No recorded closure matched this road. Unreported closures are possible.</p>}
      {feed.closures.map((c) => {
        const [label, tone] = CLOSURE_TONE[c.status] || ["Status unknown", "text-slate-600"];
        return (
          <div key={c.id} className="border border-slate-100 rounded-xl p-3">
            <p className="text-xs font-bold text-slate-900">{c.road_name}</p>
            <p className="text-xs text-slate-600 mt-0.5">
              <span className={`font-bold ${tone}`}>{label}</span> · closed {new Date(c.closed_at).toLocaleDateString()} · {c.district}
              {c.km_text && ` · road km ${c.km_text.length > 24 ? c.km_text.slice(0, 24) + "…" : c.km_text}`}
            </p>
            {c.basis && <p className="text-xs text-slate-500 mt-0.5">{c.basis}</p>}
          </div>
        );
      })}
    </div>
  );
}

function AlertRow({ tone, icon: Icon, title, time, body, riskLevel, note }) {
  const border = { red: "border-red-500", amber: "border-amber-500", sky: "border-sky-500", slate: "border-slate-300" }[tone];
  const iconTone = { red: "text-red-500", amber: "text-amber-500", sky: "text-sky-500", slate: "text-slate-500" }[tone];
  const riskTone = { High: "text-red-600", Moderate: "text-amber-700" }[riskLevel] || "text-slate-500";
  return (
    <div className={`bg-white rounded-xl border-l-4 ${border} shadow-sm shadow-slate-100 p-3.5`}>
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-start gap-2">
          <Icon className={`w-4 h-4 mt-0.5 shrink-0 ${iconTone}`} />
          <div>
            <p className="text-sm font-bold text-slate-900 leading-tight">{title}</p>
            <p className="text-xs text-slate-500 mt-0.5">{body}</p>
          </div>
        </div>
        <span className="text-xs text-slate-500 whitespace-nowrap">{time}</span>
      </div>
      {riskLevel && (
        <p className="text-xs mt-1.5 ml-6">
          <span className={`font-bold ${riskTone}`}>{riskLevel} Severity</span>
        </p>
      )}
      {note && <p className="text-xs text-slate-500 mt-0.5 ml-6">{note}</p>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Transit Details screen — /api/transit/board (real stops, no fabricated ETAs)
// ---------------------------------------------------------------------------

function TransitDetailScreen({ onBack, onReload, journey }) {
  const { data, error, loading } = useLoad(`/api/transit/board?${pairQuery(journey)}`);

  const scheduled = data?.services?.find((s) => s.route_type === "scheduled");
  const semi = data?.services?.find((s) => s.route_type === "semi_scheduled");
  const primary = scheduled || semi;
  const stops = primary?.stops || [];

  return (
    <div className="flex-1 min-h-0 flex flex-col bg-white overflow-hidden">
      <LightHeader title="Transit Details" onBack={onBack} />
      <div className="flex-1 overflow-y-auto">
        {loading ? (
          <div className="p-4 space-y-3">
            <div className="h-40 bg-slate-100 rounded-2xl animate-pulse" />
            <div className="h-24 bg-slate-100 rounded-2xl animate-pulse" />
          </div>
        ) : error ? (
          <div className="p-4"><ErrorNote message={error} onRetry={onReload} /></div>
        ) : !primary ? (
          <div className="p-4">
            <p className="text-sm text-slate-600 bg-slate-50 rounded-2xl p-4">{data?.data_gap || `No transit services found for ${journey.from} → ${journey.to}.`}</p>
            <PlacesAlong places={data?.places_along_route} />
          </div>
        ) : (
          <>
            <div className="px-4 mt-4">
              <div className="flex items-center justify-between mb-3">
                <div>
                  <p className="text-base font-bold text-slate-900">{primary.service_name}</p>
                  <p className="text-xs text-slate-500">{journey.from} → {journey.to} · {primary.operator}</p>
                </div>
                <span className="text-xs font-bold text-emerald-700 bg-emerald-50 px-2 py-1 rounded-full">
                  {primary.route_type === "scheduled" ? "SCHEDULED" : "SHARED TAXI"}
                </span>
              </div>

              {primary.route_type === "scheduled" ? (
                <div className="flex items-center justify-between bg-slate-50 rounded-2xl p-4">
                  <div>
                    <p className="text-xs text-slate-500">Scheduled Departure</p>
                    <p className="text-sm font-bold text-slate-900">
                      {clockLabel(primary.scheduled_departure) || "no service scheduled"}
                    </p>
                    <p className="text-xs text-slate-500 mt-2.5">Expected Window</p>
                    <p className="text-lg font-bold text-emerald-700">
                      {primary.window_label || (
                        <span className="text-sm font-semibold text-slate-500">
                          not enough trip history
                        </span>
                      )}
                    </p>
                    <p className="text-xs text-slate-500">
                      {primary.delay_minutes != null ? `typically ~${primary.delay_minutes} min late` : "no delay history yet"}
                    </p>
                  </div>
                  <ConfidenceRing pct={primary.confidence == null ? null : Math.round(primary.confidence * 100)} label="Confidence" size={64} />
                </div>
              ) : (
                <div className="flex items-center justify-between bg-slate-50 rounded-2xl p-4">
                  <div>
                    <p className="text-xs text-slate-500">Availability (next 20 min)</p>
                    <TaxiAvailability service={primary} size="text-lg" />
                  </div>
                </div>
              )}

              <div className="mt-4">
                <p className="text-sm font-bold text-slate-900 mb-2">Reliability Behind This Number <DataChip dataClass={primary.data_class} /></p>
                {primary.timetable && (
                  <p className="text-xs text-slate-500 mb-1">
                    Timetable: {primary.timetable.source_ref || "source not recorded"}
                    {primary.timetable.as_of && `, dated ${primary.timetable.as_of}`} ({primary.timetable.verification_status === "verified" ? "checked at the stand" : "not checked at the stand"}).
                  </p>
                )}
                <p className="text-xs text-slate-500">
                  {primary.reliability?.sample_count
                    ? `Based on ${primary.reliability.sample_count} past trips over the last ` +
                      `${primary.reliability.lookback_days ?? "?"} days, ` +
                      `${primary.reliability.data_freshness_hours ?? "?"} hours since the last observation.`
                    : primary.reliability?.note || "No trip history recorded yet for this service."}
                  {" "}Operator {primary.reliability?.operator_verified ? "is verified" : "is not yet verified"}.
                  {/* An old sample is still worth showing — but say so, don't imply it's live. */}
                  {primary.reliability?.stale && (
                    <span className="text-amber-700">
                      {" "}The most recent trip on record is over two days old, so treat this
                      window as historical rather than current.
                    </span>
                  )}
                </p>
              </div>

              <PlacesAlong places={data.places_along_route} />
              {stops.length > 0 && <div className="mt-5 pb-6">
                <p className="text-sm font-bold text-slate-900 mb-1">Route Stops</p>
                <p className="text-xs text-slate-500 mb-3">Static stop order — live vehicle position isn't tracked yet.</p>
                <div className="relative pl-2">
                  <div className="absolute left-[7px] top-2 bottom-2 w-px bg-slate-200" />
                  {stops.map((s, i) => (
                    <div key={i} className="relative flex items-center justify-between py-2.5 pl-6">
                      <span className={`absolute left-0 w-3.5 h-3.5 rounded-full ring-4 ring-white ${s.is_major ? "bg-emerald-500" : "bg-slate-300"}`} />
                      <span className={`text-sm ${s.is_major ? "font-bold text-slate-900" : "text-slate-600"}`}>{s.name}</span>
                    </div>
                  ))}
                </div>
              </div>}
            </div>
          </>
        )}
      </div>
    </div>
  );
}

function PlacesAlong({ places }) {
  if (!places?.length) return null;
  return (
    <div className="mt-5 pb-6">
      <p className="text-sm font-bold text-slate-900 mb-1">Places Along the Road</p>
      <p className="text-xs text-slate-500 mb-2">From OpenStreetMap, in travel order. Not confirmed bus stops.</p>
      {places.map((p, i) => (
        <p key={i} className="flex justify-between text-xs text-slate-700 py-1 border-b border-slate-50">
          <span className={p.place_type === "village" ? "" : "font-bold"}>{p.name}</span><span className="text-slate-500">km {p.km}</span>
        </p>
      ))}
    </div>
  );
}

function ProviderRow({ provider }) {
  const t = useText();
  const checks = provider.field_checks;
  return (
    <div className="bg-white rounded-xl p-3.5 flex items-center gap-3 border border-slate-100">
      <div className="flex-1 min-w-0">
        <p className="text-sm font-bold text-slate-900 break-words">{provider.name}</p>
        <p className="text-xs text-slate-600">{provider.subtype || provider.service_type} · {provider.distance_km} {t("km in a straight line")}</p>
        {provider.availability && <p className="text-xs text-slate-600 break-words">{t("Hours")}: {provider.availability}</p>}
        <p className={`text-xs mt-0.5 ${provider.is_verified ? "text-emerald-700" : "text-amber-800"}`}>
          {t(provider.is_verified ? "Checked by PahadLink" : provider.provenance?.source === "osm" ? "Listed on OpenStreetMap, not checked by us" : "Not verified")}
          {checks && ` · available in ${checks.available} of ${checks.checks} checks`}
          {checks?.median_response_minutes != null && ` · about ${Math.round(checks.median_response_minutes)} min to respond`}
        </p>
        <a className="inline-block py-2 text-xs font-semibold text-sky-700 underline" target="_blank" rel="noreferrer"
          href={`https://www.openstreetmap.org/?mlat=${provider.latitude}&mlon=${provider.longitude}#map=16/${provider.latitude}/${provider.longitude}`}>{t("Show on map")}</a>
      </div>
      {provider.phone ? (
        <a href={`tel:${provider.phone}`} aria-label={`${t("Call")} ${provider.name}`} className="w-12 h-12 rounded-full bg-emerald-600 flex items-center justify-center shrink-0">
          <Phone className="w-5 h-5 text-white" />
        </a>
      ) : <span className="text-xs text-slate-600 w-14 text-center shrink-0">{t("no phone listed")}</span>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Get Help screen — POST /api/help/request or /api/community-reports
// ---------------------------------------------------------------------------

const HELP_CATEGORIES = [
  { icon: Wrench, tone: "text-emerald-600 bg-emerald-50", label: "Vehicle Breakdown", kind: "help", service_type: "mechanic", severity: 2 },
  { icon: Circle, tone: "text-violet-600 bg-violet-50", label: "Puncture", kind: "help", service_type: "puncture", severity: 1 },
  { icon: Fuel, tone: "text-orange-600 bg-orange-50", label: "Fuel Delivery", kind: "help", service_type: "fuel", severity: 1 },
  { icon: BatteryWarning, tone: "text-red-600 bg-red-50", label: "Battery Problems", kind: "help", service_type: "mechanic", severity: 2 },
  { icon: CarFront, tone: "text-red-600 bg-red-50", label: "Accident", kind: "help", service_type: "police", severity: 4 },
  { icon: HeartPulse, tone: "text-red-600 bg-red-50", label: "Medical Emergency", kind: "help", service_type: "medical", severity: 5 },
  { icon: Construction, tone: "text-orange-600 bg-orange-50", label: "Road Blocked", kind: "report", report_type: "road_blocked", severity: 3 },
  { icon: MessageCircle, tone: "text-slate-600 bg-slate-100", label: "Other Help", kind: "report", report_type: "other", severity: 1 },
];

function LocationCard({ location, onRetry }) {
  const t = useText();
  return (
    <div className="mt-5">
      <p className="text-sm font-bold text-slate-900 mb-2">{t("Your Location")}</p>
      <div className={`rounded-2xl p-3.5 flex items-start gap-2.5 ${location?.approximate ? "bg-amber-50" : "bg-slate-50"}`}>
        <MapPin className={`w-4 h-4 mt-0.5 shrink-0 ${location?.approximate ? "text-amber-700" : "text-emerald-600"}`} />
        {!location ? <p className="text-sm text-slate-600">{t("Getting your location…")}</p> : location.approximate ? (
          <div>
            {/* No coordinates here: Almora's would look like the person's own position. */}
            <p className="text-sm font-bold text-amber-900">{t("We don't know where you are")}</p>
            <p className="text-xs text-amber-900 mt-0.5">{t(location.reason === "denied"
              ? "Location permission is off. Distances will be from Almora town, not from you."
              : "Your phone couldn't find its position. Distances will be from Almora town, not from you.")}</p>
            <button onClick={onRetry} className="min-h-11 text-sm font-bold underline text-amber-900">{t("Try again")}</button>
          </div>
        ) : (
          <div>
            <p className="text-sm font-bold text-slate-900">{t("From your phone")} {accuracyText(location.accuracy)}</p>
            <p className="text-xs text-slate-600 mt-0.5">{location.lat.toFixed(4)}, {location.lon.toFixed(4)}</p>
          </div>
        )}
      </div>
    </div>
  );
}

function GetHelpScreen({ onBack, onOpenSOS, journey }) {
  const t = useText();
  const [selected, setSelected] = useState(null);
  const [location, setLocation] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const locating = useRef(null);

  function locate() {
    const attempt = getLocation();
    locating.current = attempt;
    attempt.then((found) => { if (locating.current === attempt) setLocation(found); });
  }
  useEffect(() => {
    locate();
    return () => { locating.current = null; };
  }, []);

  async function handleSend() {
    if (!selected || submitting) return;
    setSubmitting(true);
    setError(null);
    setResult(null);
    try {
      if (selected.kind === "help") {
        const loc = location || (await locating.current);
        const data = await apiPost("/api/help/request", {
          location_lat: loc.lat,
          location_lon: loc.lon,
          location_approximate: loc.approximate,
          problem_type: selected.service_type,
          severity: selected.severity,
          description: `${selected.label} reported via app`,
        });
        setResult({ kind: "help", data, approximate: loc.approximate });
      } else {
        const data = await apiPost("/api/community-reports", {
          report_type: selected.report_type,
          description: `${selected.label} reported via app`,
          severity: selected.severity,
          origin: journey.from,
          destination: journey.to,
        });
        setResult({ kind: "report", data });
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  function reset() {
    setSelected(null);
    setResult(null);
    setError(null);
  }

  const provider = result?.data.matched_provider;
  return (
    <div className="flex-1 min-h-0 flex flex-col bg-white overflow-hidden">
      <LightHeader title={t("Get Help")} onBack={onBack}
        right={<button onClick={onOpenSOS} className="bg-red-600 text-white text-sm font-bold px-4 min-h-11 rounded-full">SOS</button>} />

      <div className="flex-1 overflow-y-auto px-4 pt-1">
        <EmergencyNumbers />
        {result ? (
          <div className="pb-6 mt-4">
            {result.kind === "report" ? (
              <div className="bg-emerald-50 rounded-2xl p-4">
                <div className="flex items-center gap-2 mb-1">
                  <CheckCircle2 className="w-5 h-5 text-emerald-700" />
                  <p className="text-sm font-bold text-emerald-800">{t("Report saved")}: {journey.from} → {journey.to}</p>
                </div>
                <p className="text-sm text-emerald-900">{t("Other testers on this road will see it as an unverified report. No authority has been told.")}</p>
              </div>
            ) : provider ? (
              <div className="bg-slate-50 rounded-2xl p-4">
                <p className="text-sm font-bold text-slate-900 mb-1">{t("Nearest listed help")}</p>
                <p className="text-sm text-slate-700 mb-3">{t("PahadLink has not contacted anyone. Call the provider or an emergency number yourself.")}</p>
                {/* A wider search or another kind of service must never look like what was asked for. */}
                {result.data.match?.exact_type_match === false && (
                  <p className="text-sm font-bold text-amber-800 mb-3">{t("This is not the kind of help you asked for. None of that kind is listed nearby.")}</p>
                )}
                <div className="flex flex-col gap-2">
                  {[provider, ...(result.data.alternatives || [])].map((p) => <ProviderRow key={p.id} provider={p} />)}
                </div>
              </div>
            ) : (
              <div className="bg-amber-50 rounded-2xl p-4">
                <p className="text-sm font-bold text-amber-900">{t("No help is listed nearby")}</p>
                <p className="text-sm text-amber-900">{t("Nobody has been contacted.")}</p>
              </div>
            )}
            {result.approximate && (
              <p className="text-sm text-amber-800 mt-3">{t("Your location is unknown. The distance is from Almora town: tell the operator where you really are.")}</p>
            )}
            <button onClick={reset} className="w-full border border-slate-300 text-slate-700 font-semibold py-3 rounded-full mt-4">
              {t("Send another request")}
            </button>
          </div>
        ) : (
          <>
            <p className="text-sm text-slate-700 mt-4 mb-3">{t("What do you need help with?")}</p>
            <div className="grid grid-cols-3 gap-2.5">
              {HELP_CATEGORIES.map((c) => (
                <button
                  key={c.label}
                  onClick={() => setSelected(c)}
                  aria-pressed={selected?.label === c.label}
                  className={`flex flex-col items-center gap-2 rounded-2xl px-1.5 py-3 border ${selected?.label === c.label ? "border-emerald-600 ring-2 ring-emerald-200" : "border-slate-200"}`}
                >
                  <span className={`w-9 h-9 rounded-full flex items-center justify-center ${c.tone}`}>
                    <c.icon className="w-4 h-4" />
                  </span>
                  <span className="text-xs font-semibold text-slate-700 text-center leading-tight">{t(c.label)}</span>
                </button>
              ))}
            </div>

            {selected?.kind !== "report" && <LocationCard location={location} onRetry={() => { setLocation(null); locate(); }} />}

            <ErrorNote message={error} />
            <button
              onClick={handleSend}
              disabled={!selected || submitting}
              className="w-full bg-red-600 disabled:bg-slate-200 disabled:text-slate-600 text-white font-bold py-3.5 rounded-full mt-5 flex items-center justify-center gap-2"
            >
              {submitting && <Loader2 className="w-4 h-4 animate-spin" />}
              {t(submitting ? "Searching…" : selected?.kind === "report" ? "Send Report" : "Find Help")}
            </button>
            <p className="text-center text-xs text-slate-600 mt-2 mb-6">{t(selected?.kind === "report"
              ? "Other testers on this road will see it as an unverified report. No authority has been told."
              : "PahadLink lists nearby help. It does not contact anyone for you. Your request is saved with a position rounded to about 1 km.")}</p>
          </>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// SOS screen — call buttons first; press & hold looks up the nearest medical help
// ---------------------------------------------------------------------------

const HOLD_MS = 3000;

function SOSScreen({ onBack }) {
  const t = useText();
  const [holding, setHolding] = useState(false);
  const [progress, setProgress] = useState(0);
  const [sent, setSent] = useState(false);
  const [released, setReleased] = useState(false);
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const rafRef = useRef(null);
  const startRef = useRef(0);
  const locating = useRef(null);

  async function lookUp() {
    setSending(true);
    setError(null);
    try {
      const loc = await (locating.current || getLocation());
      locating.current = null;             // "Try again" asks the phone again
      const data = await apiPost("/api/help/request", {
        location_lat: loc.lat,
        location_lon: loc.lon,
        location_approximate: loc.approximate,
        problem_type: "medical",
        severity: 5,
        description: "Emergency SOS triggered from app",
      });
      setResult({ data, approximate: loc.approximate });
    } catch (err) {
      setError(err.message);
    } finally {
      setSending(false);
    }
  }

  const step = (ts) => {
    if (!startRef.current) startRef.current = ts;
    const pct = Math.min(100, ((ts - startRef.current) / HOLD_MS) * 100);
    setProgress(pct);
    if (pct >= 100) {
      setSent(true);
      setHolding(false);
      lookUp();
      return;
    }
    rafRef.current = requestAnimationFrame(step);
  };

  const start = () => {
    if (sent) return;
    cancelAnimationFrame(rafRef.current);
    setHolding(true);
    startRef.current = 0;
    rafRef.current = requestAnimationFrame(step);
  };
  const stop = () => {
    if (sent) {
      // The button stays until the finger is gone, and a little longer for the tap that follows.
      // Otherwise that tap lands on whatever took its place: Close, or a provider's phone number.
      setTimeout(() => setReleased(true), 400);
      return;
    }
    cancelAnimationFrame(rafRef.current);
    setHolding(false);
    setProgress(0);
  };
  const isPressKey = (e) => e.key === " " || e.key === "Enter";

  useEffect(() => {
    locating.current = getLocation();      // a first position can take a while, so start now
    return () => cancelAnimationFrame(rafRef.current);
  }, []);

  const r = 46;
  const c = 2 * Math.PI * r;
  const provider = result?.data.matched_provider;

  return (
    <div className="flex-1 min-h-0 flex flex-col bg-slate-950">
      <div className="flex items-center justify-between px-4 py-2 shrink-0">
        <BackButton onBack={onBack} light />
        <h1 className="text-base font-bold text-white">{t("Emergency SOS")}</h1>
        <LanguageButton dark />
      </div>

      <div className="flex-1 overflow-y-auto flex flex-col items-center px-6 pb-6 text-center">
        {/* Nothing on this screen reaches a responder, so the numbers that do always come first. */}
        <p className="text-white text-base font-bold mt-2">{t(sent ? "Call now. Nobody has been contacted" : "In danger? Call directly:")}</p>
        <EmergencyNumbers />

        {!released && (
          <>
            <p className="text-amber-300 text-sm mt-6">{t("This button does not alert anyone. It only lists nearby hospitals and clinics.")}</p>
            <button
              onPointerDown={start} onPointerUp={stop} onPointerLeave={stop} onPointerCancel={stop}
              onKeyDown={(e) => { if (isPressKey(e)) { e.preventDefault(); if (!e.repeat) start(); } }}
              onKeyUp={(e) => { if (isPressKey(e)) stop(); }} onBlur={stop}
              onContextMenu={(e) => e.preventDefault()}
              aria-label={`SOS. ${t("Press and hold for 3 seconds")}`}
              style={{ touchAction: "none", WebkitTouchCallout: "none" }}
              className="relative w-32 h-32 mt-6 shrink-0 flex items-center justify-center select-none"
            >
              {holding && <span className="absolute inset-0 rounded-full bg-red-500 motion-safe:animate-ping opacity-30" />}
              <svg width="128" height="128" viewBox="0 0 100 100" className="absolute -rotate-90">
                <circle cx="50" cy="50" r={r} fill="none" stroke="#3f1d1d" strokeWidth="5" />
                <circle cx="50" cy="50" r={r} fill="none" stroke="#ef4444" strokeWidth="5" strokeDasharray={c} strokeDashoffset={c - (progress / 100) * c} strokeLinecap="round" />
              </svg>
              <span className="relative w-20 h-20 rounded-full bg-red-600 flex items-center justify-center text-white font-extrabold text-lg">SOS</span>
            </button>
            <p className="text-slate-300 text-sm mt-4">{sent ? "" : t(holding ? "Release to cancel" : "Press and hold for 3 seconds")}</p>
          </>
        )}
        {!sent ? null : sending ? (
          <>
            <Loader2 className="w-10 h-10 text-white animate-spin mt-8 mb-3" />
            {/* This only looks up a list. It must not read as an alert on its way to someone. */}
            <p role="status" className="text-slate-300 text-sm">{t("Looking up nearby help. Don't wait for this: call now.")}</p>
          </>
        ) : error ? (
          <div className="w-full mt-6 text-left"><p className="text-white font-bold">{t("Couldn't look up help. Call now")}</p><ErrorNote message={error} onRetry={lookUp} /></div>
        ) : (
          <div className="w-full mt-6 text-left">
            {provider ? (
              <>
                <p className="text-slate-300 text-sm mb-2">{t("Nearest listed help")}:</p>
                {/* It matters a great deal whether this is a medic or a mechanic. Never blur that. */}
                {result.data.match?.exact_type_match === false && (
                  <p className="text-amber-300 text-sm font-bold mb-2">{t("This is not the kind of help you asked for. None of that kind is listed nearby.")}</p>
                )}
                <div className="flex flex-col gap-2">
                  {[provider, ...(result.data.alternatives || [])].map((p) => <ProviderRow key={p.id} provider={p} />)}
                </div>
              </>
            ) : <p className="text-slate-300 text-sm">{t("No help is listed nearby")}. {t("Nobody has been contacted.")}</p>}
            {result?.approximate && <p className="text-amber-300 text-sm mt-3">{t("Your location is unknown. The distance is from Almora town: tell the operator where you really are.")}</p>}
          </div>
        )}
        {sent && <button onClick={onBack} className="mt-6 shrink-0 bg-white/10 text-white font-semibold px-6 min-h-12 rounded-full">{t("Close")}</button>}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Beta access
// ---------------------------------------------------------------------------

function BetaGate({ onUnlocked }) {
  const t = useText();
  const [code, setCode] = useState("");
  const [shown, setShown] = useState(false);
  const [error, setError] = useState(null);
  const [checking, setChecking] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setChecking(true);
    setError(null);
    try {
      await tryCode(code.trim());
      onUnlocked();
    } catch (err) {
      setError(err.message);
      setChecking(false);
    }
  }

  return (
    <div className="flex-1 min-h-0 overflow-y-auto flex flex-col px-5 py-4 bg-white">
      <div className="flex justify-end"><LanguageButton /></div>
      <div className="my-auto">
        <h1 className="text-xl font-extrabold text-slate-900">PahadLink beta</h1>
        <p className="text-sm text-slate-700 mt-1">{t("Enter the access code you were given.")}</p>
        <form onSubmit={submit} className="mt-4">
          <label className="text-sm text-slate-700" htmlFor="beta-code">{t("Access code")}</label>
          <div className="flex gap-2 mt-1">
            <input id="beta-code" type={shown ? "text" : "password"} autoComplete="off" autoCapitalize="none" autoCorrect="off" spellCheck={false}
              value={code} onChange={(e) => setCode(e.target.value)}
              className="flex-1 min-w-0 border border-slate-300 rounded-xl px-3 py-3 text-base" />
            <button type="button" onClick={() => setShown(!shown)} className="px-3 text-sm font-semibold text-slate-700">{t(shown ? "Hide" : "Show")}</button>
          </div>
          <ErrorNote message={error} />
          <button disabled={!code.trim() || checking}
            className="w-full bg-emerald-700 disabled:bg-slate-200 disabled:text-slate-600 text-white font-bold py-3 rounded-full mt-3">
            {t(checking ? "Checking…" : "Continue")}
          </button>
        </form>
        <div className="mt-6"><BetaNotice /></div>
        <EmergencyNumbers />
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// App shell
// ---------------------------------------------------------------------------

const REFRESH_AFTER_MS = 10 * 60 * 1000;
const SCREENS = ["welcome", "home", "map", "transit", "help", "sos", "about"];
const WITH_NAV = ["home", "map", "help", "about"];
const WELCOMED = "pahadlink.welcomed";

function firstScreen() {
  if (SCREENS.includes(window.history.state?.screen)) return window.history.state.screen;   // page reloaded
  try {
    return localStorage.getItem(WELCOMED) ? "home" : "welcome";
  } catch {
    return "welcome";
  }
}

// Screens are kept in the browser's history, so the phone's Back button goes to the previous
// screen instead of leaving the app.
function useScreen() {
  const [screen, setScreen] = useState(firstScreen);
  useEffect(() => {
    if (!window.history.state?.screen) window.history.replaceState({ screen, depth: 0 }, "");
    const onPop = (e) => setScreen(SCREENS.includes(e.state?.screen) ? e.state.screen : "home");
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, [screen]);
  const replace = (next) => {
    window.history.replaceState({ screen: next, depth: window.history.state?.depth ?? 0 }, "");
    setScreen(next);
  };
  const open = (next) => {
    if (next === screen) return;
    window.history.pushState({ screen: next, depth: (window.history.state?.depth ?? 0) + 1 }, "");
    setScreen(next);
  };
  const back = () => (window.history.state?.depth > 0 ? window.history.back() : replace("home"));
  return { screen, open, back, replace };
}

function StatusStrip() {
  const t = useText();
  const [slow, setSlow] = useState(false);
  const [offline, setOffline] = useState(navigator.onLine === false);
  useEffect(() => {
    const onSlow = (e) => setSlow(e.detail);
    const onLine = () => setOffline(navigator.onLine === false);
    window.addEventListener(SLOW, onSlow);
    window.addEventListener("online", onLine);
    window.addEventListener("offline", onLine);
    return () => {
      window.removeEventListener(SLOW, onSlow);
      window.removeEventListener("online", onLine);
      window.removeEventListener("offline", onLine);
    };
  }, []);
  const text = offline ? "Your phone is offline. What you see may be old. Calls to 112 may still work."
    : slow ? "Waking the server. The first load can take a little while…" : null;
  return (
    <div role="status" className="shrink-0">
      {text && <p className={`text-xs font-semibold text-center px-3 py-2 ${offline ? "bg-red-700 text-white" : "bg-sky-100 text-sky-900"}`}>{t(text)}</p>}
    </div>
  );
}

export default function PahadLinkApp() {
  const { screen, open, back, replace } = useScreen();
  const [journey, setJourney] = useState({ from: "Almora", to: "Dwarahat" });
  const [locked, setLocked] = useState(false);
  const [loadId, setLoadId] = useState(0);      // changing it makes the main screens load again
  const [language, setLanguage] = useState(savedLanguage);
  const reload = () => setLoadId((n) => n + 1);

  useEffect(() => { document.documentElement.lang = language; }, [language]);
  const toggle = () => {
    const next = language === "hi" ? "en" : "hi";
    saveLanguage(next);
    setLanguage(next);
  };

  useEffect(() => {
    const lock = () => setLocked(true);
    window.addEventListener(CODE_NEEDED, lock);
    return () => window.removeEventListener(CODE_NEEDED, lock);
  }, []);

  // Ages like "<1 h old" are worked out when data loads. A tab reopened hours later would go on
  // showing them, so load again when the user comes back.
  useEffect(() => {
    let hiddenAt = null;
    const onChange = () => {
      if (document.hidden) hiddenAt = Date.now();
      else if (hiddenAt && Date.now() - hiddenAt > REFRESH_AFTER_MS) setLoadId((n) => n + 1);
    };
    document.addEventListener("visibilitychange", onChange);
    return () => document.removeEventListener("visibilitychange", onChange);
  }, []);

  function finishWelcome() {
    try {
      localStorage.setItem(WELCOMED, "1");
    } catch { /* the welcome screen shows again next time */ }
    replace("home");
  }

  let content;
  if (locked) {
    content = <BetaGate onUnlocked={() => { setLocked(false); reload(); }} />;
  } else if (screen === "welcome") {
    content = <OnboardingScreen onStart={finishWelcome} />;
  } else if (screen === "transit") {
    content = <TransitDetailScreen key={loadId} onBack={back} onReload={reload} journey={journey} />;
  } else if (screen === "help") {
    content = <GetHelpScreen onBack={back} onOpenSOS={() => open("sos")} journey={journey} />;
  } else if (screen === "sos") {
    content = <SOSScreen onBack={back} />;
  } else if (screen === "map") {
    content = <LiveMapScreen key={loadId} onBack={back} onReload={reload} onOpenTransit={() => open("transit")} journey={journey} />;
  } else if (screen === "about") {
    content = <AboutScreen onBack={back} />;
  } else {
    content = <HomeScreen key={loadId} onOpen={open} onReload={reload} journey={journey} setJourney={setJourney} />;
  }

  return (
    <Language value={{ language, toggle }}>
      <div className="app-page">
        <div className="app-shell">
          <DemoBanner key={loadId} apiGet={apiGet} />
          <StatusStrip />
          {content}
          {!locked && WITH_NAV.includes(screen) && <BottomNav active={screen} onChange={open} />}
        </div>
      </div>
    </Language>
  );
}
