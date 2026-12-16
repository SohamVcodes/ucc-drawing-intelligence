import React, { useEffect, useState } from "react";
import { api } from "./api/client";
import { Sidebar } from "./components/Sidebar";
import { NavSection } from "./types";
import { DashboardPage } from "./pages/DashboardPage";
import { ProjectSetupPage } from "./pages/ProjectSetupPage";
import { ExtractionPage } from "./pages/ExtractionPage";
import { DrawingViewerPage } from "./pages/DrawingViewerPage";
import { ReviewApprovalPage } from "./pages/ReviewApprovalPage";
import { CategorySymbolManagerPage } from "./pages/CategorySymbolManagerPage";
import { HistoricalIntelligencePage } from "./pages/HistoricalIntelligencePage";
import { AnalyticsParetoPage } from "./pages/AnalyticsParetoPage";
import { ExportTrackerPage } from "./pages/ExportTrackerPage";
import { SettingsPage } from "./pages/SettingsPage";

export const App: React.FC = () => {
  const [section, setSection] = useState<NavSection>("dashboard");
  const [selectedDocId, setSelectedDocId] = useState<number | null>(null);
  const [counts, setCounts] = useState({ pending: 0, approved: 0, total: 0 });

  const refreshSidebarCounts = async () => {
    try {
      const dash = await api.getDashboard();
      const k = dash.kpis;
      const approved = k.ai_approved_comments + k.human_approved_comments + k.human_modified_comments;
      setCounts({
        pending: k.pending_review_comments,
        approved,
        total: k.total_extracted_comments,
      });
    } catch {
      // ignore background poll failures
    }
  };

  useEffect(() => {
    refreshSidebarCounts();
    const timer = setInterval(refreshSidebarCounts, 5000);
    return () => clearInterval(timer);
  }, []);

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      <Sidebar
        active={section}
        onNavigate={setSection}
        pendingCount={counts.pending}
        approvedCount={counts.approved}
        totalCount={counts.total}
      />
      <main className="flex-1 min-w-0 p-6 overflow-y-auto">
        {section === "dashboard" && <DashboardPage onNavigate={setSection} />}
        {section === "projects" && (
          <ProjectSetupPage
            onNavigate={setSection}
            onSelectDocForExtraction={(docId) => setSelectedDocId(docId)}
          />
        )}
        {section === "extraction" && (
          <ExtractionPage
            preselectedDocId={selectedDocId}
            onNavigate={setSection}
            onOpenViewer={(docId) => {
              setSelectedDocId(docId);
              setSection("viewer");
            }}
          />
        )}
        {section === "viewer" && <DrawingViewerPage initialDocId={selectedDocId} onNavigate={setSection} />}
        {section === "review" && (
          <ReviewApprovalPage
            onDataChanged={refreshSidebarCounts}
            onOpenViewer={(docId) => {
              setSelectedDocId(docId);
              setSection("viewer");
            }}
          />
        )}
        {section === "categories" && <CategorySymbolManagerPage />}
        {section === "history" && <HistoricalIntelligencePage />}
        {section === "analytics" && <AnalyticsParetoPage />}
        {section === "exports" && <ExportTrackerPage />}
        {section === "settings" && <SettingsPage />}
      </main>
    </div>
  );
};

export default App;
