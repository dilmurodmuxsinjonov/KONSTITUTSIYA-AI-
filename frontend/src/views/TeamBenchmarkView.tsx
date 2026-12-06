import { useState } from "react";
import { Trophy, Play, CheckCircle, XCircle } from "@phosphor-icons/react";
import { runBenchmark, type BenchmarkResult } from "../api";

export function TeamBenchmarkView({ selectedModel }: { selectedModel: string }) {
  const [limit, setLimit] = useState(40);
  const [loading, setLoading] = useState(false);
  const [report, setReport] = useState<BenchmarkResult | null>(null);

  const handleRun = async () => {
    setLoading(true);
    try {
      const res = await runBenchmark(limit, selectedModel || undefined);
      setReport(res);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      <section className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200 bg-white p-5">
        <div>
          <h2 className="text-sm font-bold text-slate-900">
            Jamoa Ichki Sinov Poligoni (Nizom 6–7-bo‘lim Qoidalari)
          </h2>
          <p className="mt-0.5 text-xs text-slate-500">
            9 ta rasmiy yo‘nalish bo‘yicha etalon solishtirish (noto‘g‘ri javobga 0 tezlik bonusi).
          </p>
        </div>

        <div className="flex items-center gap-3">
          <select
            value={limit}
            onChange={(e) => setLimit(Number(e.target.value))}
            className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-xs text-slate-800"
          >
            <option value={10}>10 ta savol (Tezkor)</option>
            <option value={20}>20 ta savol (O‘rta)</option>
            <option value={40}>40 ta savol (To‘liq 9 yo‘nalish)</option>
          </select>

          <button
            type="button"
            disabled={loading}
            onClick={handleRun}
            className="inline-flex items-center gap-2 rounded-lg bg-[#047857] px-4 py-2 text-xs font-semibold text-white hover:bg-[#065f46] disabled:opacity-50"
          >
            <Play size={14} weight="bold" />
            {loading ? "Sinov ketmoqda..." : "Benchmarkni Boshlash"}
          </button>
        </div>
      </section>

      {report && (
        <>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <div className="text-[11px] font-medium text-slate-500">To‘g‘ri Javoblar</div>
              <div className="mt-1 font-mono text-2xl font-bold text-[#047857]">
                {report.accuracy_pct}%
              </div>
              <div className="text-xs text-slate-500">
                {report.correct_count} / {report.total_questions}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <div className="text-[11px] font-medium text-slate-500">Modda Aniqligi</div>
              <div className="mt-1 font-mono text-2xl font-bold text-slate-900">
                {report.citation_hit_pct}%
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <div className="text-[11px] font-medium text-slate-500">O‘rtacha Ball (max 12)</div>
              <div className="mt-1 flex items-center gap-1.5 font-mono text-2xl font-bold text-slate-900">
                <Trophy size={20} className="text-amber-600" />
                {report.avg_total_score_out_of_12}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <div className="text-[11px] font-medium text-slate-500">O‘rtacha Tezlik</div>
              <div className="mt-1 font-mono text-2xl font-bold text-slate-900">
                {(report.avg_latency_ms / 1000).toFixed(2)}s
              </div>
            </div>
          </div>

          <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5">Yo‘nalish</th>
                  <th className="px-4 py-2.5">Savol</th>
                  <th className="px-4 py-2.5">Kutilgan / Topilgan Modda</th>
                  <th className="px-4 py-2.5">Ball</th>
                  <th className="px-4 py-2.5">Vaqt</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {report.details.map((d) => (
                  <tr key={d.id} className="align-top">
                    <td className="px-4 py-3">
                      {d.is_correct ? (
                        <CheckCircle size={18} weight="fill" className="text-[#047857]" />
                      ) : (
                        <XCircle size={18} weight="fill" className="text-red-600" />
                      )}
                    </td>
                    <td className="px-4 py-3 font-mono text-[11px] text-slate-600">{d.category}</td>
                    <td className="max-w-md px-4 py-3 text-slate-900">{d.question}</td>
                    <td className="px-4 py-3 font-mono text-[11px]">
                      <span className="text-slate-500">[{d.required_articles.join(",")}]</span>
                      {" -> "}
                      <span className="font-semibold text-[#047857]">
                        [{d.cited_articles.join(",")}]
                      </span>
                    </td>
                    <td className="px-4 py-3 font-mono font-semibold text-slate-900">
                      {d.total_score}
                    </td>
                    <td className="px-4 py-3 font-mono text-slate-600">{d.latency_ms} ms</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
