import React, { useEffect, useState } from "react";
import { Edit3, FileUp, Image as ImageIcon, Palette, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { ColourProfileItem, ErrorCategoryItem, SymbolItem, TrackerProfileKey } from "../types";

export const CategorySymbolManagerPage: React.FC = () => {
  const { user, isAdmin } = useAuth();
  const lockedDept = !isAdmin && user?.department ? user.department : "";
  const [tab, setTab] = useState<"categories" | "colours" | "broad" | "symbols" | "refs" | "audit">("categories");
  const [profileFilter, setProfileFilter] = useState<TrackerProfileKey>("GENERAL");
  const [tierFilter, setTierFilter] = useState<"all" | "specific" | "broad">("all");
  const [categories, setCategories] = useState<ErrorCategoryItem[]>([]);
  const [colourProfiles, setColourProfiles] = useState<ColourProfileItem[]>([]);
  const [broads, setBroads] = useState<any[]>([]);
  const [symbols, setSymbols] = useState<SymbolItem[]>([]);
  const [refDocs, setRefDocs] = useState<any[]>([]);
  const [disciplines, setDisciplines] = useState<any[]>([]);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);

  const [newCat, setNewCat] = useState({
    category_tier: "specific" as "specific" | "broad",
    error_code: "",
    name: "",
    description: "",
    examples: "",
    keywords: "",
  });
  const [editingCat, setEditingCat] = useState<ErrorCategoryItem | null>(null);
  const [editingCatKeywords, setEditingCatKeywords] = useState("");

  const [newColourProfile, setNewColourProfile] = useState({
    name: "",
    priority_tier: "project" as "project" | "discipline" | "reviewer" | "reference",
    scope_discipline: "",
    scope_reviewer: "",
    description: "",
  });
  const [ruleDraftByProfile, setRuleDraftByProfile] = useState<
    Record<number, { colour_name: string; meaning: string; semantic_classification: string; requires_action: boolean }>
  >({});

  const [newSym, setNewSym] = useState({
    discipline: lockedDept || "Pipe Support Engineering",
    symbol_name: "",
    meaning: "",
    aliases: "",
    legend_source: "",
  });
  const [editingSym, setEditingSym] = useState<SymbolItem | null>(null);
  const [editingSymAliases, setEditingSymAliases] = useState("");

  const [refForm, setRefForm] = useState({
    discipline: lockedDept || "Pipe Support Engineering",
    title: "",
    doc_type: "Symbol Legend",
    notes: "",
  });
  const [refFile, setRefFile] = useState<File | null>(null);

  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const load = async () => {
    setErr("");
    try {
      const [c, cp, b, s, d, a, r] = await Promise.all([
        api.listCategories(true),
        api.listColourProfiles(),
        api.listBroadClassifications(),
        api.listSymbols(),
        api.listDisciplines(),
        isAdmin ? api.getCategoryAuditLogs() : Promise.resolve([]),
        api.listReferenceDocs(),
      ]);
      setCategories(c);
      setColourProfiles(cp);
      setBroads(b);
      setSymbols(s);
      setDisciplines(d);
      setAuditLogs(a);
      setRefDocs(r);
    } catch (e: any) {
      setErr(e?.message || "Failed to load category and symbol configuration.");
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleAddCat = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    await api.createCategory({
      profile_key: profileFilter,
      category_tier: newCat.category_tier,
      error_code: newCat.error_code ? Number(newCat.error_code) : null,
      name: newCat.name,
      description: newCat.description,
      examples: newCat.examples,
      keywords: newCat.keywords.split(",").map((k) => k.trim()).filter(Boolean),
    });
    setNewCat({ category_tier: "specific", error_code: "", name: "", description: "", examples: "", keywords: "" });
    setMsg(`Created ${profileFilter} category (automatically included in future AI extraction prompts).`);
    await load();
  };

  const handleCreateColourProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    try {
      await api.createColourProfile({
        name: newColourProfile.name,
        priority_tier: newColourProfile.priority_tier,
        scope_discipline: newColourProfile.scope_discipline || null,
        scope_reviewer: newColourProfile.scope_reviewer || null,
        description: newColourProfile.description,
      });
      setNewColourProfile({ name: "", priority_tier: "project", scope_discipline: "", scope_reviewer: "", description: "" });
      setMsg("Created markup colour convention profile.");
      await load();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const handleAddColourRule = async (profileId: number) => {
    const draft = ruleDraftByProfile[profileId];
    if (!draft || !draft.colour_name || !draft.meaning) return;
    await api.createColourRule(profileId, draft);
    setRuleDraftByProfile((prev) => ({
      ...prev,
      [profileId]: { colour_name: "", meaning: "", semantic_classification: "Actionable correction", requires_action: true },
    }));
    setMsg("Added colour convention rule.");
    await load();
  };

  const handleSaveCatEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingCat) return;
    await api.updateCategory(editingCat.id, {
      name: editingCat.name,
      error_code: editingCat.error_code,
      description: editingCat.description,
      examples: editingCat.examples,
      keywords: editingCatKeywords.split(",").map((k) => k.trim()).filter(Boolean),
      discipline_mappings: editingCat.discipline_mappings,
      broad_classification_id: editingCat.broad_classification_id,
      confidence_threshold_override: editingCat.confidence_threshold_override,
      mapped_to_category_id: editingCat.mapped_to_category_id,
    });
    setEditingCat(null);
    setMsg("Updated category definition & recorded versioned audit log.");
    await load();
  };

  const handleAddSym = async (e: React.FormEvent) => {
    e.preventDefault();
    await api.createSymbol({
      discipline: newSym.discipline,
      symbol_name: newSym.symbol_name,
      meaning: newSym.meaning,
      aliases: newSym.aliases.split(",").map((a) => a.trim()).filter(Boolean),
      legend_source: newSym.legend_source || "User Reference",
    });
    setNewSym({ ...newSym, symbol_name: "", meaning: "", aliases: "", legend_source: "" });
    setMsg("Added engineering symbol to reference library.");
    await load();
  };

  const handleSaveSymEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingSym) return;
    await api.updateSymbol(editingSym.id, {
      discipline: editingSym.discipline,
      symbol_name: editingSym.symbol_name,
      meaning: editingSym.meaning,
      aliases: editingSymAliases.split(",").map((a) => a.trim()).filter(Boolean),
      legend_source: editingSym.legend_source,
      is_active: editingSym.is_active,
    });
    setEditingSym(null);
    setMsg("Updated engineering symbol definition.");
    await load();
  };

  const handleUploadRefDoc = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!refFile) {
      setErr("Choose a PDF, image, or text reference document to upload.");
      return;
    }
    setErr("");
    await api.uploadReferenceDoc(refForm.discipline, refForm.title, refForm.doc_type, refForm.notes, refFile);
    setRefForm({ ...refForm, title: "", notes: "" });
    setRefFile(null);
    setMsg("Uploaded engineering legend / reference document.");
    await load();
  };

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Error Category, Colour Convention & Symbol Manager</h1>
        <p className="text-xs text-slate-500">
          Manage profile-namespaced UCC Error Codes (General 17, Pipe Support 19 broad + 39 specific, GPD 41), Markup Colour Conventions, Symbol Library, and Legend Docs.
        </p>
      </div>

      {msg && <div className="p-2.5 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs">{msg}</div>}
      {err && <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-xs">{err}</div>}

      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-2 text-xs font-medium">
        {[
          ["categories", `Profile Error Categories (${categories.length})`],
          ["colours", `Markup Colour Conventions (${colourProfiles.length})`],
          ["broad", `Broader Classifications (${broads.length})`],
          ["symbols", `Symbol Reference Library (${symbols.length})`],
          ["refs", `Legends & Reference Docs (${refDocs.length})`],
          ...(isAdmin ? [["audit", `Category Audit Logs (${auditLogs.length})`]] : []),
        ].map(([k, lbl]) => (
          <button
            key={k}
            onClick={() => setTab(k as any)}
            className={`px-3 py-1.5 rounded-lg ${tab === k ? "bg-slate-900 text-white" : "bg-white border border-slate-200 text-slate-700"}`}
          >
            {lbl}
          </button>
        ))}
      </div>

      {tab === "categories" && (() => {
        const profileCats = categories.filter(
          (c) => (c.profile_key || "GENERAL") === profileFilter && (tierFilter === "all" || (c.category_tier || "specific") === tierFilter)
        );
        return (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 bg-white rounded-xl border border-slate-200 p-3 text-xs">
            <div className="flex flex-wrap gap-1.5">
              {(
                [
                  ["GENERAL", `General UCC (${categories.filter((c) => (c.profile_key || "GENERAL") === "GENERAL").length})`],
                  ["PIPE_SUPPORT", `Pipe Support (${categories.filter((c) => c.profile_key === "PIPE_SUPPORT").length})`],
                  ["GPD", `GPD (${categories.filter((c) => c.profile_key === "GPD").length})`],
                ] as const
              ).map(([pk, label]) => (
                <button
                  key={pk}
                  type="button"
                  onClick={() => {
                    setProfileFilter(pk);
                    setTierFilter("all");
                  }}
                  className={`px-3 py-1.5 rounded-lg font-medium ${
                    profileFilter === pk ? "bg-blue-600 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
            {profileFilter === "PIPE_SUPPORT" && (
              <div className="flex items-center gap-1.5">
                <span className="text-slate-500">Pipe Support Table:</span>
                {(["all", "specific", "broad"] as const).map((t) => (
                  <button
                    key={t}
                    type="button"
                    onClick={() => setTierFilter(t)}
                    className={`px-2 py-1 rounded ${tierFilter === t ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-700"}`}
                  >
                    {t === "all" ? "Both (19 + 39)" : t === "specific" ? "39 Specific Codes" : "19 Broader Categories"}
                  </button>
                ))}
              </div>
            )}
          </div>

          {isAdmin && (
          <form onSubmit={handleAddCat} className="bg-white rounded-xl border border-slate-200 p-4 grid grid-cols-1 md:grid-cols-7 gap-2.5 text-xs items-end">
            <select
              value={newCat.category_tier}
              onChange={(e) => setNewCat({ ...newCat, category_tier: e.target.value as any })}
              className="px-2.5 py-1.5 border rounded-lg"
            >
              <option value="specific">Specific Code</option>
              <option value="broad">Broad Category</option>
            </select>
            <input
              type="number"
              placeholder="Code (opt)"
              value={newCat.error_code}
              onChange={(e) => setNewCat({ ...newCat, error_code: e.target.value })}
              className="px-2.5 py-1.5 border rounded-lg"
            />
            <input
              required
              placeholder={`Add ${profileFilter} Category Name *`}
              value={newCat.name}
              onChange={(e) => setNewCat({ ...newCat, name: e.target.value })}
              className="md:col-span-2 px-2.5 py-1.5 border rounded-lg"
            />
            <input
              placeholder="Keywords / Aliases (comma-sep)"
              value={newCat.keywords}
              onChange={(e) => setNewCat({ ...newCat, keywords: e.target.value })}
              className="md:col-span-2 px-2.5 py-1.5 border rounded-lg"
            />
            <button type="submit" className="py-1.5 px-3 bg-blue-600 text-white font-semibold rounded-lg">
              Add Category
            </button>
          </form>
          )}

          <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 border-b text-slate-600">
                <tr>
                  <th className="px-3 py-2">Namespaced UID</th>
                  <th className="px-3 py-2">Tier</th>
                  <th className="px-3 py-2">Code</th>
                  <th className="px-3 py-2">Category Name</th>
                  <th className="px-3 py-2">Broad Class</th>
                  <th className="px-3 py-2">Disciplines & Keywords</th>
                  <th className="px-3 py-2">Ver</th>
                  <th className="px-3 py-2">Status</th>
                  {isAdmin && <th className="px-3 py-2 text-right">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {profileCats.map((c) => (
                  <tr key={c.id}>
                    <td className="px-3 py-2 font-mono text-[11px] text-slate-600">{c.category_uid || `#${c.id}`}</td>
                    <td className="px-3 py-2 capitalize text-[11px] text-slate-500">{c.category_tier || "specific"}</td>
                    <td className="px-3 py-2 font-semibold">{c.error_code ?? "—"}</td>
                    <td className="px-3 py-2 font-medium text-slate-900">
                      {c.name}
                      {c.mapped_to_category_id && (
                        <div className="text-[11px] text-amber-700">Mapped → Category #{c.mapped_to_category_id}</div>
                      )}
                    </td>
                    <td className="px-3 py-2">
                      {isAdmin ? (
                      <select
                        value={c.broad_classification_id ?? ""}
                        onChange={async (e) => {
                          await api.updateCategory(c.id, { broad_classification_id: e.target.value ? Number(e.target.value) : null });
                          await load();
                        }}
                        className="px-2 py-1 border rounded text-xs"
                      >
                        <option value="">—</option>
                        {broads.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
                      </select>
                      ) : (
                        <span className="text-slate-600">{c.broad_classification_name || "—"}</span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-slate-500 max-w-xs">
                      <div className="truncate">{c.keywords.join(", ")}</div>
                      {c.discipline_mappings?.length > 0 && (
                        <div className="text-[10px] text-slate-400 truncate">{c.discipline_mappings.join(" · ")}</div>
                      )}
                    </td>
                    <td className="px-3 py-2">v{c.version}</td>
                    <td className="px-3 py-2">{c.is_active ? "Active" : "Inactive"}</td>
                    {isAdmin && (
                    <td className="px-3 py-2 text-right whitespace-nowrap space-x-1">
                      <button
                        onClick={() => {
                          setEditingCat({ ...c });
                          setEditingCatKeywords((c.keywords || []).join(", "));
                        }}
                        className="px-2 py-1 rounded bg-blue-50 text-blue-700 hover:bg-blue-100 inline-flex items-center gap-1"
                      >
                        <Edit3 className="w-3 h-3" /> Edit
                      </button>
                      <button
                        onClick={async () => {
                          await api.updateCategory(c.id, { is_active: !c.is_active });
                          await load();
                        }}
                        className="px-2 py-1 rounded bg-slate-100 hover:bg-slate-200 text-slate-700"
                      >
                        {c.is_active ? "Deactivate" : "Reactivate"}
                      </button>
                    </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        );
      })()}

      {tab === "colours" && (
        <div className="space-y-4">
          <div className="p-3 rounded-xl bg-blue-50 border border-blue-200 text-xs text-blue-900">
            <strong>Colour Priority Hierarchy:</strong> Project-specific → Approved UCC Discipline-specific → Drawing Legend → Reviewer-specific → General Reference → Gemini context. Conflicts automatically route to <strong>Pending Review</strong>.
          </div>

          {isAdmin && (
          <form onSubmit={handleCreateColourProfile} className="bg-white rounded-xl border border-slate-200 p-4 grid grid-cols-1 md:grid-cols-6 gap-2.5 text-xs items-end">
            <input
              required
              placeholder="New Colour Profile Name *"
              value={newColourProfile.name}
              onChange={(e) => setNewColourProfile({ ...newColourProfile, name: e.target.value })}
              className="md:col-span-2 px-2.5 py-1.5 border rounded-lg"
            />
            <select
              value={newColourProfile.priority_tier}
              onChange={(e) => setNewColourProfile({ ...newColourProfile, priority_tier: e.target.value as any })}
              className="px-2.5 py-1.5 border rounded-lg"
            >
              <option value="project">Project Scope</option>
              <option value="discipline">UCC Discipline Scope</option>
              <option value="reviewer">Reviewer Scope</option>
              <option value="reference">General Reference</option>
            </select>
            <input
              placeholder="Discipline / Reviewer scope (opt)"
              value={newColourProfile.scope_discipline}
              onChange={(e) => setNewColourProfile({ ...newColourProfile, scope_discipline: e.target.value })}
              className="px-2.5 py-1.5 border rounded-lg"
            />
            <input
              placeholder="Description"
              value={newColourProfile.description}
              onChange={(e) => setNewColourProfile({ ...newColourProfile, description: e.target.value })}
              className="px-2.5 py-1.5 border rounded-lg"
            />
            <button type="submit" className="py-1.5 px-3 bg-blue-600 text-white font-semibold rounded-lg">
              Create Profile
            </button>
          </form>
          )}

          {colourProfiles.map((cp) => {
            const draft = ruleDraftByProfile[cp.id] || {
              colour_name: "",
              meaning: "",
              semantic_classification: "Actionable correction",
              requires_action: true,
            };
            return (
              <div key={cp.id} className="bg-white rounded-xl border border-slate-200 p-4 space-y-3 shadow-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                      <Palette className="w-4 h-4 text-indigo-600" />
                      {cp.name}
                      <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 text-[11px] font-medium capitalize">
                        Tier: {cp.priority_tier}
                      </span>
                      {cp.is_default_ucc && (
                        <span className="px-2 py-0.5 rounded bg-emerald-100 text-emerald-800 text-[11px] font-medium">
                          UCC Confirmed
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-slate-500 mt-0.5">{cp.description}</p>
                  </div>
                  <button
                    disabled={!isAdmin}
                    onClick={async () => {
                      await api.toggleColourProfile(cp.id);
                      await load();
                    }}
                    className={`px-3 py-1 rounded-lg text-xs font-medium disabled:opacity-75 ${
                      cp.is_active ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-500"
                    }`}
                  >
                    {cp.is_active ? "Active" : "Disabled"}
                  </button>
                </div>

                <table className="w-full text-xs text-left border border-slate-200 rounded-lg overflow-hidden">
                  <thead className="bg-slate-50 border-b text-slate-600">
                    <tr>
                      <th className="px-3 py-1.5">Colour</th>
                      <th className="px-3 py-1.5">Configured Meaning</th>
                      <th className="px-3 py-1.5">Semantic Classification</th>
                      <th className="px-3 py-1.5">Requires Action?</th>
                      <th className="px-3 py-1.5">Enabled</th>
                      {isAdmin && <th className="px-3 py-1.5 text-right">Remove</th>}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {cp.rules.map((r) => (
                      <tr key={r.id}>
                        <td className="px-3 py-1.5 font-semibold capitalize">{r.colour_name}</td>
                        <td className="px-3 py-1.5">{r.meaning}</td>
                        <td className="px-3 py-1.5">{r.semantic_classification}</td>
                        <td className="px-3 py-1.5">
                          <input
                            type="checkbox"
                            disabled={!isAdmin}
                            checked={r.requires_action}
                            onChange={async (e) => {
                              await api.updateColourRule(r.id, { requires_action: e.target.checked });
                              await load();
                            }}
                          />
                        </td>
                        <td className="px-3 py-1.5">
                          <input
                            type="checkbox"
                            disabled={!isAdmin}
                            checked={r.is_enabled}
                            onChange={async (e) => {
                              await api.updateColourRule(r.id, { is_enabled: e.target.checked });
                              await load();
                            }}
                          />
                        </td>
                        {isAdmin && (
                        <td className="px-3 py-1.5 text-right">
                          <button
                            onClick={async () => {
                              await api.deleteColourRule(r.id);
                              await load();
                            }}
                            className="p-1 text-rose-600 hover:bg-rose-50 rounded"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>

                {isAdmin && (
                <div className="grid grid-cols-1 md:grid-cols-5 gap-2 text-xs items-center pt-1">
                  <input
                    placeholder="Colour (e.g. Purple)"
                    value={draft.colour_name}
                    onChange={(e) =>
                      setRuleDraftByProfile((prev) => ({
                        ...prev,
                        [cp.id]: { ...draft, colour_name: e.target.value },
                      }))
                    }
                    className="px-2.5 py-1 border rounded-lg"
                  />
                  <input
                    placeholder="Meaning (e.g. Hold / Verify)"
                    value={draft.meaning}
                    onChange={(e) =>
                      setRuleDraftByProfile((prev) => ({
                        ...prev,
                        [cp.id]: { ...draft, meaning: e.target.value },
                      }))
                    }
                    className="px-2.5 py-1 border rounded-lg"
                  />
                  <select
                    value={draft.semantic_classification}
                    onChange={(e) =>
                      setRuleDraftByProfile((prev) => ({
                        ...prev,
                        [cp.id]: { ...draft, semantic_classification: e.target.value },
                      }))
                    }
                    className="px-2.5 py-1 border rounded-lg"
                  >
                    <option value="Actionable correction">Actionable correction</option>
                    <option value="Checked / No action required">Checked / No action required</option>
                    <option value="Removal instruction">Removal instruction</option>
                    <option value="Informational note">Informational note</option>
                    <option value="Drafter comment">Drafter comment</option>
                    <option value="Uncertain markup">Uncertain markup</option>
                  </select>
                  <label className="flex items-center gap-1.5 text-slate-600">
                    <input
                      type="checkbox"
                      checked={draft.requires_action}
                      onChange={(e) =>
                        setRuleDraftByProfile((prev) => ({
                          ...prev,
                          [cp.id]: { ...draft, requires_action: e.target.checked },
                        }))
                      }
                    />
                    Actionable error
                  </label>
                  <button
                    type="button"
                    onClick={() => handleAddColourRule(cp.id)}
                    className="px-3 py-1 rounded-lg bg-slate-800 text-white font-medium"
                  >
                    Add Colour Rule
                  </button>
                </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {tab === "broad" && (
        <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="bg-slate-50 border-b text-slate-600">
              <tr>
                <th className="px-3 py-2">Broad Classification</th>
                <th className="px-3 py-2">Description</th>
                <th className="px-3 py-2">Workbook Reference Examples</th>
                <th className="px-3 py-2">Mapped UCC Categories</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {broads.map((b) => {
                const mapped = categories.filter((c) => c.broad_classification_id === b.id);
                return (
                  <tr key={b.id}>
                    <td className="px-3 py-2 font-semibold text-slate-800">{b.name}</td>
                    <td className="px-3 py-2 text-slate-600">{b.description}</td>
                    <td className="px-3 py-2 text-slate-600">{b.examples}</td>
                    <td className="px-3 py-2 text-slate-700">
                      {mapped.length === 0 ? "—" : mapped.map((m) => `${m.error_code ?? ""}. ${m.name}`).join(", ")}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {tab === "symbols" && (
        <div className="space-y-4">
          <form onSubmit={handleAddSym} className="bg-white rounded-xl border border-slate-200 p-4 grid grid-cols-1 md:grid-cols-6 gap-2.5 text-xs items-end">
            <select
              value={lockedDept || newSym.discipline}
              disabled={Boolean(lockedDept)}
              onChange={(e) => setNewSym({ ...newSym, discipline: e.target.value })}
              className="px-2.5 py-1.5 border rounded-lg disabled:bg-slate-100 disabled:text-slate-700"
            >
              {lockedDept ? (
                <option value={lockedDept}>{lockedDept}</option>
              ) : (
                disciplines.map((d) => <option key={d.id} value={d.name}>{d.name}</option>)
              )}
            </select>
            <input
              required
              placeholder="Symbol Name *"
              value={newSym.symbol_name}
              onChange={(e) => setNewSym({ ...newSym, symbol_name: e.target.value })}
              className="px-2.5 py-1.5 border rounded-lg"
            />
            <input
              required
              placeholder="Engineering Meaning *"
              value={newSym.meaning}
              onChange={(e) => setNewSym({ ...newSym, meaning: e.target.value })}
              className="md:col-span-2 px-2.5 py-1.5 border rounded-lg"
            />
            <input
              placeholder="Terminology / Aliases (comma-sep)"
              value={newSym.aliases}
              onChange={(e) => setNewSym({ ...newSym, aliases: e.target.value })}
              className="px-2.5 py-1.5 border rounded-lg"
            />
            <button type="submit" className="py-1.5 px-3 bg-blue-600 text-white font-semibold rounded-lg">
              Add Symbol
            </button>
          </form>

          <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 border-b text-slate-600">
                <tr>
                  <th className="px-3 py-2">Image</th>
                  <th className="px-3 py-2">Discipline</th>
                  <th className="px-3 py-2">Symbol & Aliases</th>
                  <th className="px-3 py-2">Meaning</th>
                  <th className="px-3 py-2">Source</th>
                  <th className="px-3 py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {symbols.map((s) => (
                  <tr key={s.id}>
                    <td className="px-3 py-2">
                      <div className="flex items-center gap-1.5">
                        {s.image_path ? (
                          <img src={`/api/symbols/${s.id}/image`} alt={s.symbol_name} className="w-9 h-9 object-contain border rounded bg-white" />
                        ) : (
                          <div className="w-9 h-9 border border-dashed rounded flex items-center justify-center text-slate-400">
                            <ImageIcon className="w-4 h-4" />
                          </div>
                        )}
                        <label className="cursor-pointer text-[11px] text-blue-600 hover:underline">
                          Upload
                          <input
                            type="file"
                            accept=".png,.jpg,.jpeg"
                            className="hidden"
                            onChange={async (e) => {
                              const f = e.target.files?.[0];
                              if (f) {
                                await api.uploadSymbolImage(s.id, f);
                                setMsg(`Uploaded symbol image for '${s.symbol_name}'.`);
                                await load();
                              }
                            }}
                          />
                        </label>
                      </div>
                    </td>
                    <td className="px-3 py-2 font-medium text-slate-700">{s.discipline}</td>
                    <td className="px-3 py-2">
                      <div className="font-semibold text-slate-900">{s.symbol_name}</div>
                      {s.aliases?.length > 0 && <div className="text-[11px] text-slate-500">Aliases: {s.aliases.join(", ")}</div>}
                    </td>
                    <td className="px-3 py-2 text-slate-600 max-w-md">{s.meaning}</td>
                    <td className="px-3 py-2 text-slate-500">{s.legend_source}</td>
                    <td className="px-3 py-2 text-right whitespace-nowrap space-x-1">
                      <button
                        onClick={() => {
                          setEditingSym({ ...s });
                          setEditingSymAliases((s.aliases || []).join(", "));
                        }}
                        className="px-2 py-1 rounded bg-blue-50 text-blue-700 hover:bg-blue-100"
                      >
                        Edit
                      </button>
                      <button
                        onClick={async () => {
                          await api.toggleSymbol(s.id);
                          await load();
                        }}
                        className={`px-2 py-1 rounded ${s.is_active ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-500"}`}
                      >
                        {s.is_active ? "Active" : "Inactive"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "refs" && (
        <div className="space-y-4">
          <form onSubmit={handleUploadRefDoc} className="bg-white rounded-xl border border-slate-200 p-4 grid grid-cols-1 md:grid-cols-6 gap-2.5 text-xs items-end">
            <select
              value={lockedDept || refForm.discipline}
              disabled={Boolean(lockedDept)}
              onChange={(e) => setRefForm({ ...refForm, discipline: e.target.value })}
              className="px-2.5 py-1.5 border rounded-lg disabled:bg-slate-100 disabled:text-slate-700"
            >
              {lockedDept ? (
                <option value={lockedDept}>{lockedDept}</option>
              ) : (
                disciplines.map((d) => <option key={d.id} value={d.name}>{d.name}</option>)
              )}
            </select>
            <select
              value={refForm.doc_type}
              onChange={(e) => setRefForm({ ...refForm, doc_type: e.target.value })}
              className="px-2.5 py-1.5 border rounded-lg"
            >
              <option value="Symbol Legend">Symbol Legend</option>
              <option value="Engineering Reference">Engineering Reference</option>
              <option value="Terminology">Engineering Terminology</option>
            </select>
            <input
              required
              placeholder="Title *"
              value={refForm.title}
              onChange={(e) => setRefForm({ ...refForm, title: e.target.value })}
              className="px-2.5 py-1.5 border rounded-lg"
            />
            <input
              placeholder="Notes / Terminology guidance"
              value={refForm.notes}
              onChange={(e) => setRefForm({ ...refForm, notes: e.target.value })}
              className="px-2.5 py-1.5 border rounded-lg"
            />
            <input
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.txt,.md"
              onChange={(e) => setRefFile(e.target.files?.[0] || null)}
              className="text-xs"
            />
            <button type="submit" className="py-1.5 px-3 bg-blue-600 text-white font-semibold rounded-lg inline-flex items-center justify-center gap-1">
              <FileUp className="w-3.5 h-3.5" /> Upload Reference
            </button>
          </form>

          <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 border-b text-slate-600">
                <tr>
                  <th className="px-3 py-2">Discipline</th>
                  <th className="px-3 py-2">Type</th>
                  <th className="px-3 py-2">Title & Notes</th>
                  <th className="px-3 py-2">File</th>
                  <th className="px-3 py-2 text-right">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {refDocs.length === 0 ? (
                  <tr><td colSpan={5} className="px-4 py-6 text-center text-slate-400">No symbol legends or reference documents uploaded yet.</td></tr>
                ) : (
                  refDocs.map((r) => (
                    <tr key={r.id}>
                      <td className="px-3 py-2 font-medium">{r.discipline}</td>
                      <td className="px-3 py-2">{r.doc_type}</td>
                      <td className="px-3 py-2">
                        <div className="font-semibold text-slate-900">{r.title}</div>
                        {r.notes && <div className="text-slate-500">{r.notes}</div>}
                      </td>
                      <td className="px-3 py-2">
                        <a href={r.download_url} className="text-blue-600 hover:underline">{r.file_name}</a>
                      </td>
                      <td className="px-3 py-2 text-right">
                        <button
                          onClick={async () => {
                            await api.toggleReferenceDoc(r.id);
                            await load();
                          }}
                          className={`px-2 py-1 rounded ${r.is_active ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-500"}`}
                        >
                          {r.is_active ? "Active" : "Inactive"}
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {isAdmin && tab === "audit" && (
        <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-2 text-xs">
          {auditLogs.length === 0 ? (
            <div className="text-slate-400">No category mutations recorded yet.</div>
          ) : (
            auditLogs.map((l) => (
              <div key={l.id} className="p-2 bg-slate-50 rounded border border-slate-100">
                <strong>Category #{l.category_id}</strong> ({l.action}) by {l.changed_by} — Old: <code>{JSON.stringify(l.old_value)}</code> → New: <code>{JSON.stringify(l.new_value)}</code>
              </div>
            ))
          )}
        </div>
      )}

      {/* Edit Category Modal */}
      {editingCat && (
        <div className="fixed inset-0 bg-slate-900/50 z-50 flex items-center justify-center p-4">
          <form onSubmit={handleSaveCatEdit} className="bg-white rounded-xl max-w-2xl w-full p-5 space-y-3 text-xs max-h-[90vh] overflow-y-auto">
            <div className="flex justify-between items-center border-b pb-2">
              <h3 className="text-sm font-semibold">Edit Error Category #{editingCat.id} (v{editingCat.version})</h3>
              <button type="button" onClick={() => setEditingCat(null)}>✕</button>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <label className="space-y-1">
                <span className="text-slate-600">Category Name</span>
                <input
                  required
                  value={editingCat.name}
                  onChange={(e) => setEditingCat({ ...editingCat, name: e.target.value })}
                  className="w-full px-2.5 py-1.5 border rounded-lg"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-600">Error Code</span>
                <input
                  type="number"
                  value={editingCat.error_code ?? ""}
                  onChange={(e) => setEditingCat({ ...editingCat, error_code: e.target.value ? Number(e.target.value) : null })}
                  className="w-full px-2.5 py-1.5 border rounded-lg"
                />
              </label>
              <label className="col-span-2 space-y-1">
                <span className="text-slate-600">Description</span>
                <textarea
                  rows={2}
                  value={editingCat.description}
                  onChange={(e) => setEditingCat({ ...editingCat, description: e.target.value })}
                  className="w-full px-2.5 py-1.5 border rounded-lg"
                />
              </label>
              <label className="col-span-2 space-y-1">
                <span className="text-slate-600">Examples</span>
                <textarea
                  rows={2}
                  value={editingCat.examples}
                  onChange={(e) => setEditingCat({ ...editingCat, examples: e.target.value })}
                  className="w-full px-2.5 py-1.5 border rounded-lg"
                />
              </label>
              <label className="col-span-2 space-y-1">
                <span className="text-slate-600">Keywords & Aliases (comma-separated)</span>
                <input
                  value={editingCatKeywords}
                  onChange={(e) => setEditingCatKeywords(e.target.value)}
                  className="w-full px-2.5 py-1.5 border rounded-lg"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-600">Auto-Approval Threshold Override (%)</span>
                <input
                  type="number"
                  min={50}
                  max={100}
                  placeholder="Global default"
                  value={editingCat.confidence_threshold_override ?? ""}
                  onChange={(e) =>
                    setEditingCat({
                      ...editingCat,
                      confidence_threshold_override: e.target.value ? Number(e.target.value) : null,
                    })
                  }
                  className="w-full px-2.5 py-1.5 border rounded-lg"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-600">Map Old Category → New Category</span>
                <select
                  value={editingCat.mapped_to_category_id ?? ""}
                  onChange={(e) =>
                    setEditingCat({
                      ...editingCat,
                      mapped_to_category_id: e.target.value ? Number(e.target.value) : null,
                    })
                  }
                  className="w-full px-2.5 py-1.5 border rounded-lg"
                >
                  <option value="">None (Canonical)</option>
                  {categories
                    .filter((c) => c.id !== editingCat.id)
                    .map((c) => <option key={c.id} value={c.id}>#{c.id} {c.name}</option>)}
                </select>
              </label>
              <div className="col-span-2 space-y-1">
                <span className="text-slate-600">Mapped Engineering Disciplines</span>
                <div className="flex flex-wrap gap-2">
                  {disciplines.map((d) => {
                    const checked = (editingCat.discipline_mappings || []).includes(d.name);
                    return (
                      <label key={d.id} className="inline-flex items-center gap-1 bg-slate-50 px-2 py-1 rounded border">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) => {
                            const next = e.target.checked
                              ? [...(editingCat.discipline_mappings || []), d.name]
                              : (editingCat.discipline_mappings || []).filter((x) => x !== d.name);
                            setEditingCat({ ...editingCat, discipline_mappings: next });
                          }}
                        />
                        {d.name}
                      </label>
                    );
                  })}
                </div>
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setEditingCat(null)} className="px-3 py-1.5 rounded-lg bg-slate-100">Cancel</button>
              <button type="submit" className="px-4 py-1.5 rounded-lg bg-blue-600 text-white font-semibold">Save Category Changes</button>
            </div>
          </form>
        </div>
      )}

      {/* Edit Symbol Modal */}
      {editingSym && (
        <div className="fixed inset-0 bg-slate-900/50 z-50 flex items-center justify-center p-4">
          <form onSubmit={handleSaveSymEdit} className="bg-white rounded-xl max-w-lg w-full p-5 space-y-3 text-xs">
            <div className="flex justify-between items-center border-b pb-2">
              <h3 className="text-sm font-semibold">Edit Symbol #{editingSym.id}</h3>
              <button type="button" onClick={() => setEditingSym(null)}>✕</button>
            </div>
            <select
              value={lockedDept || editingSym.discipline}
              disabled={Boolean(lockedDept)}
              onChange={(e) => setEditingSym({ ...editingSym, discipline: e.target.value })}
              className="w-full px-2.5 py-1.5 border rounded-lg disabled:bg-slate-100 disabled:text-slate-700"
            >
              {lockedDept ? (
                <option value={lockedDept}>{lockedDept}</option>
              ) : (
                disciplines.map((d) => <option key={d.id} value={d.name}>{d.name}</option>)
              )}
            </select>
            <input
              required
              value={editingSym.symbol_name}
              onChange={(e) => setEditingSym({ ...editingSym, symbol_name: e.target.value })}
              placeholder="Symbol Name"
              className="w-full px-2.5 py-1.5 border rounded-lg"
            />
            <textarea
              required
              rows={3}
              value={editingSym.meaning}
              onChange={(e) => setEditingSym({ ...editingSym, meaning: e.target.value })}
              placeholder="Engineering Meaning"
              className="w-full px-2.5 py-1.5 border rounded-lg"
            />
            <input
              value={editingSymAliases}
              onChange={(e) => setEditingSymAliases(e.target.value)}
              placeholder="Terminology / Aliases (comma-separated)"
              className="w-full px-2.5 py-1.5 border rounded-lg"
            />
            <input
              value={editingSym.legend_source}
              onChange={(e) => setEditingSym({ ...editingSym, legend_source: e.target.value })}
              placeholder="Legend Source"
              className="w-full px-2.5 py-1.5 border rounded-lg"
            />
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setEditingSym(null)} className="px-3 py-1.5 rounded-lg bg-slate-100">Cancel</button>
              <button type="submit" className="px-4 py-1.5 rounded-lg bg-blue-600 text-white font-semibold">Save Symbol</button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
