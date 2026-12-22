import React, { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, Download, FileSpreadsheet, Loader2, Save, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { ProjectItem } from "../types";

const SCOPE_OPTIONS = ["2D Drawing", "3D Model", "Load Table", "Calcs", "Design Report", "Other"];

async function triggerBlobDownload(downloadUrl: string, fileName: string): Promise<void> {
  const res = await fetch(downloadUrl, { credentials: "include" });
  if (!res.ok) {
    throw new Error(`Download failed (HTTP ${res.status})`);
  }
  const blob = await res.blob();
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = fileName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}

function departmentDefaultFormat(dept: string): "detailed" | "pipe_support" | "gpd" {
  const low = dept.trim().toLowerCase();
  if (low.includes("pipe support")) return "pipe_support";
  if (low === "gpd" || low.includes("general product")) return "gpd";
  return "detailed";
}

export const ExportTrackerPage: React.FC = () => {
  const { user, isAdmin } = useAuth();
  const lockedDept = !isAdmin && user?.department ? user.department : "";
  const [projects, setProjects] = useState<ProjectItem[]>([]);
  const [departments, setDepartments] = useState<string[]>([]);
  const [deptDocs, setDeptDocs] = useState<any[]>([]);
  const [history, setHistory] = useState<any[]>([]);

  const [department, setDepartment] = useState<string>(lockedDept);
  const [selectedDocIds, setSelectedDocIds] = useState<number[]>([]);
  const [exportFormat, setExportFormat] = useState<"detailed" | "simple" | "pipe_support" | "gpd" | "pending_draft">(
    lockedDept ? departmentDefaultFormat(lockedDept) : "detailed"
  );
  const [dateFrom, setDateFrom] = useState<string>("");
  const [dateTo, setDateTo] = useState<string>("");
  const [includeAiApproved, setIncludeAiApproved] = useState<boolean>(true);
  const [includeHumanApproved, setIncludeHumanApproved] = useState<boolean>(true);

  const [headerDate, setHeaderDate] = useState<string>(new Date().toISOString().slice(0, 10));
  const [contractNumber, setContractNumber] = useState<string>("");
  const [plantName, setPlantName] = useState<string>("");
  const [epodWoNumber, setEpodWoNumber] = useState<string>("");
  const [scopeOfWork, setScopeOfWork] = useState<string>("2D Drawing");
  const [designer, setDesigner] = useState<string>("");
  const [checker, setChecker] = useState<string>("");
  const [ecrNumber, setEcrNumber] = useState<string>("");
  const [ucwRating, setUcwRating] = useState<string>("");

  const [preview, setPreview] = useState<any>(null);
  const [previewLoading, setPreviewLoading] = useState<boolean>(false);
  const [generating, setGenerating] = useState<boolean>(false);
  const [savingDefaults, setSavingDefaults] = useState<boolean>(false);
  const [lastExport, setLastExport] = useState<any>(null);
  const [notice, setNotice] = useState<string>("");
  const [err, setErr] = useState<string>("");

  const defaultProject = useMemo(() => projects[0] || null, [projects]);

  const loadInitial = useCallback(async () => {
    try {
      const [projs, filterRes, hist] = await Promise.all([
        api.listProjects(),
        api.getAnalyticsFilters(),
        api.listExports(),
      ]);
      setProjects(projs);
      setDepartments(filterRes.departments || []);
      setDeptDocs(filterRes.documents || []);
      setHistory(hist);
      if (projs.length > 0) {
        const p = projs[0];
        setHeaderDate(p.project_date || new Date().toISOString().slice(0, 10));
        setContractNumber(p.contract_number || "");
        setPlantName(p.plant_name || "");
        setEpodWoNumber(p.epod_wo_number || "");
        setScopeOfWork(p.scope_of_work || "2D Drawing");
        setDesigner(p.ucc_i_designer || "");
        setChecker(p.ucc_i_checker || "");
      }
    } catch (e: any) {
      setErr(e.message || "Failed to load export settings.");
    }
  }, []);

  useEffect(() => {
    loadInitial();
  }, [loadInitial]);

  useEffect(() => {
    api
      .getAnalyticsFilters({ department: department || undefined })
      .then((res) => {
        const docs = res.documents || [];
        setDeptDocs(docs);
        const validIds = new Set(docs.map((d: any) => d.id));
        setSelectedDocIds((prev) => prev.filter((id) => validIds.has(id)));
      })
      .catch(() => {});
  }, [department]);

  const handleDepartmentChange = (nextDept: string) => {
    setDepartment(nextDept);
    setSelectedDocIds([]);
    if (exportFormat !== "pending_draft") {
      setExportFormat(nextDept ? departmentDefaultFormat(nextDept) : "detailed");
    }
  };

  const buildPayload = useCallback(
    () => ({
      export_format: exportFormat,
      department: department || null,
      document_ids: selectedDocIds.length > 0 ? selectedDocIds : null,
      date_from: dateFrom || null,
      date_to: dateTo || null,
      include_ai_approved: includeAiApproved,
      include_human_approved: includeHumanApproved,
      tracker_overrides: {
        project_date: headerDate,
        contract_number: contractNumber,
        plant_name: plantName,
        epod_wo_number: epodWoNumber,
        scope_of_work: scopeOfWork,
        ucc_i_designer: designer,
        ucc_i_checker: checker,
        ecr_number: ecrNumber || null,
        ucw_rating: ucwRating ? Number(ucwRating) : null,
      },
    }),
    [
      exportFormat,
      department,
      selectedDocIds,
      dateFrom,
      dateTo,
      includeAiApproved,
      includeHumanApproved,
      headerDate,
      contractNumber,
      plantName,
      epodWoNumber,
      scopeOfWork,
      designer,
      checker,
      ecrNumber,
      ucwRating,
    ]
  );

  const loadPreview = useCallback(async () => {
    setPreviewLoading(true);
    setErr("");
    try {
      const res = await api.previewExport(buildPayload());
      setPreview(res);
    } catch (e: any) {
      setErr(e.message || "Failed to load Excel export preview.");
    } finally {
      setPreviewLoading(false);
    }
  }, [buildPayload]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      loadPreview();
    }, 180);
    return () => window.clearTimeout(timer);
  }, [loadPreview]);

  const handleSaveDefaults = async () => {
    if (!defaultProject) return;
    setSavingDefaults(true);
    setErr("");
    setNotice("");
    try {
      await api.updateProjectHeader(defaultProject.id, {
        project_date: headerDate,
        contract_number: contractNumber,
        plant_name: plantName,
        epod_wo_number: epodWoNumber,
        scope_of_work: scopeOfWork,
        ucc_i_designer: designer,
        ucc_i_checker: checker,
      });
      setNotice("Tracker header defaults saved.");
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setSavingDefaults(false);
    }
  };

  const handleGenerateAndDownload = async () => {
    setErr("");
    setNotice("");
    setGenerating(true);
    try {
      const res = await api.generateExport(buildPayload());
      setLastExport(res);
      await triggerBlobDownload(res.download_url, res.file_name);
      const hist = await api.listExports();
      setHistory(hist);
      setNotice(`Generated and downloaded ${res.file_name} (incl. Repetitive Error Summary sheet).`);
    } catch (e: any) {
      setErr(e.message || "Excel generation failed.");
    } finally {
      setGenerating(false);
    }
  };

  const handleDownloadExisting = async (item: any) => {
    setErr("");
    try {
      await triggerBlobDownload(item.download_url, item.file_name);
    } catch (e: any) {
      setErr(e.message || "Failed to download file.");
    }
  };

  const handleDeleteExport = async (exportId: number) => {
    setErr("");
    try {
      await api.deleteExport(exportId);
      setHistory((prev) => prev.filter((x) => x.id !== exportId));
    } catch (e: any) {
      setErr(e.message || "Failed to delete export.");
    }
  };

  const toggleDocId = (id: number) => {
    setSelectedDocIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const previewRows: any[] = preview?.detailed_rows || preview?.rows || [];
  const summaryBars: any[] = preview?.summary_bars || [];
  const counts = preview?.status_counts || {};
  const recordCount = preview?.total_error_count ?? preview?.record_count ?? 0;

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Department-Specific Excel Error Tracker Export</h1>
        <p className="text-xs text-slate-500">
          Select an Engineering Department and one or multiple PDFs to export approved actionable errors into Sheet 1 (Detailed Error Tracker / Company Template) plus Sheet 2 (<code>Repetitive Error Summary</code> with native bar chart).
        </p>
      </div>

      {err && <div className="p-3 bg-rose-50 border border-rose-200 text-rose-800 rounded-lg text-xs">{err}</div>}
      {notice && (
        <div className="p-3 bg-emerald-50 border border-emerald-200 text-emerald-800 rounded-lg text-xs flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{notice}</span>
        </div>
      )}

      {/* Step 1 & 2: Department & PDF Selection */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-4 shadow-xs text-xs">
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
          <label className="space-y-1">
            <span className="text-slate-600 font-medium">1. Engineering Department</span>
            <select
              value={lockedDept || department}
              disabled={Boolean(lockedDept)}
              onChange={(e) => handleDepartmentChange(e.target.value)}
              className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white disabled:bg-slate-100 disabled:text-slate-700"
            >
              {lockedDept ? (
                <option value={lockedDept}>{lockedDept}</option>
              ) : (
                <>
                  <option value="">All Departments</option>
                  {departments.map((d) => (
                    <option key={d} value={d}>{d}</option>
                  ))}
                </>
              )}
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-slate-600 font-medium">Excel Workbook Format</span>
            <select
              value={exportFormat}
              onChange={(e) => setExportFormat(e.target.value as any)}
              className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white"
            >
              <option value="detailed">General UCC Detailed Tracker — Sheet1 (2) + Summary</option>
              <option value="pipe_support">Pipe Support Error Tracker + Detailed + Summary</option>
              <option value="gpd">GPD Repetitive Error Tracker + Detailed + Summary</option>
              <option value="simple">General UCC Simple Tracker — Sheet1 + Summary</option>
              <option value="pending_draft">Pending Comments Draft (Marked Unapproved)</option>
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-slate-600 font-medium">Date From</span>
            <input
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-600 font-medium">Date To</span>
            <input
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg"
            />
          </label>
        </div>

        {/* Multi-PDF Checklist for Selected Department */}
        <div className="pt-2 border-t border-slate-100 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-slate-700 font-semibold">
              2. Eligible PDFs {department ? `for ${department}` : "(All Departments)"} —{" "}
              {selectedDocIds.length === 0
                ? `All ${deptDocs.length} PDFs included`
                : `${selectedDocIds.length} of ${deptDocs.length} selected`}
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setSelectedDocIds(deptDocs.map((d) => d.id))}
                disabled={deptDocs.length === 0}
                className="px-2.5 py-1 rounded bg-slate-100 hover:bg-slate-200 text-slate-700 disabled:opacity-50"
              >
                Select All ({deptDocs.length})
              </button>
              {selectedDocIds.length > 0 && (
                <button
                  type="button"
                  onClick={() => setSelectedDocIds([])}
                  className="px-2.5 py-1 rounded bg-slate-100 hover:bg-slate-200 text-slate-700"
                >
                  Clear Selection
                </button>
              )}
            </div>
          </div>

          {deptDocs.length === 0 ? (
            <div className="text-slate-400 py-2">No PDFs stored for this Engineering Department yet.</div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2 max-h-40 overflow-y-auto p-1">
              {deptDocs.map((d) => {
                const checked = selectedDocIds.includes(d.id);
                const dwgs = d.drawing_numbers?.length ? d.drawing_numbers.join(", ") : "—";
                return (
                  <label
                    key={d.id}
                    className={`flex items-start gap-2 p-2 rounded-lg border cursor-pointer ${
                      checked ? "bg-blue-50 border-blue-400" : "bg-slate-50 border-slate-200 hover:bg-slate-100"
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleDocId(d.id)}
                      className="mt-0.5"
                    />
                    <div className="min-w-0">
                      <div className="font-medium text-slate-800 truncate">{d.file_name}</div>
                      <div className="text-[11px] text-slate-500">
                        {d.discipline} · Dwg: {dwgs} · <strong>{d.approved_error_count}</strong> approved err
                      </div>
                    </div>
                  </label>
                );
              })}
            </div>
          )}
        </div>

        {exportFormat !== "pending_draft" && (
          <div className="flex flex-wrap items-center gap-4 pt-2 border-t border-slate-100">
            <span className="text-slate-600 font-medium">Official Approval Scope:</span>
            <label className="flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={includeAiApproved}
                onChange={(e) => setIncludeAiApproved(e.target.checked)}
                className="rounded border-slate-300"
              />
              <span>AI Approved ({counts.ai_approved_available ?? 0})</span>
            </label>
            <label className="flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={includeHumanApproved}
                onChange={(e) => setIncludeHumanApproved(e.target.checked)}
                className="rounded border-slate-300"
              />
              <span>Human Approved / Modified ({counts.human_approved_available ?? 0})</span>
            </label>
            {(counts.pending_available ?? 0) > 0 && (
              <span className="text-amber-700 bg-amber-50 border border-amber-200 px-2 py-0.5 rounded">
                {counts.pending_available} Pending Review record(s) excluded from official export
              </span>
            )}
          </div>
        )}

        {/* Tracker Header Columns */}
        <div className="pt-3 border-t border-slate-100 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-slate-700 font-semibold">Tracker Header Defaults</span>
            {defaultProject && (
              <button
                type="button"
                onClick={handleSaveDefaults}
                disabled={savingDefaults}
                className="px-2.5 py-1 rounded border border-slate-300 hover:bg-slate-50 text-slate-700 inline-flex items-center gap-1"
              >
                <Save className="w-3.5 h-3.5" />
                {savingDefaults ? "Saving..." : "Save as Defaults"}
              </button>
            )}
          </div>
          <div className="grid grid-cols-2 md:grid-cols-5 lg:grid-cols-9 gap-2">
            <label className="space-y-1">
              <span className="text-slate-500">Date</span>
              <input type="date" value={headerDate} onChange={(e) => setHeaderDate(e.target.value)} className="w-full px-2 py-1.5 border border-slate-300 rounded" />
            </label>
            <label className="space-y-1">
              <span className="text-slate-500">Contract #</span>
              <input type="text" placeholder="e.g. 55129-10" value={contractNumber} onChange={(e) => setContractNumber(e.target.value)} className="w-full px-2 py-1.5 border border-slate-300 rounded" />
            </label>
            <label className="space-y-1">
              <span className="text-slate-500">Plant Name</span>
              <input type="text" placeholder="e.g. Cleco Madison" value={plantName} onChange={(e) => setPlantName(e.target.value)} className="w-full px-2 py-1.5 border border-slate-300 rounded" />
            </label>
            <label className="space-y-1">
              <span className="text-slate-500">E-Pod WO #</span>
              <input type="text" placeholder="e.g. E481-25-017" value={epodWoNumber} onChange={(e) => setEpodWoNumber(e.target.value)} className="w-full px-2 py-1.5 border border-slate-300 rounded" />
            </label>
            <label className="space-y-1">
              <span className="text-slate-500">Scope of Work</span>
              <select value={scopeOfWork} onChange={(e) => setScopeOfWork(e.target.value)} className="w-full px-2 py-1.5 border border-slate-300 rounded bg-white">
                {SCOPE_OPTIONS.map((opt) => (
                  <option key={opt} value={opt}>{opt}</option>
                ))}
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-slate-500">UCC-I Designer</span>
              <input type="text" placeholder="e.g. ASB" value={designer} onChange={(e) => setDesigner(e.target.value)} className="w-full px-2 py-1.5 border border-slate-300 rounded" />
            </label>
            <label className="space-y-1">
              <span className="text-slate-500">UCC-I Checker</span>
              <input type="text" placeholder="e.g. AAJ" value={checker} onChange={(e) => setChecker(e.target.value)} className="w-full px-2 py-1.5 border border-slate-300 rounded" />
            </label>
            <label className="space-y-1">
              <span className="text-slate-500">ECR # (GPD)</span>
              <input type="text" placeholder="e.g. 814806" value={ecrNumber} onChange={(e) => setEcrNumber(e.target.value)} className="w-full px-2 py-1.5 border border-slate-300 rounded" />
            </label>
            <label className="space-y-1">
              <span className="text-slate-500">UCW Rating (PS)</span>
              <input type="number" step="0.5" placeholder="e.g. 2.5" value={ucwRating} onChange={(e) => setUcwRating(e.target.value)} className="w-full px-2 py-1.5 border border-slate-300 rounded" />
            </label>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3 pt-2 border-t border-slate-100">
          <button
            onClick={handleGenerateAndDownload}
            disabled={generating}
            className="px-4 py-2 rounded-lg bg-blue-600 text-white font-semibold hover:bg-blue-700 disabled:opacity-60 flex items-center gap-1.5"
          >
            {generating ? <Loader2 className="w-4 h-4 animate-spin" /> : <FileSpreadsheet className="w-4 h-4" />}
            {generating ? "Generating Excel..." : `Generate & Download Excel (${recordCount} errors)`}
          </button>

          {recordCount === 0 && (counts.pending_available ?? 0) > 0 && exportFormat !== "pending_draft" && (
            <button
              type="button"
              onClick={() => setExportFormat("pending_draft")}
              className="px-3 py-2 rounded-lg bg-amber-100 text-amber-900 font-medium hover:bg-amber-200 flex items-center gap-1.5"
            >
              <AlertTriangle className="w-4 h-4" /> Switch to Pending Draft ({counts.pending_available} rows)
            </button>
          )}

          {lastExport && (
            <button
              type="button"
              onClick={() => handleDownloadExisting(lastExport)}
              className="px-3.5 py-2 rounded-lg bg-emerald-600 text-white font-semibold hover:bg-emerald-700 flex items-center gap-1.5"
            >
              <Download className="w-4 h-4" /> Download {lastExport.file_name} Again
            </button>
          )}
        </div>
      </div>

      {/* Preview: Sheet 1 + Sheet 2 Side by Side / Stacked */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-5">
        <div className="xl:col-span-2 bg-white rounded-xl border border-slate-200 overflow-hidden shadow-xs">
          <div className="px-4 py-3 border-b border-slate-200 flex items-center justify-between">
            <div className="text-sm font-semibold text-slate-800">
              Sheet 1 Preview — Detailed Error Tracker ({recordCount} row{recordCount === 1 ? "" : "s"})
            </div>
            {previewLoading && (
              <span className="text-xs text-slate-400 flex items-center gap-1">
                <Loader2 className="w-3.5 h-3.5 animate-spin" /> Updating...
              </span>
            )}
          </div>
          <div className="overflow-x-auto max-h-80">
            <table className="w-full text-[11px] text-left border-collapse">
              <thead className="bg-slate-50 border-b text-slate-700 sticky top-0">
                <tr>
                  <th className="px-2.5 py-2">Dept</th>
                  <th className="px-2.5 py-2">PDF / Drawing</th>
                  <th className="px-2.5 py-2 min-w-[200px]">Original Comment / Observed Markup</th>
                  <th className="px-2.5 py-2 min-w-[200px]">AI Interpretation</th>
                  <th className="px-2.5 py-2">Category</th>
                  <th className="px-2.5 py-2">Markup / Element</th>
                  <th className="px-2.5 py-2">Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {previewRows.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="px-4 py-6 text-center text-slate-400">
                      No matching approved actionable records for the selected department / PDFs.
                    </td>
                  </tr>
                ) : (
                  previewRows.map((r, i) => (
                    <tr key={`${r.candidate_id}-${i}`} className="hover:bg-slate-50">
                      <td className="px-2.5 py-1.5 whitespace-nowrap">{r.department || "—"}</td>
                      <td className="px-2.5 py-1.5 whitespace-nowrap">
                        <div className="font-medium text-slate-800">{r.pdf_filename || "—"}</div>
                        <div className="text-[10px] text-slate-500">p.{r.page_number ?? 1} · {r.drawing_number || "—"}</div>
                      </td>
                      <td className="px-2.5 py-1.5 text-slate-800">{r.errors_description}</td>
                      <td className="px-2.5 py-1.5 text-slate-600">{r.ai_interpretation || "—"}</td>
                      <td className="px-2.5 py-1.5 whitespace-nowrap">{r.category_of_error || "—"}</td>
                      <td className="px-2.5 py-1.5 whitespace-nowrap">
                        <div>{r.markup_type || "—"}</div>
                        <div className="text-[10px] text-slate-500">{r.related_element || "—"} · {r.markup_colour || "—"}</div>
                      </td>
                      <td className="px-2.5 py-1.5 whitespace-nowrap">
                        <span className={`px-1.5 py-0.5 rounded font-medium ${r.approval_source === "Human" ? "bg-indigo-100 text-indigo-800" : "bg-emerald-100 text-emerald-800"}`}>
                          {r.approval_source}
                        </span>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* Sheet 2 Preview: Repetitive Error Summary */}
        <div className="bg-white rounded-xl border border-slate-200 overflow-hidden shadow-xs">
          <div className="px-4 py-3 border-b border-slate-200">
            <div className="text-sm font-semibold text-slate-800">Sheet 2 — Repetitive Error Summary</div>
            <div className="text-[11px] text-slate-500">
              {preview?.selected_pdf_count ?? 0} PDF(s) · Total Errors: <strong>{recordCount}</strong>
            </div>
          </div>
          <div className="overflow-x-auto max-h-80">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 border-b text-slate-700 sticky top-0">
                <tr>
                  <th className="px-3 py-2">Sr.</th>
                  <th className="px-3 py-2">Error Category</th>
                  <th className="px-3 py-2 text-right">Frequency</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {summaryBars.length === 0 ? (
                  <tr>
                    <td colSpan={3} className="px-3 py-6 text-center text-slate-400">
                      No errors to summarize.
                    </td>
                  </tr>
                ) : (
                  summaryBars.map((b, i) => (
                    <tr key={b.category}>
                      <td className="px-3 py-1.5 text-slate-500">{i + 1}</td>
                      <td className="px-3 py-1.5 text-slate-800">{b.category}</td>
                      <td className="px-3 py-1.5 text-right font-semibold">{b.count}</td>
                    </tr>
                  ))
                )}
              </tbody>
              {summaryBars.length > 0 && (
                <tfoot className="bg-slate-50 border-t font-semibold text-slate-800">
                  <tr>
                    <td className="px-3 py-2" colSpan={2}>Total Approved Actionable Errors</td>
                    <td className="px-3 py-2 text-right">{recordCount}</td>
                  </tr>
                </tfoot>
              )}
            </table>
          </div>
        </div>
      </div>

      {/* Export History */}
      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden shadow-xs">
        <div className="px-4 py-3 border-b border-slate-200 text-sm font-semibold text-slate-800">
          Export History
        </div>
        <table className="w-full text-xs text-left">
          <thead className="bg-slate-50 border-b text-slate-600">
            <tr>
              <th className="px-3 py-2">File Name</th>
              <th className="px-3 py-2">Format</th>
              <th className="px-3 py-2">Records</th>
              <th className="px-3 py-2">Generated</th>
              <th className="px-3 py-2 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {history.length === 0 ? (
              <tr>
                <td colSpan={5} className="px-4 py-6 text-center text-slate-400">
                  No workbooks exported yet.
                </td>
              </tr>
            ) : (
              history.map((h) => (
                <tr key={h.id}>
                  <td className="px-3 py-2 font-medium text-slate-800">{h.file_name}</td>
                  <td className="px-3 py-2">{h.export_format}</td>
                  <td className="px-3 py-2">{h.record_count}</td>
                  <td className="px-3 py-2 text-slate-500">{h.created_at?.slice(0, 19).replace("T", " ")}</td>
                  <td className="px-3 py-2 text-right space-x-1.5">
                    <button
                      type="button"
                      onClick={() => handleDownloadExisting(h)}
                      className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-900 text-white inline-flex items-center gap-1"
                    >
                      <Download className="w-3.5 h-3.5" /> Download
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeleteExport(h.id)}
                      title="Delete export record"
                      className="px-2 py-1 rounded border border-slate-200 hover:bg-rose-50 hover:text-rose-700 text-slate-500 inline-flex items-center"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
