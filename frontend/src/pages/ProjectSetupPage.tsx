import React, { useEffect, useState } from "react";
import { FileText, Files, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { DocumentItem, NavSection } from "../types";
import { ApiLimitAlert, ApiLimitAlertData } from "../components/ApiLimitAlert";

export const ProjectSetupPage: React.FC<{
  onNavigate: (s: NavSection) => void;
  onSelectDocForExtraction: (docId: number) => void;
}> = ({ onNavigate, onSelectDocForExtraction }) => {
  const { isAdmin } = useAuth();
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [disciplines, setDisciplines] = useState<any[]>([]);
  const [dragSingle, setDragSingle] = useState<boolean>(false);
  const [dragBatch, setDragBatch] = useState<boolean>(false);
  const [uploading, setUploading] = useState<boolean>(false);
  const [startingDocId, setStartingDocId] = useState<number | null>(null);
  const [activeDocJobs, setActiveDocJobs] = useState<Record<number, any>>({});
  const [apiLimitAlert, setApiLimitAlert] = useState<ApiLimitAlertData | null>(null);
  const [statusMsg, setStatusMsg] = useState<string>("");
  const [errorMsg, setErrorMsg] = useState<string>("");
  const [justUploadedIds, setJustUploadedIds] = useState<number[]>([]);

  const loadAll = async () => {
    setErrorMsg("");
    const [docsRes, discsRes, jobsRes] = await Promise.allSettled([
      api.listDocuments(),
      api.listDisciplines(),
      api.listJobs(),
    ]);
    if (docsRes.status === "fulfilled") setDocuments(docsRes.value);
    if (discsRes.status === "fulfilled") setDisciplines(discsRes.value);
    if (jobsRes.status === "fulfilled") {
      setApiLimitAlert(jobsRes.value.api_limit_alert || null);
      const map: Record<number, any> = {};
      for (const j of jobsRes.value.jobs || []) {
        if ((j.status === "queued" || j.status === "running" || j.status === "paused") && !map[j.document_id]) {
          map[j.document_id] = j;
        }
      }
      setActiveDocJobs(map);
    }

    const firstErr = [docsRes, discsRes].find((r) => r.status === "rejected") as PromiseRejectedResult | undefined;
    if (firstErr) setErrorMsg(firstErr.reason?.message || "Failed to load data.");
  };

  const handleOneClickExtract = async (d: DocumentItem) => {
    if (startingDocId === d.id) return;
    setErrorMsg("");
    setStartingDocId(d.id);
    try {
      await api.startJob({
        document_id: d.id,
        page_start: 1,
        page_end: d.page_count,
        cloud_consent_confirmed: true,
        dpi: 0,
      });
      onSelectDocForExtraction(d.id);
      onNavigate("extraction");
    } catch (err: any) {
      setErrorMsg(err.message || "Failed to start extraction.");
      await loadAll();
    } finally {
      setStartingDocId(null);
    }
  };

  const handleCancelDocJob = async (d: DocumentItem) => {
    setErrorMsg("");
    try {
      await api.cancelDocumentJobs(d.id);
      setStatusMsg(`Cancelled active extraction for '${d.file_name}'.`);
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err.message || "Failed to cancel extraction.");
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleSingleUpload = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setErrorMsg("");
    setUploading(true);
    setStatusMsg("Uploading & inspecting drawing with PyMuPDF...");
    try {
      const res = await api.uploadDrawings([files[0]], true);
      const uploadedIds = (res.uploaded || []).map((u: any) => u.id).filter(Boolean);
      if (isAdmin && uploadedIds.length > 0) {
        setJustUploadedIds(uploadedIds);
      }
      setStatusMsg(
        isAdmin
          ? `Uploaded '${res.uploaded[0]?.file_name}' (${res.uploaded[0]?.page_count} page(s)). Please select the appropriate Engineering Department below.`
          : `Uploaded '${res.uploaded[0]?.file_name}' (${res.uploaded[0]?.page_count} page(s)).`
      );
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err.message);
      setStatusMsg("");
    } finally {
      setUploading(false);
    }
  };

  const handleBatchUpload = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setErrorMsg("");
    setUploading(true);
    setStatusMsg("Uploading & unpacking drawing package...");
    try {
      const res = await api.uploadDrawings(files, true);
      const uploadedIds = (res.uploaded || []).map((u: any) => u.id).filter(Boolean);
      if (isAdmin && uploadedIds.length > 0) {
        setJustUploadedIds(uploadedIds);
      }
      setStatusMsg(
        isAdmin
          ? `Uploaded ${res.uploaded.length} drawing(s) successfully. Please select the appropriate Engineering Department for the highlighted file(s) below.`
          : `Uploaded ${res.uploaded.length} drawing(s) successfully.`
      );
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err.message);
      setStatusMsg("");
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Upload Engineering Drawings</h1>
        <p className="text-xs text-slate-500 mt-0.5">
          Upload a single PDF/image drawing or upload multiple PDFs / a ZIP package at once.
        </p>
      </div>

      {apiLimitAlert && (
        <ApiLimitAlert alert={apiLimitAlert} onOpenSettings={() => onNavigate("settings")} />
      )}
      {statusMsg && <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs">{statusMsg}</div>}
      {errorMsg && <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-xs">{errorMsg}</div>}


      {/* Two Upload Options: Single PDF vs Multiple PDFs / ZIP Package */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        <label
          onDragOver={(e) => {
            e.preventDefault();
            setDragSingle(true);
          }}
          onDragLeave={() => setDragSingle(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragSingle(false);
            handleSingleUpload(e.dataTransfer.files);
          }}
          className={`bg-white rounded-xl border-2 border-dashed p-6 text-center cursor-pointer transition-colors flex flex-col items-center justify-center gap-2 shadow-xs ${
            dragSingle ? "border-blue-500 bg-blue-50/60" : "border-slate-300 hover:border-blue-400 hover:bg-blue-50/30"
          }`}
        >
          <input
            type="file"
            accept=".pdf,.png,.jpg,.jpeg"
            disabled={uploading}
            className="hidden"
            onChange={(e) => {
              handleSingleUpload(e.target.files);
              e.target.value = "";
            }}
          />
          <div className="p-2.5 rounded-full bg-blue-50 text-blue-600">
            <FileText className="w-5 h-5" />
          </div>
          <div className="text-sm font-semibold text-slate-800">Upload Single PDF / Drawing</div>
          <div className="text-xs text-slate-500">
            Select or drop one PDF, PNG, or JPG engineering drawing
          </div>
        </label>

        <label
          onDragOver={(e) => {
            e.preventDefault();
            setDragBatch(true);
          }}
          onDragLeave={() => setDragBatch(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragBatch(false);
            handleBatchUpload(e.dataTransfer.files);
          }}
          className={`bg-white rounded-xl border-2 border-dashed p-6 text-center cursor-pointer transition-colors flex flex-col items-center justify-center gap-2 shadow-xs ${
            dragBatch ? "border-indigo-500 bg-indigo-50/60" : "border-slate-300 hover:border-indigo-400 hover:bg-indigo-50/30"
          }`}
        >
          <input
            type="file"
            multiple
            accept=".pdf,.png,.jpg,.jpeg,.zip"
            disabled={uploading}
            className="hidden"
            onChange={(e) => {
              handleBatchUpload(e.target.files);
              e.target.value = "";
            }}
          />
          <div className="p-2.5 rounded-full bg-indigo-50 text-indigo-600">
            <Files className="w-5 h-5" />
          </div>
          <div className="text-sm font-semibold text-slate-800">Upload Multiple PDFs / ZIP Package</div>
          <div className="text-xs text-slate-500">
            Select or drop multiple PDF/image files, or a <code>.zip</code> archive containing drawings
          </div>
        </label>
      </div>

      {/* Uploaded Drawings Table */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-xs space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-sm font-semibold text-slate-800">
            Uploaded Drawings ({documents.length})
          </div>
          {isAdmin && justUploadedIds.length > 0 && (
            <div className="px-3 py-1.5 rounded-lg bg-amber-50 border border-amber-300 text-amber-900 text-xs font-medium">
              Please select or confirm the <strong>Engineering Department</strong> for the highlighted file(s) below.
            </div>
          )}
        </div>
        {documents.length === 0 ? (
          <div className="text-xs text-slate-400 py-6 text-center border border-slate-100 rounded-lg">
            No drawings uploaded yet. Choose Single PDF or Multiple PDFs / ZIP above to begin.
          </div>
        ) : (
          <div className="overflow-x-auto border border-slate-200 rounded-lg">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 text-slate-600 border-b border-slate-200">
                <tr>
                  <th className="px-3 py-2">File & Folder Hints</th>
                  <th className="px-3 py-2">Pages</th>
                  <th className="px-3 py-2">Engineering Department</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {documents.map((d) => {
                  const needsDeptPrompt = isAdmin && justUploadedIds.includes(d.id);
                  return (
                  <tr
                    key={d.id}
                    className={needsDeptPrompt ? "bg-amber-50/80 ring-1 ring-inset ring-amber-300" : undefined}
                  >
                    <td className="px-3 py-2">
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-slate-800">{d.file_name}</span>
                        {needsDeptPrompt && (
                          <span className="px-1.5 py-0.5 rounded bg-amber-200 text-amber-950 text-[10px] font-semibold">
                            New
                          </span>
                        )}
                      </div>
                      {(d.folder_contract_hint || d.folder_wo_hint || d.folder_ecr_hint) && (
                        <div className="text-[11px] text-slate-500 flex flex-wrap gap-2 mt-0.5">
                          {d.folder_contract_hint && <span>Contract: <strong>{d.folder_contract_hint}</strong></span>}
                          {d.folder_wo_hint && <span>WO: <strong>{d.folder_wo_hint}</strong></span>}
                          {d.folder_ecr_hint && <span>ECR: <strong>{d.folder_ecr_hint}</strong></span>}
                        </div>
                      )}
                    </td>
                    <td className="px-3 py-2">{d.page_count}</td>
                    <td className="px-3 py-2">
                      <div className="flex flex-col gap-1">
                        <select
                          value={d.confirmed_discipline || d.detected_discipline}
                          disabled={!isAdmin}
                          onChange={async (e) => {
                            await api.updateDocument(d.id, { confirmed_discipline: e.target.value });
                            setJustUploadedIds((prev) => prev.filter((id) => id !== d.id));
                            await loadAll();
                          }}
                          className={`px-2 py-1 border rounded text-xs disabled:bg-slate-100 disabled:text-slate-700 ${
                            needsDeptPrompt
                              ? "border-amber-500 ring-2 ring-amber-300 bg-white font-semibold text-slate-900"
                              : "border-slate-300"
                          }`}
                        >
                          <option value="Unknown">Unknown (Confirm)</option>
                          {disciplines.map((disc) => (
                            <option key={disc.id} value={disc.name}>{disc.name}</option>
                          ))}
                        </select>
                        {needsDeptPrompt && (
                          <span className="text-[10px] font-medium text-amber-800">
                            Select department for this file
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-3 py-2">
                      {d.processing_status === "API Limit Reached" || d.processing_status === "API Key Error" ? (
                        <span className="px-2 py-0.5 rounded bg-rose-100 border border-rose-300 text-rose-900 font-semibold text-[11px]">
                          {d.processing_status}
                        </span>
                      ) : (
                        <span className="text-slate-600">{d.processing_status}</span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-right space-x-2 whitespace-nowrap">
                      {activeDocJobs[d.id] ? (
                        <>
                          <button
                            onClick={() => {
                              onSelectDocForExtraction(d.id);
                              onNavigate("extraction");
                            }}
                            className="px-2.5 py-1 rounded bg-amber-50 text-amber-800 hover:bg-amber-100 font-medium"
                          >
                            Extraction ({activeDocJobs[d.id].processed_pages}/{activeDocJobs[d.id].total_pages})
                          </button>
                          <button
                            onClick={() => handleCancelDocJob(d)}
                            className="px-2.5 py-1 rounded bg-rose-50 text-rose-700 hover:bg-rose-100 font-medium"
                          >
                            Cancel
                          </button>
                        </>
                      ) : (
                        <button
                          onClick={() => handleOneClickExtract(d)}
                          disabled={startingDocId === d.id}
                          className="px-2.5 py-1 rounded bg-blue-600 text-white hover:bg-blue-700 disabled:opacity-50 font-medium"
                        >
                          {startingDocId === d.id ? "Starting..." : "Extract"}
                        </button>
                      )}
                      <button
                        onClick={async () => {
                          await api.deleteDocument(d.id);
                          setJustUploadedIds((prev) => prev.filter((id) => id !== d.id));
                          await loadAll();
                        }}
                        className="p-1 text-rose-600 hover:bg-rose-50 rounded"
                        title="Delete file"
                      >
                        <Trash2 className="w-3.5 h-3.5 inline" />
                      </button>
                    </td>
                  </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
