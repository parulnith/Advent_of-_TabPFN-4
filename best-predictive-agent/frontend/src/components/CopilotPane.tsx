import { useEffect, useRef, useState } from "react";
import { ArrowRight, GitBranch, Sparkles } from "lucide-react";

type Props = {
  isEvDataset: boolean;
  datasetName: string;
  trip: Record<string, any> | null;
  externalAsk: { id: number; text: string } | null;
  onChatEffects: (res: any) => void;
  onOpenKeys: () => void;
  onOpenUpload: () => void;
  onOpenTrace: () => void;
};

const FRIENDLY_NAMES: Record<string, string> = {
  ambient_temperature_C: "Outside heat",
  ac_usage: "Air conditioning",
  terrain_type: "Road slope / hills",
  traffic_condition: "Traffic",
  driving_style: "Driving style",
  battery_age_years: "Battery age",
  avg_driving_speed_kmh: "Speed",
  passengers: "Passengers",
  battery_capacity_kWh: "Battery size",
  ARAI_certified_range_km: "Certified range",
};

export function humanizeFeature(name: string): string {
  return FRIENDLY_NAMES[name] || name.replace(/_/g, " ");
}

const EV_EXAMPLES = [
  {
    label: "Worst EV under ₹20L in heavy traffic vs. brochure?",
    question: "Which EV under 20 lakh has been the worst performer in heavy traffic compared to its brochure range?",
  },
  {
    label: "Can we promise 220 km Mumbai–Pune in a 3-yr Nexon EV?",
    question:
      "A customer is buying a 3-year-old Tata Nexon EV Long Range for a 220 km Mumbai–Pune ghat trip in 42°C heat with 4 people and AC — should we promise them one-charge arrival?",
  },
  {
    label: "How much range does AC actually cost in Indian summers?",
    question: "How much range does AC actually cost an EV in Indian summers?",
  },
  {
    label: "What will a Nexon EV's resale value be after 3 years?",
    question: "What will the resale value of a Tata Nexon EV be after 3 years?",
  },
];

export default function CopilotPane({
  isEvDataset,
  datasetName,
  trip,
  externalAsk,
  onChatEffects,
  onOpenKeys,
  onOpenUpload,
  onOpenTrace,
}: Props) {
  const [history, setHistory] = useState<any[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [pendingQuestion, setPendingQuestion] = useState("");
  const [errorMsg, setErrorMsg] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  const populateInput = (text: string) => {
    setInput(text);
    setErrorMsg("");
    requestAnimationFrame(() => inputRef.current?.focus());
  };

  const ask = async (question: string) => {
    if (!question.trim() || loading) return;
    setInput(question);
    setPendingQuestion(question);
    setErrorMsg("");
    setLoading(true);
    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question,
          trip_context: trip || null,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `Request failed (${res.status})`);
      }
      const data = await res.json();
      setHistory((prev) => [...prev, data]);
      onChatEffects(data);
      setInput("");
    } catch (e: any) {
      setErrorMsg(e?.message || "Could not reach VoltYatra backend.");
    } finally {
      setPendingQuestion("");
      setLoading(false);
    }
  };

  useEffect(() => {
    if (externalAsk?.text) {
      populateInput(externalAsk.text);
    }
  }, [externalAsk?.id]);

  const latest = history[history.length - 1];
  const earlier = history.slice(0, -1).reverse();

  return (
    <section className="bg-white rounded-2xl border border-gray-200/80 shadow-xs p-6 sm:p-8 space-y-5">
      <div className="space-y-1">
        <h1 className="text-xl sm:text-2xl font-semibold tracking-tight text-gray-900">
          {isEvDataset ? "How far will an EV really go on Indian roads?" : `Ask anything about ${datasetName}`}
        </h1>
        <p className="text-sm text-gray-500">
          {isEvDataset
            ? "Ask anything about Indian EVs — prices, specs, or how far a car will go on your trip."
            : "Ask any question about your uploaded dataset."}
        </p>
      </div>

      {/* Single Unified Question Bar */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          ask(input);
        }}
        className="flex items-center gap-2"
      >
        <input
          ref={inputRef}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={
            isEvDataset
              ? "e.g. Will a Nexon EV make a 220 km Mumbai–Pune trip in 42°C summer heat?"
              : "Ask a question about your data..."
          }
          className="flex-1 text-sm px-4 py-3 rounded-xl border border-gray-200 bg-[#FAFAF8] focus:bg-white focus:outline-none focus:border-emerald-600 transition"
        />
        <button
          type="submit"
          disabled={loading || !input.trim()}
          className="px-5 py-3 rounded-xl bg-gray-900 hover:bg-gray-800 text-white text-sm font-medium flex items-center gap-1.5 disabled:opacity-40 transition"
        >
          {loading ? "Checking..." : "Ask"}
          {!loading && <ArrowRight className="w-4 h-4" />}
        </button>
      </form>

      {/* 4 Dealership Sample Chips (click to fill the box above) */}
      {isEvDataset && (
        <div className="flex flex-wrap gap-2">
          {EV_EXAMPLES.map((ex) => (
            <button
              key={ex.label}
              onClick={() => populateInput(ex.question)}
              className="text-xs px-3 py-1.5 rounded-full bg-gray-100/80 hover:bg-gray-200/70 text-gray-700 transition"
            >
              {ex.label}
            </button>
          ))}
        </div>
      )}

      {/* Live Loading Banner / Error */}
      {loading && pendingQuestion && (
        <div className="rounded-xl bg-emerald-50/70 border border-emerald-200/80 px-4 py-3 text-xs text-emerald-900 animate-pulse">
          <strong>Checking:</strong> &ldquo;{pendingQuestion}&rdquo; — deciding lookup vs. TabPFN prediction...
        </div>
      )}
      {errorMsg && (
        <div className="rounded-xl bg-rose-50 border border-rose-200 px-4 py-3 text-xs text-rose-800">
          {errorMsg}
        </div>
      )}

      {/* Latest Answer */}
      {latest && (
        <div className="pt-4 border-t border-gray-100 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs text-gray-400 truncate">&ldquo;{latest.question}&rdquo;</span>
            <RoutePill route={latest.routing?.route} />
          </div>

          {latest.routing?.reason && (
            <p className="text-xs text-gray-500 -mt-2">
              <strong className="font-medium text-gray-600">Why this path:</strong> {latest.routing.reason}
            </p>
          )}

          <p className="text-[15px] leading-relaxed text-gray-800">{latest.answer}</p>

          {latest.routing?.route === "cannot_predict" && (
            <div className="bg-rose-50/60 border border-rose-200/80 rounded-xl p-4 space-y-2.5 text-xs">
              {latest.missing_data_needed?.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-rose-900 font-medium mr-1">Data needed to predict this:</span>
                  {latest.missing_data_needed.map((item: string) => (
                    <span
                      key={item}
                      className="px-2.5 py-0.5 rounded-full bg-white border border-rose-200 text-rose-800"
                    >
                      {item}
                    </span>
                  ))}
                </div>
              )}
              <div>
                <button
                  onClick={onOpenUpload}
                  className="text-rose-800 hover:underline font-medium"
                >
                  Upload a CSV with this data →
                </button>
              </div>
            </div>
          )}

          {latest.prediction?.needs_token && (
            <div className="flex items-center justify-between gap-3 bg-amber-50/80 border border-amber-200 rounded-xl px-4 py-3 text-xs text-amber-900">
              <span>{latest.prediction.message}</span>
              <button
                onClick={onOpenKeys}
                className="px-3 py-1.5 rounded-lg bg-amber-600 text-white font-medium shrink-0"
              >
                Add TabPFN key
              </button>
            </div>
          )}

          {latest.prediction && !latest.prediction.needs_token && !latest.prediction.error && (
            <RangeResultSummary
              prediction={latest.prediction}
              tripDistance={latest.trip_distance_km}
              brochureRange={latest.updated_trip?.ARAI_certified_range_km}
              counterfactual={latest.counterfactual}
              onTryWhatIf={
                isEvDataset && latest.routing?.route === "prediction"
                  ? () => ask("What if I switch to Eco mode and lower speed to 70 km/h on that same trip?")
                  : undefined
              }
            />
          )}

          {/* Optional link to right-side Visual Flow Graph */}
          <div className="flex items-center justify-end">
            <button
              onClick={onOpenTrace}
              className="inline-flex items-center gap-1.5 text-xs text-gray-500 hover:text-emerald-700 font-medium transition"
            >
              <GitBranch className="w-3.5 h-3.5" />
              See flow graph →
            </button>
          </div>
        </div>
      )}

      {earlier.length > 0 && (
        <details className="text-xs text-gray-400 pt-1">
          <summary className="cursor-pointer hover:text-gray-600">
            Previous questions ({earlier.length})
          </summary>
          <div className="mt-2 space-y-2">
            {earlier.map((item, idx) => (
              <div key={idx} className="p-3 rounded-xl bg-gray-50 text-gray-600 space-y-1">
                <div className="font-medium text-gray-800">{item.question}</div>
                <div>{item.answer}</div>
              </div>
            ))}
          </div>
        </details>
      )}
    </section>
  );
}

function RoutePill({ route }: { route?: string }) {
  if (route === "lookup") {
    return (
      <span className="text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-sky-50 text-sky-700 shrink-0">
        From catalog
      </span>
    );
  }
  if (route === "prediction") {
    return (
      <span className="text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 shrink-0">
        Predicted range
      </span>
    );
  }
  if (route === "cannot_predict") {
    return (
      <span className="text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-rose-50 text-rose-700 shrink-0">
        Not in dataset
      </span>
    );
  }
  return (
    <span className="text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-amber-50 text-amber-800 shrink-0">
      Catalog + Prediction
    </span>
  );
}

function RangeResultSummary({
  prediction,
  tripDistance,
  brochureRange,
  counterfactual,
  onTryWhatIf,
}: {
  prediction: any;
  tripDistance?: number;
  brochureRange?: number;
  counterfactual?: any;
  onTryWhatIf?: () => void;
}) {
  const first = prediction?.predictions?.[0];
  if (!first) return null;

  if (first.p50 === undefined) {
    return (
      <div className="bg-[#FAFAF8] rounded-xl border border-gray-200/80 p-4 text-sm">
        Predicted outcome: <strong>{first.predicted_class}</strong> (
        {Math.round((first.top_probability || 0) * 100)}% confidence)
      </div>
    );
  }

  const maxScale = Math.max(Number(brochureRange || 0), first.p90 * 1.1, Number(tripDistance || 0) * 1.1, 350);
  const lowPct = Math.min(100, Math.max(0, (first.p10 / maxScale) * 100));
  const highPct = Math.min(100, Math.max(lowPct, (first.p90 / maxScale) * 100));
  const medPct = Math.min(100, Math.max(0, (first.p50 / maxScale) * 100));
  const tripPct = tripDistance ? Math.min(100, (tripDistance / maxScale) * 100) : null;

  return (
    <div className="bg-[#FAFAF8] rounded-xl border border-gray-200/80 p-4 space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className="text-sm text-gray-700">
          Likely range: <strong className="text-lg text-gray-900">{first.p50} km</strong>
          <span className="text-xs text-gray-500 ml-2">
            (expected window: {first.p10} – {first.p90} km)
          </span>
        </div>
        {brochureRange && <span className="text-xs text-gray-400">Brochure claim: {brochureRange} km</span>}
      </div>

      <div className="relative h-2.5 bg-gray-200 rounded-full overflow-visible">
        <div
          className="absolute top-0 h-2.5 bg-emerald-200 rounded-full"
          style={{ left: `${lowPct}%`, width: `${Math.max(3, highPct - lowPct)}%` }}
        />
        <div
          className="absolute -top-0.5 w-2.5 h-3.5 bg-emerald-600 rounded-full"
          style={{ left: `calc(${medPct}% - 5px)` }}
          title={`Likely range: ${first.p50} km`}
        />
        {tripPct !== null && (
          <div
            className="absolute -top-1 w-0.5 h-4.5 bg-gray-900"
            style={{ left: `${tripPct}%` }}
            title={`Your trip: ${tripDistance} km`}
          />
        )}
      </div>

      {tripDistance && (
        <div className="flex items-center justify-between text-[11px] text-gray-500">
          <span>
            {first.p10 >= tripDistance
              ? `Even worst-case (${first.p10} km) clears your ${tripDistance} km trip.`
              : first.p50 >= tripDistance
              ? `Your ${tripDistance} km trip is close to the lower end (${first.p10} km) — plan a backup charger.`
              : `Likely short of ${tripDistance} km on a single charge — plan one quick stop.`}
          </span>
          {onTryWhatIf && !counterfactual && (
            <button
              onClick={onTryWhatIf}
              className="text-emerald-700 hover:underline font-medium inline-flex items-center gap-1 shrink-0 ml-2"
            >
              <Sparkles className="w-3 h-3" /> Try Eco mode
            </button>
          )}
        </div>
      )}

      {counterfactual && (
        <div className="text-xs bg-emerald-50 border border-emerald-200/80 rounded-lg px-3 py-2 flex items-center justify-between text-emerald-900">
          <span>
            Before: <strong>{counterfactual.before.p50} km</strong> → After:{" "}
            <strong>{counterfactual.after.p50} km</strong>
          </span>
          <span className="font-semibold">
            {counterfactual.after.p50 - counterfactual.before.p50 >= 0 ? "+" : ""}
            {Math.round((counterfactual.after.p50 - counterfactual.before.p50) * 10) / 10} km
          </span>
        </div>
      )}

      {prediction.feature_drivers?.length > 0 && (
        <div className="flex flex-wrap gap-1.5 pt-1">
          {prediction.feature_drivers.slice(0, 3).map((d: any) => (
            <span
              key={d.feature}
              className="text-[11px] px-2.5 py-1 rounded-lg bg-white border border-gray-200 text-gray-600"
            >
              {humanizeFeature(d.feature)}:{" "}
              <strong className={d.impact >= 0 ? "text-emerald-700" : "text-rose-700"}>
                {d.impact >= 0 ? "+" : ""}
                {d.impact} km
              </strong>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
