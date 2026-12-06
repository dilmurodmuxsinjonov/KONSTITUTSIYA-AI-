import { X, BookBookmark, Timer } from "@phosphor-icons/react";
import type { AskResponse } from "../api";

interface Props {
  open: boolean;
  onClose: () => void;
  question: string;
  response: AskResponse | null;
}

export function JudgePresentationModal({ open, onClose, question, response }: Props) {
  if (!open || !response) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#09090B]/95 p-6 text-slate-100">
      <div className="relative flex max-h-[90vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border border-white/10 bg-[#121215] p-8">
        <div className="flex items-center justify-between border-b border-white/10 pb-4">
          <div className="flex items-center gap-3">
            <span className="rounded-md bg-[#10B981]/15 px-3 py-1 font-mono text-sm font-semibold text-[#10B981]">
              HAKAM EKRANI
            </span>
            <span className="flex items-center gap-1.5 font-mono text-sm text-slate-300">
              <Timer size={16} className="text-[#10B981]" />
              {(response.latency_ms / 1000).toFixed(2)} soniya
            </span>
            <span className="font-mono text-xs text-slate-400">
              Model: {response.model_used}
            </span>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg border border-white/10 p-2 text-slate-300 hover:bg-white/10"
            aria-label="Yopish"
          >
            <X size={20} />
          </button>
        </div>

        <div className="mt-6 space-y-6 overflow-y-auto pr-2">
          <div>
            <div className="text-xs font-semibold tracking-wider text-slate-400 uppercase">
              Savol
            </div>
            <p className="mt-1.5 text-xl font-medium leading-snug text-white">{question}</p>
          </div>

          <div className="rounded-xl border border-[#10B981]/30 bg-[#10B981]/5 p-6">
            <div className="text-xs font-semibold tracking-wider text-[#10B981] uppercase">
              Agent Javobi
            </div>
            <p className="mt-2 whitespace-pre-line text-2xl font-medium leading-relaxed text-slate-50">
              {response.answer}
            </p>
          </div>

          {response.citations_detail.length > 0 && (
            <div>
              <div className="mb-2 flex items-center gap-2 text-xs font-semibold tracking-wider text-slate-400 uppercase">
                <BookBookmark size={15} className="text-[#10B981]" />
                Rasmiy Modda Asosi (lex.uz/-6445145)
              </div>
              <div className="grid gap-3 md:grid-cols-2">
                {response.citations_detail.map((c) => (
                  <div
                    key={c.article_number}
                    className="rounded-lg border border-white/10 bg-white/[0.03] p-4"
                  >
                    <div className="font-mono text-sm font-bold text-[#10B981]">
                      {c.article_number}-modda — {c.chapter_title}
                    </div>
                    <p className="mt-2 line-clamp-6 text-sm leading-relaxed text-slate-300">
                      {c.official_text}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
