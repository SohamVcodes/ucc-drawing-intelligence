import React, { useEffect, useState } from "react";
import { api } from "./api/client";
import { Sidebar } from "./components/Sidebar";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { NavSection } from "./types";
import { AuthPage } from "./pages/AuthPage";
import { AdminUsersPage } from "./pages/AdminUsersPage";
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

const AuthenticatedApp: React.FC = () => {
  const { user, loading, isAdmin, setUser, logout } = useAuth();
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
    if (!user) return;
    refreshSidebarCounts();
    const timer = setInterval(refreshSidebarCounts, 5000);
    return () => clearInterval(timer);
  }, [user]);

  useEffect(() => {
    if (user && !isAdmin && (section === "admin" || section === "settings")) {
      setSection("dashboard");
    }
  }, [user, isAdmin, section]);

  if (loading) {
    return (
      <div className="min-h-screen bg-slate-900 flex items-center justify-center text-slate-300 text-sm">
        Checking session...
      </div>
    );
  }

  if (!user) {
    return (
      <AuthPage
        onAuthenticated={(u) => {
          setSection("dashboard");
          setSelectedDocId(null);
          setUser(u);
        }}
      />
    );
  }

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      <Sidebar
        active={section}
        onNavigate={setSection}
        pendingCount={counts.pending}
        approvedCount={counts.approved}
        totalCount={counts.total}
        user={user}
        onLogout={logout}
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
        {section === "admin" && isAdmin && <AdminUsersPage />}
        {section === "settings" && isAdmin && <SettingsPage />}
      </main>
    </div>
  );
};

export const App: React.FC = () => (
  <AuthProvider>
    <AuthenticatedApp />
  </AuthProvider>
);

export default App;
