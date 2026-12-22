import React, { useEffect, useState } from "react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { CorrectiveActionItem, TrackerProfileKey } from "../types";

function departmentToProfileKey(dept: string): TrackerProfileKey {
  const low = dept.trim().toLowerCase();
  if (low.includes("pipe support")) return "PIPE_SUPPORT";
  if (low === "gpd" || low.includes("general product")) return "GPD";
  return "GENERAL";
}

export const HistoricalIntelligencePage: React.FC = () => {
  const { user, isAdmin } = useAuth();
  const lockedDept = !isAdmin && user?.department ? user.department : "";
  const lockedProfile: TrackerProfileKey | "" = lockedDept ? departmentToProfileKey(lockedDept) : "";
  const canViewGpd = isAdmin || user?.department === "GPD";

  const [profileFilter, setProfileFilter] = useState<string>(lockedProfile);
  const [preview, setPreview] = useState<any>(null);
  const [previewProfile, setPreviewProfile] = useState<TrackerProfileKey>(lockedProfile || "GENERAL");
  const [confirmedMappings, setConfirmedMappings] = useState<Record<string, number>>({});
  const [categories, setCategories] = useState<any[]>([]);
  const [disciplines, setDisciplines] = useState<any[]>([]);
  const [examples, setExamples] = useState<any[]>([]);
  const [totalHist, setTotalHist] = useState<number>(0);
  const [learningStats, setLearningStats] = useState<any>(null);
  const [groups, setGroups] = useState<any[]>([]);
  const [gpdRepetitive, setGpdRepetitive] = useState<any[]>([]);
  const [actions, setActions] = useState<CorrectiveActionItem[]>([]);
  const [actionProfileTab, setActionProfileTab] = useState<TrackerProfileKey>(lockedProfile || "PIPE_SUPPORT");
  const [newAction, setNewAction] = useState({
    error_code: "",
    category_name: "",
    error_description: "",
    responsible_lead: "",
    corrective_actions: "",
    urgency: "3",
    impact: "3",
    implementation_ease: "3",
  });
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [disciplineFilter, setDisciplineFilter] = useState<string>(lockedDept);
  const [sourceFilter, setSourceFilter] = useState<string>("");
  const [msg, setMsg] = useState<string>("");
  const [err, setErr] = useState<string>("");

  const load = async () => {
    setErr("");
    try {
      const effDisc = lockedDept || disciplineFilter || undefined;
      const effProfile = lockedProfile || profileFilter || undefined;
      const effActionProfile: TrackerProfileKey = lockedProfile || actionProfileTab;
      const [exRes, grpRes, cats, discs, lStats, actRes, gpdRep] = await Promise.all([
        api.listHistoricalExamples({
          query: searchQuery || undefined,
          discipline: effDisc,
          profile_key: effProfile,
          source_sheet: sourceFilter || undefined,
        }),
        api.listRepetitiveGroups(false),
        api.listCategories(false),
        api.listDisciplines(),
        api.getLearningStats(effDisc),
        api.listCorrectiveActions(effActionProfile),
        canViewGpd ? api.listGpdRepetitive() : Promise.resolve([]),
      ]);
      setExamples(exRes.items || []);
      if (exRes.total_count !== undefined) setTotalHist(exRes.total_count);
      setGroups(grpRes);
      setCategories(cats);
      setDisciplines(discs);
      setLearningStats(lStats);
      setActions(actRes);
      setGpdRepetitive(gpdRep);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  useEffect(() => {
    load();
  }, [disciplineFilter, sourceFilter, profileFilter, actionProfileTab]);

  const handlePreviewWorkbook = async (pk: TrackerProfileKey) => {
    setErr("");
    try {
      setPreviewProfile(pk);
      const prev = pk === "GENERAL" ? await api.previewWorkbookImport() : await api.previewProfileImport(pk);
      setPreview(prev);
      const defaults: Record<string, number> = {};
      (prev.mapping_candidates || []).forEach((m: any) => {
        const match = categories.find(
          (c) => (c.profile_key || "GENERAL") === pk && c.error_code === m.suggested_error_code
        );
        if (match) defaults[m.raw_label] = match.id;
      });
      setConfirmedMappings(defaults);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleConfirmImport = async () => {
    setErr("");
    if (previewProfile === "GENERAL") {
      const res = await api.confirmWorkbookImport(
        Object.keys(confirmedMappings).length ? confirmedMappings : undefined,
        true
      );
      setMsg(`Imported ${res.imported_dynamic} records from Report Dynamic Sheet and ${res.imported_raw} records from RAW - Pipesupport.`);
    } else {
      const res = await api.confirmProfileImport(
        previewProfile,
        Object.keys(confirmedMappings).length ? confirmedMappings : undefined
      );
      setMsg(`Imported ${res.imported_records ?? 0} ${previewProfile} observations and ${res.imported_actions ?? 0} corrective-action references.`);
    }
    setPreview(null);
    await load();
  };

  const handleCreateAction = async (e: React.FormEvent) => {
    e.preventDefault();
    await api.createCorrectiveAction({
      profile_key: actionProfileTab,
      error_code: newAction.error_code ? Number(newAction.error_code) : null,
      category_name: newAction.category_name,
      error_description: newAction.error_description,
      responsible_lead: newAction.responsible_lead,
      corrective_actions: newAction.corrective_actions,
      urgency: newAction.urgency ? Number(newAction.urgency) : null,
      impact: newAction.impact ? Number(newAction.impact) : null,
      implementation_ease: newAction.implementation_ease ? Number(newAction.implementation_ease) : null,
      status: "Open",
    });
    setNewAction({
      error_code: "",
      category_name: "",
      error_description: "",
      responsible_lead: "",
      corrective_actions: "",
      urgency: "3",
      impact: "3",
      implementation_ease: "3",
    });
    setMsg("Added corrective action item.");
    await load();
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Historical Error Intelligence & Feedback Memory</h1>
          <p className="text-xs text-slate-500">
            Import historical observations from the UCC workbook with mapping confirmation, search RapidFuzz matches, and confirm recurring-error groups.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {isAdmin && (
            <>
              <button
                onClick={async () => {
                  setErr("");
                  const r = await api.syncPdfsLearning();
                  setMsg(`Synced learning memory from earlier PDFs: ${r.total_live_feedback} unique PDF lessons active (${r.deduplicated_removed} duplicates merged).`);
                  await load();
                }}
                className="px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700"
              >
                Learn from Earlier PDFs
              </button>
              <button
                onClick={() => handlePreviewWorkbook("GENERAL")}
                className="px-3 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-semibold hover:bg-blue-700"
              >
                Import General Workbook
              </button>
              <button
                onClick={() => handlePreviewWorkbook("PIPE_SUPPORT")}
                className="px-3 py-1.5 rounded-lg bg-indigo-600 text-white text-xs font-semibold hover:bg-indigo-700"
              >
                Import Pipe Support (415+39)
              </button>
              <button
                onClick={() => handlePreviewWorkbook("GPD")}
                className="px-3 py-1.5 rounded-lg bg-teal-600 text-white text-xs font-semibold hover:bg-teal-700"
              >
                Import GPD (556+41)
              </button>
            </>
          )}
          <button
            onClick={() => api.listRepetitiveGroups(true).then(setGroups)}
            className="px-3 py-1.5 rounded-lg bg-slate-800 text-white text-xs font-semibold"
          >
            Rebuild Similarity Groups
          </button>
        </div>
      </div>

      {learningStats && (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          <div className="bg-white border border-slate-200 rounded-xl p-3">
            <div className="text-slate-500">Learned from Earlier PDFs</div>
            <div className="text-xl font-bold text-emerald-700">{learningStats.live_pdf_examples}</div>
            <div className="text-[11px] text-slate-400">Approved & human-verified PDF observations injected into Gemini</div>
          </div>
          <div className="bg-white border border-slate-200 rounded-xl p-3">
            <div className="text-slate-500">Workbook Historical Archive</div>
            <div className="text-xl font-bold text-blue-700">{learningStats.workbook_examples}</div>
            <div className="text-[11px] text-slate-400">Report Dynamic Sheet & RAW - Pipesupport examples</div>
          </div>
          <div className="bg-white border border-slate-200 rounded-xl p-3">
            <div className="text-slate-500">Human Corrections Taught to AI</div>
            <div className="text-xl font-bold text-indigo-700">{learningStats.correction_lessons_count}</div>
            <div className="text-[11px] text-slate-400">Past AI mistakes fixed by engineers, fed back to future PDF runs</div>
          </div>
        </div>
      )}

      {msg && <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs">{msg}</div>}
      {err && <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-xs">{err}</div>}

      {preview && (
        <div className="bg-amber-50 border border-amber-200 rounded-xl p-4 space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <div className="font-semibold text-amber-900">
              Historical Import Preview: {preview.dynamic_count} records in Report Dynamic Sheet + {preview.raw_pipesupport_count} records in RAW - Pipesupport
            </div>
            <button onClick={handleConfirmImport} className="px-3 py-1.5 rounded-lg bg-emerald-600 text-white font-semibold">
              Confirm & Import Historical Records
            </button>
          </div>
          <div className="bg-white rounded-lg border border-amber-200 p-2.5 max-h-56 overflow-y-auto">
            <div className="font-semibold mb-1.5 text-slate-700">Confirm Mapping for Historical Category Labels → UCC Categories:</div>
            {preview.mapping_candidates.map((m: any) => (
              <div key={m.raw_label} className="flex flex-wrap items-center justify-between gap-2 py-1 border-b border-slate-100">
                <span>
                  <code>{m.raw_label}</code>{" "}
                  {m.is_ambiguous && <span className="px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[10px] font-medium">variant / confirm</span>}
                </span>
                <select
                  value={confirmedMappings[m.raw_label] ?? ""}
                  onChange={(e) =>
                    setConfirmedMappings({ ...confirmedMappings, [m.raw_label]: Number(e.target.value) })
                  }
                  className="px-2 py-1 border border-slate-300 rounded text-xs bg-white"
                >
                  <option value="">Auto ({m.suggested_error_code}: {m.suggested_category_name})</option>
                  {categories.map((cat) => (
                    <option key={cat.id} value={cat.id}>
                      {cat.error_code ? `${cat.error_code}. ` : ""}{cat.name}
                    </option>
                  ))}
                </select>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Similarity Search */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-3 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-sm font-semibold text-slate-800">
            Feedback Memory ({totalHist} stored historical records)
          </div>
          <div className="flex flex-wrap gap-2 text-xs">
            <select
              value={lockedProfile || profileFilter}
              disabled={Boolean(lockedProfile)}
              onChange={(e) => setProfileFilter(e.target.value)}
              className="px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white disabled:bg-slate-100 disabled:text-slate-700"
            >
              {lockedProfile ? (
                <option value={lockedProfile}>{lockedProfile}</option>
              ) : (
                <>
                  <option value="">All Profiles</option>
                  <option value="GENERAL">General UCC</option>
                  <option value="PIPE_SUPPORT">Pipe Support</option>
                  <option value="GPD">GPD</option>
                </>
              )}
            </select>
            <select
              value={sourceFilter}
              onChange={(e) => setSourceFilter(e.target.value)}
              className="px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white"
            >
              <option value="">All Sources</option>
              <option value="Report Dynamic Sheet">Report Dynamic Sheet</option>
              <option value="RAW - Pipesupport">RAW - Pipesupport</option>
              <option value="Live Feedback">Live Feedback</option>
            </select>
            <select
              value={lockedDept || disciplineFilter}
              disabled={Boolean(lockedDept)}
              onChange={(e) => setDisciplineFilter(e.target.value)}
              className="px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white disabled:bg-slate-100 disabled:text-slate-700"
            >
              {lockedDept ? (
                <option value={lockedDept}>{lockedDept}</option>
              ) : (
                <>
                  <option value="">All Disciplines</option>
                  {disciplines.map((d) => <option key={d.id} value={d.name}>{d.name}</option>)}
                </>
              )}
            </select>
            <input
              placeholder="Test RapidFuzz similarity lookup (e.g. 'weld size missing')..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && load()}
              className="px-3 py-1.5 border border-slate-300 rounded-lg text-xs w-72"
            />
            <button onClick={load} className="px-3 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-medium">
              Search
            </button>
          </div>
        </div>

        <div className="max-h-72 overflow-y-auto border border-slate-200 rounded-lg">
          <table className="w-full text-xs text-left">
            <thead className="bg-slate-50 border-b text-slate-600 sticky top-0">
              <tr>
                <th className="px-3 py-2">Source</th>
                <th className="px-3 py-2">Project / Discipline</th>
                <th className="px-3 py-2">Observation</th>
                <th className="px-3 py-2">Category (Code)</th>
                {searchQuery && <th className="px-3 py-2">Similarity</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {examples.length === 0 ? (
                <tr><td colSpan={5} className="px-4 py-6 text-center text-slate-400">No historical examples imported yet. Click "Preview UCC Historical Workbook Import" above.</td></tr>
              ) : (
                examples.map((ex: any) => (
                  <tr key={ex.id}>
                    <td className="px-3 py-2 text-slate-500">{ex.source_sheet}</td>
                    <td className="px-3 py-2">
                      <div className="font-medium text-slate-800">{ex.project_name || "—"}</div>
                      <div className="text-slate-500">{ex.discipline}</div>
                    </td>
                    <td className="px-3 py-2 text-slate-800">{ex.original_comment}</td>
                    <td className="px-3 py-2 whitespace-nowrap">
                      {ex.error_code ? `#${ex.error_code} ` : ""}{ex.category_name || "Unmapped"}
                    </td>
                    {searchQuery && <td className="px-3 py-2 font-semibold text-blue-700">{ex.similarity}%</td>}
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Recurring Error Similarity Groups */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-2 shadow-xs">
        <h2 className="text-sm font-semibold text-slate-800">Recurring Error Clusters Across Drawings & Projects</h2>
        {groups.length === 0 ? (
          <div className="text-xs text-slate-400 py-4">No approved observations clustered yet.</div>
        ) : (
          <div className="space-y-2">
            {groups.map((g) => (
              <div key={g.group_id} className="p-3 rounded-lg border border-slate-200 flex items-center justify-between text-xs">
                <div>
                  <div className="font-semibold text-slate-900">{g.canonical_description}</div>
                  <div className="text-slate-500 mt-0.5">
                    Scope: <strong>{g.repetition_scope}</strong> | Occurrences: <strong>{g.repetitive_count}</strong> | Drawings: <strong>{g.drawing_count ?? "Unknown"}</strong> | Category: {g.category_name}
                  </div>
                </div>
                {g.user_confirmed ? (
                  <span className="px-2 py-1 rounded bg-emerald-50 text-emerald-700 font-semibold">Confirmed</span>
                ) : (
                  <button
                    onClick={() => api.confirmRepetitiveGroup(g.group_id).then(load)}
                    className="px-2.5 py-1 rounded bg-blue-600 text-white font-medium"
                  >
                    Confirm Group
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* GPD ECR Repetitive Analysis (GPD & Admin only) */}
      {canViewGpd && (
      <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-2 shadow-xs text-xs">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-800">GPD ECR Repetitive Error Analysis</h2>
          <span className="text-[11px] text-slate-500">Grouped by ECR + confirmed repetitive issue (individual comments retained in DB)</span>
        </div>
        {gpdRepetitive.length === 0 ? (
          <div className="text-slate-400 py-3">No approved actionable GPD records grouped yet.</div>
        ) : (
          <div className="overflow-x-auto border border-slate-200 rounded-lg">
            <table className="w-full text-left">
              <thead className="bg-slate-50 border-b text-slate-600">
                <tr>
                  <th className="px-3 py-1.5">ECR #</th>
                  <th className="px-3 py-1.5">Repetitive Error</th>
                  <th className="px-3 py-1.5">Drawings</th>
                  <th className="px-3 py-1.5">Repetitive Count</th>
                  <th className="px-3 py-1.5">Category</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {gpdRepetitive.map((r, idx) => (
                  <tr key={idx}>
                    <td className="px-3 py-1.5 font-semibold">{r.ecr_number}</td>
                    <td className="px-3 py-1.5">{r.repetitive_error}</td>
                    <td className="px-3 py-1.5">{r.number_of_drawings}</td>
                    <td className="px-3 py-1.5 font-semibold">{r.number_of_repetitive_error}</td>
                    <td className="px-3 py-1.5">{r.category_of_error}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      )}

      {/* Corrective Actions Manager */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-3 shadow-xs text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-slate-800">Corrective Action Management ({actions.length})</h2>
            <p className="text-[11px] text-slate-500">Historical corrective actions are advisory suggestions; confirm leads, priority scores, and status below.</p>
          </div>
          <div className="flex gap-1.5">
            {(lockedProfile ? [lockedProfile] : (["PIPE_SUPPORT", "GPD", "GENERAL"] as const)).map((pk) => (
              <button
                key={pk}
                onClick={() => setActionProfileTab(pk)}
                className={`px-2.5 py-1 rounded-lg font-medium ${(lockedProfile || actionProfileTab) === pk ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-700"}`}
              >
                {pk}
              </button>
            ))}
          </div>
        </div>

        <form onSubmit={handleCreateAction} className="grid grid-cols-1 md:grid-cols-6 gap-2 items-end bg-slate-50 p-3 rounded-lg border border-slate-200">
          <input
            type="number"
            placeholder="Code"
            value={newAction.error_code}
            onChange={(e) => setNewAction({ ...newAction, error_code: e.target.value })}
            className="px-2 py-1 border rounded bg-white"
          />
          <input
            placeholder="Category Name"
            value={newAction.category_name}
            onChange={(e) => setNewAction({ ...newAction, category_name: e.target.value })}
            className="px-2 py-1 border rounded bg-white"
          />
          <input
            required
            placeholder="Corrective Action Description *"
            value={newAction.corrective_actions}
            onChange={(e) => setNewAction({ ...newAction, corrective_actions: e.target.value })}
            className="md:col-span-2 px-2 py-1 border rounded bg-white"
          />
          <input
            placeholder="Responsible Lead"
            value={newAction.responsible_lead}
            onChange={(e) => setNewAction({ ...newAction, responsible_lead: e.target.value })}
            className="px-2 py-1 border rounded bg-white"
          />
          <button type="submit" className="px-3 py-1 rounded bg-blue-600 text-white font-semibold">
            Add Action Item
          </button>
        </form>

        <div className="max-h-64 overflow-y-auto border border-slate-200 rounded-lg">
          <table className="w-full text-left">
            <thead className="bg-slate-50 border-b text-slate-600 sticky top-0">
              <tr>
                <th className="px-3 py-1.5">Code / Category</th>
                <th className="px-3 py-1.5">Corrective Action</th>
                <th className="px-3 py-1.5">Lead</th>
                <th className="px-3 py-1.5">Score (U/I/E)</th>
                <th className="px-3 py-1.5">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {actions.map((a) => (
                <tr key={a.id}>
                  <td className="px-3 py-1.5 font-medium">
                    {a.error_code ? `#${a.error_code} ` : ""}{a.category_name || "—"}
                    {a.is_historical_reference && <div className="text-[10px] text-slate-400">Historical Ref ({a.source_sheet})</div>}
                  </td>
                  <td className="px-3 py-1.5 max-w-md">{a.corrective_actions || a.error_description}</td>
                  <td className="px-3 py-1.5">{a.responsible_lead || "—"}</td>
                  <td className="px-3 py-1.5">{a.totals ?? "—"}</td>
                  <td className="px-3 py-1.5">
                    <select
                      value={a.status}
                      onChange={async (e) => {
                        await api.updateCorrectiveAction(a.id, { status: e.target.value });
                        await load();
                      }}
                      className="px-2 py-0.5 border rounded bg-white text-[11px]"
                    >
                      <option value="Open">Open</option>
                      <option value="In Progress">In Progress</option>
                      <option value="Completed">Completed</option>
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
