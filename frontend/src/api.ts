export interface CitationDetail {
  article_number: number;
  section_title: string;
  chapter_title: string;
  official_text: string;
  amendment_note: string;
}

export interface ChatHistoryMessage {
  role: "user" | "assistant";
  content: string;
}

export interface ChatTurn {
  id: string;
  question: string;
  streamingText: string;
  response: AskResponse | null;
  loading: boolean;
  error: string;
  timestamp: string;
}

export interface AskResponse {
  answer: string;
  reasoning_summary: string;
  cited_articles: number[];
  citations_detail: CitationDetail[];
  question_type: string;
  retrieval_ms: number;
  latency_ms: number;
  tokens_per_sec: number;
  model_used: string;
  offline_locked: boolean;
  integrity_seal: string;
}

export interface SystemStatus {
  status: string;
  active_model: string;
  available_models: string[];
  hardware: {
    tier: string;
    vram_mb: number;
    cpu_cores: number;
    recommended_fallback: string;
  };
  offline_locked: boolean;
  integrity_seal: string;
  corpus: {
    edition: string;
    sections: number;
    chapters: number;
    articles: number;
    indexed_search_units: number;
  };
}

export interface ArticleRecord {
  article_number: number;
  section_number: number;
  section_title: string;
  chapter_number: number | null;
  chapter_title: string;
  full_text: string;
  amendments: string[];
  commentaries: { text: string; linked_doc_ids: string[] }[];
}

export interface BenchmarkResult {
  model_used: string;
  total_questions: number;
  correct_count: number;
  accuracy_pct: number;
  citation_hit_pct: number;
  avg_total_score_out_of_12: number;
  avg_latency_ms: number;
  by_category: Record<
    string,
    {
      count: number;
      accuracy_pct: number;
      avg_score: number;
      avg_latency_ms: number;
    }
  >;
  details: Array<{
    id: number;
    category: string;
    difficulty: string;
    question: string;
    answer: string;
    reference_answer: string;
    required_articles: number[];
    cited_articles: number[];
    is_correct: boolean;
    score_correctness: number;
    score_citation: number;
    score_completeness: number;
    speed_bonus: number;
    total_score: number;
    latency_ms: number;
  }>;
}

export async function fetchStatus(): Promise<SystemStatus> {
  const res = await fetch("/api/v1/status");
  if (!res.ok) throw new Error("Server bilan aloqa o'rnatib bo'lmadi");
  return res.json();
}

export async function freezeOffline(): Promise<{ offline_locked: boolean; integrity_seal: string }> {
  const res = await fetch("/api/v1/freeze", { method: "POST" });
  if (!res.ok) throw new Error("Oflayn muhrlashda xatolik");
  return res.json();
}

export async function askQuestion(
  question: string,
  model?: string,
  history: ChatHistoryMessage[] = []
): Promise<AskResponse> {
  const res = await fetch("/api/v1/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, model, history }),
  });
  if (!res.ok) throw new Error("So'rov bajarilmadi");
  return res.json();
}

export async function streamQuestion(
  question: string,
  model: string | undefined,
  onEvent: (ev: { event: string; [key: string]: unknown }) => void,
  history: ChatHistoryMessage[] = []
): Promise<void> {
  const res = await fetch("/api/v1/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, model, history }),
  });
  if (!res.ok || !res.body) throw new Error("Oqimli javob xatoligi");

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n\n");
    buffer = lines.pop() ?? "";
    for (const chunk of lines) {
      const line = chunk.trim();
      if (!line.startsWith("data: ")) continue;
      try {
        const parsed = JSON.parse(line.slice(6));
        onEvent(parsed);
      } catch {
        // ignore malformed chunk
      }
    }
  }
}

export async function fetchArticles(search = ""): Promise<{
  sections: Array<{ section_number: number; full_header: string; start_article: number; end_article: number }>;
  chapters: Array<{ chapter_number: number; section_number: number; full_header: string; start_article: number; end_article: number }>;
  articles: ArticleRecord[];
}> {
  const q = encodeURIComponent(search);
  const res = await fetch(`/api/v1/articles?search=${q}`);
  if (!res.ok) throw new Error("Moddalarni yuklab bo'lmadi");
  return res.json();
}

export async function runBatch(questions: string[], model?: string) {
  const res = await fetch("/api/v1/batch", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ questions, model }),
  });
  if (!res.ok) throw new Error("Batch bajarishda xatolik");
  return res.json();
}

export async function runBenchmark(limit = 40, model?: string): Promise<BenchmarkResult> {
  const res = await fetch("/api/v1/benchmark/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ limit, model }),
  });
  if (!res.ok) throw new Error("Benchmark bajarishda xatolik");
  return res.json();
}
