import { useEffect, useState } from "react";
import { GitBranch, RotateCcw, SlidersHorizontal } from "lucide-react";
import ShowroomPane from "./components/ShowroomPane";
import CopilotPane from "./components/CopilotPane";
import TraceGraphPane from "./components/TraceGraphPane";
import { ToolsDrawer, type DrawerTab } from "./components/ExtrasViews";

export type AppStatus = {
  dataset_name: string;
  is_ev_dataset: boolean;
  target_column: string;
  gemini_configured: boolean;
  tabpfn_configured: boolean;
  mcp_url: string;
  readiness: any;
  columns: string[];
};

export default function App() {
  const [status, setStatus] = useState<AppStatus | null>(null);
  const [showroom, setShowroom] = useState<any>(null);
  const [trip, setTrip] = useState<Record<string, any> | null>(null);
  const [highlightedModels, setHighlightedModels] = useState<string[]>([]);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerTab, setDrawerTab] = useState<DrawerTab>("keys");
  const [externalAsk, setExternalAsk] = useState<{ id: number; text: string } | null>(null);
  const [showTrace, setShowTrace] = useState(false);
  const [latestResponse, setLatestResponse] = useState<any>(null);

  const refreshData = async () => {
    const [stRes, shRes] = await Promise.all([fetch("/api/status"), fetch("/api/showroom")]);
    const st = await stRes.json();
    const sh = await shRes.json();
    setStatus(st);
    setShowroom(sh);
    if (sh.is_ev_dataset && sh.default_trip) {
      setTrip(sh.default_trip);
    } else if (sh.sample_row) {
      setTrip(sh.sample_row);
    }
  };

  useEffect(() => {
    refreshData();
  }, []);

  const openTools = (tab: DrawerTab = "keys") => {
    setDrawerTab(tab);
    setDrawerOpen(true);
  };

  const resetToEv = async () => {
    await fetch("/api/reset-dataset", { method: "POST" });
    setHighlightedModels([]);
    await refreshData();
  };

  const handleChatEffects = (res: any) => {
    setLatestResponse(res);
    if (res.highlighted_models?.length) {
      setHighlightedModels(res.highlighted_models);
    } else if (res.routing?.route === "lookup") {
      setHighlightedModels([]);
    }
    if (res.updated_trip) {
      setTrip(res.updated_trip);
    }
  };

  const askAboutCar = (car: any) => {
    const q = `How far will a ${car.make} ${car.model} (${car.variant}) realistically go on a 200 km Indian summer trip with AC on?`;
    setExternalAsk({ id: Date.now(), text: q });
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const allReady = status?.gemini_configured && status?.tabpfn_configured;

  return (
    <div className="min-h-screen bg-[#FAFAF8] text-[#111827]">
      {/* Minimal Header */}
      <header className={`${showTrace ? "max-w-6xl" : "max-w-4xl"} mx-auto px-5 pt-6 pb-3 flex items-center justify-between gap-4 transition-all`}>
        <div className="flex items-center gap-2.5">
          <span className="w-2.5 h-2.5 rounded-full bg-emerald-600" />
          <span className="font-semibold text-base tracking-tight">VoltYatra</span>
          <span className="hidden sm:inline text-xs text-gray-400">· Real-world range for Indian EVs</span>
        </div>

        <div className="flex items-center gap-2">
          {status && !status.is_ev_dataset && (
            <div className="flex items-center gap-1.5 text-xs bg-white border border-gray-200 rounded-full px-3 py-1 text-gray-700">
              <span className="max-w-[140px] truncate">{status.dataset_name}</span>
              <button
                onClick={resetToEv}
                title="Back to India EV dataset"
                className="text-gray-400 hover:text-gray-800"
              >
                <RotateCcw className="w-3 h-3" />
              </button>
            </div>
          )}

          <button
            onClick={() => setShowTrace(!showTrace)}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-full border text-xs font-medium transition ${
              showTrace
                ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                : "border-gray-200 bg-white hover:bg-gray-50 text-gray-700"
            }`}
          >
            <GitBranch className="w-3.5 h-3.5" />
            <span>Flow Graph</span>
          </button>

          <button
            onClick={() => openTools("keys")}
            className="flex items-center gap-2 px-3 py-1.5 rounded-full border border-gray-200 bg-white hover:bg-gray-50 text-xs font-medium text-gray-700 transition"
          >
            <SlidersHorizontal className="w-3.5 h-3.5 text-gray-500" />
            <span>Tools &amp; Keys</span>
            <span
              className={`w-1.5 h-1.5 rounded-full ${
                allReady ? "bg-emerald-500" : status?.tabpfn_configured ? "bg-amber-400" : "bg-rose-400"
              }`}
            />
          </button>
        </div>
      </header>

      {/* Centered or Split Layout (when Flow Graph is toggled on) */}
      <main className={`${showTrace ? "max-w-6xl" : "max-w-4xl"} mx-auto px-5 pb-16 pt-2 transition-all`}>
        <div className={showTrace ? "grid grid-cols-1 lg:grid-cols-12 gap-6 items-start" : "space-y-8"}>
          <div className={showTrace ? "lg:col-span-7 space-y-8" : "space-y-8"}>
            <CopilotPane
              isEvDataset={status?.is_ev_dataset ?? true}
              datasetName={status?.dataset_name || ""}
              trip={trip}
              externalAsk={externalAsk}
              onChatEffects={handleChatEffects}
              onOpenKeys={() => openTools("keys")}
              onOpenUpload={() => openTools("upload")}
              onOpenTrace={() => setShowTrace(true)}
            />

            <ShowroomPane
              status={status}
              showroom={showroom}
              highlightedModels={highlightedModels}
              onSelectCar={askAboutCar}
            />
          </div>

          {showTrace && (
            <div className="lg:col-span-5 lg:sticky lg:top-6">
              <TraceGraphPane latest={latestResponse} onClose={() => setShowTrace(false)} />
            </div>
          )}
        </div>
      </main>

      {drawerOpen && (
        <ToolsDrawer
          status={status}
          activeTab={drawerTab}
          setActiveTab={setDrawerTab}
          onClose={() => setDrawerOpen(false)}
          onRefresh={refreshData}
          onDatasetChanged={async () => {
            setHighlightedModels([]);
            await refreshData();
            setDrawerOpen(false);
          }}
        />
      )}
    </div>
  );
}
