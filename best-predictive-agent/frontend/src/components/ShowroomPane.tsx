import { useState } from "react";
import { Search } from "lucide-react";
import type { AppStatus } from "../App";

type Props = {
  status: AppStatus | null;
  showroom: any;
  highlightedModels: string[];
  onSelectCar: (car: any) => void;
};

export default function ShowroomPane({ status, showroom, highlightedModels, onSelectCar }: Props) {
  const [search, setSearch] = useState("");
  const [showAll, setShowAll] = useState(false);

  if (!showroom || !status) {
    return <div className="text-sm text-gray-400 py-8 text-center">Loading catalog...</div>;
  }

  // Generic Uploaded CSV View (simple preview only — ask questions in the box above)
  if (!showroom.is_ev_dataset) {
    const rows: Record<string, any>[] = showroom.preview_rows || [];
    const cols: string[] = showroom.columns || [];
    return (
      <section className="bg-white rounded-2xl border border-gray-200/80 p-6 space-y-3">
        <div>
          <h2 className="font-semibold text-sm">{showroom.dataset_name}</h2>
          <p className="text-xs text-gray-500">
            Showing first {Math.min(rows.length, 8)} rows · Target: <strong>{showroom.target_column}</strong>
          </p>
        </div>

        <div className="overflow-x-auto max-h-72 border border-gray-100 rounded-xl">
          <table className="w-full text-xs text-left">
            <thead className="bg-gray-50 text-gray-500 sticky top-0">
              <tr>
                {cols.slice(0, 7).map((c) => (
                  <th key={c} className="px-3 py-2 font-medium whitespace-nowrap">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {rows.slice(0, 8).map((r, i) => (
                <tr key={i}>
                  {cols.slice(0, 7).map((c) => (
                    <td key={c} className="px-3 py-1.5 whitespace-nowrap text-gray-700">
                      {String(r[c] ?? "")}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    );
  }

  // Subtle Indian EV Catalog
  const catalog: any[] = showroom.catalog || [];
  const filtered = catalog.filter((c) => {
    const label = `${c.make} ${c.model} ${c.variant}`.toLowerCase();
    return !search || label.includes(search.toLowerCase());
  });

  const matchingHighlighted = filtered.filter((c) => {
    const fullName = `${c.make} ${c.model} ${c.variant}`.toLowerCase();
    return highlightedModels.some(
      (m) => fullName.includes(m.toLowerCase()) || m.toLowerCase().includes(`${c.make} ${c.model}`.toLowerCase())
    );
  });

  const visibleCars =
    showAll || search
      ? filtered
      : matchingHighlighted.length > 0
      ? matchingHighlighted.slice(0, 6)
      : filtered.slice(0, 6);

  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-semibold text-sm text-gray-900">
            {matchingHighlighted.length > 0 ? "Matching EVs" : "Popular Indian EVs"}
          </h2>
          <p className="text-xs text-gray-500">Click any car to ask about its real-world range above.</p>
        </div>

        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-gray-400 absolute left-2.5 top-2" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search EV..."
              className="pl-7 pr-3 py-1 text-xs border border-gray-200 rounded-full bg-white focus:outline-none focus:border-emerald-600 w-36 sm:w-44"
            />
          </div>
          {filtered.length > 6 && !search && (
            <button
              onClick={() => setShowAll(!showAll)}
              className="text-xs text-gray-600 hover:text-gray-900 px-2.5 py-1 rounded-full bg-white border border-gray-200"
            >
              {showAll ? "Show top 6" : `Show all ${filtered.length}`}
            </button>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
        {visibleCars.map((car) => {
          const fullName = `${car.make} ${car.model} ${car.variant}`;
          const isHighlighted = highlightedModels.some(
            (m) =>
              fullName.toLowerCase().includes(m.toLowerCase()) ||
              m.toLowerCase().includes(`${car.make} ${car.model}`.toLowerCase())
          );
          return (
            <button
              key={fullName}
              onClick={() => onSelectCar(car)}
              className={`text-left p-4 rounded-2xl border bg-white transition ${
                isHighlighted
                  ? "border-amber-400 bg-amber-50/40"
                  : "border-gray-200/80 hover:border-gray-300"
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="font-semibold text-sm text-gray-900">
                    {car.make} {car.model}
                  </div>
                  <div className="text-xs text-gray-400">{car.variant}</div>
                </div>
                <span className="text-xs font-medium text-gray-700">₹{car.price_lakh_INR}L</span>
              </div>
              <div className="mt-3 pt-2.5 border-t border-gray-100 flex items-center justify-between text-xs text-gray-500">
                <span>{car.ARAI_certified_range_km} km brochure</span>
                <span className="text-emerald-700 font-medium">~{car.typical_real_range_km} km real</span>
              </div>
            </button>
          );
        })}
      </div>
    </section>
  );
}
