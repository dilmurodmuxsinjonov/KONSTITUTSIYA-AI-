import { useEffect, useState } from "react";
import { fetchStatus, freezeOffline, type ChatTurn, type SystemStatus } from "./api";
import { HeaderStatus } from "./components/HeaderStatus";
import { CompetitionCockpit } from "./views/CompetitionCockpit";
import { ExplorerView } from "./views/ExplorerView";
import { BatchEvaluatorView } from "./views/BatchEvaluatorView";
import { TeamBenchmarkView } from "./views/TeamBenchmarkView";

const CHAT_STORAGE_KEY = "konstitutsiya_chat_turns_v1";

function loadInitialTurns(): ChatTurn[] {
  try {
    const raw = localStorage.getItem(CHAT_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter((t): t is ChatTurn => Boolean(t && typeof t.id === "string" && typeof t.question === "string"))
      .map((t) => ({ ...t, loading: false }));
  } catch {
    return [];
  }
}

export function App() {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [activeTab, setActiveTab] = useState<"cockpit" | "explorer" | "batch" | "benchmark">("cockpit");
  const [selectedModel, setSelectedModel] = useState("");
  const [chatTurns, setChatTurns] = useState<ChatTurn[]>(loadInitialTurns);

  useEffect(() => {
    try {
      const serializable = chatTurns.filter((t) => !t.loading).slice(-40);
      localStorage.setItem(CHAT_STORAGE_KEY, JSON.stringify(serializable));
    } catch {
      // Ignore storage quota errors cleanly
    }
  }, [chatTurns]);

  useEffect(() => {
    fetchStatus()
      .then((s) => {
        setStatus(s);
        setSelectedModel(s.active_model);
      })
      .catch(() => {});
  }, []);

  const handleFreeze = async () => {
    const res = await freezeOffline();
    setStatus((prev) =>
      prev ? { ...prev, offline_locked: res.offline_locked, integrity_seal: res.integrity_seal } : prev
    );
  };

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A]">
      <HeaderStatus
        status={status}
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        selectedModel={selectedModel}
        setSelectedModel={setSelectedModel}
        onFreeze={handleFreeze}
      />

      <main className="mx-auto max-w-[1440px] px-4 py-6 sm:px-6">
        {activeTab === "cockpit" && (
          <CompetitionCockpit
            selectedModel={selectedModel}
            turns={chatTurns}
            setTurns={setChatTurns}
          />
        )}
        {activeTab === "explorer" && <ExplorerView />}
        {activeTab === "batch" && <BatchEvaluatorView selectedModel={selectedModel} />}
        {activeTab === "benchmark" && <TeamBenchmarkView selectedModel={selectedModel} />}
      </main>
    </div>
  );
}

export default App;
