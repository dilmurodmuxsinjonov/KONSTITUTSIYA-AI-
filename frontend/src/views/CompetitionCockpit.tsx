import { useState, useEffect, useRef, type Dispatch, type SetStateAction } from "react";
import {
  PaperPlaneRight,
  Copy,
  Check,
  ChatCircleText,
  MonitorPlay,
  Timer,
  MagnifyingGlass,
  Sparkle,
  Plus,
  BookOpenText,
} from "@phosphor-icons/react";
import {
  streamQuestion,
  askQuestion,
  type AskResponse,
  type ChatHistoryMessage,
  type ChatTurn,
} from "../api";
import { ArticleCitationCard } from "../components/ArticleCitationCard";
import { JudgePresentationModal } from "../components/JudgePresentationModal";

const QUICK_PROMPTS = [
  "2026-yilgi O‘RQ-1158 Konstitutsiyaviy Qonuni bilan Konstitutsiyaning qaysi moddalariga o‘zgartish kiritilgan?",
  "Fuqaro sud qarorisiz 60 soat ushlab turildi va unga huquqlari tushuntirilmadi. Bu qonuniymi?",
  "Viloyat hokimi bir vaqtning o‘zida xalq deputatlari Kengashi raisi bo‘la oladimi?",
  "Prezident tomonidan qaytarilgan qonunni parlament qanday qilib kuchga kirita oladi?",
  "Konstitutsiyaning qaysi qoidalarini umuman qayta ko‘rib chiqish mumkin emas?",
];

interface Props {
  selectedModel: string;
  turns: ChatTurn[];
  setTurns: Dispatch<SetStateAction<ChatTurn[]>>;
}

function cleanStreamPreview(raw: string): string {
  return raw
    .replace(/<tahlil>[\s\S]*?<\/tahlil>/gi, "")
    .replace(/<\/?(?:tahlil|javob)>/gi, "")
    .trim();
}

export function CompetitionCockpit({ selectedModel, turns, setTurns }: Props) {
  const [question, setQuestion] = useState("");
  const [activeTurnId, setActiveTurnId] = useState<string | null>(() =>
    turns.length ? turns[turns.length - 1].id : null
  );
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [judgeTurnId, setJudgeTurnId] = useState<string | null>(null);
  const [liveElapsedMs, setLiveElapsedMs] = useState(0);

  const inputRef = useRef<HTMLTextAreaElement>(null);
  const threadEndRef = useRef<HTMLDivElement>(null);

  const isStreaming = turns.some((t) => t.loading);

  useEffect(() => {
    if (!isStreaming) return;
    const started = performance.now();
    const id = setInterval(() => setLiveElapsedMs(Math.round(performance.now() - started)), 45);
    return () => clearInterval(id);
  }, [isStreaming]);

  useEffect(() => {
    threadEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns.length, isStreaming]);

  // Keep activeTurnId pointing to a valid turn (latest by default)
  const inspectedTurn =
    turns.find((t) => t.id === activeTurnId) ?? (turns.length ? turns[turns.length - 1] : null);
  const inspectedResponse = inspectedTurn?.response ?? null;
  const judgeTurn = turns.find((t) => t.id === judgeTurnId && t.response) ?? null;

  const buildRecentHistory = (priorTurns: ChatTurn[]): ChatHistoryMessage[] => {
    const msgs: ChatHistoryMessage[] = [];
    for (const t of priorTurns.slice(-3)) {
      if (t.question.trim()) {
        msgs.push({ role: "user", content: t.question.trim() });
      }
      if (t.response?.answer?.trim()) {
        msgs.push({ role: "assistant", content: t.response.answer.trim() });
      }
    }
    return msgs;
  };

  const handleSubmit = async (overrideQ?: string) => {
    const q = (overrideQ ?? question).trim();
    if (!q || isStreaming) return;

    const history = buildRecentHistory(turns);
    const turnId = `turn-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    const nowLabel = new Date().toLocaleTimeString("uz-UZ", { hour: "2-digit", minute: "2-digit" });

    const newTurn: ChatTurn = {
      id: turnId,
      question: q,
      streamingText: "",
      response: null,
      loading: true,
      error: "",
      timestamp: nowLabel,
    };

    setQuestion("");
    setLiveElapsedMs(0);
    setTurns((prev) => [...prev, newTurn]);
    setActiveTurnId(turnId);

    const updateTurn = (updater: (t: ChatTurn) => ChatTurn) => {
      setTurns((prev) => prev.map((t) => (t.id === turnId ? updater(t) : t)));
    };

    try {
      await streamQuestion(
        q,
        selectedModel || undefined,
        (ev) => {
          if (ev.event === "token" && typeof ev.token === "string") {
            updateTurn((t) => ({ ...t, streamingText: t.streamingText + ev.token }));
          } else if (ev.event === "done") {
            const doneRes = ev as unknown as AskResponse;
            updateTurn((t) => ({ ...t, response: doneRes, loading: false }));
          }
        },
        history
      );
      updateTurn((t) => (t.loading ? { ...t, loading: false } : t));
    } catch {
      try {
        const res = await askQuestion(q, selectedModel || undefined, history);
        updateTurn((t) => ({ ...t, response: res, loading: false }));
      } catch (e2) {
        updateTurn((t) => ({
          ...t,
          loading: false,
          error: e2 instanceof Error ? e2.message : "Xatolik yuz berdi",
        }));
      }
    }
  };

  const handleNewChat = () => {
    if (isStreaming) return;
    setTurns([]);
    setActiveTurnId(null);
    setJudgeTurnId(null);
    setQuestion("");
    inputRef.current?.focus();
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.altKey && e.key.toLowerCase() === "n") {
        e.preventDefault();
        handleNewChat();
      } else if (e.key === "F9" && inspectedResponse && inspectedTurn) {
        e.preventDefault();
        setJudgeTurnId((prev) => (prev ? null : inspectedTurn.id));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [inspectedResponse, inspectedTurn, isStreaming]);

  const copyAnswer = (turn: ChatTurn) => {
    if (!turn.response) return;
    navigator.clipboard.writeText(turn.response.answer);
    setCopiedId(turn.id);
    setTimeout(() => setCopiedId((cur) => (cur === turn.id ? null : cur)), 1600);
  };

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
      {/* Left 7 columns: Persistent Multi-Turn Chat Thread + Anchored Input */}
      <div className="flex flex-col rounded-xl border border-slate-200 bg-white lg:col-span-7 lg:h-[calc(100vh-7.25rem)]">
        {/* Chat Header */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-5 py-3">
          <div className="flex items-center gap-2">
            <ChatCircleText size={18} weight="fill" className="text-[#047857]" />
            <span className="text-xs font-semibold tracking-wide text-slate-800 uppercase">
              Huquqiy Maslahat Chati
            </span>
            {turns.length > 0 && (
              <span className="rounded-full bg-emerald-50 px-2 py-0.5 font-mono text-[11px] font-medium text-[#047857]">
                {turns.length} ta savol-javob
              </span>
            )}
          </div>

          <div className="flex items-center gap-2">
            {turns.length > 0 && (
              <button
                type="button"
                disabled={isStreaming}
                onClick={handleNewChat}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50 active:scale-[0.98]"
                title="Alt+N — Yangi suhbat boshlash"
              >
                <Plus size={14} weight="bold" />
                Yangi suhbat
              </button>
            )}
          </div>
        </div>

        {/* Scrollable Conversation History */}
        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-4">
          {turns.length === 0 ? (
            <div className="flex h-full flex-col justify-center py-6">
              <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50/70 p-6 text-center">
                <Sparkle size={26} className="mx-auto text-[#047857]" />
                <h2 className="mt-2 text-sm font-semibold text-slate-800">
                  Muloqot tarixi saqlanadigan Konstitutsiya AI Chati
                </h2>
                <p className="mt-1 text-xs leading-relaxed text-slate-500">
                  Har bir savol va javob shu yerda ketma-ket saqlanadi — keyingi aniqlashtiruvchi savollaringizda ham oldingi muloqot mazmuni hisobga olinadi.
                </p>
              </div>

              <div className="mt-4">
                <div className="mb-2 text-[11px] font-semibold tracking-wider text-slate-500 uppercase">
                  Tezkor Boshlash Uchun Savollar
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {QUICK_PROMPTS.map((qp, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => handleSubmit(qp)}
                      className="rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-left text-xs text-slate-700 transition hover:border-[#047857]/40 hover:bg-emerald-50/50"
                    >
                      {qp.length > 72 ? qp.slice(0, 72) + "…" : qp}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            turns.map((turn, idx) => {
              const isSelected = inspectedTurn?.id === turn.id;
              const preview = cleanStreamPreview(turn.streamingText);
              return (
                <div key={turn.id} className="space-y-3">
                  {/* User Bubble */}
                  <div className="flex justify-end">
                    <div className="max-w-[85%] rounded-2xl rounded-br-sm bg-[#0F172A] px-4 py-2.5 text-sm leading-relaxed text-white shadow-xs">
                      <div className="whitespace-pre-line">{turn.question}</div>
                      <div className="mt-1 text-right font-mono text-[10px] text-slate-400">
                        #{idx + 1} · {turn.timestamp}
                      </div>
                    </div>
                  </div>

                  {/* Assistant Bubble */}
                  <div
                    onClick={() => setActiveTurnId(turn.id)}
                    className={`cursor-pointer rounded-2xl rounded-tl-sm border p-4 transition ${
                      isSelected
                        ? "border-[#047857]/50 bg-emerald-50/20 ring-1 ring-[#047857]/20"
                        : "border-slate-200 bg-white hover:border-slate-300"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-2.5">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="inline-flex items-center gap-1 rounded-md bg-emerald-50 px-2 py-0.5 font-mono text-[11px] font-semibold text-[#047857]">
                          <Timer size={13} weight="bold" />
                          {turn.response
                            ? `${(turn.response.latency_ms / 1000).toFixed(2)} s`
                            : `${(liveElapsedMs / 1000).toFixed(2)} s`}
                        </span>
                        {turn.response && (
                          <>
                            <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">
                              RAG: {turn.response.retrieval_ms} ms
                            </span>
                            {turn.response.tokens_per_sec > 0 && (
                              <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">
                                {turn.response.tokens_per_sec} tok/s
                              </span>
                            )}
                            <span className="inline-flex items-center gap-1 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-700">
                              <BookOpenText size={11} className="text-[#047857]" />
                              {turn.response.cited_articles.length} modda
                            </span>
                          </>
                        )}
                      </div>

                      {turn.response && (
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setActiveTurnId(turn.id);
                              setJudgeTurnId(turn.id);
                            }}
                            className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                          >
                            <MonitorPlay size={13} className="text-[#047857]" />
                            Hakam
                          </button>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              copyAnswer(turn);
                            }}
                            className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                          >
                            {copiedId === turn.id ? (
                              <Check size={13} className="text-[#047857]" />
                            ) : (
                              <Copy size={13} />
                            )}
                            {copiedId === turn.id ? "Nusxalandi" : "Nusxa"}
                          </button>
                        </div>
                      )}
                    </div>

                    {turn.error ? (
                      <div className="mt-3 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-700">
                        {turn.error}
                      </div>
                    ) : (
                      <div className="mt-3 whitespace-pre-line text-sm leading-relaxed text-slate-900">
                        {turn.response
                          ? turn.response.answer
                          : preview || "Konstitutsiya va kodeks moddalari tahlil qilinmoqda..."}
                      </div>
                    )}

                    {turn.response?.reasoning_summary && (
                      <details
                        onClick={(e) => e.stopPropagation()}
                        className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-2.5"
                      >
                        <summary className="cursor-pointer text-[11px] font-semibold text-slate-600">
                          Mantiqiy Tahlil Zanjiri (&lt;tahlil&gt;)
                        </summary>
                        <p className="mt-1.5 whitespace-pre-line text-xs leading-relaxed text-slate-600">
                          {turn.response.reasoning_summary}
                        </p>
                      </details>
                    )}
                  </div>
                </div>
              );
            })
          )}
          <div ref={threadEndRef} />
        </div>

        {/* Anchored Multi-Turn Chat Input Composer */}
        <div className="border-t border-slate-200 bg-slate-50/70 p-4">
          <div className="flex flex-col gap-2">
            <textarea
              id="question-input"
              ref={inputRef}
              rows={2}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  handleSubmit();
                }
              }}
              placeholder={
                turns.length > 0
                  ? "Davomiy savol yozing (masalan: Agar u 17 yoshda bo‘lsa-chi? Yoki yangi mavzu)..."
                  : "Savolingizni yozing (Lotin yoki Kirill)..."
              }
              className="w-full resize-none rounded-lg border border-slate-200 bg-white px-3.5 py-2.5 text-sm leading-relaxed text-slate-900 placeholder:text-slate-400 focus:border-[#047857] focus:outline-none"
            />
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-mono text-[11px] text-slate-400">
                Enter — Yuborish | Shift+Enter — Yangi qator | Alt+N — Yangi suhbat | F9 — Hakam
              </span>
              <button
                type="button"
                disabled={isStreaming || !question.trim()}
                onClick={() => handleSubmit()}
                className="inline-flex items-center gap-2 rounded-lg bg-[#047857] px-4 py-2 text-xs font-semibold text-white transition hover:bg-[#065f46] disabled:cursor-not-allowed disabled:opacity-50 active:scale-[0.98]"
              >
                <PaperPlaneRight size={15} weight="bold" />
                {isStreaming
                  ? `Javob yozilmoqda (${(liveElapsedMs / 1000).toFixed(1)}s)`
                  : "Yuborish"}
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Right 5 columns: Official Verbatim Constitution Sources for Selected Turn */}
      <div className="space-y-3 lg:col-span-5">
        <div className="flex items-center justify-between rounded-xl border border-slate-200 bg-white px-4 py-3">
          <div className="flex items-center gap-2 text-xs font-semibold text-slate-800">
            <MagnifyingGlass size={15} className="text-[#047857]" />
            Tasdiqlangan Rasmiy Modda Manbalari
          </div>
          {inspectedResponse && (
            <span className="font-mono text-xs text-[#047857]">
              {inspectedResponse.cited_articles.length} ta modda
            </span>
          )}
        </div>

        {!inspectedResponse && !isStreaming && (
          <div className="rounded-xl border border-dashed border-slate-300 bg-white/60 p-8 text-center">
            <Sparkle size={26} className="mx-auto text-slate-400" />
            <p className="mt-2 text-xs font-medium text-slate-600">
              Savol yuborilganda javobda keltirilgan barcha Konstitutsiya moddalarining{" "}
              <span className="font-mono">lex.uz/-6445145</span> dagi so‘zma-so‘z matni shu yerda ochiladi. Chatdagi istalgan javobni bosib, uning manbalarini ko‘rishingiz mumkin.
            </p>
          </div>
        )}

        {inspectedResponse?.citations_detail.map((cit) => (
          <ArticleCitationCard key={cit.article_number} citation={cit} />
        ))}
      </div>

      <JudgePresentationModal
        open={Boolean(judgeTurn)}
        onClose={() => setJudgeTurnId(null)}
        question={judgeTurn?.question ?? ""}
        response={judgeTurn?.response ?? null}
      />
    </div>
  );
}
