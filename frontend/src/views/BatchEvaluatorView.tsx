import { useState } from "react";
import { Play, DownloadSimple } from "@phosphor-icons/react";
import { runBatch } from "../api";

export function BatchEvaluatorView({ selectedModel }: { selectedModel: string }) {
  const [rawInput, setRawInput] = useState(
    "O'zbekiston Konstitutsiyasi nechta moddadan iborat?\nShaxs sud qarorisiz necha soat ushlab turilishi mumkin?\n2026-yilgi O'RQ-1158 qonuni 15-moddaga qanday o'zgartirish kiritgan?"
  );
  const [loading, setLoading] = useState(false);
  const [results, setResults] = useState<Array<Record<string, unknown>>>([]);

  const handleRun = async () => {
    const lines = rawInput
      .split("\n")
      .map((s) => s.trim())
      .filter(Boolean);
    if (!lines.length) return;
    setLoading(true);
    try {
      const data = await runBatch(lines, selectedModel || undefined);
      setResults(data.results || []);
    } finally {
      setLoading(false);
    }
  };

  const downloadJson = () => {
    const blob = new Blob([JSON.stringify(results, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "konstitutsiya_ai_batch_javoblar.json";
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-4">
      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <label className="text-xs font-semibold tracking-wide text-slate-700 uppercase">
          Har bir satrda bittadan savol kiriting (Ommaviy tekshiruv)
        </label>
        <textarea
          rows={6}
          value={rawInput}
          onChange={(e) => setRawInput(e.target.value)}
          className="mt-2 w-full rounded-lg border border-slate-200 bg-slate-50 p-3 font-mono text-xs text-slate-900 focus:border-[#047857] focus:bg-white focus:outline-none"
        />
        <div className="mt-3 flex items-center justify-between">
          <button
            type="button"
            disabled={loading}
            onClick={handleRun}
            className="inline-flex items-center gap-2 rounded-lg bg-[#047857] px-4 py-2 text-xs font-semibold text-white hover:bg-[#065f46] disabled:opacity-50"
          >
            <Play size={14} weight="bold" />
            {loading ? "Bajarilmoqda..." : "Barcha Savollarga Javob Olish"}
          </button>

          {results.length > 0 && (
            <button
              type="button"
              onClick={downloadJson}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <DownloadSimple size={14} />
              JSON Yuklab Olish
            </button>
          )}
        </div>
      </section>

      {results.length > 0 && (
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
              <tr>
                <th className="px-4 py-2.5">#</th>
                <th className="px-4 py-2.5">Savol</th>
                <th className="px-4 py-2.5">Javob</th>
                <th className="px-4 py-2.5">Moddalar</th>
                <th className="px-4 py-2.5">Vaqt</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {results.map((r, i) => (
                <tr key={i} className="align-top">
                  <td className="px-4 py-3 font-mono text-slate-500">{String(r.index)}</td>
                  <td className="max-w-xs px-4 py-3 font-medium text-slate-900">{String(r.question)}</td>
                  <td className="max-w-md whitespace-pre-line px-4 py-3 text-slate-700">{String(r.answer)}</td>
                  <td className="px-4 py-3 font-mono text-[#047857]">
                    {Array.isArray(r.cited_articles) ? r.cited_articles.join(", ") : ""}
                  </td>
                  <td className="px-4 py-3 font-mono text-slate-600">{String(r.latency_ms)} ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
