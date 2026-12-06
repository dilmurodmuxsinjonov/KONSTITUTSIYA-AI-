import { BookOpenText, SealCheck } from "@phosphor-icons/react";
import type { CitationDetail } from "../api";

export function ArticleCitationCard({ citation }: { citation: CitationDetail }) {
  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-2.5">
        <div className="flex items-center gap-2">
          <span className="inline-flex items-center gap-1 rounded-md bg-[#047857] px-2 py-0.5 font-mono text-xs font-semibold text-white">
            <BookOpenText size={13} weight="bold" />
            {citation.article_number}-modda
          </span>
          <span className="text-xs font-medium text-slate-600">{citation.chapter_title}</span>
        </div>
        {citation.amendment_note && (
          <span className="inline-flex items-center gap-1 rounded border border-amber-200 bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800">
            <SealCheck size={12} weight="bold" />
            2026 O‘RQ-1158 tahriri
          </span>
        )}
      </div>

      <p className="mt-2.5 whitespace-pre-line text-xs leading-relaxed text-slate-700">
        {citation.official_text}
      </p>

      {citation.amendment_note && (
        <p className="mt-2 rounded-md bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-500">
          {citation.amendment_note}
        </p>
      )}
    </article>
  );
}
