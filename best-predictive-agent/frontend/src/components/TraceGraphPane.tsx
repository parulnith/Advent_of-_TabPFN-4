import { ArrowDown, CheckCircle2, Cpu, Database, GitBranch, ShieldAlert, Sparkles, X } from "lucide-react";
import { humanizeFeature } from "./CopilotPane";

export default function TraceGraphPane({
  latest,
  onClose,
}: {
  latest: any | null;
  onClose: () => void;
}) {
  return (
    <aside className="bg-white rounded-2xl border border-gray-200/80 shadow-xs p-5 space-y-4">
      <div className="flex items-center justify-between border-b border-gray-100 pb-3">
        <div className="flex items-center gap-2">
          <GitBranch className="w-4 h-4 text-emerald-600" />
          <h2 className="font-semibold text-sm text-gray-900">Agent Flow Graph</h2>
        </div>
        <button onClick={onClose} className="p-1 text-gray-400 hover:text-gray-700" title="Close flow graph">
          <X className="w-4 h-4" />
        </button>
      </div>

      {!latest ? (
        <EmptyArchitectureGraph />
      ) : (
        <LiveTraceGraph latest={latest} />
      )}
    </aside>
  );
}

function Connector({ label }: { label?: string }) {
  return (
    <div className="flex flex-col items-center py-1 text-gray-300">
      <div className="w-px h-3 bg-gray-300" />
      {label && <span className="text-[10px] text-gray-400 px-2 py-0.5 bg-[#FAFAF8] rounded-full">{label}</span>}
      <ArrowDown className="w-3.5 h-3.5 text-gray-400 -mt-0.5" />
    </div>
  );
}

function EmptyArchitectureGraph() {
  return (
    <div className="space-y-1 text-xs">
      <p className="text-gray-500 pb-2">Ask any question on the left to watch the live path light up here.</p>

      <div className="p-3 rounded-xl border border-gray-200 bg-[#FAFAF8] text-center font-medium text-gray-800">
        1. Customer / Dealer Question
      </div>
      <Connector />
      <div className="p-3 rounded-xl border border-gray-200 bg-white text-center space-y-0.5">
        <div className="font-semibold text-gray-900">2. Gemini Router</div>
        <div className="text-[11px] text-gray-500">Checks schema + classifies intent</div>
      </div>
      <Connector label="picks 1 of 4 paths" />

      <div className="grid grid-cols-2 gap-2">
        <div className="p-2.5 rounded-xl border border-sky-200 bg-sky-50/60">
          <div className="font-semibold text-sky-900">Lookup</div>
          <div className="text-[11px] text-sky-700">Pandas table lookup</div>
        </div>
        <div className="p-2.5 rounded-xl border border-emerald-200 bg-emerald-50/60">
          <div className="font-semibold text-emerald-900">Prediction</div>
          <div className="text-[11px] text-emerald-700">Leakage Guard → TabPFN MCP</div>
        </div>
        <div className="p-2.5 rounded-xl border border-amber-200 bg-amber-50/60">
          <div className="font-semibold text-amber-900">Ambiguous</div>
          <div className="text-[11px] text-amber-800">Runs Lookup + TabPFN</div>
        </div>
        <div className="p-2.5 rounded-xl border border-rose-200 bg-rose-50/60">
          <div className="font-semibold text-rose-900">Not in dataset</div>
          <div className="text-[11px] text-rose-700">Refuses to guess</div>
        </div>
      </div>
    </div>
  );
}

function LiveTraceGraph({ latest }: { latest: any }) {
  const r = latest.routing || {};
  const route = r.route || "lookup";
  const lookupPct = Math.round((r.lookup_prob || 0) * 100);
  const predPct = Math.round((r.prediction_prob || 0) * 100);

  const routeColors: Record<string, string> = {
    lookup: "border-sky-200 bg-sky-50/50",
    prediction: "border-emerald-200 bg-emerald-50/50",
    ambiguous: "border-amber-200 bg-amber-50/50",
    cannot_predict: "border-rose-200 bg-rose-50/50",
  };

  const drivers = latest.prediction?.feature_drivers?.slice(0, 5) || [];
  const maxImpact = Math.max(1, ...drivers.map((d: any) => Math.abs(d.impact || 0)));

  return (
    <div className="text-xs">
      {/* Node 1: Question */}
      <div className="p-3 rounded-xl border border-gray-200 bg-[#FAFAF8]">
        <div className="text-[10px] uppercase tracking-wider text-gray-400 font-semibold mb-0.5">1. Question</div>
        <div className="text-gray-800 font-medium line-clamp-2">&ldquo;{latest.question}&rdquo;</div>
      </div>

      <Connector />

      {/* Node 2: Router */}
      <div className={`p-3 rounded-xl border ${routeColors[route] || "border-gray-200 bg-white"} space-y-2`}>
        <div className="flex items-center justify-between gap-2">
          <span className="text-[10px] uppercase tracking-wider font-semibold text-gray-600">
            2. Router ({r.router_backend})
          </span>
          <span className="text-[10px] text-gray-500">{r.latency_ms} ms</span>
        </div>

        {/* 2-tone probability split bar */}
        <div className="space-y-1">
          <div className="h-2 rounded-full bg-gray-200 overflow-hidden flex">
            <div className="bg-sky-500 h-full" style={{ width: `${lookupPct}%` }} />
            <div className="bg-emerald-500 h-full" style={{ width: `${predPct}%` }} />
          </div>
          <div className="flex justify-between text-[10px] text-gray-600">
            <span>Lookup: {lookupPct}%</span>
            <span>Prediction: {predPct}%</span>
          </div>
        </div>

        <p className="text-[11px] text-gray-700">{r.reason}</p>
      </div>

      <Connector label={`routed → ${route.replace("_", " ")}`} />

      {/* Node 3A: Lookup Pandas */}
      {latest.lookup && (
        <div className="p-3 rounded-xl border border-sky-200 bg-white space-y-2">
          <div className="flex items-center justify-between">
            <span className="font-semibold text-sky-900 flex items-center gap-1.5">
              <Database className="w-3.5 h-3.5 text-sky-600" />
              Catalog Lookup (Pandas)
            </span>
            <span className="text-[11px] text-sky-700">{latest.lookup.row_count} row(s)</span>
          </div>
          <details>
            <summary className="cursor-pointer text-[11px] text-gray-500 hover:text-gray-800">Show pandas query</summary>
            <pre className="mt-1.5 p-2 rounded-lg bg-gray-900 text-gray-100 text-[10px] overflow-x-auto">
              {latest.lookup.code || latest.lookup.sql}
            </pre>
          </details>
        </div>
      )}

      {/* Connector between Lookup & TabPFN when both ran (ambiguous) */}
      {latest.lookup && latest.prediction && <Connector label="+ controlled prediction" />}

      {/* Node 3B: TabPFN Readiness + MCP + Drivers */}
      {latest.prediction && (
        <div className="space-y-0">
          {latest.prediction.readiness?.checks && (
            <div className="p-3 rounded-xl border border-gray-200 bg-white space-y-2">
              <div className="font-semibold text-gray-900">Readiness &amp; Leakage Guard</div>
              <div className="flex flex-wrap gap-1.5">
                {latest.prediction.readiness.checks.map((c: any) => (
                  <span
                    key={c.label}
                    className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] border ${
                      c.status === "warn"
                        ? "bg-amber-50 border-amber-200 text-amber-900"
                        : "bg-emerald-50 border-emerald-200 text-emerald-800"
                    }`}
                  >
                    <CheckCircle2 className="w-3 h-3" />
                    {c.label}: {c.detail}
                  </span>
                ))}
              </div>
            </div>
          )}

          {latest.prediction.mcp_trace && (
            <>
              <Connector />
              <div className="p-3 rounded-xl border border-emerald-200 bg-emerald-50/40 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-emerald-900 flex items-center gap-1.5">
                    <Cpu className="w-3.5 h-3.5 text-emerald-600" />
                    Prior Labs TabPFN MCP
                  </span>
                  <span className="text-[10px] text-emerald-700">
                    {latest.prediction.fit_cached ? "Cached fit" : `${latest.prediction.latency_ms} ms`}
                  </span>
                </div>

                {latest.prediction.mcp_trace.tools_called?.length > 0 ? (
                  <div className="flex flex-wrap items-center gap-1">
                    {latest.prediction.mcp_trace.tools_called.map((tool: string, i: number) => (
                      <span key={tool} className="inline-flex items-center gap-1">
                        <span className="px-2 py-0.5 rounded bg-white border border-emerald-200 text-[10px] font-medium text-emerald-900">
                          {tool}
                        </span>
                        {i < latest.prediction.mcp_trace.tools_called.length - 1 && (
                          <span className="text-emerald-400">→</span>
                        )}
                      </span>
                    ))}
                  </div>
                ) : (
                  <div className="text-[11px] text-gray-600">{latest.prediction.mcp_trace.note}</div>
                )}
              </div>
            </>
          )}

          {drivers.length > 0 && (
            <>
              <Connector />
              <div className="p-3 rounded-xl border border-gray-200 bg-white space-y-2">
                <div className="font-semibold text-gray-900">What Moved This Prediction</div>
                <div className="space-y-1.5">
                  {drivers.map((d: any) => {
                    const widthPct = Math.max(8, Math.round((Math.abs(d.impact) / maxImpact) * 100));
                    const pos = d.impact >= 0;
                    return (
                      <div key={d.feature} className="space-y-0.5">
                        <div className="flex justify-between text-[11px]">
                          <span className="text-gray-700">{humanizeFeature(d.feature)}</span>
                          <span className={`font-semibold ${pos ? "text-emerald-700" : "text-rose-700"}`}>
                            {pos ? "+" : ""}
                            {d.impact} km
                          </span>
                        </div>
                        <div className="h-1.5 bg-gray-100 rounded-full overflow-hidden">
                          <div
                            className={`h-full rounded-full ${pos ? "bg-emerald-500" : "bg-rose-400"}`}
                            style={{ width: `${widthPct}%` }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </>
          )}
        </div>
      )}

      {/* Node 3C: Honest Refusal */}
      {route === "cannot_predict" && (
        <div className="p-3 rounded-xl border border-rose-200 bg-rose-50/50 space-y-1.5">
          <div className="font-semibold text-rose-900 flex items-center gap-1.5">
            <ShieldAlert className="w-3.5 h-3.5 text-rose-600" />
            Blocked LLM Guess · Skipped TabPFN
          </div>
          <div className="text-[11px] text-rose-800">Target is missing from dataset columns.</div>
        </div>
      )}

      <Connector />

      {/* Node 4: Grounded Reply */}
      <div className="p-3 rounded-xl border border-gray-200 bg-[#FAFAF8] flex items-center gap-2">
        <Sparkles className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
        <span className="text-[11px] text-gray-700">
          <strong>Final Answer:</strong> Plain-English summary grounded in tool outputs.
        </span>
      </div>
    </div>
  );
}
