import React, { useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, Clock, Cpu, FileCheck, FolderKanban, Layers } from "lucide-react";
import { api } from "../api/client";
import { NavSection } from "../types";
import { ApiLimitAlert } from "../components/ApiLimitAlert";
import { StatusBadge } from "../components/StatusBadge";

export const DashboardPage: React.FC<{ onNavigate: (s: NavSection) => void }> = ({ onNavigate }) => {
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.getDashboard().then(setData).catch((e) => setError(e.message));
  }, []);

  if (error) return <div className="p-4 bg-rose-50 border border-rose-200 text-rose-700 rounded-lg text-sm">{error}</div>;
  if (!data) return <div className="text-sm text-slate-500">Loading dashboard metrics...</div>;

  const k = data.kpis;
  const approvedTotal = k.ai_approved_comments + k.human_approved_comments + k.human_modified_comments;

  const cards = [
    { label: "Total Projects", value: k.total_projects, icon: FolderKanban, tone: "text-slate-700 bg-slate-100" },
    { label: "Uploaded Drawings", value: k.total_drawings, icon: Layers, tone: "text-blue-700 bg-blue-50" },
    { label: "Pages Processed", value: k.total_pages_processed, icon: FileCheck, tone: "text-indigo-700 bg-indigo-50" },
    { label: "Total Extracted", value: k.total_extracted_comments, icon: AlertCircle, tone: "text-slate-800 bg-slate-100" },
    { label: "AI Approved", value: k.ai_approved_comments, icon: CheckCircle2, tone: "text-emerald-700 bg-emerald-50" },
    { label: "Pending Review", value: k.pending_review_comments, icon: Clock, tone: "text-amber-700 bg-amber-50" },
    { label: "Human Modified", value: k.human_modified_comments, icon: CheckCircle2, tone: "text-indigo-700 bg-indigo-50" },
    { label: "Rejected / Excluded", value: k.rejected_candidates, icon: AlertCircle, tone: "text-rose-700 bg-rose-50" },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Engineering Review Dashboard</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Official Approved Records ({approvedTotal}) vs. Pending Human Review ({k.pending_review_comments})
          </p>
        </div>
        <div className="flex gap-2">
          <button
            onClick={() => onNavigate("projects")}
            className="px-3 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-medium hover:bg-blue-700"
          >
            Upload Drawings
          </button>
          <button
            onClick={() => onNavigate("review")}
            className="px-3 py-1.5 rounded-lg bg-white border border-slate-300 text-slate-700 text-xs font-medium hover:bg-slate-50"
          >
            Open Review Queue ({k.pending_review_comments})
          </button>
        </div>
      </div>

      {data.api_limit_alert && (
        <ApiLimitAlert
          alert={data.api_limit_alert}
          onOpenSettings={() => onNavigate("settings")}
        />
      )}

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3.5">
        {cards.map((c) => {
          const Icon = c.icon;
          return (
            <div key={c.label} className="bg-white rounded-xl border border-slate-200 p-4 shadow-xs">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-500">{c.label}</span>
                <span className={`p-1.5 rounded-lg ${c.tone}`}>
                  <Icon className="w-4 h-4" />
                </span>
              </div>
              <div className="mt-2 text-2xl font-bold text-slate-900">{c.value}</div>
            </div>
          );
        })}
      </div>

      <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-xs space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="p-1.5 rounded-lg bg-slate-100 text-slate-700"><Cpu className="w-4 h-4" /></span>
            <div>
              <h2 className="text-sm font-semibold text-slate-800">Project API Token Usage (Isolated to This App)</h2>
              <p className="text-[11px] text-slate-500">
                Measured locally from Gemini API responses inside this UCC workspace — external projects on your Google account are never included.
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-3 text-xs bg-slate-50 border border-slate-200 rounded-lg px-3 py-1.5">
            <span>Active Drawings: <strong>{(data.api_usage?.active_drawings_total_tokens ?? 0).toLocaleString()}</strong> tok</span>
            <span>In: <strong>{(data.api_usage?.active_drawings_input_tokens ?? 0).toLocaleString()}</strong></span>
            <span>Out: <strong>{(data.api_usage?.active_drawings_output_tokens ?? 0).toLocaleString()}</strong></span>
            <span>Est. Cost: <strong>${(data.api_usage?.active_drawings_cost_usd ?? 0).toFixed(4)}</strong></span>
          </div>
        </div>
        {(data.api_usage?.by_document || []).length > 0 && (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-2 text-xs">
            {data.api_usage.by_document.map((d: any) => (
              <div key={d.document_id} className="border border-slate-200 rounded-lg px-3 py-2 flex items-center justify-between bg-slate-50/50">
                <div className="truncate pr-2">
                  <div className="font-medium text-slate-800 truncate">{d.file_name}</div>
                  <div className="text-[11px] text-slate-500">{d.input_tokens.toLocaleString()} in / {d.output_tokens.toLocaleString()} out</div>
                </div>
                <div className="text-right shrink-0">
                  <div className="font-semibold text-slate-900">{d.total_tokens.toLocaleString()}</div>
                  <div className="text-[11px] text-slate-500">${d.estimated_cost_usd.toFixed(4)}</div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-xs">
          <h2 className="text-sm font-semibold text-slate-800 mb-3">Most Frequent Approved Error Categories</h2>
          {data.top_categories.length === 0 ? (
            <div className="text-xs text-slate-500 py-6 text-center">
              No approved comments yet. Upload a drawing or run extraction to see official category counts.
            </div>
          ) : (
            <div className="space-y-2.5">
              {data.top_categories.map((item: any) => (
                <div key={item.category} className="flex items-center justify-between text-xs">
                  <span className="text-slate-700 font-medium">{item.category}</span>
                  <span className="px-2 py-0.5 rounded bg-blue-50 text-blue-700 font-semibold">{item.count}</span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-xs">
          <h2 className="text-sm font-semibold text-slate-800 mb-3">Recent Projects & Extraction Jobs</h2>
          <div className="space-y-2">
            {data.recent_projects.length === 0 ? (
              <div className="text-xs text-slate-500 py-6 text-center">No projects created yet.</div>
            ) : (
              data.recent_projects.map((p: any) => (
                <div key={p.id} className="flex items-center justify-between py-1.5 border-b border-slate-100 text-xs">
                  <div>
                    <div className="font-semibold text-slate-800">
                      {p.plant_name} — {p.contract_number}
                    </div>
                    <div className="text-slate-500">
                      WO: {p.epod_wo_number} | Scope: {p.scope_of_work} | Date: {p.project_date}
                    </div>
                  </div>
                  <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700">{p.documents_count} file(s)</span>
                </div>
              ))
            )}
            {data.recent_jobs.slice(0, 4).map((j: any) => (
              <div key={j.job_uid} className="flex items-center justify-between pt-2 text-xs text-slate-600">
                <span className="font-mono">{j.job_uid}</span>
                <span>
                  {j.processed_pages}/{j.total_pages} pages ({j.model_name})
                </span>
                <StatusBadge status={j.status} />
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
