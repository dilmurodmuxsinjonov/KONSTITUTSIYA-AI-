import { useEffect, useState } from "react";
import { MagnifyingGlass, SealCheck } from "@phosphor-icons/react";
import { fetchArticles, type ArticleRecord } from "../api";

export function ExplorerView() {
  const [search, setSearch] = useState("");
  const [articles, setArticles] = useState<ArticleRecord[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const t = setTimeout(async () => {
      setLoading(true);
      try {
        const res = await fetchArticles(search);
        setArticles(res.articles);
      } finally {
        setLoading(false);
      }
    }, 180);
    return () => clearTimeout(t);
  }, [search]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4">
        <div className="relative flex-1 min-w-[260px]">
          <MagnifyingGlass size={16} className="absolute top-1/2 left-3 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Modda raqami (masalan: 15, 27, 109) yoki kalit so'z bo'yicha qidirish..."
            className="w-full rounded-lg border border-slate-200 bg-slate-50 py-2 pr-3 pl-9 text-xs text-slate-900 focus:border-[#047857] focus:bg-white focus:outline-none"
          />
        </div>
        <span className="font-mono text-xs text-slate-600">
          {loading ? "Yuklanmoqda..." : `${articles.length} ta modda topildi`}
        </span>
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        {articles.map((art) => (
          <article key={art.article_number} className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-2">
              <span className="rounded bg-[#047857] px-2 py-0.5 font-mono text-xs font-semibold text-white">
                {art.article_number}-modda
              </span>
              <span className="text-[11px] font-medium text-slate-500">{art.chapter_title}</span>
            </div>
            {art.amendments.length > 0 && (
              <div className="mt-2 inline-flex items-center gap-1 rounded border border-amber-200 bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800">
                <SealCheck size={12} weight="bold" />
                2026 O‘RQ-1158 yangilanishi
              </div>
            )}
            <p className="mt-2 whitespace-pre-line text-xs leading-relaxed text-slate-700">
              {art.full_text}
            </p>
          </article>
        ))}
      </div>
    </div>
  );
}
