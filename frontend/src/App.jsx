import React, { useState, useRef, useEffect } from "react";
import {
  Menu, Bell, ArrowLeft, MapPin, CloudRain, Cloud, AlertTriangle, Wifi,
  Star, Phone, Navigation, Layers, Compass, Wrench, Fuel, BatteryWarning,
  CarFront, HeartPulse, Construction, MessageCircle, ShieldAlert, TrendingUp,
  Radio, Plus, SlidersHorizontal, RefreshCw, ChevronRight, Locate, Mountain,
  Bus, Home as HomeIcon, Map as MapIcon, Calendar, CircleUserRound,
  ArrowLeftRight, Circle, CheckCircle2, Info, X
} from "lucide-react";

// ---------------------------------------------------------------------------
// Small shared bits
// ---------------------------------------------------------------------------

function RiskPill({ level }) {
  const map = {
    Low: "bg-emerald-50 text-emerald-600",
    Moderate: "bg-amber-50 text-amber-600",
    High: "bg-red-50 text-red-600",
  };
  return (
    <span className={`text-[11px] font-bold px-2.5 py-1 rounded-full whitespace-nowrap ${map[level]}`}>
      {level} Risk
    </span>
  );
}

function ConfidenceRing({ pct, size = 56, label = "Confidence" }) {
  const r = 20;
  const c = 2 * Math.PI * r;
  const off = c - (pct / 100) * c;
  return (
    <div className="flex flex-col items-center" style={{ width: size }}>
      <svg width={size} height={size} viewBox="0 0 48 48" className="-rotate-90">
        <circle cx="24" cy="24" r={r} fill="none" stroke="#E2E8F0" strokeWidth="4" />
        <circle
          cx="24" cy="24" r={r} fill="none" stroke="#16A34A" strokeWidth="4"
          strokeDasharray={c} strokeDashoffset={off} strokeLinecap="round"
        />
      </svg>
      <span className="text-sm font-bold text-slate-900 -mt-8">{pct}%</span>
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
          <button
            key={it.id}
            onClick={() => onChange(it.id)}
            className="flex flex-col items-center gap-1 px-2 py-1"
          >
            <Icon
              className={`w-5 h-5 ${isActive ? "text-emerald-600" : "text-slate-400"}`}
              strokeWidth={isActive ? 2.5 : 2}
            />
            <span className={`text-[10px] font-medium ${isActive ? "text-emerald-600" : "text-slate-400"}`}>
              {it.label}
            </span>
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

// ---------------------------------------------------------------------------
// Onboarding screen
// ---------------------------------------------------------------------------

function OnboardingScreen({ onStart, onLogin }) {
  return (
    <div className="relative flex-1 flex flex-col overflow-hidden bg-slate-950">
      {/* backdrop: layered mountain silhouettes, code-drawn (no stock photo) */}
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
        {/* winding road */}
        <path d="M60,850 C120,720 40,650 130,560 C210,480 150,430 220,360" fill="none" stroke="#2a3441" strokeWidth="22" strokeLinecap="round" />
        <path d="M60,850 C120,720 40,650 130,560 C210,480 150,430 220,360" fill="none" stroke="#4b5563" strokeWidth="2" strokeDasharray="10 10" />
      </svg>
      <div className="absolute inset-0 bg-gradient-to-t from-slate-950 via-slate-950/40 to-transparent" />

      <div className="relative flex items-center justify-end px-5 pt-4">
        <span className="text-[11px] font-semibold text-white bg-white/10 backdrop-blur px-2.5 py-1 rounded-full">
          EN
        </span>
      </div>

      <div className="relative flex-1 flex flex-col items-center justify-center px-8 text-center">
        <div className="w-24 h-24 rounded-full bg-white/10 backdrop-blur flex items-center justify-center mb-5 ring-1 ring-white/20">
          <Mountain className="w-11 h-11 text-emerald-400" strokeWidth={2.2} />
        </div>
        <h1 className="text-4xl font-extrabold text-white tracking-tight">PahadLink</h1>
        <p className="text-slate-300 text-sm mt-2 italic">Your Journey. Our Responsibility.</p>
      </div>

      <div className="relative px-6 pb-3 flex flex-col gap-3">
        <button
          onClick={onStart}
          className="w-full bg-emerald-500 hover:bg-emerald-600 text-white font-semibold py-3.5 rounded-full shadow-lg shadow-emerald-900/40 transition-colors"
        >
          Get Started
        </button>
        <button
          onClick={onLogin}
          className="w-full border border-white/30 text-white font-semibold py-3.5 rounded-full"
        >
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
// Home screen
// ---------------------------------------------------------------------------

function ActionTile({ icon: Icon, label, sub, tone, badge, onClick }) {
  const tones = {
    emerald: "bg-emerald-50 text-emerald-600",
    sky: "bg-sky-50 text-sky-600",
    red: "bg-red-50 text-red-600",
  };
  const labelTone = {
    emerald: "text-emerald-700",
    sky: "text-sky-700",
    red: "text-red-700",
  };
  return (
    <button onClick={onClick} className={`relative flex-1 rounded-2xl p-3.5 flex flex-col items-center gap-1.5 ${tones[tone]}`}>
      {badge && (
        <span className="absolute top-2 right-2 bg-red-500 text-white text-[9px] font-bold px-1.5 py-0.5 rounded-full">
          {badge}
        </span>
      )}
      <Icon className="w-5 h-5" strokeWidth={2.2} />
      <span className={`text-sm font-bold ${labelTone[tone]}`}>{label}</span>
      <span className="text-[11px] text-slate-500">{sub}</span>
    </button>
  );
}

function SectionHeader({ title, onViewAll }) {
  return (
    <div className="flex items-center justify-between mb-2.5">
      <h2 className="text-[15px] font-bold text-slate-900">{title}</h2>
      {onViewAll && (
        <button onClick={onViewAll} className="text-xs font-semibold text-emerald-600">
          View All
        </button>
      )}
    </div>
  );
}

function HomeScreen({ onOpenTransit, onOpenHelp, onOpenSOS, onGoMap, journey, setJourney }) {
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
          <h1 className="text-white text-xl font-bold">Namaste, Arjun 👋</h1>
          <p className="text-slate-400 text-sm mt-0.5">Where do you want to go today?</p>
        </div>
      </div>

      <div className="px-4 -mt-10">
        {/* From/To card */}
        <div className="bg-white rounded-2xl shadow-md shadow-slate-200 p-4 flex items-center gap-3">
          <div className="flex-1">
            <div className="flex items-center gap-2 pb-2.5 mb-2.5 border-b border-slate-100">
              <MapPin className="w-4 h-4 text-emerald-500 shrink-0" />
              <div>
                <p className="text-[11px] text-slate-400 leading-none mb-1">From</p>
                <p className="text-sm font-bold text-slate-900 leading-none">{journey.from}</p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <MapPin className="w-4 h-4 text-red-500 shrink-0" />
              <div>
                <p className="text-[11px] text-slate-400 leading-none mb-1">To</p>
                <p className="text-sm font-bold text-slate-900 leading-none">{journey.to}</p>
              </div>
            </div>
          </div>
          <button
            onClick={() => setJourney({ from: journey.to, to: journey.from })}
            className="w-10 h-10 rounded-full bg-emerald-500 flex items-center justify-center shrink-0"
          >
            <ArrowLeftRight className="w-4 h-4 text-white" />
          </button>
        </div>

        {/* Quick actions */}
        <div className="flex gap-3 mt-3">
          <ActionTile icon={Navigation} label="GO" sub="Plan Journey" tone="emerald" onClick={onOpenTransit} />
          <ActionTile icon={Cloud} label="KNOW" sub="Live Updates" tone="sky" onClick={onGoMap} />
          <ActionTile icon={ShieldAlert} label="HELP" sub="Get Assistance" tone="red" badge="SOS" onClick={onOpenHelp} />
        </div>

        {/* Live around you */}
        <div className="mt-5">
          <SectionHeader title="Live Around You" />
          <div className="grid grid-cols-3 gap-2.5">
            <div className="bg-white rounded-xl p-3 shadow-sm shadow-slate-200">
              <CloudRain className="w-4 h-4 text-sky-500 mb-2" />
              <p className="text-[11px] text-slate-400">Weather</p>
              <p className="text-sm font-bold text-slate-900">18°C</p>
              <p className="text-[10px] text-slate-400">Light Rain</p>
            </div>
            <div className="bg-white rounded-xl p-3 shadow-sm shadow-slate-200">
              <AlertTriangle className="w-4 h-4 text-amber-500 mb-2" />
              <p className="text-[11px] text-slate-400">Road Condition</p>
              <p className="text-sm font-bold text-amber-600 leading-tight">Moderate Risk</p>
              <p className="text-[10px] text-amber-600">Proceed with Caution</p>
            </div>
            <div className="bg-white rounded-xl p-3 shadow-sm shadow-slate-200">
              <Wifi className="w-4 h-4 text-emerald-500 mb-2" />
              <p className="text-[11px] text-slate-400">Connectivity</p>
              <p className="text-sm font-bold text-emerald-600">Good</p>
              <p className="text-[10px] text-slate-400">4G</p>
            </div>
          </div>
        </div>

        {/* Upcoming transport */}
        <div className="mt-5">
          <SectionHeader title="Upcoming Transport" />
          <button onClick={onOpenTransit} className="w-full text-left bg-white rounded-2xl p-4 shadow-sm shadow-slate-200">
            <div className="flex items-center gap-2 mb-3">
              <Bus className="w-4 h-4 text-slate-700" />
              <span className="text-sm font-bold text-slate-900 flex-1">Next Bus to Dwarahat</span>
              <span className="text-[10px] font-bold text-emerald-600 bg-emerald-50 px-2 py-0.5 rounded-full">LIVE</span>
            </div>
            <p className="text-xs text-slate-500 mb-3">Bus #102 (Almora – Dwarahat)</p>
            <div className="flex items-center justify-between">
              <div>
                <p className="text-[11px] text-slate-400">Estimated Arrival</p>
                <p className="text-xl font-bold text-slate-900">08:16 AM</p>
                <p className="text-[11px] text-slate-400">(12 minutes remaining)</p>
              </div>
              <ConfidenceRing pct={85} />
            </div>
          </button>
        </div>

        {/* Why PahadLink */}
        <div className="mt-5 bg-slate-900 rounded-2xl p-4">
          <h2 className="text-white font-bold text-[15px] mb-3">Why PahadLink?</h2>
          <div className="grid grid-cols-2 gap-3.5">
            {[
              { icon: TrendingUp, tone: "text-emerald-400", title: "Smart Predictions", body: "Accurate timing for buses & shared vehicles using AI." },
              { icon: ShieldAlert, tone: "text-sky-400", title: "Live Safety Updates", body: "Real-time alerts about weather, hazards & road conditions." },
              { icon: HeartPulse, tone: "text-red-400", title: "Help When Needed", body: "Connect with verified local helpers quickly." },
              { icon: Radio, tone: "text-violet-400", title: "Works Offline", body: "Store-and-forward keeps you connected." },
            ].map((f, i) => (
              <div key={i}>
                <f.icon className={`w-4 h-4 mb-1.5 ${f.tone}`} />
                <p className="text-xs font-bold text-white leading-tight">{f.title}</p>
                <p className="text-[10px] text-slate-400 leading-snug mt-0.5">{f.body}</p>
              </div>
            ))}
          </div>
        </div>

        {/* Popular routes */}
        <div className="mt-5">
          <SectionHeader title="Popular Routes" onViewAll={() => {}} />
          <div className="bg-white rounded-2xl shadow-sm shadow-slate-200 divide-y divide-slate-100">
            {[
              { r: "Almora → Dwarahat", sub: "2h 15m · 38 km", risk: "Moderate" },
              { r: "Almora → Bageshwar", sub: "3h 10m · 85 km", risk: "Low" },
              { r: "Almora → Pithoragarh", sub: "5h 20m · 150 km", risk: "High" },
            ].map((row, i) => (
              <div key={i} className="flex items-center justify-between px-4 py-3">
                <div>
                  <p className="text-sm font-bold text-slate-900">{row.r}</p>
                  <p className="text-[11px] text-slate-400">{row.sub}</p>
                </div>
                <RiskPill level={row.risk} />
              </div>
            ))}
          </div>
        </div>

        {/* Quick actions grid */}
        <div className="mt-5">
          <SectionHeader title="Quick Actions" />
          <div className="grid grid-cols-2 gap-2.5">
            {[
              { icon: CarFront, tone: "text-emerald-600", label: "Book Shared Taxi" },
              { icon: Bus, tone: "text-sky-600", label: "Check Bus Timing" },
              { icon: AlertTriangle, tone: "text-amber-600", label: "Report Incident" },
              { icon: Radio, tone: "text-violet-600", label: "My Journey" },
            ].map((qa, i) => (
              <button key={i} className="bg-white rounded-xl p-3 flex flex-col items-center gap-1.5 shadow-sm shadow-slate-200">
                <qa.icon className={`w-5 h-5 ${qa.tone}`} />
                <span className="text-[11px] font-semibold text-slate-700 text-center leading-tight">{qa.label}</span>
              </button>
            ))}
          </div>
        </div>

        {/* Emergency SOS */}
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

// ---------------------------------------------------------------------------
// Live Map screen
// ---------------------------------------------------------------------------

function LiveMapScreen({ onBack, onOpenTransit }) {
  const [tab, setTab] = useState("Map");
  return (
    <div className="flex-1 flex flex-col bg-white overflow-hidden">
      <LightHeader title="Live Map" onBack={onBack} right={<SlidersHorizontal className="w-4.5 h-4.5 text-slate-700" />} />
      <div className="flex items-center gap-5 px-4 pt-3 border-b border-slate-100 shrink-0">
        {["Map", "Hazards", "Traffic", "Transit"].map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`text-sm pb-2.5 font-semibold ${tab === t ? "text-emerald-600 border-b-2 border-emerald-500" : "text-slate-400"}`}
          >
            {t}
          </button>
        ))}
      </div>

      <div className="flex-1 overflow-y-auto">
        <div className="relative h-52 bg-emerald-50 m-4 mb-3 rounded-2xl overflow-hidden">
          <svg className="absolute inset-0 w-full h-full" viewBox="0 0 300 200" preserveAspectRatio="none">
            <rect width="300" height="200" fill="#eef6ee" />
            <path d="M20,180 C60,140 40,100 90,80 C140,60 160,40 220,20" fill="none" stroke="#22c55e" strokeWidth="4" />
            <path d="M90,80 C120,90 140,110 160,120" fill="none" stroke="#f59e0b" strokeWidth="4" />
            <path d="M160,120 C190,140 200,160 210,175" fill="none" stroke="#ef4444" strokeWidth="4" />
          </svg>
          <button onClick={onOpenTransit} className="absolute left-[26%] top-[36%] flex flex-col items-center">
            <span className="w-7 h-7 rounded-full bg-slate-900 flex items-center justify-center shadow">
              <Bus className="w-3.5 h-3.5 text-white" />
            </span>
          </button>
          <span className="absolute left-[50%] top-[54%] flex items-center justify-center">
            <AlertTriangle className="w-5 h-5 text-amber-500 drop-shadow" fill="white" />
          </span>
          <span className="absolute right-[16%] top-[8%] flex flex-col items-center">
            <MapPin className="w-6 h-6 text-red-500" fill="white" />
          </span>
          <div className="absolute right-2.5 top-2.5 flex flex-col gap-1.5">
            {[Locate, Layers, Compass].map((Icon, i) => (
              <span key={i} className="w-7 h-7 rounded-full bg-white shadow flex items-center justify-center">
                <Icon className="w-3.5 h-3.5 text-slate-600" />
              </span>
            ))}
          </div>
        </div>

        <div className="px-4">
          <div className="bg-white border border-slate-100 rounded-2xl p-3.5 shadow-sm shadow-slate-100">
            <div className="flex items-center justify-between mb-2.5">
              <span className="text-sm font-bold text-slate-900">Map Layers</span>
              <ChevronRight className="w-4 h-4 text-slate-400 rotate-90" />
            </div>
            <div className="flex justify-between">
              {[
                { icon: CloudRain, label: "Weather" },
                { icon: Mountain, label: "Landslide" },
                { icon: Construction, label: "Road Block" },
                { icon: AlertTriangle, label: "Accident" },
                { icon: MessageCircle, label: "More" },
              ].map((l, i) => (
                <div key={i} className="flex flex-col items-center gap-1">
                  <span className="w-9 h-9 rounded-full bg-slate-50 flex items-center justify-center">
                    <l.icon className="w-4 h-4 text-slate-600" />
                  </span>
                  <span className="text-[9px] text-slate-500">{l.label}</span>
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="px-4 mt-4 pb-6">
          <SectionHeader title="Active Alerts in Area" onViewAll={() => {}} />
          <div className="flex flex-col gap-2.5">
            <AlertRow tone="red" icon={AlertTriangle} title="Landslide Reported" time="20 min ago"
              body="Near Jageshwar Road" extra="2 km ahead" riskLevel="High" />
            <AlertRow tone="amber" icon={AlertTriangle} title="Heavy Rainfall" time="45 min ago"
              body="In Almora District" riskLevel="Moderate" />
            <AlertRow tone="sky" icon={Info} title="Road Work" time="1 hr ago"
              body="Near Kosi" extra="Minor Delay Possible" />
          </div>
        </div>
      </div>
    </div>
  );
}

function AlertRow({ tone, icon: Icon, title, time, body, extra, riskLevel }) {
  const border = { red: "border-red-500", amber: "border-amber-500", sky: "border-sky-500" }[tone];
  const iconTone = { red: "text-red-500", amber: "text-amber-500", sky: "text-sky-500" }[tone];
  const riskTone = { High: "text-red-600", Moderate: "text-amber-600" }[riskLevel] || "text-slate-400";
  return (
    <div className={`bg-white rounded-xl border-l-4 ${border} shadow-sm shadow-slate-100 p-3.5`}>
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-start gap-2">
          <Icon className={`w-4 h-4 mt-0.5 ${iconTone}`} />
          <div>
            <p className="text-sm font-bold text-slate-900 leading-tight">{title}</p>
            <p className="text-xs text-slate-500 mt-0.5">{body}</p>
          </div>
        </div>
        <span className="text-[10px] text-slate-400 whitespace-nowrap">{time}</span>
      </div>
      {extra && (
        <p className="text-[11px] text-slate-500 mt-1.5 ml-6">
          {extra}{riskLevel && <> · <span className={`font-bold ${riskTone}`}>{riskLevel} Risk</span></>}
        </p>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Transit Details screen
// ---------------------------------------------------------------------------

function TransitDetailScreen({ onBack }) {
  const stops = [
    { name: "Almora Bus Stand", time: "08:00 AM", state: "done" },
    { name: "Someshwar", time: "08:28 AM", state: "current" },
    { name: "Kosi", time: "08:45 AM", state: "upcoming" },
    { name: "Dwarahat", time: "09:05 AM", state: "upcoming" },
  ];
  return (
    <div className="flex-1 flex flex-col bg-white overflow-hidden">
      <LightHeader title="Transit Details" onBack={onBack} right={<Bell className="w-4.5 h-4.5 text-slate-700" />} />
      <div className="flex-1 overflow-y-auto">
        <div className="relative h-40 bg-emerald-50 mx-4 mt-4 rounded-2xl overflow-hidden">
          <svg className="absolute inset-0 w-full h-full" viewBox="0 0 300 150" preserveAspectRatio="none">
            <rect width="300" height="150" fill="#eef6ee" />
            <path d="M40,30 C90,50 100,90 160,100 C200,108 220,120 250,130" fill="none" stroke="#3b82f6" strokeWidth="4" />
          </svg>
          <div className="absolute left-[10%] top-[14%] flex flex-col items-center">
            <span className="w-7 h-7 rounded-full bg-slate-900 flex items-center justify-center shadow">
              <Bus className="w-3.5 h-3.5 text-white" />
            </span>
            <span className="text-[10px] font-semibold text-slate-700 bg-white/80 px-1.5 rounded mt-1">Almora</span>
          </div>
          <div className="absolute right-[12%] bottom-[10%] flex flex-col items-center">
            <MapPin className="w-6 h-6 text-red-500" fill="white" />
            <span className="text-[10px] font-semibold text-slate-700 bg-white/80 px-1.5 rounded mt-0.5">Dwarahat</span>
          </div>
          <div className="absolute left-[34%] top-[10%] bg-white rounded-lg shadow px-2.5 py-1.5">
            <p className="text-[11px] font-bold text-slate-900">Bus #102</p>
            <p className="text-[10px] text-slate-500">4.3 km away</p>
          </div>
        </div>

        <div className="px-4 mt-4">
          <div className="flex items-center justify-between mb-3">
            <div>
              <p className="text-base font-bold text-slate-900">Bus #102</p>
              <p className="text-xs text-slate-500">Almora → Dwarahat</p>
            </div>
            <span className="text-[10px] font-bold text-emerald-600 bg-emerald-50 px-2 py-1 rounded-full">LIVE</span>
          </div>

          <div className="flex items-center justify-between bg-slate-50 rounded-2xl p-4">
            <div>
              <p className="text-[11px] text-slate-400">Scheduled Time</p>
              <p className="text-sm font-bold text-slate-900">08:00 AM</p>
              <p className="text-[11px] text-slate-400 mt-2.5">Estimated Arrival</p>
              <p className="text-lg font-bold text-emerald-600">08:16 AM</p>
              <p className="text-[11px] text-slate-400">(12 minutes remaining)</p>
            </div>
            <ConfidenceRing pct={85} label="On-time Confidence" size={64} />
          </div>

          <div className="mt-4">
            <p className="text-sm font-bold text-slate-900 mb-2">Current Status</p>
            <div className="flex items-center gap-2 text-slate-700">
              <Navigation className="w-4 h-4 text-emerald-500" />
              <p className="text-sm">Moving towards Someshwar</p>
            </div>
            <p className="text-xs text-slate-400 ml-6">4.3 km away from Almora</p>
            <div className="flex items-center gap-1.5 ml-6 mt-1">
              <RefreshCw className="w-3 h-3 text-slate-400" />
              <p className="text-[11px] text-slate-400 italic">Last Updated: 2 min ago</p>
            </div>
          </div>

          <div className="mt-5 pb-6">
            <p className="text-sm font-bold text-slate-900 mb-3">Stops</p>
            <div className="relative pl-2">
              <div className="absolute left-[7px] top-2 bottom-2 w-px bg-slate-200" />
              {stops.map((s, i) => (
                <div key={i} className="relative flex items-center justify-between py-2.5 pl-6">
                  <span
                    className={`absolute left-0 w-3.5 h-3.5 rounded-full ring-4 ring-white ${
                      s.state === "done" ? "bg-emerald-500" : s.state === "current" ? "bg-sky-500" : "bg-slate-300"
                    }`}
                  />
                  <span className={`text-sm ${s.state === "current" ? "font-bold text-slate-900" : "text-slate-600"}`}>
                    {s.name}
                  </span>
                  <div className="flex items-center gap-2">
                    <span className="text-xs text-slate-400">{s.time}</span>
                    <Plus className="w-3.5 h-3.5 text-slate-300" />
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Get Help screen
// ---------------------------------------------------------------------------

function GetHelpScreen({ onBack, onOpenSOS }) {
  const categories = [
    { icon: Wrench, tone: "text-emerald-600 bg-emerald-50", label: "Vehicle Breakdown" },
    { icon: Circle, tone: "text-violet-600 bg-violet-50", label: "Puncture" },
    { icon: Fuel, tone: "text-orange-600 bg-orange-50", label: "Fuel Delivery" },
    { icon: BatteryWarning, tone: "text-red-600 bg-red-50", label: "Battery Problems" },
    { icon: CarFront, tone: "text-red-600 bg-red-50", label: "Accident" },
    { icon: HeartPulse, tone: "text-red-600 bg-red-50", label: "Medical Emergency" },
    { icon: Construction, tone: "text-orange-600 bg-orange-50", label: "Road Blocked" },
    { icon: MessageCircle, tone: "text-slate-600 bg-slate-100", label: "Other Help" },
  ];
  const [selected, setSelected] = useState(null);

  return (
    <div className="flex-1 flex flex-col bg-white overflow-hidden">
      <div className="flex items-center justify-between px-4 py-4 border-b border-slate-100 shrink-0">
        <button onClick={onBack} className="w-8 h-8 flex items-center justify-center -ml-1">
          <ArrowLeft className="w-5 h-5 text-slate-900" />
        </button>
        <h1 className="text-base font-bold text-slate-900">Get Help</h1>
        <button onClick={onOpenSOS} className="bg-red-500 text-white text-xs font-bold px-3 py-1.5 rounded-full">
          SOS
        </button>
      </div>

      <div className="flex-1 overflow-y-auto px-4 pt-4">
        <p className="text-sm text-slate-500 mb-3">What do you need help with?</p>
        <div className="grid grid-cols-3 gap-2.5">
          {categories.map((c, i) => (
            <button
              key={i}
              onClick={() => setSelected(c.label)}
              className={`flex flex-col items-center gap-2 rounded-2xl p-3 border ${
                selected === c.label ? "border-emerald-400 ring-2 ring-emerald-100" : "border-slate-100"
              }`}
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
              <p className="text-sm font-bold text-slate-900">Near Someshwar, Almora</p>
              <p className="text-xs text-slate-500">Uttarakhand, India</p>
              <p className="text-[10px] text-slate-400 font-mono mt-1">Lat 29.5935, Long 79.6593</p>
            </div>
          </div>
        </div>

        <div className="mt-4">
          <p className="text-sm font-bold text-slate-900 mb-2">Nearest Help Available</p>
          <div className="bg-slate-50 rounded-2xl p-3.5 flex items-center gap-3">
            <span className="w-11 h-11 rounded-full bg-emerald-100 flex items-center justify-center shrink-0">
              <Wrench className="w-5 h-5 text-emerald-600" />
            </span>
            <div className="flex-1">
              <p className="text-sm font-bold text-slate-900">Rakesh Mechanic</p>
              <p className="text-xs text-slate-500">4.2 km away</p>
              <div className="flex items-center gap-1 mt-0.5">
                <Star className="w-3 h-3 text-amber-400" fill="#fbbf24" />
                <span className="text-[11px] text-slate-500">4.8 (128 trips)</span>
                <span className="text-[11px] text-slate-400 ml-1">· ETA: 18-22 min</span>
              </div>
            </div>
            <button className="w-9 h-9 rounded-full bg-emerald-500 flex items-center justify-center shrink-0">
              <Phone className="w-4 h-4 text-white" />
            </button>
          </div>
        </div>

        <button onClick={onOpenSOS} className="w-full bg-red-500 text-white font-bold py-3.5 rounded-full mt-6">
          Send Help Request
        </button>
        <p className="text-center text-[11px] text-slate-400 mt-2 mb-6">
          Your request will be shared with nearby helpers
        </p>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// SOS screen
// ---------------------------------------------------------------------------

function SOSScreen({ onBack }) {
  const [holding, setHolding] = useState(false);
  const [progress, setProgress] = useState(0);
  const [sent, setSent] = useState(false);
  const rafRef = useRef(null);
  const startRef = useRef(0);

  const HOLD_MS = 3000;

  const step = (ts) => {
    if (!startRef.current) startRef.current = ts;
    const pct = Math.min(100, ((ts - startRef.current) / HOLD_MS) * 100);
    setProgress(pct);
    if (pct >= 100) {
      setSent(true);
      setHolding(false);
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
            <CheckCircle2 className="w-16 h-16 text-emerald-400 mb-4" />
            <h2 className="text-white text-xl font-bold">Alert Sent</h2>
            <p className="text-slate-400 text-sm mt-2">
              Nearby helpers and your emergency contacts have been notified with your live location.
            </p>
            <button onClick={onBack} className="mt-8 bg-white/10 text-white font-semibold px-6 py-3 rounded-full">
              Back to Safety
            </button>
          </>
        ) : (
          <>
            <p className="text-slate-400 text-xs mb-6">Press &amp; hold the button for 3 seconds</p>
            <button
              onMouseDown={start}
              onMouseUp={stop}
              onMouseLeave={stop}
              onTouchStart={start}
              onTouchEnd={stop}
              className="relative w-32 h-32 flex items-center justify-center select-none"
            >
              {holding && (
                <span className="absolute inset-0 rounded-full bg-red-500 animate-ping opacity-30" />
              )}
              <svg width="128" height="128" viewBox="0 0 100 100" className="absolute -rotate-90">
                <circle cx="50" cy="50" r={r} fill="none" stroke="#3f1d1d" strokeWidth="5" />
                <circle
                  cx="50" cy="50" r={r} fill="none" stroke="#ef4444" strokeWidth="5"
                  strokeDasharray={c} strokeDashoffset={c - (progress / 100) * c} strokeLinecap="round"
                />
              </svg>
              <span className="relative w-20 h-20 rounded-full bg-red-500 flex items-center justify-center text-white font-extrabold text-lg">
                SOS
              </span>
            </button>
            <p className="text-slate-500 text-[11px] mt-6">Release to cancel</p>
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
// App shell
// ---------------------------------------------------------------------------

export default function PahadLinkApp() {
  const [started, setStarted] = useState(false);
  const [tab, setTab] = useState("home");
  const [pushed, setPushed] = useState(null); // 'transit' | 'help' | 'sos' | null
  const [journey, setJourney] = useState({ from: "Almora", to: "Dwarahat" });

  let content;
  if (!started) {
    content = <OnboardingScreen onStart={() => setStarted(true)} onLogin={() => setStarted(true)} />;
  } else if (pushed === "transit") {
    content = <TransitDetailScreen onBack={() => setPushed(null)} />;
  } else if (pushed === "help") {
    content = <GetHelpScreen onBack={() => setPushed(null)} onOpenSOS={() => setPushed("sos")} />;
  } else if (pushed === "sos") {
    content = <SOSScreen onBack={() => setPushed(null)} />;
  } else if (tab === "home") {
    content = (
      <HomeScreen
        journey={journey}
        setJourney={setJourney}
        onOpenTransit={() => setPushed("transit")}
        onOpenHelp={() => setPushed("help")}
        onOpenSOS={() => setPushed("sos")}
        onGoMap={() => setTab("map")}
      />
    );
  } else if (tab === "map") {
    content = <LiveMapScreen onBack={() => setTab("home")} onOpenTransit={() => setPushed("transit")} />;
  } else if (tab === "bookings") {
    content = <PlaceholderScreen title="Your Bookings" icon={Calendar} />;
  } else {
    content = <PlaceholderScreen title="Your Profile" icon={CircleUserRound} />;
  }

  const showBottomNav = started && !pushed;

  return (
    <div className="min-h-screen w-full flex items-center justify-center bg-slate-100 py-8">
      <div
        className="relative flex flex-col w-full bg-white overflow-hidden"
        style={{
          maxWidth: 390,
          height: 820,
          borderRadius: 44,
          boxShadow: "0 30px 60px -20px rgba(15,23,42,0.35), 0 0 0 10px #0f172a",
        }}
      >
        {content}
        {showBottomNav && <BottomNav active={tab} onChange={setTab} />}
      </div>
    </div>
  );
}