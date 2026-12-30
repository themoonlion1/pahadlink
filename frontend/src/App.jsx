import { useState, useRef, useEffect } from "react";
import {
  Menu, Bell, ArrowLeft, MapPin, CloudRain, Cloud, AlertTriangle, Wifi,
  Phone, Navigation, Wrench, Fuel, BatteryWarning,
  CarFront, HeartPulse, Construction, MessageCircle, ShieldAlert, TrendingUp,
  Radio, Mountain,
  Bus, Home as HomeIcon, Map as MapIcon, Calendar, CircleUserRound,
  ArrowLeftRight, Circle, CheckCircle2, Info, Loader2
} from "lucide-react";
import { DataChip, DemoBanner, RouteMap, SegmentList, SourceList } from "./provenance.jsx";
import { apiGet, apiPost, CODE_NEEDED, tryCode } from "./api.js";

// Falls back to Almora town if the browser denies/lacks geolocation. That is a placeholder,
// not a position: every screen that uses it must say so (see `approximate`).
function getLocation() {
  const fallback = { lat: 29.5935, lon: 79.6593, approximate: true };
  return new Promise((resolve) => {
    if (!navigator.geolocation) {
      resolve(fallback);
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => resolve({ lat: pos.coords.latitude, lon: pos.coords.longitude, approximate: false }),
      () => resolve(fallback),
      { timeout: 4000 }
    );
  });
}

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

// "Insufficient data" still carries a number, but only from terrain. Showing it would suggest
// a judgement nobody has made.
const isScored = (status) => / Risk$/.test(status ?? "");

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
    Low: "bg-emerald-50 text-emerald-600",
    Moderate: "bg-amber-50 text-amber-600",
    High: "bg-red-50 text-red-600",
  };
  return (
    <span className={`text-[11px] font-bold px-2.5 py-1 rounded-full whitespace-nowrap ${map[level] || "bg-slate-100 text-slate-500"}`}>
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
  const box = "w-full text-sm font-bold text-slate-900 bg-transparent py-0.5 -ml-1";
  return (
    <div className="flex-1">
      <div className="flex items-center gap-2 pb-2 mb-2 border-b border-slate-100">
        <MapPin className="w-4 h-4 text-emerald-500 shrink-0" />
        <label className="flex-1 text-[11px] text-slate-400">From
          <select className={box} value={journey.from} onChange={(e) => changeOrigin(e.target.value)}>
            {withCurrent(origins, journey.from).map((o) => <option key={o}>{o}</option>)}
          </select>
        </label>
      </div>
      <div className="flex items-center gap-2">
        <MapPin className="w-4 h-4 text-red-500 shrink-0" />
        <label className="flex-1 text-[11px] text-slate-400">To
          <select className={box} value={journey.to} onChange={(e) => setJourney({ ...journey, to: e.target.value })}>
            {withCurrent(destinationsFrom(journey.from), journey.to).map((d) => <option key={d}>{d}</option>)}
          </select>
        </label>
      </div>
    </div>
  );
}

function WarningList({ feed }) {
  if (!feed) return <p className="text-[11px] text-slate-500">Checking official warnings…</p>;
  if (feed.failed) {
    return (
      <p className="text-[11px] text-red-700 bg-red-50 rounded-lg px-3 py-2">Official warnings couldn't be loaded. There may be some in force.</p>
    );
  }
  return (
    <div className="flex flex-col gap-2">
      {feed.warnings.map((w) => (
        <div key={w.id} className="bg-amber-50 border-l-4 border-amber-500 rounded-xl p-3">
          <p className="text-xs font-bold text-amber-900">{w.event} · {w.severity} <span className="font-normal">({w.districts.join(", ")})</span></p>
          <p className="text-[11px] text-amber-900 mt-0.5">{w.headline}</p>
          <p className="text-[10px] text-amber-800 mt-1">{w.sender} · until {clockLabel(w.expires_at)}, {new Date(w.expires_at).toLocaleDateString()}</p>
        </div>
      ))}
      {feed.incomplete && (
        <p className="text-[11px] text-amber-800 bg-amber-50 rounded-lg px-3 py-2">Some official alerts couldn't be read at the last check, so this list may be missing one.</p>
      )}
      {feed.stale ? (
        <p className="text-[11px] text-red-700 bg-red-50 rounded-lg px-3 py-2">
          Official warnings {feed.last_checked ? `were last checked ${timeAgo(feed.last_checked)}` : "have never been checked"}. There may be newer ones.
        </p>
      ) : feed.warnings.length === 0 && !feed.incomplete && (
        <p className="text-[11px] text-slate-500">No official warning in force for these districts (checked {timeAgo(feed.last_checked)}).</p>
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
      <span className="text-[10px] text-slate-500 mt-6 text-center leading-tight">{label}</span>
    </div>
  );
}

function BottomNav({ active, onChange }) {
  const items = [
    { id: "home", label: "Home", icon: HomeIcon },
    { id: "map", label: "Map", icon: MapIcon },
    { id: "bookings", label: "Bookings", icon: Calendar },
    { id: "profile", label: "Profile", icon: CircleUserRound },
  ];
  return (
    <div className="flex items-center justify-around border-t border-slate-100 bg-white py-2.5 px-2 shrink-0">
      {items.map((it) => {
        const isActive = active === it.id;
        const Icon = it.icon;
        return (
          <button key={it.id} onClick={() => onChange(it.id)} className="flex flex-col items-center gap-1 px-2 py-1">
            <Icon className={`w-5 h-5 ${isActive ? "text-emerald-600" : "text-slate-400"}`} strokeWidth={isActive ? 2.5 : 2} />
            <span className={`text-[10px] font-medium ${isActive ? "text-emerald-600" : "text-slate-400"}`}>{it.label}</span>
          </button>
        );
      })}
    </div>
  );
}

function LightHeader({ title, onBack, right }) {
  return (
    <div className="flex items-center justify-between px-4 py-4 border-b border-slate-100 bg-white shrink-0">
      <button onClick={onBack} className="w-8 h-8 flex items-center justify-center -ml-1">
        <ArrowLeft className="w-5 h-5 text-slate-900" />
      </button>
      <h1 className="text-base font-bold text-slate-900">{title}</h1>
      <div className="w-8 h-8 flex items-center justify-center">{right}</div>
    </div>
  );
}

function ErrorNote({ message }) {
  if (!message) return null;
  return (
    <div className="bg-red-50 text-red-600 text-xs rounded-lg px-3 py-2 mt-2 mb-1">
      That didn't work: {message.replace(/\.$/, "")}.
    </div>
  );
}

function SectionHeader({ title, onViewAll }) {
  return (
    <div className="flex items-center justify-between mb-2.5">
      <h2 className="text-[15px] font-bold text-slate-900">{title}</h2>
      {onViewAll && <button onClick={onViewAll} className="text-xs font-semibold text-emerald-600">View All</button>}
    </div>
  );
}

function ActionTile({ icon: Icon, label, sub, tone, badge, onClick }) {
  const tones = { emerald: "bg-emerald-50 text-emerald-600", sky: "bg-sky-50 text-sky-600", red: "bg-red-50 text-red-600" };
  const labelTone = { emerald: "text-emerald-700", sky: "text-sky-700", red: "text-red-700" };
  return (
    <button onClick={onClick} className={`relative flex-1 rounded-2xl p-3.5 flex flex-col items-center gap-1.5 ${tones[tone]}`}>
      {badge && (
        <span className="absolute top-2 right-2 bg-red-500 text-white text-[9px] font-bold px-1.5 py-0.5 rounded-full">{badge}</span>
      )}
      <Icon className="w-5 h-5" strokeWidth={2.2} />
      <span className={`text-sm font-bold ${labelTone[tone]}`}>{label}</span>
      <span className="text-[11px] text-slate-500">{sub}</span>
    </button>
  );
}

// ---------------------------------------------------------------------------
// Onboarding screen (no backend data needed)
// ---------------------------------------------------------------------------

function OnboardingScreen({ onStart, onLogin }) {
  return (
    <div className="relative flex-1 flex flex-col overflow-hidden bg-slate-950">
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

      <div className="relative flex items-center justify-end px-5 pt-4">
        <span className="text-[11px] font-semibold text-white bg-white/10 backdrop-blur px-2.5 py-1 rounded-full">EN</span>
      </div>

      <div className="relative flex-1 flex flex-col items-center justify-center px-8 text-center">
        <div className="w-24 h-24 rounded-full bg-white/10 backdrop-blur flex items-center justify-center mb-5 ring-1 ring-white/20">
          <Mountain className="w-11 h-11 text-emerald-400" strokeWidth={2.2} />
        </div>
        <h1 className="text-4xl font-extrabold text-white tracking-tight">PahadLink</h1>
        <p className="text-slate-300 text-sm mt-2 italic">Your Journey. Our Responsibility.</p>
      </div>

      <div className="relative px-6 pb-3 flex flex-col gap-3">
        <button onClick={onStart} className="w-full bg-emerald-500 hover:bg-emerald-600 text-white font-semibold py-3.5 rounded-full shadow-lg shadow-emerald-900/40 transition-colors">
          Get Started
        </button>
        <button onClick={onLogin} className="w-full border border-white/30 text-white font-semibold py-3.5 rounded-full">
          I'm Already a User
        </button>
      </div>

      <div className="relative grid grid-cols-3 gap-2 px-6 pb-8 pt-4">
        {[
          { icon: TrendingUp, label: "Smart Transit Prediction" },
          { icon: ShieldAlert, label: "Live Safety Updates" },
          { icon: HeartPulse, label: "Help & Emergency" },
        ].map((it, i) => (
          <div key={i} className="flex flex-col items-center gap-1.5 text-center">
            <it.icon className="w-5 h-5 text-emerald-400" />
            <span className="text-[10px] text-slate-300 leading-tight">{it.label}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Home screen — /api/transit/board, /api/weather/latest, /api/risk-map-data,
// /api/routes, /api/connectivity/status
// ---------------------------------------------------------------------------

function HomeScreen({ onOpenTransit, onOpenHelp, onOpenSOS, onGoMap, journey, setJourney }) {
  const [transitData, setTransitData] = useState(null);
  const [loadingTransit, setLoadingTransit] = useState(true);
  const [transitError, setTransitError] = useState(null);

  const [weather, setWeather] = useState(null);
  const [riskData, setRiskData] = useState([]);
  const [routesData, setRoutesData] = useState([]);
  const [connectivity, setConnectivity] = useState(null);
  const [warnings, setWarnings] = useState(null);
  const [sideError, setSideError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoadingTransit(true);
      setTransitError(null);
      try {
        const data = await apiGet(`/api/transit/board?origin=${encodeURIComponent(journey.from)}&destination=${encodeURIComponent(journey.to)}`);
        if (!cancelled) setTransitData(data);
      } catch (err) {
        if (!cancelled) setTransitError(err.message);
      } finally {
        if (!cancelled) setLoadingTransit(false);
      }
    })();
    return () => { cancelled = true; };
  }, [journey.from, journey.to]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      // Clear first: until the reply arrives, the old road's weather and warnings would be
      // showing under the new road's name.
      setWeather(null);
      setWarnings(null);
      try {
        const data = await apiGet(`/api/weather/latest?origin=${encodeURIComponent(journey.from)}&destination=${encodeURIComponent(journey.to)}`);
        if (!cancelled) setWeather(data);
      } catch {
        if (!cancelled) setWeather({ available: false, failed: true });
      }
      try {
        const data = await apiGet(`/api/warnings?origin=${encodeURIComponent(journey.from)}&destination=${encodeURIComponent(journey.to)}`);
        if (!cancelled) setWarnings(data);
      } catch {
        if (!cancelled) setWarnings({ failed: true });
      }
    })();
    return () => { cancelled = true; };
  }, [journey.from, journey.to]);

  // Scoped to the current origin for two reasons: the unfiltered endpoint scores all 63
  // routes (one hazard-model prediction each) just to fill one card, and this still
  // returns every destination reachable from here, which is what "Popular Routes" needs.
  //
  // The dependency array used to be empty, so swapping From/To left the risk and
  // connectivity cards showing the previous corridor's numbers.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [risk, routes, conn] = await Promise.all([
          apiGet(`/api/risk-map-data?origin=${encodeURIComponent(journey.from)}`),
          apiGet("/api/routes"),
          apiGet("/api/connectivity/status"),
        ]);
        if (!cancelled) {
          setRiskData(risk.routes || []);
          setRoutesData(routes.routes || []);
          setConnectivity(conn);
        }
      } catch (err) {
        if (!cancelled) setSideError(err.message);
      }
    })();
    return () => { cancelled = true; };
  }, [journey.from]);

  const currentRisk = pickCorridorRisk(riskData, journey.from, journey.to);
  const riskLevel = currentRisk ? riskLevelFromStatus(currentRisk.status) : null;

  const popularRoutes = (() => {
    const seen = new Set();
    const out = [];
    for (const r of riskData.filter((r) => r.origin === journey.from)) {
      if (seen.has(r.destination)) continue;
      seen.add(r.destination);
      const meta = routesData.find((x) => x.origin === r.origin && x.destination === r.destination);
      out.push({ ...r, distance_km: r.distance_km ?? meta?.distance_km });
      if (out.length >= 3) break;
    }
    return out;
  })();

  const connMeta = (() => {
    if (!connectivity) return { label: "Checking…", tone: "text-slate-400", sub: "" };
    const map = {
      ONLINE: { label: "Good", tone: "text-emerald-600" },
      LIMITED: { label: "Limited", tone: "text-amber-600" },
      OFFLINE: { label: "Offline", tone: "text-red-600" },
      RELAY_AVAILABLE: { label: "Relay Only", tone: "text-amber-600" },
      NO_RELAY: { label: "Offline", tone: "text-red-600" },
      UNKNOWN: { label: "Not measured", tone: "text-slate-600" },
    };
    const m = map[connectivity.state] || { label: connectivity.state, tone: "text-slate-600" };
    const sub = connectivity.unsynced_messages > 0 ? `${connectivity.unsynced_messages} pending sync` : connectivity.state;
    return { ...m, sub };
  })();

  const best = transitData?.services?.find((s) => s.route_type === "scheduled") || transitData?.services?.find((s) => s.route_type === "semi_scheduled");

  return (
    <div className="flex-1 overflow-y-auto bg-slate-50">
      <div className="bg-slate-900 pb-14 px-4 pt-1 rounded-b-[28px]">
        <div className="flex items-center justify-between py-2">
          <Menu className="w-5 h-5 text-white" />
          <span className="text-white font-bold text-[15px]">PahadLink</span>
          <div className="relative">
            <Bell className="w-5 h-5 text-white" />
            <span className="absolute -top-0.5 -right-0.5 w-2 h-2 rounded-full bg-red-500 ring-2 ring-slate-900" />
          </div>
        </div>
        <div className="mt-3">
          <h1 className="text-white text-xl font-bold">Namaste 👋</h1>
          <p className="text-slate-400 text-sm mt-0.5">Where do you want to go today?</p>
        </div>
      </div>

      <div className="px-4 -mt-10">
        <div className="bg-white rounded-2xl shadow-md shadow-slate-200 p-4 flex items-center gap-3">
          <JourneyPicker journey={journey} setJourney={setJourney} routes={routesData} />
          <button onClick={() => setJourney({ from: journey.to, to: journey.from })} aria-label="Swap direction" className="w-10 h-10 rounded-full bg-emerald-500 flex items-center justify-center shrink-0">
            <ArrowLeftRight className="w-4 h-4 text-white" />
          </button>
        </div>

        <div className="flex gap-3 mt-3">
          <ActionTile icon={Navigation} label="GO" sub="Plan Journey" tone="emerald" onClick={onOpenTransit} />
          <ActionTile icon={Cloud} label="KNOW" sub="Live Updates" tone="sky" onClick={onGoMap} />
          <ActionTile icon={ShieldAlert} label="HELP" sub="Get Assistance" tone="red" badge="SOS" onClick={onOpenHelp} />
        </div>

        <div className="mt-5">
          <SectionHeader title="On This Road" />
          <div className="grid grid-cols-3 gap-2.5">
            <div className="bg-white rounded-xl p-3 shadow-sm shadow-slate-200">
              <CloudRain className="w-4 h-4 text-sky-500 mb-2" />
              <p className="text-[11px] text-slate-400">Weather</p>
              {weather?.available ? (
                <>
                  <p className="text-sm font-bold text-slate-900">{weather.temperature_c == null ? "—" : `${Math.round(weather.temperature_c)}°C`}</p>
                  <p className="text-[10px] text-slate-400">
                    {weather.rainfall_mm > 0 ? `${weather.rainfall_mm.toFixed(1)}mm rain` : weather.snow_flag ? "Snow" : "No rain indicated"}
                  </p>
                  {weather.along_route && <p className="text-[10px] text-slate-400">worst point on the road</p>}
                  {/* Never let a simulated or 5-day-old value pass for a live reading. */}
                  <div className="mt-1">
                    <DataChip dataClass={weather.data_class} ageHours={weather.age_hours} stale={weather.stale} />
                  </div>
                </>
              ) : (
                <>
                  <p className="text-xs text-slate-400 mt-1">{!weather ? "Loading…" : weather.failed ? "Couldn't load" : "No reading yet"}</p>
                  {/* The backend now explains *why* it has nothing, which is the
                      difference between an empty state and an apparent bug. */}
                  {weather?.how_to_populate && (
                    <p className="text-[9px] text-slate-400 mt-1 leading-tight">
                      {weather.reason}
                    </p>
                  )}
                </>
              )}
            </div>
            <div className="bg-white rounded-xl p-3 shadow-sm shadow-slate-200">
              <AlertTriangle className="w-4 h-4 text-amber-500 mb-2" />
              <p className="text-[11px] text-slate-400">Road Condition</p>
              {currentRisk ? (
                <>
                  <p className={`text-sm font-bold leading-tight ${riskLevel === "High" ? "text-red-600" : riskLevel === "Moderate" ? "text-amber-600" : riskLevel === "Low" ? "text-emerald-600" : "text-slate-600"}`}>
                    {currentRisk.status}
                  </p>
                  <p className="text-[10px] text-slate-400">
                    {!isScored(currentRisk.status) ? "Too little current data to score" : `Score ${Math.round(currentRisk.risk_score)}/100`}
                    {currentRisk.variant_count > 1 && ` · worst of ${currentRisk.variant_count} routes`}
                  </p>
                  {currentRisk.evidence?.missing.length > 0 && (
                    <p className="text-[9px] text-amber-700 leading-tight mt-0.5">Not known: {currentRisk.evidence.missing.join(", ")}</p>
                  )}
                </>
              ) : (
                <p className="text-xs text-slate-400 mt-1">No data yet</p>
              )}
            </div>
            <div className="bg-white rounded-xl p-3 shadow-sm shadow-slate-200">
              <Wifi className="w-4 h-4 text-emerald-500 mb-2" />
              <p className="text-[11px] text-slate-400">Connectivity</p>
              <p className="text-sm font-bold text-slate-600">{connMeta.label}</p>
              <p className="text-[10px] text-slate-400">{connectivity?.simulated === false ? "check your phone's signal" : "simulated state, not your phone's signal"}</p>
            </div>
          </div>
          <div className="mt-2.5"><WarningList feed={warnings} /></div>
          <ErrorNote message={sideError} />
        </div>

        <div className="mt-5">
          <SectionHeader title="Upcoming Transport" />
          {loadingTransit ? (
            <div className="bg-white rounded-2xl p-4 shadow-sm shadow-slate-200 animate-pulse">
              <div className="h-4 bg-slate-200 rounded w-3/4 mb-3" />
              <div className="h-3 bg-slate-200 rounded w-1/2 mb-2" />
              <div className="h-8 bg-slate-200 rounded w-full" />
            </div>
          ) : transitError ? (
            <ErrorNote message={transitError} />
          ) : best ? (
            <button onClick={onOpenTransit} className="w-full text-left bg-white rounded-2xl p-4 shadow-sm shadow-slate-200">
              <div className="flex items-center gap-2 mb-3">
                <Bus className="w-4 h-4 text-slate-700" />
                <span className="text-sm font-bold text-slate-900 flex-1">{best.service_name}</span>
                <span className="text-[10px] font-bold text-emerald-600 bg-emerald-50 px-2 py-0.5 rounded-full">
                  {best.route_type === "scheduled" ? "SCHEDULED" : "SHARED"}
                </span>
              </div>
              {best.route_type === "scheduled" ? (
                <div className="flex items-center justify-between">
                  <div>
                    <p className="text-[11px] text-slate-400">Expected Window</p>
                    <p className="text-xl font-bold text-slate-900">
                      {best.window_label || clockLabel(best.scheduled_departure) || "No service found"}
                    </p>
                    <p className="text-[11px] text-slate-400">
                      {best.reliability?.sample_count
                        ? `from ${best.reliability.sample_count} past trips` +
                          (best.reliability.lookback_days
                            ? ` (last ${best.reliability.lookback_days} days)`
                            : " (all recorded history)")
                        : "timetable only — no trips observed yet"}
                    </p>
                    {best.evidence_status === "insufficient" && <p className="text-[11px] text-amber-700">too few to predict a delay</p>}
                    <DataChip dataClass={best.data_class} />
                  </div>
                  <ConfidenceRing pct={best.confidence == null ? null : Math.round(best.confidence * 100)} />
                </div>
              ) : (
                <div className="flex items-center justify-between">
                  <div>
                    <p className="text-[11px] text-slate-400">Availability (next 20 min)</p>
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
              { icon: TrendingUp, tone: "text-emerald-400", title: "Smart Predictions", body: "Bus and taxi estimates from recorded trips, only once there are enough." },
              { icon: ShieldAlert, tone: "text-sky-400", title: "Safety Updates", body: "Forecasts, official warnings and reported closures, each with its age." },
              { icon: HeartPulse, tone: "text-red-400", title: "Help When Needed", body: "Find mapped hospitals, fuel, mechanics and police nearby." },
              { icon: Radio, tone: "text-violet-400", title: "Offline Relay", body: "Prototype: message relay is simulated for now." },
            ].map((f, i) => (
              <div key={i}>
                <f.icon className={`w-4 h-4 mb-1.5 ${f.tone}`} />
                <p className="text-xs font-bold text-white leading-tight">{f.title}</p>
                <p className="text-[10px] text-slate-400 leading-snug mt-0.5">{f.body}</p>
              </div>
            ))}
          </div>
        </div>

        <div className="mt-5">
          <SectionHeader title="Popular Routes" />
          <div className="bg-white rounded-2xl shadow-sm shadow-slate-200 divide-y divide-slate-100">
            {popularRoutes.length === 0 ? (
              <p className="text-xs text-slate-400 px-4 py-3">No other routes found from {journey.from} yet.</p>
            ) : (
              popularRoutes.map((row, i) => (
                <div key={i} className="flex items-center justify-between px-4 py-3">
                  <div>
                    <p className="text-sm font-bold text-slate-900">{row.origin} → {row.destination}</p>
                    <p className="text-[11px] text-slate-400">{row.distance_km ? `${row.distance_km} km` : "distance unknown"}</p>
                  </div>
                  <RiskPill level={riskLevelFromStatus(row.status)} />
                </div>
              ))
            )}
          </div>
        </div>

        <div className="mt-5 mb-6 bg-slate-900 rounded-2xl p-5 flex flex-col items-center text-center">
          <p className="text-slate-400 text-xs mb-3">Tap for Emergency</p>
          <button onClick={onOpenSOS} className="relative w-16 h-16 rounded-full bg-red-500 flex items-center justify-center">
            <span className="absolute inset-0 rounded-full bg-red-500 animate-ping opacity-40" />
            <span className="relative text-white font-extrabold text-xs">SOS</span>
          </button>
          <p className="text-slate-500 text-[11px] mt-3">Press &amp; Hold for 3 seconds</p>
        </div>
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
      {range && <p className="text-[11px] text-slate-500">likely between {Math.round(range[0] * 100)}% and {Math.round(range[1] * 100)}%</p>}
      {service.median_wait_minutes != null && <p className="text-[11px] text-slate-500">typical wait {Math.round(service.median_wait_minutes)} min</p>}
      <p className="text-[11px] text-slate-400">{service.reliability?.note}</p>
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

function LiveMapScreen({ onBack, onOpenTransit, journey }) {
  const [tab, setTab] = useState("Map");
  const [reports, setReports] = useState([]);
  const [risk, setRisk] = useState(null);
  const [closures, setClosures] = useState(null);
  const [warnings, setWarnings] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoading(true);
      setError(null);
      try {
        const pair = `origin=${encodeURIComponent(journey.from)}&destination=${encodeURIComponent(journey.to)}`;
        const [reportsData, riskData, closureData, warningData] = await Promise.all([
          apiGet(`/api/community-reports?${pair}&limit=6`),
          apiGet(`/api/risk-map-data?${pair}`),
          apiGet(`/api/closures?${pair}&include_open=true&limit=12`),
          apiGet(`/api/warnings?${pair}`),
        ]);
        if (!cancelled) {
          setReports(reportsData.reports || []);
          setClosures(closureData);
          setWarnings(warningData);
          // Same corridor can have several roads; colour the map for the worst one.
          setRisk(pickCorridorRisk(riskData.routes, journey.from, journey.to));
        }
      } catch (err) {
        if (!cancelled) setError(err.message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, [journey.from, journey.to]);

  return (
    <div className="flex-1 flex flex-col bg-white overflow-hidden">
      <LightHeader title={`${journey.from} → ${journey.to}`} onBack={onBack} />
      <div className="flex items-center gap-5 px-4 pt-3 border-b border-slate-100 shrink-0">
        {["Map", "Hazards", "Closures", "Sources"].map((t) => (
          <button key={t} onClick={() => setTab(t)} className={`text-sm pb-2.5 font-semibold ${tab === t ? "text-emerald-600 border-b-2 border-emerald-500" : "text-slate-400"}`}>
            {t}
          </button>
        ))}
      </div>

      <div className="flex-1 overflow-y-auto">
        {tab !== "Map" && (
          <div className="px-4 py-4">
            <ErrorNote message={error} />
            {tab === "Hazards" && (loading ? <div className="h-24 bg-slate-100 rounded-xl animate-pulse" /> : <SegmentList risk={risk} />)}
            {tab === "Closures" && <ClosureList feed={closures} />}
            {tab === "Sources" && <SourceList apiGet={apiGet} />}
          </div>
        )}
        {tab === "Map" && (<>
        <div className="relative bg-emerald-50 m-4 mb-3 rounded-2xl overflow-hidden">
          {loading ? <div className="h-52 animate-pulse bg-slate-100" /> : <RouteMap risk={risk} from={journey.from} to={journey.to} />}
          {risk && (
            <div className="flex items-end justify-between gap-2 bg-white/90 px-3 py-2">
              <div>
                <p className="text-[11px] font-bold text-slate-900">{risk.status}{isScored(risk.status) ? ` · ${Math.round(risk.risk_score)}/100` : ""}
                  <span className="font-normal text-slate-500">{risk.distance_km ? ` · ${risk.distance_km} km` : ""}{risk.variant_count > 1 ? ` · worst of ${risk.variant_count} roads` : ""}</span>
                </p>
                {risk.worst_segment && <p className="text-[10px] text-slate-600">Highest near km {Math.round(risk.worst_segment.start_km)}, {risk.worst_segment.district}: {risk.reasons[0]}</p>}
                {risk.evidence?.missing.length > 0 && <p className="text-[10px] text-amber-700">Not known: {risk.evidence.missing.join(", ")}</p>}
              </div>
              <button onClick={onOpenTransit} aria-label="Transit details" className="w-7 h-7 rounded-full bg-slate-900 flex items-center justify-center shrink-0">
                <Bus className="w-3.5 h-3.5 text-white" />
              </button>
            </div>
          )}
        </div>
        <p className="px-4 text-[10px] text-slate-500">Colours: green low, amber moderate, red high, grey not enough data, dotted closure reported somewhere on this stretch. Road © OpenStreetMap contributors.</p>
        <div className="px-4 mt-4"><SectionHeader title="Official Warnings" /><WarningList feed={error ? { failed: true } : warnings} /></div>

        <div className="px-4 mt-4 pb-6">
          <SectionHeader title="Traveller Reports" />
          {loading ? (
            <div className="flex flex-col gap-2.5">
              {[0, 1].map((i) => <div key={i} className="h-16 bg-slate-100 rounded-xl animate-pulse" />)}
            </div>
          ) : error ? (
            <ErrorNote message={error} />
          ) : reports.length === 0 ? (
            <p className="text-xs text-slate-400 bg-slate-50 rounded-xl p-3.5">No community reports for {journey.from} → {journey.to} yet.</p>
          ) : (
            <div className="flex flex-col gap-2.5">
              {reports.map((r) => {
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

const CLOSURE_TONE = { closed: ["Closed", "text-red-600"], partial: ["Partly open", "text-amber-600"], open: ["Reopened", "text-emerald-600"] };

function ClosureList({ feed }) {
  if (!feed) return <p className="text-xs text-slate-500">Closure data hasn't loaded.</p>;
  return (
    <div className="flex flex-col gap-2.5">
      <p className={`text-[11px] rounded-lg px-3 py-2 ${feed.stale ? "bg-red-50 text-red-700" : "bg-slate-50 text-slate-600"}`}>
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
            <p className="text-[11px] text-slate-600 mt-0.5">
              <span className={`font-bold ${tone}`}>{label}</span> · closed {new Date(c.closed_at).toLocaleDateString()} · {c.district}
              {c.km_text && ` · road km ${c.km_text.length > 24 ? c.km_text.slice(0, 24) + "…" : c.km_text}`}
            </p>
            {c.basis && <p className="text-[10px] text-slate-500 mt-0.5">{c.basis}</p>}
          </div>
        );
      })}
    </div>
  );
}

function AlertRow({ tone, icon: Icon, title, time, body, riskLevel, note }) {
  const border = { red: "border-red-500", amber: "border-amber-500", sky: "border-sky-500", slate: "border-slate-300" }[tone];
  const iconTone = { red: "text-red-500", amber: "text-amber-500", sky: "text-sky-500", slate: "text-slate-400" }[tone];
  const riskTone = { High: "text-red-600", Moderate: "text-amber-600" }[riskLevel] || "text-slate-400";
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
        <span className="text-[10px] text-slate-400 whitespace-nowrap">{time}</span>
      </div>
      {riskLevel && (
        <p className="text-[11px] mt-1.5 ml-6">
          <span className={`font-bold ${riskTone}`}>{riskLevel} Severity</span>
        </p>
      )}
      {note && <p className="text-[10px] text-slate-500 mt-0.5 ml-6">{note}</p>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Transit Details screen — /api/transit/board (real stops, no fabricated ETAs)
// ---------------------------------------------------------------------------

function TransitDetailScreen({ onBack, journey }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoading(true);
      setError(null);
      try {
        const result = await apiGet(`/api/transit/board?origin=${encodeURIComponent(journey.from)}&destination=${encodeURIComponent(journey.to)}`);
        if (!cancelled) setData(result);
      } catch (err) {
        if (!cancelled) setError(err.message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, [journey.from, journey.to]);

  const scheduled = data?.services?.find((s) => s.route_type === "scheduled");
  const semi = data?.services?.find((s) => s.route_type === "semi_scheduled");
  const primary = scheduled || semi;
  const stops = primary?.stops || [];

  return (
    <div className="flex-1 flex flex-col bg-white overflow-hidden">
      <LightHeader title="Transit Details" onBack={onBack} right={<Bell className="w-4.5 h-4.5 text-slate-700" />} />
      <div className="flex-1 overflow-y-auto">
        {loading ? (
          <div className="p-4 space-y-3">
            <div className="h-40 bg-slate-100 rounded-2xl animate-pulse" />
            <div className="h-24 bg-slate-100 rounded-2xl animate-pulse" />
          </div>
        ) : error ? (
          <div className="p-4"><ErrorNote message={error} /></div>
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
                <span className="text-[10px] font-bold text-emerald-600 bg-emerald-50 px-2 py-1 rounded-full">
                  {primary.route_type === "scheduled" ? "SCHEDULED" : "SHARED TAXI"}
                </span>
              </div>

              {primary.route_type === "scheduled" ? (
                <div className="flex items-center justify-between bg-slate-50 rounded-2xl p-4">
                  <div>
                    <p className="text-[11px] text-slate-400">Scheduled Departure</p>
                    <p className="text-sm font-bold text-slate-900">
                      {clockLabel(primary.scheduled_departure) || "no service scheduled"}
                    </p>
                    <p className="text-[11px] text-slate-400 mt-2.5">Expected Window</p>
                    <p className="text-lg font-bold text-emerald-600">
                      {primary.window_label || (
                        <span className="text-sm font-semibold text-slate-400">
                          not enough trip history
                        </span>
                      )}
                    </p>
                    <p className="text-[11px] text-slate-400">
                      {primary.delay_minutes != null ? `typically ~${primary.delay_minutes} min late` : "no delay history yet"}
                    </p>
                  </div>
                  <ConfidenceRing pct={primary.confidence == null ? null : Math.round(primary.confidence * 100)} label="Confidence" size={64} />
                </div>
              ) : (
                <div className="flex items-center justify-between bg-slate-50 rounded-2xl p-4">
                  <div>
                    <p className="text-[11px] text-slate-400">Availability (next 20 min)</p>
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
                    <span className="text-amber-600">
                      {" "}The most recent trip on record is over two days old, so treat this
                      window as historical rather than current.
                    </span>
                  )}
                </p>
              </div>

              <PlacesAlong places={data.places_along_route} />
              {stops.length > 0 && <div className="mt-5 pb-6">
                <p className="text-sm font-bold text-slate-900 mb-1">Route Stops</p>
                <p className="text-[11px] text-slate-400 mb-3">Static stop order — live vehicle position isn't tracked yet.</p>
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
      <p className="text-[11px] text-slate-500 mb-2">From OpenStreetMap, in travel order. Not confirmed bus stops.</p>
      {places.map((p, i) => (
        <p key={i} className="flex justify-between text-xs text-slate-700 py-1 border-b border-slate-50">
          <span className={p.place_type === "village" ? "" : "font-bold"}>{p.name}</span><span className="text-slate-500">km {p.km}</span>
        </p>
      ))}
    </div>
  );
}

// PahadLink contacts nobody, so the numbers that do reach someone are always on screen.
function EmergencyNumbers({ numbers }) {
  const list = numbers || [{ name: "Emergency (police, fire, ambulance)", number: "112" }, { name: "Ambulance", number: "108" }];
  return (
    <div className="flex gap-2 mt-3 w-full">
      {list.map((n) => (
        <a key={n.number} href={`tel:${n.number}`} className="flex-1 bg-red-600 text-white rounded-xl px-3 py-2.5 text-center">
          <span className="block text-base font-extrabold">Call {n.number}</span>
          <span className="block text-[10px]">{n.name}</span>
        </a>
      ))}
    </div>
  );
}

function ProviderRow({ provider }) {
  const checks = provider.field_checks;
  return (
    <div className="bg-white rounded-xl p-3.5 flex items-center gap-3 border border-slate-100">
      <div className="flex-1">
        <p className="text-sm font-bold text-slate-900">{provider.name}</p>
        <p className="text-xs text-slate-600">{provider.subtype || provider.service_type} · {provider.distance_km} km in a straight line</p>
        {provider.availability && <p className="text-[11px] text-slate-500">Hours: {provider.availability}</p>}
        <p className={`text-[11px] mt-0.5 ${provider.is_verified ? "text-emerald-700" : "text-amber-700"}`}>
          {provider.is_verified ? "Checked by PahadLink" : provider.provenance?.source === "osm" ? "Listed on OpenStreetMap, not checked by us" : "Not verified"}
          {checks && ` · available in ${checks.available} of ${checks.checks} checks`}
          {checks?.median_response_minutes != null && ` · about ${Math.round(checks.median_response_minutes)} min to respond`}
        </p>
        <a className="text-[11px] font-semibold text-sky-700 underline" target="_blank" rel="noreferrer"
          href={`https://www.openstreetmap.org/?mlat=${provider.latitude}&mlon=${provider.longitude}#map=16/${provider.latitude}/${provider.longitude}`}>Show on map</a>
      </div>
      {provider.phone ? (
        <a href={`tel:${provider.phone}`} aria-label={`Call ${provider.name}`} className="w-9 h-9 rounded-full bg-emerald-500 flex items-center justify-center shrink-0">
          <Phone className="w-4 h-4 text-white" />
        </a>
      ) : <span className="text-[10px] text-slate-500 w-14 text-center">no phone listed</span>}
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

function GetHelpScreen({ onBack, onOpenSOS, journey }) {
  const [selected, setSelected] = useState(null);
  const [location, setLocation] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    getLocation().then(setLocation);
  }, []);

  async function handleSend() {
    if (!selected) return;
    setSubmitting(true);
    setError(null);
    setResult(null);
    try {
      const loc = location || (await getLocation());
      if (selected.kind === "help") {
        const data = await apiPost("/api/help/request", {
          location_lat: loc.lat,
          location_lon: loc.lon,
          problem_type: selected.service_type,
          severity: selected.severity,
          description: `${selected.label} reported via app`,
        });
        setResult({ kind: "help", data });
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

  return (
    <div className="flex-1 flex flex-col bg-white overflow-hidden">
      <div className="flex items-center justify-between px-4 py-4 border-b border-slate-100 shrink-0">
        <button onClick={onBack} className="w-8 h-8 flex items-center justify-center -ml-1">
          <ArrowLeft className="w-5 h-5 text-slate-900" />
        </button>
        <h1 className="text-base font-bold text-slate-900">Get Help</h1>
        <button onClick={onOpenSOS} className="bg-red-500 text-white text-xs font-bold px-3 py-1.5 rounded-full">SOS</button>
      </div>

      <div className="flex-1 overflow-y-auto px-4 pt-4">
        {result ? (
          <div className="pb-6">
            {result.kind === "help" ? (
              result.data.matched_provider ? (
                <div className="bg-slate-50 rounded-2xl p-4">
                  <p className="text-sm font-bold text-slate-900 mb-1">Nearest listed help</p>
                  <p className="text-xs text-slate-600 mb-3">{result.data.contact_note}</p>
                  <div className="flex flex-col gap-2">
                    {[result.data.matched_provider, ...(result.data.alternatives || [])].map((p) => <ProviderRow key={p.id} provider={p} />)}
                  </div>
                  {/* If we widened the search or crossed service categories to find
                      anyone, say it plainly. "Request matched" alone would imply we
                      found exactly what was asked for. */}
                  {result.data.match && result.data.match.exact_type_match === false && (
                    <p className="text-[11px] text-amber-700 mt-2 leading-snug">
                      No {result.data.match.requested_type} provider is listed nearby.
                      This is the closest {result.data.match.service_type} provider
                      {result.data.match.radius_km ? ` within ${result.data.match.radius_km} km` : ""}.
                    </p>
                  )}
                  <p className="text-[11px] text-slate-500 mt-2">{result.data.all_nearby_count} provider(s) nearby in total.</p>
                </div>
              ) : (
                <div className="bg-amber-50 rounded-2xl p-4">
                  <p className="text-sm font-bold text-amber-700 mb-1">No provider matched automatically</p>
                  <p className="text-xs text-amber-700">{result.data.message}</p>
                </div>
              )
            ) : (
              <div className="bg-emerald-50 rounded-2xl p-4">
                <div className="flex items-center gap-2 mb-1">
                  <CheckCircle2 className="w-5 h-5 text-emerald-600" />
                  <p className="text-sm font-bold text-emerald-700">Report submitted</p>
                </div>
                <p className="text-xs text-emerald-700">Thanks — this helps other travelers on {journey.from} → {journey.to}.</p>
              </div>
            )}
            {result.kind === "help" && <EmergencyNumbers numbers={result.data.emergency_numbers} />}
            {result.kind === "help" && location?.approximate && (
              <p className="text-[11px] text-amber-700 mt-2">Your location was unavailable, so distances are from Almora town.</p>
            )}
            <button onClick={reset} className="w-full border border-slate-200 text-slate-700 font-semibold py-3 rounded-full mt-4">
              Send another request
            </button>
          </div>
        ) : (
          <>
            <p className="text-sm text-slate-500 mb-3">What do you need help with?</p>
            <div className="grid grid-cols-3 gap-2.5">
              {HELP_CATEGORIES.map((c, i) => (
                <button
                  key={i}
                  onClick={() => setSelected(c)}
                  className={`flex flex-col items-center gap-2 rounded-2xl p-3 border ${selected?.label === c.label ? "border-emerald-400 ring-2 ring-emerald-100" : "border-slate-100"}`}
                >
                  <span className={`w-9 h-9 rounded-full flex items-center justify-center ${c.tone}`}>
                    <c.icon className="w-4 h-4" />
                  </span>
                  <span className="text-[10px] font-semibold text-slate-700 text-center leading-tight">{c.label}</span>
                </button>
              ))}
            </div>

            <div className="mt-5">
              <p className="text-sm font-bold text-slate-900 mb-2">Your Location</p>
              <div className="bg-slate-50 rounded-2xl p-3.5 flex items-start gap-2.5">
                <MapPin className="w-4 h-4 text-emerald-500 mt-0.5" />
                <div>
                  {location ? (
                    <>
                      <p className="text-sm font-bold text-slate-900">{location.approximate ? "Approximate location" : "Current location"}</p>
                      <p className="text-[10px] text-slate-400 font-mono mt-1">Lat {location.lat.toFixed(4)}, Long {location.lon.toFixed(4)}</p>
                      {location.approximate && <p className="text-[10px] text-amber-600 mt-0.5">Location permission unavailable — using Almora town as a placeholder.</p>}
                    </>
                  ) : (
                    <p className="text-xs text-slate-400">Getting your location…</p>
                  )}
                </div>
              </div>
            </div>

            <ErrorNote message={error} />

            <button
              onClick={handleSend}
              disabled={!selected || submitting}
              className="w-full bg-red-500 disabled:bg-slate-200 disabled:text-slate-400 text-white font-bold py-3.5 rounded-full mt-6 flex items-center justify-center gap-2"
            >
              {submitting && <Loader2 className="w-4 h-4 animate-spin" />}
              {submitting ? "Searching…" : selected?.kind === "report" ? "Send Report" : "Find Help"}
            </button>
            <p className="text-center text-[11px] text-slate-400 mt-2 mb-6">PahadLink lists nearby help. It does not contact anyone for you. Your request, including the location above, is saved so we can test the beta.</p>
          </>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// SOS screen — press & hold, then POST /api/help/request (severity 5, medical)
// ---------------------------------------------------------------------------

function SOSScreen({ onBack }) {
  const [holding, setHolding] = useState(false);
  const [progress, setProgress] = useState(0);
  const [sent, setSent] = useState(false);
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const rafRef = useRef(null);
  const startRef = useRef(0);

  const HOLD_MS = 3000;

  async function triggerEmergency() {
    setSending(true);
    setError(null);
    try {
      const loc = await getLocation();
      const data = await apiPost("/api/help/request", {
        location_lat: loc.lat,
        location_lon: loc.lon,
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
      triggerEmergency();
      return;
    }
    rafRef.current = requestAnimationFrame(step);
  };

  const start = () => {
    if (sent) return;
    setHolding(true);
    startRef.current = 0;
    rafRef.current = requestAnimationFrame(step);
  };
  const stop = () => {
    if (sent) return;
    setHolding(false);
    setProgress(0);
    startRef.current = 0;
    if (rafRef.current) cancelAnimationFrame(rafRef.current);
  };

  useEffect(() => () => rafRef.current && cancelAnimationFrame(rafRef.current), []);

  const r = 46;
  const c = 2 * Math.PI * r;

  return (
    <div className="flex-1 flex flex-col bg-slate-950">
      <div className="flex items-center justify-between px-4 py-4 shrink-0">
        <button onClick={onBack} className="w-8 h-8 flex items-center justify-center -ml-1">
          <ArrowLeft className="w-5 h-5 text-white" />
        </button>
        <h1 className="text-base font-bold text-white">Emergency SOS</h1>
        <div className="w-8 h-8" />
      </div>

      <div className="flex-1 flex flex-col items-center justify-center px-8 text-center">
        {sent ? (
          <>
            {sending ? (
              <>
                <Loader2 className="w-12 h-12 text-white animate-spin mb-4" />
                {/* This only looks up a list. It must not read as an alert on its way to someone. */}
                <p className="text-slate-300 text-sm">Looking up nearby help. Don't wait for this: call now.</p>
                <EmergencyNumbers />
              </>
            ) : error ? (
              <>
                <AlertTriangle className="w-14 h-14 text-amber-400 mb-4" />
                <h2 className="text-white text-lg font-bold">Couldn't look up help — call now</h2>
                <EmergencyNumbers />
                <p className="text-slate-400 text-sm mt-2">{error}</p>
                <button onClick={triggerEmergency} className="mt-6 bg-white/10 text-white font-semibold px-6 py-3 rounded-full">Try again</button>
              </>
            ) : (
              <>
                {/* Nothing here reaches a responder, so it must never read as "help is coming". */}
                <Phone className="w-12 h-12 text-red-400 mb-3" />
                <h2 className="text-white text-xl font-bold">Call now — nobody has been contacted</h2>
                <EmergencyNumbers numbers={result?.data?.emergency_numbers} />
                {result?.data?.matched_provider ? (
                  <>
                    <p className="text-slate-300 text-xs mt-4 mb-2">Nearest listed help:</p>
                    <div className="w-full text-left"><ProviderRow provider={result.data.matched_provider} /></div>
                    {/* In an emergency it matters a great deal whether the person
                        coming is a medic or a mechanic. Never blur that. */}
                    {result.data.match && result.data.match.exact_type_match === false && (
                      <p className="text-amber-400 text-xs mt-2 max-w-xs">
                        This is a {result.data.match.service_type} provider, not
                        {" "}{result.data.match.requested_type}. No{" "}
                        {result.data.match.requested_type} provider is listed nearby.
                      </p>
                    )}
                  </>
                ) : (
                  <p className="text-slate-400 text-sm mt-2">
                    {result?.data?.message || "No provider is listed nearby."}
                  </p>
                )}
                {result?.approximate && <p className="text-amber-400 text-xs mt-2">Your location was unavailable. The distance above is from Almora town: tell the operator where you really are.</p>}
              </>
            )}
            <button onClick={onBack} className="mt-8 bg-white/10 text-white font-semibold px-6 py-3 rounded-full">Close</button>
          </>
        ) : (
          <>
            <p className="text-slate-400 text-xs mb-6">Press &amp; hold the button for 3 seconds</p>
            <button
              onMouseDown={start} onMouseUp={stop} onMouseLeave={stop}
              onTouchStart={start} onTouchEnd={stop}
              className="relative w-32 h-32 flex items-center justify-center select-none"
            >
              {holding && <span className="absolute inset-0 rounded-full bg-red-500 animate-ping opacity-30" />}
              <svg width="128" height="128" viewBox="0 0 100 100" className="absolute -rotate-90">
                <circle cx="50" cy="50" r={r} fill="none" stroke="#3f1d1d" strokeWidth="5" />
                <circle cx="50" cy="50" r={r} fill="none" stroke="#ef4444" strokeWidth="5" strokeDasharray={c} strokeDashoffset={c - (progress / 100) * c} strokeLinecap="round" />
              </svg>
              <span className="relative w-20 h-20 rounded-full bg-red-500 flex items-center justify-center text-white font-extrabold text-lg">SOS</span>
            </button>
            <p className="text-slate-500 text-[11px] mt-6">Release to cancel</p>
            <p className="text-amber-400 text-xs mt-6">Experimental: this lists nearby help. It does not alert anyone.</p>
            <p className="text-slate-300 text-xs mt-3">In danger? Call directly:</p>
            <EmergencyNumbers />
          </>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Placeholder tabs
// ---------------------------------------------------------------------------

function PlaceholderScreen({ title, icon: Icon }) {
  return (
    <div className="flex-1 flex flex-col items-center justify-center bg-slate-50 px-8 text-center">
      <Icon className="w-10 h-10 text-slate-300 mb-3" />
      <p className="text-sm font-semibold text-slate-400">{title}</p>
      <p className="text-xs text-slate-300 mt-1">Coming soon</p>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Beta access
// ---------------------------------------------------------------------------

function BetaGate({ onUnlocked }) {
  const [code, setCode] = useState("");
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
    <div className="flex-1 overflow-y-auto flex flex-col justify-center px-6 py-8 bg-white">
      <h1 className="text-xl font-extrabold text-slate-900">PahadLink beta</h1>
      <p className="text-sm text-slate-600 mt-1">Enter the access code you were given.</p>
      <form onSubmit={submit} className="mt-4">
        <label className="text-xs text-slate-600" htmlFor="beta-code">Access code</label>
        <input id="beta-code" type="password" autoComplete="off" value={code} onChange={(e) => setCode(e.target.value)}
          className="w-full border border-slate-300 rounded-xl px-3 py-3 text-sm mt-1" />
        <ErrorNote message={error} />
        <button disabled={!code.trim() || checking}
          className="w-full bg-emerald-600 disabled:bg-slate-200 disabled:text-slate-500 text-white font-bold py-3 rounded-full mt-3">
          {checking ? "Checking…" : "Continue"}
        </button>
      </form>
      <p className="text-xs text-slate-600 mt-6">
        This is a test version with missing data and unproven risk estimates. Don't rely on it for travel
        decisions. It cannot alert anyone in an emergency. Call:
      </p>
      <EmergencyNumbers />
    </div>
  );
}

// ---------------------------------------------------------------------------
// App shell
// ---------------------------------------------------------------------------

const REFRESH_AFTER_MS = 10 * 60 * 1000;

export default function PahadLinkApp() {
  const [started, setStarted] = useState(false);
  const [tab, setTab] = useState("home");
  const [pushed, setPushed] = useState(null); // 'transit' | 'help' | 'sos' | null
  const [journey, setJourney] = useState({ from: "Almora", to: "Dwarahat" });
  const [locked, setLocked] = useState(false);
  const [loadId, setLoadId] = useState(0);      // changing it makes the main screens load again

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

  let content;
  if (locked) {
    content = <BetaGate onUnlocked={() => { setLocked(false); setLoadId((n) => n + 1); }} />;
  } else if (!started) {
    content = <OnboardingScreen onStart={() => setStarted(true)} onLogin={() => setStarted(true)} />;
  } else if (pushed === "transit") {
    content = <TransitDetailScreen key={loadId} onBack={() => setPushed(null)} journey={journey} />;
  } else if (pushed === "help") {
    content = <GetHelpScreen onBack={() => setPushed(null)} onOpenSOS={() => setPushed("sos")} journey={journey} />;
  } else if (pushed === "sos") {
    content = <SOSScreen onBack={() => setPushed(null)} />;
  } else if (tab === "home") {
    content = (
      <HomeScreen
        key={loadId}
        journey={journey}
        setJourney={setJourney}
        onOpenTransit={() => setPushed("transit")}
        onOpenHelp={() => setPushed("help")}
        onOpenSOS={() => setPushed("sos")}
        onGoMap={() => setTab("map")}
      />
    );
  } else if (tab === "map") {
    content = <LiveMapScreen key={loadId} onBack={() => setTab("home")} onOpenTransit={() => setPushed("transit")} journey={journey} />;
  } else if (tab === "bookings") {
    content = <PlaceholderScreen title="Your Bookings" icon={Calendar} />;
  } else {
    content = <PlaceholderScreen title="Your Profile" icon={CircleUserRound} />;
  }

  const showBottomNav = started && !pushed && !locked;

  return (
    <div className="min-h-screen w-full flex items-center justify-center bg-slate-100 py-8">
      <div
        className="relative flex flex-col w-full bg-white overflow-hidden"
        style={{ maxWidth: 390, height: 820, borderRadius: 44, boxShadow: "0 30px 60px -20px rgba(15,23,42,0.35), 0 0 0 10px #0f172a" }}
      >
        <DemoBanner key={loadId} apiGet={apiGet} />
        {content}
        {showBottomNav && <BottomNav active={tab} onChange={setTab} />}
      </div>
    </div>
  );
}
