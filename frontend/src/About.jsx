import { useState } from "react";
import { Info } from "lucide-react";
import { apiPost } from "./api.js";
import { useText } from "./i18n.js";
import { EmergencyNumbers, ErrorNote, LanguageButton, LightHeader } from "./ui.jsx";

// What testers must know. Update the second line when a source is connected
// (backend/ingestion/sources.py), and its Hindi in i18n.js.
const NOTICE = [
  "PahadLink is experimental and may be wrong.",
  "Official warnings, road closures, landslide records and bus times are not connected yet.",
  "Risk information may be incomplete. Ask locally before you travel.",
  "This is not an emergency service. It cannot alert anyone. Call 112.",
];

export function BetaNotice() {
  const t = useText();
  return (
    <div className="bg-amber-50 border border-amber-300 text-amber-950 rounded-xl p-3.5">
      <p className="text-sm font-bold">{t("Beta: please read")}</p>
      <ul className="list-disc pl-5 mt-1 text-sm space-y-1">{NOTICE.map((line) => <li key={line}>{t(line)}</li>)}</ul>
    </div>
  );
}

// One line on the main screens; the whole notice is one tap away.
export function BetaStrip({ onOpen }) {
  const t = useText();
  return (
    <button onClick={onOpen} className="w-full text-left bg-amber-50 border border-amber-300 text-amber-950 rounded-xl px-3 py-2.5 mt-3 flex gap-2.5">
      <Info className="w-4 h-4 mt-0.5 shrink-0" />
      <span className="text-xs">{t("Experimental. Warnings and closures are not connected. Not an emergency service.")}{" "}
        <span className="font-bold underline">{t("Details and feedback")}</span></span>
    </button>
  );
}

const RATINGS = [["useful", "Yes"], ["partly", "Partly"], ["not_useful", "No"]];

function FeedbackForm() {
  const t = useText();
  const [rating, setRating] = useState(null);
  const [message, setMessage] = useState("");
  const [state, setState] = useState("writing");      // writing, sending, sent
  const [error, setError] = useState(null);

  async function send(e) {
    e.preventDefault();
    setState("sending");
    setError(null);
    try {
      await apiPost("/api/feedback", { message: message.trim(), rating, screen: "about" });
      setState("sent");
      setMessage("");
      setRating(null);
    } catch (err) {
      setError(err.message);
      setState("writing");
    }
  }

  if (state === "sent") {
    return (
      <div className="bg-emerald-50 rounded-xl p-3.5 text-sm text-emerald-800">
        {t("Thank you. Your feedback was saved.")}
        <button onClick={() => setState("writing")} className="block font-bold underline min-h-11">{t("Write another")}</button>
      </div>
    );
  }
  return (
    <form onSubmit={send}>
      <p id="rating-label" className="text-sm text-slate-700">{t("Was PahadLink useful?")}</p>
      <div role="group" aria-labelledby="rating-label" className="flex gap-2 mt-1.5">
        {RATINGS.map(([value, label]) => (
          <button key={value} type="button" aria-pressed={rating === value} onClick={() => setRating(value)}
            className={`flex-1 min-h-11 rounded-xl border text-sm font-semibold ${rating === value ? "border-emerald-600 bg-emerald-50 text-emerald-800" : "border-slate-300 text-slate-700"}`}>
            {t(label)}
          </button>
        ))}
      </div>
      <label htmlFor="feedback" className="block text-sm text-slate-700 mt-3">{t("What was wrong, missing or confusing?")}</label>
      <textarea id="feedback" rows={4} maxLength={1000} value={message} onChange={(e) => setMessage(e.target.value)}
        className="w-full border border-slate-300 rounded-xl px-3 py-2.5 text-base mt-1" />
      <p className="text-xs text-slate-600">{t("Please don't write names, phone numbers or an emergency here.")}</p>
      <ErrorNote message={error} />
      <button disabled={!message.trim() || state === "sending"}
        className="w-full bg-emerald-600 disabled:bg-slate-200 disabled:text-slate-600 text-white font-bold py-3 rounded-full mt-3">
        {state === "sending" ? t("Sending…") : t("Send feedback")}
      </button>
    </form>
  );
}

export function AboutScreen({ onBack }) {
  const t = useText();
  return (
    <div className="flex-1 min-h-0 flex flex-col bg-white">
      <LightHeader title={t("About this beta")} onBack={onBack} right={<LanguageButton />} />
      <div className="flex-1 overflow-y-auto px-4 py-4">
        <BetaNotice />
        <EmergencyNumbers />
        <h2 className="text-base font-bold text-slate-900 mt-6 mb-2">{t("Send feedback")}</h2>
        <FeedbackForm />
        <h2 className="text-base font-bold text-slate-900 mt-6 mb-1">{t("What we store")}</h2>
        <p className="text-sm text-slate-700 pb-4">{t("Help requests are saved with a position rounded to about 1 km, and reports and feedback as you send them. No name or phone number is asked for.")}</p>
      </div>
    </div>
  );
}
