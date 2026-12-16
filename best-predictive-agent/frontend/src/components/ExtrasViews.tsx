import { useEffect, useState } from "react";
import { CheckCircle2, Download, RotateCcw, Upload, X } from "lucide-react";
import type { AppStatus } from "../App";

export type DrawerTab = "keys" | "upload" | "benchmark" | "mcp";

export function ToolsDrawer({
  status,
  activeTab,
  setActiveTab,
  onClose,
  onRefresh,
  onDatasetChanged,
}: {
  status: AppStatus | null;
  activeTab: DrawerTab;
  setActiveTab: (t: DrawerTab) => void;
  onClose: () => void;
  onRefresh: () => Promise<void>;
  onDatasetChanged: () => Promise<void>;
}) {
  return (
    <div className="fixed inset-0 bg-black/25 z-50 flex justify-end" onClick={onClose}>
      <div
        className="w-full max-w-lg bg-white h-full shadow-2xl flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-5 py-4 border-b border-gray-100 flex items-center justify-between">
          <div className="flex items-center gap-1 bg-gray-100 p-1 rounded-xl text-xs font-medium">
            {[
              { id: "keys", label: "API Keys" },
              { id: "upload", label: "Upload CSV" },
              { id: "benchmark", label: "Benchmark" },
              { id: "mcp", label: "MCP & Skill" },
            ].map((t) => (
              <button
                key={t.id}
                onClick={() => setActiveTab(t.id as DrawerTab)}
                className={`px-3 py-1.5 rounded-lg transition ${
                  activeTab === t.id ? "bg-white text-gray-900 shadow-xs" : "text-gray-500 hover:text-gray-900"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
          <button onClick={onClose} className="p-1.5 text-gray-400 hover:text-gray-700">
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5">
          {activeTab === "keys" && <KeysPanel status={status} onSaved={onRefresh} />}
          {activeTab === "upload" && <UploadCsvPanel status={status} onDatasetChanged={onDatasetChanged} />}
          {activeTab === "benchmark" && <BenchmarkPanel status={status} onOpenKeys={() => setActiveTab("keys")} />}
          {activeTab === "mcp" && <McpSkillPanel />}
        </div>
      </div>
    </div>
  );
}

function KeysPanel({ status, onSaved }: { status: AppStatus | null; onSaved: () => Promise<void> }) {
  const [gemini, setGemini] = useState("");
  const [tabpfn, setTabpfn] = useState("");
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState("");

  const save = async () => {
    setSaving(true);
    setSavedMsg("");
    await fetch("/api/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ gemini_api_key: gemini, tabpfn_token: tabpfn }),
    });
    await onSaved();
    setSaving(false);
    setSavedMsg("Saved to local .env");
  };

  return (
    <div className="space-y-4">
      <div>
        <h3 className="font-semibold text-base">API Keys</h3>
        <p className="text-xs text-gray-500">Saved locally in your `.env` file. Never leaves your machine.</p>
      </div>

      <label className="block text-xs space-y-1">
        <span className="font-medium text-gray-700">
          GEMINI_API_KEY {status?.gemini_configured ? "✅ active" : "(for natural chat & SQL)"}
        </span>
        <input
          type="password"
          value={gemini}
          onChange={(e) => setGemini(e.target.value)}
          placeholder="Paste Google AI Studio key..."
          className="w-full px-3 py-2 border border-gray-200 rounded-xl text-sm"
        />
      </label>

      <label className="block text-xs space-y-1">
        <span className="font-medium text-gray-700">
          TABPFN_TOKEN {status?.tabpfn_configured ? "✅ active" : "(from platform.priorlabs.ai/account/api-keys)"}
        </span>
        <input
          type="password"
          value={tabpfn}
          onChange={(e) => setTabpfn(e.target.value)}
          placeholder="Paste Prior Labs TabPFN token..."
          className="w-full px-3 py-2 border border-gray-200 rounded-xl text-sm"
        />
      </label>

      {savedMsg && <div className="text-xs text-emerald-700 font-medium">{savedMsg}</div>}

      <button
        onClick={save}
        disabled={saving}
        className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-medium"
      >
        {saving ? "Saving..." : "Save Keys"}
      </button>
    </div>
  );
}

function UploadCsvPanel({ status, onDatasetChanged }: { status: AppStatus | null; onDatasetChanged: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [targetCol, setTargetCol] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const handleUpload = async () => {
    if (!file) return;
    setBusy(true);
    setError("");
    const form = new FormData();
    form.append("file", file);
    if (targetCol.trim()) form.append("target_column", targetCol.trim());
    try {
      const res = await fetch("/api/upload", { method: "POST", body: form });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Upload failed");
      onDatasetChanged();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const resetToIndiaEv = async () => {
    setBusy(true);
    await fetch("/api/reset-dataset", { method: "POST" });
    setBusy(false);
    onDatasetChanged();
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="font-semibold text-base">Upload Any CSV</h3>
          <p className="text-xs text-gray-500">Test the exact same agent on any table.</p>
        </div>
        {!status?.is_ev_dataset && (
          <button
            onClick={resetToIndiaEv}
            className="flex items-center gap-1 text-xs px-2.5 py-1.5 rounded-lg border border-gray-200 hover:bg-gray-50"
          >
            <RotateCcw className="w-3.5 h-3.5" /> Reset to India EV
          </button>
        )}
      </div>

      <label className="block border-2 border-dashed border-gray-200 rounded-2xl p-6 text-center cursor-pointer hover:border-emerald-500 transition">
        <Upload className="w-6 h-6 mx-auto text-gray-400 mb-2" />
        <span className="text-sm font-medium text-gray-700 block">
          {file ? file.name : "Choose a CSV file"}
        </span>
        <span className="text-xs text-gray-400">At least 12 rows and 2 columns</span>
        <input type="file" accept=".csv" className="hidden" onChange={(e) => setFile(e.target.files?.[0] || null)} />
      </label>

      <label className="block text-xs space-y-1">
        <span className="font-medium text-gray-700">Target column (optional — defaults to last column)</span>
        <input
          value={targetCol}
          onChange={(e) => setTargetCol(e.target.value)}
          placeholder="e.g. Churn, price, real_world_range_km"
          className="w-full text-sm px-3 py-2 border border-gray-200 rounded-xl"
        />
      </label>

      {error && <div className="text-xs text-rose-700 bg-rose-50 p-3 rounded-xl">{error}</div>}

      <button
        onClick={handleUpload}
        disabled={!file || busy}
        className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-medium disabled:opacity-50"
      >
        {busy ? "Loading CSV..." : "Load CSV"}
      </button>
    </div>
  );
}

function BenchmarkPanel({ status, onOpenKeys }: { status: AppStatus | null; onOpenKeys: () => void }) {
  const [res, setRes] = useState<any>(null);
  const [loading, setLoading] = useState(false);

  const runBench = async () => {
    setLoading(true);
    try {
      const r = await fetch("/api/benchmark", { method: "POST" });
      setRes(await r.json());
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h3 className="font-semibold text-base">Benchmark &amp; Report</h3>
          <p className="text-xs text-gray-500">TabPFN vs. Gradient Boosting on {status?.dataset_name}</p>
        </div>
        <a
          href="/api/report"
          download="voltyatra_report.md"
          className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-gray-200 text-xs font-medium hover:bg-gray-50"
        >
          <Download className="w-3.5 h-3.5" /> report.md
        </a>
      </div>

      <button
        onClick={runBench}
        disabled={loading}
        className="w-full py-2.5 rounded-xl bg-emerald-600 text-white text-sm font-medium hover:bg-emerald-700 disabled:opacity-50"
      >
        {loading ? "Running benchmark..." : "Run Benchmark"}
      </button>

      {res?.needs_token && (
        <div className="bg-amber-50 border border-amber-200 rounded-xl p-3 text-xs text-amber-900 flex items-center justify-between">
          <span>{res.message}</span>
          <button onClick={onOpenKeys} className="underline font-medium">
            Add key
          </button>
        </div>
      )}

      {res && !res.needs_token && !res.error && (
        <div className="grid grid-cols-2 gap-3">
          <div className="p-3.5 rounded-xl border border-gray-200 bg-gray-50">
            <div className="text-xs text-gray-500">{res.baseline.name}</div>
            <div className="text-xl font-bold mt-1">
              {res.task_type === "regression" ? `R² ${res.baseline.r2}` : `AUC ${res.baseline.roc_auc}`}
            </div>
            {res.baseline.mae !== undefined && <div className="text-xs text-gray-500">MAE: {res.baseline.mae}</div>}
          </div>
          <div className="p-3.5 rounded-xl border border-emerald-300 bg-emerald-50">
            <div className="text-xs text-emerald-800">{res.tabpfn.name}</div>
            <div className="text-xl font-bold text-emerald-900 mt-1">
              {res.task_type === "regression" ? `R² ${res.tabpfn.r2}` : `AUC ${res.tabpfn.roc_auc}`}
            </div>
            {res.tabpfn.mae !== undefined && <div className="text-xs text-emerald-800">MAE: {res.tabpfn.mae}</div>}
          </div>
        </div>
      )}
    </div>
  );
}

function McpSkillPanel() {
  const [info, setInfo] = useState<any>(null);

  useEffect(() => {
    fetch("/api/mcp-info")
      .then((r) => r.json())
      .then(setInfo);
  }, []);

  if (!info) return <div className="text-xs text-gray-500">Checking TabPFN MCP server...</div>;

  return (
    <div className="space-y-4 text-xs">
      <div className="flex items-center justify-between">
        <h3 className="font-semibold text-base">TabPFN MCP &amp; Skill</h3>
        <span
          className={`px-2 py-0.5 rounded-full font-medium ${
            info.live_mcp?.connected ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800"
          }`}
        >
          {info.live_mcp?.connected ? "Connected" : "Needs Token"}
        </span>
      </div>

      {info.live_mcp?.tools?.length > 0 ? (
        <div className="space-y-1.5">
          {info.live_mcp.tools.map((t: any) => (
            <div key={t.name} className="p-2.5 rounded-xl bg-gray-50 border border-gray-100">
              <div className="font-medium text-gray-900 flex items-center gap-1">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" /> {t.name}
              </div>
              <div className="text-gray-500 mt-0.5">{t.description}</div>
            </div>
          ))}
        </div>
      ) : (
        <div className="bg-amber-50 text-amber-900 p-3 rounded-xl">{info.live_mcp?.note}</div>
      )}

      <pre className="bg-gray-900 text-gray-100 p-3 rounded-xl overflow-x-auto">
        {JSON.stringify(info.mcp_json, null, 2)}
      </pre>

      <pre className="bg-gray-50 border border-gray-200 p-3 rounded-xl overflow-x-auto max-h-60 whitespace-pre-wrap">
        {info.skill_preview}
      </pre>
    </div>
  );
}
