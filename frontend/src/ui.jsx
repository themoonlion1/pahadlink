import { useContext } from "react";
import { ArrowLeft } from "lucide-react";
import { Language, useText } from "./i18n.js";

// Small pieces used by several screens.

export function BackButton({ onBack, light = false }) {
  const t = useText();
  return (
    <button onClick={onBack} aria-label={t("Back")} className="w-11 h-11 flex items-center justify-center -ml-2 shrink-0">
      <ArrowLeft className={`w-5 h-5 ${light ? "text-white" : "text-slate-900"}`} />
    </button>
  );
}

export function LightHeader({ title, onBack, right }) {
  return (
    <div className="flex items-center justify-between px-4 py-2 border-b border-slate-100 bg-white shrink-0">
      <BackButton onBack={onBack} />
      <h1 className="text-base font-bold text-slate-900 text-center">{title}</h1>
      <div className="min-w-11 h-11 -mr-2 flex items-center justify-center">{right}</div>
    </div>
  );
}

export function ErrorNote({ message, onRetry }) {
  const t = useText();
  if (!message) return null;
  return (
    <div role="alert" className="bg-red-50 text-red-700 text-sm rounded-lg px-3 py-2 mt-2 mb-1">
      {t("That didn't work")}: {t(message).replace(/[.।]$/, "")}.
      {onRetry && <button onClick={onRetry} className="block font-bold underline min-h-11">{t("Try again")}</button>}
    </div>
  );
}

// PahadLink contacts nobody, so the numbers that do reach someone are always on screen.
export function EmergencyNumbers() {
  const t = useText();
  return (
    <div className="flex gap-2 mt-3 w-full">
      {[["112", "Police, fire, ambulance"], ["108", "Ambulance"]].map(([number, name]) => (
        <a key={number} href={`tel:${number}`} className="flex-1 bg-red-600 text-white rounded-xl px-3 py-2.5 text-center">
          <span className="block text-lg font-extrabold">{t("Call")} {number}</span>
          <span className="block text-xs">{t(name)}</span>
        </a>
      ))}
    </div>
  );
}

export function LanguageButton({ dark = false }) {
  const { language, toggle } = useContext(Language);
  return (
    <button onClick={toggle} lang={language === "hi" ? "en" : "hi"}
      className={`min-h-11 px-3.5 text-sm font-semibold rounded-full ${dark ? "text-white bg-white/10" : "text-slate-700 bg-slate-100"}`}>
      {language === "hi" ? "English" : "हिन्दी"}
    </button>
  );
}
