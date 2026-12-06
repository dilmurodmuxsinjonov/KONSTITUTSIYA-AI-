import { useState, useEffect, useRef } from "react";
import {
  PaperPlaneRight,
  Copy,
  Check,
  Eraser,
  MonitorPlay,
  Timer,
  MagnifyingGlass,
  Sparkle,
} from "@phosphor-icons/react";
import { streamQuestion, askQuestion, type AskResponse } from "../api";
import { ArticleCitationCard } from "../components/ArticleCitationCard";
import { JudgePresentationModal } from "../components/JudgePresentationModal";

const QUICK_PROMPTS = [
  "2026-yilgi O‘RQ-1158 Konstitutsiyaviy Qonuni bilan Konstitutsiyaning qaysi moddalariga o‘zgartish kiritilgan?",
  "Fuqaro sud qarorisiz 60 soat ushlab turildi va unga huquqlari tushuntirilmadi. Bu qonuniymi?",
  "Viloyat hokimi bir vaqtning o‘zida xalq deputatlari Kengashi raisi bo‘la oladimi?",
  "Prezident tomonidan qaytarilgan qonunni parlament qanday qilib kuchga kirita oladi?",
  "Konstitutsiyaning qaysi qoidalarini umuman qayta ko‘rib chiqish mumkin emas?",
];

export function CompetitionCockpit({ selectedModel }: { selectedModel: string }) {
  const [question, setQuestion] = useState("");
  const [submittedQuestion, setSubmittedQuestion] = useState("");
  const [streamingText, setStreamingText] = useState("");
  const [response, setResponse] = useState<AskResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const [judgeMode, setJudgeMode] = useState(false);
  const [liveElapsedMs, setLiveElapsedMs] = useState(0);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (!loading) return;
    const started = performance.now();
    const id = setInterval(() => setLiveElapsedMs(Math.round(performance.now() - started)), 45);
    return () => clearInterval(id);
  }, [loading]);

  const handleSubmit = async (overrideQ?: string) => {
    const q = (overrideQ ?? question).trim();
    if (!q || loading) return;
    setSubmittedQuestion(q);
    setLoading(true);
    setError("");
    setResponse(null);
    setStreamingText("");
    setLiveElapsedMs(0);

    try {
      await streamQuestion(q, selectedModel || undefined, (ev) => {
        if (ev.event === "token" && typeof ev.token === "string") {
          setStreamingText((prev) => prev + ev.token);
        } else if (ev.event === "done") {
          setResponse(ev as unknown as AskResponse);
        }
      });
    } catch {
      // Fallback to synchronous /api/v1/ask if stream fails
      try {
        const res = await askQuestion(q, selectedModel || undefined);
        setResponse(res);
      } catch (e2) {
        setError(e2 instanceof Error ? e2.message : "Xatolik yuz berdi");
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.altKey && e.key.toLowerCase() === "n") {
        e.preventDefault();
        setQuestion("");
        setResponse(null);
        setStreamingText("");
        inputRef.current?.focus();
      } else if (e.key === "F9" && response) {
        e.preventDefault();
        setJudgeMode((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [response]);

  const copyAnswer = () => {
    if (!response) return;
    navigator.clipboard.writeText(response.answer);
    setCopied(true);
    setTimeout(() => setCopied(false), 1600);
  };

  const cleanStreamPreview = streamingText
    .replace(/<tahlil>[\s\S]*?<\/tahlil>/gi, "")
    .replace(/<\/?(?:tahlil|javob)>/gi, "")
    .trim();

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
      {/* Left 7 columns: Question & Verified Answer */}
      <div className="space-y-4 lg:col-span-7">
        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <div className="flex items-center justify-between">
            <label htmlFor="question-input" className="text-xs font-semibold tracking-wide text-slate-700 uppercase">
              Musobaqa Savoli (Lotin yoki Kirill)
            </label>
            <span className="font-mono text-[11px] text-slate-400">
              Ctrl+Enter — Yuborish | Alt+N — Tozalash | F9 — Hakam Ekrani
            </span>
          </div>

          <textarea
            id="question-input"
            ref={inputRef}
            rows={4}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                e.preventDefault();
                handleSubmit();
              }
            }}
            placeholder="Masalan: Fuqaro sud qarorisiz 60 soat ushlab turildi. Bu Konstitutsiyaga mosmi?"
            className="mt-2.5 w-full resize-none rounded-lg border border-slate-200 bg-slate-50/70 p-3.5 text-sm leading-relaxed text-slate-900 placeholder:text-slate-400 focus:border-[#047857] focus:bg-white focus:outline-none"
          />

          <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  setQuestion("");
                  setResponse(null);
                  setStreamingText("");
                  inputRef.current?.focus();
                }}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50 active:scale-[0.98]"
              >
                <Eraser size={15} />
                Tozalash
              </button>
              {response && (
                <button
                  type="button"
                  onClick={() => setJudgeMode(true)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 active:scale-[0.98]"
                >
                  <MonitorPlay size={15} className="text-[#047857]" />
                  Hakam Ekrani (F9)
                </button>
              )}
            </div>

            <button
              type="button"
              disabled={loading || !question.trim()}
              onClick={() => handleSubmit()}
              className="inline-flex items-center gap-2 rounded-lg bg-[#047857] px-5 py-2.5 text-xs font-semibold text-white transition hover:bg-[#065f46] disabled:cursor-not-allowed disabled:opacity-50 active:scale-[0.98]"
            >
              <PaperPlaneRight size={15} weight="bold" />
              {loading ? `Tahlil qilinmoqda (${(liveElapsedMs / 1000).toFixed(2)}s)` : "Javob Olish"}
            </button>
          </div>
        </section>

        {/* Quick Examples */}
        <section className="rounded-xl border border-slate-200 bg-white p-4">
          <div className="mb-2 text-[11px] font-semibold tracking-wider text-slate-500 uppercase">
            Tezkor Sinov Savollari
          </div>
          <div className="flex flex-wrap gap-1.5">
            {QUICK_PROMPTS.map((qp, idx) => (
              <button
                key={idx}
                type="button"
                onClick={() => {
                  setQuestion(qp);
                  handleSubmit(qp);
                }}
                className="rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-left text-xs text-slate-700 transition hover:border-[#047857]/40 hover:bg-emerald-50/50"
              >
                {qp.length > 68 ? qp.slice(0, 68) + "…" : qp}
              </button>
            ))}
          </div>
        </section>

        {/* Answer Display */}
        {error && (
          <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-xs text-red-700">
            {error}
          </div>
        )}

        {(loading || response) && (
          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
              <div className="flex items-center gap-2">
                <span className="inline-flex items-center gap-1 rounded-md bg-emerald-50 px-2 py-1 font-mono text-xs font-semibold text-[#047857]">
                  <Timer size={14} weight="bold" />
                  {response
                    ? `${(response.latency_ms / 1000).toFixed(2)} s (${response.latency_ms} ms)`
                    : `${(liveElapsedMs / 1000).toFixed(2)} s`}
                </span>
                {response && (
                  <>
                    <span className="rounded bg-slate-100 px-2 py-1 font-mono text-[11px] text-slate-600">
                      RAG: {response.retrieval_ms} ms
                    </span>
                    <span className="rounded bg-slate-100 px-2 py-1 font-mono text-[11px] text-slate-600">
                      {response.question_type}
                    </span>
                  </>
                )}
              </div>

              {response && (
                <button
                  type="button"
                  onClick={copyAnswer}
                  className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  {copied ? <Check size={14} className="text-[#047857]" /> : <Copy size={14} />}
                  {copied ? "Nusxalandi" : "Nusxalash"}
                </button>
              )}
            </div>

            <div className="mt-4 whitespace-pre-line text-sm leading-relaxed text-slate-900">
              {response ? response.answer : cleanStreamPreview || "Konstitutsiya moddalari qidirilmoqda..."}
            </div>

            {response?.reasoning_summary && (
              <details className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3">
                <summary className="cursor-pointer text-xs font-semibold text-slate-600">
                  Mantiqiy Tahlil Zanjiri (&lt;tahlil&gt;)
                </summary>
                <p className="mt-2 whitespace-pre-line text-xs leading-relaxed text-slate-600">
                  {response.reasoning_summary}
                </p>
              </details>
            )}
          </section>
        )}
      </div>

      {/* Right 5 columns: Official Verbatim Constitution Sources */}
      <div className="space-y-3 lg:col-span-5">
        <div className="flex items-center justify-between rounded-xl border border-slate-200 bg-white px-4 py-3">
          <div className="flex items-center gap-2 text-xs font-semibold text-slate-800">
            <MagnifyingGlass size={15} className="text-[#047857]" />
            Tasdiqlangan Rasmiy Modda Manbalari
          </div>
          {response && (
            <span className="font-mono text-xs text-[#047857]">
              {response.cited_articles.length} ta modda
            </span>
          )}
        </div>

        {!response && !loading && (
          <div className="rounded-xl border border-dashed border-slate-300 bg-white/60 p-8 text-center">
            <Sparkle size={26} className="mx-auto text-slate-400" />
            <p className="mt-2 text-xs font-medium text-slate-600">
              Savol yuborilganda javobda keltirilgan barcha Konstitutsiya moddalarining{" "}
              <span className="font-mono">lex.uz/-6445145</span> dagi so‘zma-so‘z matni shu yerda ochiladi.
            </p>
          </div>
        )}

        {response?.citations_detail.map((cit) => (
          <ArticleCitationCard key={cit.article_number} citation={cit} />
        ))}
      </div>

      <JudgePresentationModal
        open={judgeMode}
        onClose={() => setJudgeMode(false)}
        question={submittedQuestion}
        response={response}
      />
    </div>
  );
}
