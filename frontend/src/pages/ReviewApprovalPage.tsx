import React, { useEffect, useState } from "react";
import { Check, Edit3, ExternalLink, GitMerge, Plus, RotateCcw, X } from "lucide-react";
import { api } from "../api/client";
import { CandidateItem, ErrorCategoryItem, ProjectItem } from "../types";
import { StatusBadge } from "../components/StatusBadge";

const FILTER_TABS = [
  "All",
  "Pending Review",
  "AI Approved",
  "Human Approved",
  "Human Modified",
  "Rejected",
  "Reopened",
];

export const ReviewApprovalPage: React.FC<{
  onDataChanged: () => void;
  onOpenViewer?: (docId: number) => void;
}> = ({ onDataChanged, onOpenViewer }) => {
  const [candidates, setCandidates] = useState<CandidateItem[]>([]);
  const [categories, setCategories] = useState<ErrorCategoryItem[]>([]);
  const [projects, setProjects] = useState<ProjectItem[]>([]);
  const [disciplines, setDisciplines] = useState<any[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("All");
  const [projectFilter, setProjectFilter] = useState<string>("");
  const [disciplineFilter, setDisciplineFilter] = useState<string>("");
  const [search, setSearch] = useState<string>("");
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [editing, setEditing] = useState<CandidateItem | null>(null);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [showManualModal, setShowManualModal] = useState(false);
  const [manualForm, setManualForm] = useState({
    project_id: 0,
    document_id: 0,
    page_number: 1,
    drawing_number: "",
    drawing_title: "",
    original_comment: "",
    normalized_interpretation: "",
    error_category_name: "",
  });
  const [msg, setMsg] = useState("");

  const load = async () => {
    const [cands, cats, projs, discs] = await Promise.all([
      api.listCandidates({
        status: statusFilter,
        project_id: projectFilter || undefined,
        discipline: disciplineFilter || undefined,
        search,
      }),
      api.listCategories(false),
      api.listProjects(),
      api.listDisciplines(),
    ]);
    setCandidates(cands);
    setCategories(cats);
    setProjects(projs);
    setDisciplines(discs);
    if (cats.length && !manualForm.error_category_name) {
      setManualForm((f) => ({ ...f, error_category_name: cats[0].name }));
    }
    if (projs.length && !manualForm.project_id) {
      const firstDoc = projs[0].documents[0];
      setManualForm((f) => ({ ...f, project_id: projs[0].id, document_id: firstDoc?.id || 0 }));
    }
  };

  useEffect(() => {
    load();
  }, [statusFilter, projectFilter, disciplineFilter]);

  const handleAction = async (id: number, action: string, extra?: any) => {
    await api.reviewCandidate(id, { action, ...extra });
    setEditing(null);
    await load();
    onDataChanged();
  };

  const handleBulkApprove = async () => {
    if (selectedIds.length === 0) return;
    if (!window.confirm(`Confirm bulk approval for ${selectedIds.length} selected candidate(s)?`)) return;
    const res = await api.bulkApprove(selectedIds);
    setMsg(`Bulk approved ${res.approved_count} comment(s).`);
    setSelectedIds([]);
    await load();
    onDataChanged();
  };

  const handleMergeDuplicates = async () => {
    if (selectedIds.length < 2) return;
    const sorted = [...selectedIds].sort((a, b) => a - b);
    const primaryId = sorted[0];
    const dupIds = sorted.slice(1);
    if (!window.confirm(`Merge ${dupIds.length} duplicate(s) (#${dupIds.join(", #")}) into primary record #${primaryId}?`)) return;
    const res = await api.mergeCandidates(primaryId, dupIds);
    setMsg(`Merged ${res.merged_count} duplicate record(s) into #${res.primary_id}.`);
    setSelectedIds([]);
    await load();
    onDataChanged();
  };

  const openEditor = async (c: CandidateItem) => {
    setEditing({ ...c });
    const hist = await api.getCandidateHistory(c.id);
    setAuditLogs(hist);
  };

  const handleAddManual = async (e: React.FormEvent) => {
    e.preventDefault();
    await api.createManualCandidate(manualForm);
    setShowManualModal(false);
    setManualForm({ ...manualForm, original_comment: "", normalized_interpretation: "" });
    await load();
    onDataChanged();
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Human Review & Approval</h1>
          <p className="text-xs text-slate-500">
            Verify pending extractions, override AI decisions, inspect original evidence, and record feedback.
          </p>
        </div>
        <div className="flex gap-2">
          {selectedIds.length >= 2 && (
            <button
              onClick={handleMergeDuplicates}
              className="px-3 py-1.5 rounded-lg bg-amber-600 text-white text-xs font-semibold hover:bg-amber-700 flex items-center gap-1"
            >
              <GitMerge className="w-3.5 h-3.5" /> Merge Duplicates ({selectedIds.length})
            </button>
          )}
          {selectedIds.length > 0 && (
            <button
              onClick={handleBulkApprove}
              className="px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700"
            >
              Bulk Approve Selected ({selectedIds.length})
            </button>
          )}
          <button
            onClick={() => setShowManualModal(true)}
            className="px-3 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-semibold hover:bg-blue-700 flex items-center gap-1"
          >
            <Plus className="w-3.5 h-3.5" /> Add Missing Comment
          </button>
        </div>
      </div>

      {msg && <div className="p-2.5 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs">{msg}</div>}

      {/* Filter Tabs + Search */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-white p-2.5 rounded-xl border border-slate-200">
        <div className="flex flex-wrap gap-1.5">
          {FILTER_TABS.map((t) => (
            <button
              key={t}
              onClick={() => setStatusFilter(t)}
              className={`px-2.5 py-1 rounded-lg text-xs font-medium transition-colors ${
                statusFilter === t ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              {t}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap gap-2 text-xs">
          <select
            value={projectFilter}
            onChange={(e) => setProjectFilter(e.target.value)}
            className="px-2 py-1 border border-slate-300 rounded-lg bg-white"
          >
            <option value="">All Projects</option>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.plant_name}</option>)}
          </select>
          <select
            value={disciplineFilter}
            onChange={(e) => setDisciplineFilter(e.target.value)}
            className="px-2 py-1 border border-slate-300 rounded-lg bg-white"
          >
            <option value="">All Disciplines</option>
            {disciplines.map((d) => <option key={d.id} value={d.name}>{d.name}</option>)}
          </select>
          <input
            placeholder="Search comment, drawing #, category..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && load()}
            className="px-3 py-1 border border-slate-300 rounded-lg text-xs w-52"
          />
          <button onClick={load} className="px-3 py-1 rounded-lg bg-slate-800 text-white text-xs">
            Search
          </button>
        </div>
      </div>

      {/* Table */}
      <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto shadow-xs">
        <table className="w-full text-xs text-left">
          <thead className="bg-slate-50 text-slate-600 border-b border-slate-200">
            <tr>
              <th className="px-3 py-2">
                <input
                  type="checkbox"
                  checked={candidates.length > 0 && selectedIds.length === candidates.length}
                  onChange={(e) => setSelectedIds(e.target.checked ? candidates.map((c) => c.id) : [])}
                />
              </th>
              <th className="px-3 py-2">Drawing / Page</th>
              <th className="px-3 py-2">Original Comment (Verbatim)</th>
              <th className="px-3 py-2">Category & Code</th>
              <th className="px-3 py-2">AI Indicator</th>
              <th className="px-3 py-2">Status</th>
              <th className="px-3 py-2 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {candidates.length === 0 ? (
              <tr><td colSpan={7} className="px-4 py-8 text-center text-slate-400">No candidates match this filter.</td></tr>
            ) : (
              candidates.map((c) => (
                <tr key={c.id} className="hover:bg-slate-50/70">
                  <td className="px-3 py-2">
                    <input
                      type="checkbox"
                      checked={selectedIds.includes(c.id)}
                      onChange={(e) =>
                        setSelectedIds(
                          e.target.checked ? [...selectedIds, c.id] : selectedIds.filter((id) => id !== c.id)
                        )
                      }
                    />
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    <div className="font-semibold text-slate-800">{c.drawing_number}</div>
                    <div className="text-slate-500">p.{c.page_number} · {c.engineering_discipline}</div>
                  </td>
                  <td className="px-3 py-2 max-w-md">
                    <div className="text-slate-900 font-medium">{c.original_comment}</div>
                    <div className="flex flex-wrap gap-1 mt-1 text-[10px]">
                      {c.profile_key && (
                        <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 font-medium">
                          {c.profile_key}
                        </span>
                      )}
                      {c.detected_colour && (
                        <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 capitalize">
                          {c.detected_colour}
                        </span>
                      )}
                    </div>
                    {c.uncertainty_reason && (
                      <div className="text-[11px] text-amber-700 mt-0.5">{c.uncertainty_reason}</div>
                    )}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    <span className="inline-flex items-center px-2 py-0.5 rounded bg-amber-50 border border-amber-300 text-amber-950 font-semibold">
                      {c.error_code ? `#${c.error_code} ` : ""}{c.error_category_name}
                    </span>
                  </td>
                  <td className="px-3 py-2 font-semibold">{c.overall_confidence}%</td>
                  <td className="px-3 py-2 whitespace-nowrap"><StatusBadge status={c.approval_status} /></td>
                  <td className="px-3 py-2 text-right whitespace-nowrap space-x-1">
                    <button onClick={() => handleAction(c.id, "approve")} className="p-1 bg-emerald-50 text-emerald-700 rounded hover:bg-emerald-100" title="Approve">
                      <Check className="w-3.5 h-3.5" />
                    </button>
                    <button onClick={() => openEditor(c)} className="p-1 bg-blue-50 text-blue-700 rounded hover:bg-blue-100" title="Edit & Inspect">
                      <Edit3 className="w-3.5 h-3.5" />
                    </button>
                    <button onClick={() => handleAction(c.id, "reject")} className="p-1 bg-rose-50 text-rose-700 rounded hover:bg-rose-100" title="Reject">
                      <X className="w-3.5 h-3.5" />
                    </button>
                    <button onClick={() => handleAction(c.id, "reopen")} className="p-1 bg-purple-50 text-purple-700 rounded hover:bg-purple-100" title="Reopen">
                      <RotateCcw className="w-3.5 h-3.5" />
                    </button>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* Edit & Override Modal */}
      {editing && (
        <div className="fixed inset-0 bg-slate-900/50 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-4xl w-full p-5 space-y-3 max-h-[92vh] overflow-y-auto shadow-xl">
            <div className="flex justify-between items-center border-b pb-2">
              <div className="flex items-center gap-3">
                <h3 className="text-sm font-semibold text-slate-900">Edit & Verify Candidate #{editing.id}</h3>
                {onOpenViewer && (
                  <button
                    type="button"
                    onClick={() => {
                      const docId = editing.document_id;
                      setEditing(null);
                      onOpenViewer(docId);
                    }}
                    className="px-2 py-0.5 rounded bg-slate-100 hover:bg-slate-200 text-slate-700 text-[11px] font-medium inline-flex items-center gap-1"
                  >
                    <ExternalLink className="w-3 h-3" /> Open Full Drawing
                  </button>
                )}
              </div>
              <button onClick={() => setEditing(null)} className="text-slate-400 hover:text-slate-700">✕</button>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
              {/* Drawing Evidence Crop */}
              <div className="lg:col-span-5 space-y-2">
                <div className="text-xs font-semibold text-slate-700">Original Drawing Evidence (Page {editing.page_number})</div>
                <div className="border border-slate-200 rounded-lg bg-slate-950/5 overflow-hidden flex items-center justify-center min-h-48">
                  <img
                    src={`/api/candidates/${editing.id}/evidence`}
                    alt="Original drawing evidence crop"
                    className="max-h-72 w-auto object-contain"
                  />
                </div>
                <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200 text-[11px] space-y-1">
                  <div className="font-semibold text-slate-700">
                    Confidence Indicator: {editing.overall_confidence}% ({editing.source_type})
                  </div>
                  <div className="grid grid-cols-2 gap-1 text-slate-600">
                    {Object.entries(editing.confidence_components || {}).map(([k, v]) => (
                      <div key={k}>
                        {k.replace("_", " ")}: <strong>{v === null ? "N/A" : `${v}%`}</strong>
                      </div>
                    ))}
                  </div>
                  {editing.ai_prediction?.original_comment_transcription && (
                    <div className="pt-1 border-t border-slate-200 text-slate-500">
                      <strong>Original AI Prediction:</strong> {editing.ai_prediction.original_comment_transcription} → {editing.ai_prediction.error_category}
                    </div>
                  )}
                </div>
              </div>

              {/* Editable Fields */}
              <div className="lg:col-span-7 space-y-3">
                <div className="grid grid-cols-2 gap-3 text-xs">
                  <label className="space-y-1">
                    <span className="text-slate-600">Drawing #</span>
                    <input
                      value={editing.drawing_number}
                      onChange={(e) => setEditing({ ...editing, drawing_number: e.target.value })}
                      className="w-full px-2.5 py-1.5 border rounded-lg"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-slate-600">Drawing Title</span>
                    <input
                      value={editing.drawing_title}
                      onChange={(e) => setEditing({ ...editing, drawing_title: e.target.value })}
                      className="w-full px-2.5 py-1.5 border rounded-lg"
                    />
                  </label>
                  <label className="col-span-2 space-y-1">
                    <span className="text-slate-600">Original Comment (Verbatim Transcription)</span>
                    <textarea
                      rows={2}
                      value={editing.original_comment}
                      onChange={(e) => setEditing({ ...editing, original_comment: e.target.value })}
                      className="w-full px-2.5 py-1.5 border rounded-lg"
                    />
                  </label>
                  <label className="col-span-2 space-y-1">
                    <span className="text-slate-600">Normalized Interpretation</span>
                    <textarea
                      rows={2}
                      value={editing.normalized_interpretation}
                      onChange={(e) => setEditing({ ...editing, normalized_interpretation: e.target.value })}
                      className="w-full px-2.5 py-1.5 border rounded-lg"
                    />
                  </label>
                  <label className="col-span-2 space-y-1">
                    <span className="text-slate-600">UCC Error Category ({editing.profile_key || "GENERAL"})</span>
                    <select
                      value={editing.error_category_name}
                      onChange={(e) => setEditing({ ...editing, error_category_name: e.target.value })}
                      className="w-full px-2.5 py-1.5 border rounded-lg"
                    >
                      {categories
                        .filter((cat) => (cat.profile_key || "GENERAL") === (editing.profile_key || "GENERAL"))
                        .map((cat) => (
                          <option key={cat.id} value={cat.name}>
                            {cat.error_code ? `${cat.error_code}. ` : ""}{cat.name}
                          </option>
                        ))}
                    </select>
                  </label>
                  <label className="space-y-1">
                    <span className="text-slate-600">Semantic Classification</span>
                    <select
                      value={editing.semantic_classification || "Actionable correction"}
                      onChange={(e) => {
                        const sem = e.target.value;
                        setEditing({
                          ...editing,
                          semantic_classification: sem,
                          is_actionable_error: !["Checked / No action required", "Review status", "Original drawing content"].includes(sem),
                        });
                      }}
                      className="w-full px-2.5 py-1.5 border rounded-lg"
                    >
                      <option value="Actionable correction">Actionable correction</option>
                      <option value="Removal instruction">Removal instruction</option>
                      <option value="Informational note">Informational note</option>
                      <option value="Checked / No action required">Checked / No action required</option>
                      <option value="Drafter comment">Drafter comment</option>
                      <option value="Review status">Review status</option>
                      <option value="Uncertain markup">Uncertain markup</option>
                    </select>
                  </label>
                  <label className="flex items-center gap-2 pt-5 text-slate-700">
                    <input
                      type="checkbox"
                      checked={editing.is_actionable_error ?? true}
                      onChange={(e) => setEditing({ ...editing, is_actionable_error: e.target.checked })}
                    />
                    Include as actionable error
                  </label>
                </div>

                <div className="flex flex-wrap gap-2 pt-1">
                  <button
                    onClick={() =>
                      handleAction(editing.id, "edit_and_approve", {
                        drawing_number: editing.drawing_number,
                        drawing_title: editing.drawing_title,
                        original_comment: editing.original_comment,
                        normalized_interpretation: editing.normalized_interpretation,
                        error_category_name: editing.error_category_name,
                        semantic_classification: editing.semantic_classification,
                        is_actionable_error: editing.is_actionable_error,
                      })
                    }
                    className="px-3 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-semibold"
                  >
                    Edit & Approve
                  </button>
                  <button
                    onClick={() =>
                      handleAction(editing.id, "edit_save_pending", {
                        drawing_number: editing.drawing_number,
                        drawing_title: editing.drawing_title,
                        original_comment: editing.original_comment,
                        normalized_interpretation: editing.normalized_interpretation,
                        error_category_name: editing.error_category_name,
                        semantic_classification: editing.semantic_classification,
                        is_actionable_error: editing.is_actionable_error,
                      })
                    }
                    className="px-3 py-1.5 rounded-lg bg-amber-500 text-white text-xs font-semibold"
                  >
                    Save Edits (Keep Pending)
                  </button>
                  <button
                    onClick={() => handleAction(editing.id, "convert_to_actionable")}
                    className="px-3 py-1.5 rounded-lg bg-indigo-100 text-indigo-800 text-xs font-semibold"
                  >
                    Convert to Actionable
                  </button>
                  <button
                    onClick={() => handleAction(editing.id, "mark_not_comment")}
                    className="px-3 py-1.5 rounded-lg bg-rose-100 text-rose-700 text-xs font-semibold"
                  >
                    Mark as Not a Comment
                  </button>
                </div>

                <div className="border-t pt-2">
                  <div className="text-xs font-semibold text-slate-700 mb-1">Audit Trail ({auditLogs.length})</div>
                  <div className="space-y-1 max-h-32 overflow-y-auto text-[11px] text-slate-600">
                    {auditLogs.map((ev) => (
                      <div key={ev.id} className="bg-slate-50 px-2 py-1 rounded">
                        <strong>{ev.action}</strong> ({ev.previous_status || "New"} → {ev.new_status}) by {ev.reviewer}
                        {ev.notes ? ` — ${ev.notes}` : ""}
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Manual Entry Modal */}
      {showManualModal && (
        <div className="fixed inset-0 bg-slate-900/50 z-50 flex items-center justify-center p-4">
          <form onSubmit={handleAddManual} className="bg-white rounded-xl max-w-lg w-full p-5 space-y-3 text-xs">
            <div className="flex justify-between items-center border-b pb-2">
              <h3 className="text-sm font-semibold">Add Missing Comment Manually</h3>
              <button type="button" onClick={() => setShowManualModal(false)}>✕</button>
            </div>
            <select
              value={manualForm.document_id}
              onChange={(e) => {
                const docId = Number(e.target.value);
                const proj = projects.find((p) => p.documents.some((d) => d.id === docId));
                setManualForm({ ...manualForm, document_id: docId, project_id: proj?.id || manualForm.project_id });
              }}
              className="w-full px-2.5 py-1.5 border rounded-lg"
            >
              {projects.flatMap((p) =>
                p.documents.map((d) => <option key={d.id} value={d.id}>{p.plant_name} — {d.file_name}</option>)
              )}
            </select>
            <div className="grid grid-cols-2 gap-2">
              <input
                required
                placeholder="Drawing #"
                value={manualForm.drawing_number}
                onChange={(e) => setManualForm({ ...manualForm, drawing_number: e.target.value })}
                className="px-2.5 py-1.5 border rounded-lg"
              />
              <input
                type="number"
                min={1}
                placeholder="Page #"
                value={manualForm.page_number}
                onChange={(e) => setManualForm({ ...manualForm, page_number: Number(e.target.value) })}
                className="px-2.5 py-1.5 border rounded-lg"
              />
            </div>
            <textarea
              required
              rows={2}
              placeholder="Original comment text"
              value={manualForm.original_comment}
              onChange={(e) => setManualForm({ ...manualForm, original_comment: e.target.value })}
              className="w-full px-2.5 py-1.5 border rounded-lg"
            />
            <select
              value={manualForm.error_category_name}
              onChange={(e) => setManualForm({ ...manualForm, error_category_name: e.target.value })}
              className="w-full px-2.5 py-1.5 border rounded-lg"
            >
              {categories.map((cat) => <option key={cat.id} value={cat.name}>{cat.name}</option>)}
            </select>
            <button type="submit" className="w-full py-2 bg-blue-600 text-white font-semibold rounded-lg">
              Save & Approve Comment
            </button>
          </form>
        </div>
      )}
    </div>
  );
};
