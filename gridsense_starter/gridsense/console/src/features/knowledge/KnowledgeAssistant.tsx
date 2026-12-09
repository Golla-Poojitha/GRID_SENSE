import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AgenticChat } from "./AgenticChat";
import { AgenticSkillsPanel, type SkillId } from "./AgenticSkillsPanel";
import { DocumentsTab } from "./DocumentsTab";
import { GroundedQaTab } from "./GroundedQaTab";
import { fetchSkills, saveSkillExchange } from "./api";
import { KnowledgeLoadingSkeleton } from "./StateViews";
import type { ChatMessage } from "./types";
import "./knowledge.css";

type ActiveTab = "chat" | "qa" | "documents";

const DEFAULT_ACTIVE_SKILLS = [
  "knowledge_qa",
  "forecast_assessment",
  "anomaly_assessment",
  "knowledge_documents",
  "model_report",
];

export default function KnowledgeAssistant({ canManageDocuments = true }: { canManageDocuments?: boolean } = {}) {
  const [activeTab, setActiveTab] = useState<ActiveTab>("chat");
  const queryClient = useQueryClient();
  const skillsQuery = useQuery({ queryKey: ["knowledge", "skills"], queryFn: fetchSkills, retry: false });
  const skills = skillsQuery.data?.skills ?? [];
  const canAskQuestions = skills.some((skill) => skill.id === "knowledge_qa");
  const canReadDocuments = skills.some((skill) => skill.id === "knowledge_documents");
  const [activeSkills, setActiveSkills] = useState<string[]>([]);
  const initializedSkillKey = useRef("");
  const availableSkillKey = skills.map((skill) => skill.id).sort().join("|");

  useEffect(() => {
    if (activeTab === "documents" && !canReadDocuments) setActiveTab("chat");
  }, [activeTab, canReadDocuments]);

  useEffect(() => {
    if (!availableSkillKey) {
      initializedSkillKey.current = "";
      setActiveSkills([]);
      return;
    }
    const permittedList = availableSkillKey.split("|");
    const permittedSkills = new Set(permittedList);
    if (initializedSkillKey.current !== availableSkillKey) {
      initializedSkillKey.current = availableSkillKey;
      const defaults = DEFAULT_ACTIVE_SKILLS.filter((id) => permittedSkills.has(id));
      if (defaults.length > 0) {
        setActiveSkills(defaults);
      } else {
        const fallback = permittedList.filter((id) => id !== "csv_ingestion").slice(0, 1);
        setActiveSkills(fallback);
      }
      return;
    }
    setActiveSkills((current) => current.filter((skill) => permittedSkills.has(skill)));
  }, [availableSkillKey]);

  async function recordSkillExchange(skill: SkillId, userMessage: string, assistantMessage: string) {
    await queryClient.cancelQueries({ queryKey: ["knowledge", "chat", "history"] });
    const exchange = await saveSkillExchange(skill, userMessage, assistantMessage);
    queryClient.setQueryData<{ messages: ChatMessage[] }>(["knowledge", "chat", "history"], (current) => ({
      messages: [...(current?.messages ?? []), ...exchange.messages],
    }));
  }

  return <main className="knowledge-page">
    <header className="knowledge-heading">
      <div>
        <span className="knowledge-eyebrow">GridSense Agentic Assistant</span>
        <h1>Knowledge &amp; Agentic</h1>
        <p>Ask general questions in chat, or use a permitted skill to read live GridSense services and complete approved workflows.</p>
      </div>
      <div className="knowledge-tab-group" role="tablist" aria-label="Knowledge sections">
        <button type="button" role="tab" aria-selected={activeTab === "chat"}
          className={activeTab === "chat" ? "knowledge-tab active" : "knowledge-tab"} onClick={() => setActiveTab("chat")}>Agentic chat</button>
        {canAskQuestions && <button type="button" role="tab" aria-selected={activeTab === "qa"}
          className={activeTab === "qa" ? "knowledge-tab active" : "knowledge-tab"} onClick={() => setActiveTab("qa")}>Grounded Q&amp;A</button>}
        {canReadDocuments && <button type="button" role="tab" aria-selected={activeTab === "documents"}
          className={activeTab === "documents" ? "knowledge-tab active" : "knowledge-tab"} onClick={() => setActiveTab("documents")}>Document corpus</button>}
      </div>
    </header>

    {activeTab === "documents" ? <DocumentsTab canManageDocuments={canManageDocuments} /> : activeTab === "qa" ? <GroundedQaTab /> : <>
      {skillsQuery.isLoading && <KnowledgeLoadingSkeleton label="Loading role permissions and Agentic skills…" />}
      {skillsQuery.error && <p className="knowledge-refusal-reason" role="alert">Could not load Agentic skills. Check your session and try again.</p>}
      {skillsQuery.data && <AgenticSkillsPanel role={skillsQuery.data.role} skills={skills}
        activeSkills={activeSkills} onActiveSkillsChange={setActiveSkills}
        onSkillExchange={recordSkillExchange} onOpenDocuments={() => setActiveTab("documents")} />}
      <AgenticChat canAsk={canAskQuestions || activeSkills.length > 0} activeSkills={activeSkills} />
    </>}
  </main>;
}
