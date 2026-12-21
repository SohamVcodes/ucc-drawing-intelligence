import React, { useEffect, useState } from "react";
import { CheckCircle2, Eye, Loader2, Pause, Play, RefreshCw, Square, XCircle } from "lucide-react";
import { api } from "../api/client";
import { ExtractionJob, NavSection, ProjectItem } from "../types";
import { ApiLimitAlert, ApiLimitAlertData } from "../components/ApiLimitAlert";
import { StatusBadge } from "../components/StatusBadge";

export const ExtractionPage: React.FC<{
  preselectedDocId: number | null;
  onNavigate: (s: NavSection) => void;
  onOpenViewer: (docId: number) => void;
}> = ({ preselectedDocId, onNavigate, onOpenViewer }) => {
  const [projects, setProjects] = useState<ProjectItem[]>([]);
  const [jobs, setJobs] = useState<ExtractionJob[]>([]);
  const [usageScope, setUsageScope] = useState<"active" | "selected" | "all">("active");
  const [apiUsage, setApiUsage] = useState<any>({
    total_input_tokens: 0,
    total_output_tokens: 0,
    total_tokens: 0,
    total_estimated_cost_usd: 0,
    active_drawings_input_tokens: 0,
    active_drawings_output_tokens: 0,
    active_drawings_total_tokens: 0,
    active_drawings_cost_usd: 0,
    cached_hits: 0,
    by_document: [],
  });
  const [selectedDocId, setSelectedDocId] = useState<number | null>(preselectedDocId);
  const [pageStart, setPageStart] = useState<number>(1);
  const [pageEnd, setPageEnd] = useState<number>(1);
  const [cloudConsent, setCloudConsent] = useState<boolean>(true);
  const [starting, setStarting] = useState<boolean>(false);
  const [cancellingUid, setCancellingUid] = useState<string | null>(null);
  const [apiLimitAlert, setApiLimitAlert] = useState<ApiLimitAlertData | null>(null);
  const [err, setErr] = useState<string>("");

  const allDocs = projects.flatMap((p) => p.documents.map((d) => ({ ...d, projectName: p.plant_name })));
  const selectedDoc = allDocs.find((d) => d.id === selectedDocId) || allDocs[0] || null;
  const activeSelectedJob = selectedDoc
    ? jobs.find((j) => j.document_id === selectedDoc.id && (j.status === "queued" || j.status === "running"))
    : null;

  const refresh = async () => {
    try {
      const [projs, jobRes] = await Promise.all([api.listProjects(), api.listJobs()]);
      setProjects(projs);
      setJobs(jobRes.jobs);
      setApiUsage(jobRes.api_usage);
      setApiLimitAlert(jobRes.api_limit_alert || null);
      const docs = projs.flatMap((p: ProjectItem) => p.documents);
      if (!selectedDocId && docs.length > 0) {
        setSelectedDocId(docs[0].id);
        setPageEnd(Math.min(docs[0].page_count, 5));
      }
    } catch (e: any) {
      setErr(e.message);
    }
  };

  useEffect(() => {
    if (preselectedDocId) {
      setSelectedDocId(preselectedDocId);
    }
  }, [preselectedDocId]);

  useEffect(() => {
    refresh();
    const hasRunning = jobs.some((j) => j.status === "queued" || j.status === "running");
    const timer = setInterval(refresh, hasRunning ? 1200 : 3000);
    return () => clearInterval(timer);
  }, [jobs.some((j) => j.status === "queued" || j.status === "running")]);

  useEffect(() => {
    if (selectedDoc) {
      setPageStart(1);
      setPageEnd(Math.min(selectedDoc.page_count, 10));
    }
  }, [selectedDoc?.id]);

  const handleStart = async () => {
    if (!selectedDoc || starting || activeSelectedJob) return;
    setErr("");
    setStarting(true);
    try {
      await api.startJob({
        document_id: selectedDoc.id,
        page_start: pageStart,
        page_end: pageEnd,
        cloud_consent_confirmed: cloudConsent,
        dpi: 0,
      });
      await refresh();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setStarting(false);
    }
  };

  const handleCancel = async (jobUid: string) => {
    setErr("");
    setCancellingUid(jobUid);
    try {
      await api.cancelJob(jobUid);
      await refresh();
    } catch (e: any) {
      setErr(e.message || "Failed to cancel job.");
    } finally {
      setCancellingUid(null);
    }
  };

  const selectedDocUsage = (apiUsage.by_document || []).find((d: any) => d.document_id === selectedDoc?.id) || null;
  const shownInput =
    usageScope === "selected"
      ? selectedDocUsage?.input_tokens ?? 0
      : usageScope === "active"
        ? apiUsage.active_drawings_input_tokens ?? 0
        : apiUsage.total_input_tokens ?? 0;
  const shownOutput =
    usageScope === "selected"
      ? selectedDocUsage?.output_tokens ?? 0
      : usageScope === "active"
        ? apiUsage.active_drawings_output_tokens ?? 0
        : apiUsage.total_output_tokens ?? 0;
  const shownCost =
    usageScope === "selected"
      ? selectedDocUsage?.estimated_cost_usd ?? 0
      : usageScope === "active"
        ? apiUsage.active_drawings_cost_usd ?? 0
        : apiUsage.total_estimated_cost_usd ?? 0;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Page-Wise AI Extraction Engine</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            App-isolated Gemini token tracking (excludes external projects on your Google account).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3 text-xs bg-white border border-slate-200 rounded-lg px-3 py-2">
          <select
            value={usageScope}
            onChange={(e) => setUsageScope(e.target.value as any)}
            className="px-2 py-1 border border-slate-200 rounded bg-slate-50 text-slate-700 font-medium"
          >
            <option value="active">This UCC Workspace (Active Drawings)</option>
            {selectedDoc && <option value="selected">Selected Drawing: {selectedDoc.file_name}</option>}
            <option value="all">All Historical App Logs</option>
          </select>
          <span>In: <strong>{shownInput.toLocaleString()}</strong></span>
          <span>Out: <strong>{shownOutput.toLocaleString()}</strong></span>
          <span>Total: <strong>{(shownInput + shownOutput).toLocaleString()}</strong></span>
          <span>Est. Cost: <strong>${shownCost.toFixed(4)}</strong></span>
        </div>
      </div>

      {apiLimitAlert && (
        <ApiLimitAlert
          alert={apiLimitAlert}
          onOpenSettings={() => onNavigate("settings")}
          onRetry={
            apiLimitAlert.job_uid
              ? () => api.retryFailedJob(apiLimitAlert.job_uid!).then(refresh)
              : undefined
          }
        />
      )}
      {err && <div className="p-3 bg-rose-50 border border-rose-200 text-rose-800 rounded-lg text-xs">{err}</div>}

      {/* Live Status & Progress Banner for Selected / Recently Extracted Drawing */}
      {(() => {
        const focusJob = selectedDoc ? jobs.find((j) => j.document_id === selectedDoc.id) : jobs[0];
        if (!focusJob || !selectedDoc) return null;
        const pct = focusJob.total_pages > 0 ? Math.min(100, Math.round((focusJob.processed_pages / focusJob.total_pages) * 100)) : 0;
        const isActive = focusJob.status === "queued" || focusJob.status === "running";
        const isDone = focusJob.status === "completed" || focusJob.status === "completed_with_errors";
        return (
          <div className={`rounded-xl border p-4 shadow-xs space-y-2.5 ${
            isDone
              ? "bg-emerald-50/70 border-emerald-200"
              : isActive
              ? "bg-blue-50/70 border-blue-200"
              : "bg-white border-slate-200"
          }`}>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                {isActive && <Loader2 className="w-4 h-4 text-blue-600 animate-spin" />}
                {isDone && <CheckCircle2 className="w-4 h-4 text-emerald-600" />}
                <div>
                  <div className="text-sm font-semibold text-slate-900">
                    {selectedDoc.file_name} — <span className="font-mono text-xs">{focusJob.job_uid}</span>
                  </div>
                  <div className="text-xs text-slate-600">
                    Progress: <strong>{focusJob.processed_pages} / {focusJob.total_pages}</strong> pages ({pct}%) ·
                    Saved: <strong>{focusJob.stats?.created ?? 0}</strong> ·
                    Pending Review: <strong>{focusJob.stats?.uncertain ?? 0}</strong> ·
                    Excluded: <strong>{focusJob.stats?.excluded ?? 0}</strong>
                  </div>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <StatusBadge status={focusJob.status} />
                {(isDone || focusJob.processed_pages > 0) && (
                  <button
                    onClick={() => onOpenViewer(selectedDoc.id)}
                    className="px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold flex items-center gap-1.5 shadow-xs"
                  >
                    <Eye className="w-3.5 h-3.5" /> Open Drawing & Comment Viewer
                  </button>
                )}
              </div>
            </div>
            <div className="w-full h-2 bg-slate-200 rounded-full overflow-hidden">
              <div
                className={`h-full transition-all duration-300 ${
                  focusJob.status === "failed"
                    ? "bg-rose-500"
                    : isDone
                    ? "bg-emerald-500"
                    : "bg-blue-600"
                }`}
                style={{ width: `${pct}%` }}
              />
            </div>
            {focusJob.error_message && (
              <div className="text-xs text-rose-700 font-medium">{focusJob.error_message}</div>
            )}
          </div>
        );
      })()}

      <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-3 shadow-xs">
        <h2 className="text-sm font-semibold text-slate-800">Start New Extraction Job</h2>
        {allDocs.length === 0 ? (
          <div className="text-xs text-slate-500 py-3">
            No uploaded drawings yet. Go to <button onClick={() => onNavigate("projects")} className="text-blue-600 underline">Drawing Upload</button>.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-6 gap-3 items-end text-xs">
            <label className="md:col-span-3 space-y-1">
              <span className="text-slate-600">Select Drawing File</span>
              <select
                value={selectedDoc?.id ?? ""}
                onChange={(e) => setSelectedDocId(Number(e.target.value))}
                className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg"
              >
                {allDocs.map((d) => (
                  <option key={d.id} value={d.id}>
                    [{d.projectName}] {d.file_name} ({d.page_count}p)
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-slate-600">Page Start</span>
              <input
                type="number"
                min={1}
                max={selectedDoc?.page_count || 1}
                value={pageStart}
                onChange={(e) => setPageStart(Number(e.target.value))}
                className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-600">Page End (max {selectedDoc?.page_count || 1})</span>
              <input
                type="number"
                min={pageStart}
                max={selectedDoc?.page_count || 1}
                value={pageEnd}
                onChange={(e) => setPageEnd(Number(e.target.value))}
                className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg"
              />
            </label>
            {activeSelectedJob ? (
              <button
                onClick={() => handleCancel(activeSelectedJob.job_uid)}
                disabled={cancellingUid === activeSelectedJob.job_uid}
                className="py-2 px-4 rounded-lg bg-rose-600 text-white font-semibold hover:bg-rose-700 disabled:opacity-50 flex items-center justify-center gap-1.5"
              >
                <XCircle className="w-3.5 h-3.5" />
                {cancellingUid === activeSelectedJob.job_uid ? "Cancelling..." : "Cancel Active Job"}
              </button>
            ) : (
              <button
                onClick={handleStart}
                disabled={starting}
                className="py-2 px-4 rounded-lg bg-blue-600 text-white font-semibold hover:bg-blue-700 disabled:opacity-50 flex items-center justify-center gap-1.5"
              >
                <Play className="w-3.5 h-3.5" /> {starting ? "Starting..." : "Start Extraction"}
              </button>
            )}
          </div>
        )}
        <label className="flex items-center gap-2 text-xs text-slate-600 pt-1">
          <input type="checkbox" checked={cloudConsent} onChange={(e) => setCloudConsent(e.target.checked)} />
          Confirm cloud-processing consent for the selected drawing pages before sending to the configured AI provider API.
        </label>
      </div>

      {/* Job History Table */}
      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden shadow-xs">
        <div className="px-4 py-3 border-b border-slate-200 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-800">Extraction Jobs</h2>
          <button onClick={refresh} className="text-xs text-blue-600 flex items-center gap-1 hover:underline">
            <RefreshCw className="w-3.5 h-3.5" /> Refresh
          </button>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="bg-slate-50 text-slate-600 border-b border-slate-200">
              <tr>
                <th className="px-3 py-2">Job ID</th>
                <th className="px-3 py-2">Document</th>
                <th className="px-3 py-2">Provider / Model</th>
                <th className="px-3 py-2">Pages</th>
                <th className="px-3 py-2">Results Breakdown</th>
                <th className="px-3 py-2">Tokens & Cost</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2 text-right">Controls</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {jobs.length === 0 ? (
                <tr><td colSpan={8} className="px-4 py-6 text-center text-slate-400">No extraction jobs started yet.</td></tr>
              ) : (
                jobs.map((j) => (
                  <tr key={j.job_uid}>
                    <td className="px-3 py-2 font-mono">{j.job_uid}</td>
                    <td className="px-3 py-2 font-medium text-slate-800">{j.file_name}</td>
                    <td className="px-3 py-2">{j.provider} / {j.model_name}</td>
                    <td className="px-3 py-2">
                      {j.processed_pages} / {j.total_pages} (p.{j.page_start}-{j.page_end})
                    </td>
                    <td className="px-3 py-2 text-slate-600">
                      Total: {j.stats.created || 0} | Uncertain: {j.stats.uncertain || 0} | Excluded: {j.stats.excluded || 0} | Dup: {j.stats.duplicates || 0}
                      {j.error_message && (
                        <div
                          className={`mt-1 px-2 py-1 rounded text-[11px] font-medium max-w-md break-words ${
                            j.error_kind === "quota_limit" || j.error_kind === "auth_error"
                              ? "bg-rose-100 border border-rose-300 text-rose-900"
                              : "text-rose-600"
                          }`}
                        >
                          {j.error_message}
                        </div>
                      )}
                    </td>
                    <td className="px-3 py-2 text-slate-700 whitespace-nowrap">
                      <div>
                        <strong>{(j.token_usage?.total_tokens ?? 0).toLocaleString()}</strong> tok
                        <span className="text-slate-400"> ({(j.token_usage?.input_tokens ?? 0).toLocaleString()} in / {(j.token_usage?.output_tokens ?? 0).toLocaleString()} out)</span>
                      </div>
                      <div className="text-[11px] text-slate-500">
                        ${(j.token_usage?.estimated_cost_usd ?? 0).toFixed(4)}
                        {(j.token_usage?.cached_hits ?? 0) > 0 ? ` · ${j.token_usage?.cached_hits} cached` : ""}
                      </div>
                    </td>
                    <td className="px-3 py-2"><StatusBadge status={j.status} /></td>
                    <td className="px-3 py-2 text-right space-x-1.5 whitespace-nowrap">
                      {(j.status === "running" || j.status === "queued") && (
                        <button
                          onClick={() => api.pauseJob(j.job_uid).then(refresh)}
                          className="p-1 bg-amber-50 text-amber-700 rounded hover:bg-amber-100"
                          title="Pause"
                        >
                          <Pause className="w-3.5 h-3.5" />
                        </button>
                      )}
                      {(j.status === "running" || j.status === "queued" || j.status === "paused") && (
                        <button
                          onClick={() => handleCancel(j.job_uid)}
                          disabled={cancellingUid === j.job_uid}
                          className="px-2 py-1 bg-rose-50 text-rose-700 rounded hover:bg-rose-100 inline-flex items-center gap-1 font-medium disabled:opacity-50"
                          title="Cancel extraction"
                        >
                          <Square className="w-3 h-3" />
                          {cancellingUid === j.job_uid ? "Stopping..." : "Cancel"}
                        </button>
                      )}
                      {j.status === "paused" && (
                        <button onClick={() => api.resumeJob(j.job_uid).then(refresh)} className="px-2 py-1 bg-blue-50 text-blue-700 rounded">Resume</button>
                      )}
                      {j.failed_pages?.length > 0 && (
                        <button onClick={() => api.retryFailedJob(j.job_uid).then(refresh)} className="px-2 py-1 bg-orange-50 text-orange-700 rounded">Retry Failed</button>
                      )}
                      <button onClick={() => onOpenViewer(j.document_id)} className="px-2 py-1 bg-slate-800 text-white rounded">
                        View Drawing
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
