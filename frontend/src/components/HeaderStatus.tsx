import { Scales, LockKey, ShieldCheck, Cpu, Lightning } from "@phosphor-icons/react";
import type { SystemStatus } from "../api";

interface Props {
  status: SystemStatus | null;
  activeTab: "cockpit" | "explorer" | "batch" | "benchmark";
  setActiveTab: (t: "cockpit" | "explorer" | "batch" | "benchmark") => void;
  selectedModel: string;
  setSelectedModel: (m: string) => void;
  onFreeze: () => void;
}

export function HeaderStatus({
  status,
  activeTab,
  setActiveTab,
  selectedModel,
  setSelectedModel,
  onFreeze,
}: Props) {
  const tabs = [
    { id: "cockpit", label: "Musobaqa Pulti" },
    { id: "explorer", label: "Konstitutsiya (155 modda)" },
    { id: "batch", label: "Ommaviy Savollar" },
    { id: "benchmark", label: "Ichki Sinov (40 savol)" },
  ] as const;

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur-sm">
      <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#047857] text-white">
            <Scales size={20} weight="bold" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-sm font-bold tracking-tight text-slate-900 sm:text-base">
                Konstitutsiya AI Agent
              </h1>
              <span className="rounded border border-emerald-200 bg-emerald-50 px-1.5 py-0.5 font-mono text-[11px] font-medium text-[#047857]">
                2026 O‘RQ-1158
              </span>
            </div>
            <p className="text-xs text-slate-500">
              100% Lokal Oflayn Huquqiy Intellektual Tizim
            </p>
          </div>
        </div>

        <nav className="flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 p-1">
          {tabs.map((tab) => {
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={`rounded-md px-3 py-1.5 text-xs font-medium transition-all focus-visible:outline-2 focus-visible:outline-[#047857] active:scale-[0.98] ${
                  active
                    ? "bg-white text-slate-900 shadow-xs ring-1 ring-slate-200/70"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {tab.label}
              </button>
            );
          })}
        </nav>

        <div className="flex items-center gap-2">
          {status && (
            <>
              <div className="hidden items-center gap-1.5 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs text-slate-700 lg:flex">
                <Cpu size={14} className="text-[#047857]" />
                <span className="font-mono text-[11px]">
                  {status.hardware.vram_mb > 0
                    ? `GPU ${Math.round(status.hardware.vram_mb / 1024)}GB`
                    : `CPU ${status.hardware.cpu_cores}T`}
                </span>
              </div>

              <select
                value={selectedModel}
                onChange={(e) => setSelectedModel(e.target.value)}
                aria-label="Lokal AI modelini tanlash"
                className="rounded-md border border-slate-200 bg-white px-2.5 py-1.5 font-mono text-xs text-slate-800 focus:border-[#047857] focus:outline-none"
              >
                {status.available_models.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>

              {status.offline_locked ? (
                <div className="flex items-center gap-1.5 rounded-md border border-emerald-200 bg-emerald-50 px-2.5 py-1.5 text-xs font-medium text-[#047857]">
                  <ShieldCheck size={15} weight="bold" />
                  <span>Oflayn Qulflangan</span>
                  <span className="hidden font-mono text-[10px] text-emerald-700 xl:inline">
                    {status.integrity_seal.slice(0, 14)}
                  </span>
                </div>
              ) : (
                <button
                  onClick={onFreeze}
                  className="flex items-center gap-1.5 rounded-md border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-xs font-medium text-amber-800 transition hover:bg-amber-100 active:scale-[0.98]"
                  title="Tashqi tarmoqni dasturiy bloklash va SHA-256 muhrni yoqish"
                >
                  <LockKey size={14} weight="bold" />
                  <span>Oflayn Muhrlash</span>
                </button>
              )}
            </>
          )}
          {!status && (
            <span className="flex items-center gap-1 text-xs text-slate-500">
              <Lightning size={14} /> Ulanmoqda...
            </span>
          )}
        </div>
      </div>
    </header>
  );
}
