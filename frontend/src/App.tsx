import { useEffect, useState } from "react";
import { fetchStatus, freezeOffline, type SystemStatus } from "./api";
import { HeaderStatus } from "./components/HeaderStatus";
import { CompetitionCockpit } from "./views/CompetitionCockpit";
import { ExplorerView } from "./views/ExplorerView";
import { BatchEvaluatorView } from "./views/BatchEvaluatorView";
import { TeamBenchmarkView } from "./views/TeamBenchmarkView";

export function App() {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [activeTab, setActiveTab] = useState<"cockpit" | "explorer" | "batch" | "benchmark">("cockpit");
  const [selectedModel, setSelectedModel] = useState("");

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
        {activeTab === "cockpit" && <CompetitionCockpit selectedModel={selectedModel} />}
        {activeTab === "explorer" && <ExplorerView />}
        {activeTab === "batch" && <BatchEvaluatorView selectedModel={selectedModel} />}
        {activeTab === "benchmark" && <TeamBenchmarkView selectedModel={selectedModel} />}
      </main>
    </div>
  );
}

export default App;
