import React, { useCallback, useEffect, useRef, useState } from "react";
import { Edit3, Expand, PanelRightClose, PanelRightOpen, RefreshCw, Shrink, Square } from "lucide-react";
import { api } from "../api/client";
import { CandidateItem, DocumentItem, ErrorCategoryItem, NavSection } from "../types";
import { ApiLimitAlert } from "../components/ApiLimitAlert";
import { PdfAnnotationViewer } from "../components/PdfAnnotationViewer";
import { StatusBadge } from "../components/StatusBadge";

export const DrawingViewerPage: React.FC<{
  initialDocId: number | null;
  onNavigate?: (s: NavSection) => void;
}> = ({ initialDocId, onNavigate }) => {
  const [allDocs, setAllDocs] = useState<DocumentItem[]>([]);
  const [selectedDocId, setSelectedDocId] = useState<number | null>(initialDocId);
  const [docData, setDocData] = useState<any>(null);
  const [currentPage, setCurrentPage] = useState<number>(1);
  const [selectedCandidateId, setSelectedCandidateId] = useState<number | null>(null);
  const [focusRequestSeq, setFocusRequestSeq] = useState<number>(0);
  const [onlyCurrentPage, setOnlyCurrentPage] = useState<boolean>(false);
  const [showExcluded, setShowExcluded] = useState<boolean>(false);
  const [activeJob, setActiveJob] = useState<any>(null);
  const [startingExtract, setStartingExtract] = useState<boolean>(false);
  const [cancelling, setCancelling] = useState<boolean>(false);
  const [pageMetaEdit, setPageMetaEdit] = useState<{ drawing_number: string; drawing_title: string; revision: string } | null>(null);
  const [metaMsg, setMetaMsg] = useState<string>("");
  const [err, setErr] = useState<string>("");
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false);
  const [isExpanded, setIsExpanded] = useState<boolean>(false);
  const [showCommentsPanel, setShowCommentsPanel] = useState<boolean>(true);
  const [categories, setCategories] = useState<ErrorCategoryItem[]>([]);
  const [editingCandId, setEditingCandId] = useState<number | null>(null);
  const [candEditForm, setCandEditForm] = useState<{
    original_comment: string;
    normalized_interpretation: string;
    error_category_name: string;
    markup_type: string;
    notes: string;
  }>({
    original_comment: "",
    normalized_interpretation: "",
    error_category_name: "",
    markup_type: "",
    notes: "",
  });
  const viewerRootRef = useRef<HTMLDivElement | null>(null);
  const cardRefs = useRef<Record<number, HTMLDivElement | null>>({});

  useEffect(() => {
    const handleFullscreenChange = () => {
      const active = document.fullscreenElement === viewerRootRef.current;
      setIsFullscreen(active);
      if (!active) {
        setIsExpanded(false);
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && isExpanded && !document.fullscreenElement) {
        setIsExpanded(false);
      }
    };
    document.addEventListener("fullscreenchange", handleFullscreenChange);
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("fullscreenchange", handleFullscreenChange);
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [isExpanded]);

  const isFullScreenActive = isFullscreen || isExpanded;

  const toggleFullscreen = useCallback(async () => {
    const el = viewerRootRef.current;
    if (isFullScreenActive) {
      setIsExpanded(false);
      if (document.fullscreenElement) {
        await document.exitFullscreen().catch(() => {});
      }
      return;
    }
    setIsExpanded(true);
    if (el?.requestFullscreen) {
      try {
        await el.requestFullscreen();
      } catch {
        // Browser fullscreen blocked or unsupported; keep fixed viewport-fill fallback active
      }
    }
  }, [isFullScreenActive]);

  useEffect(() => {
    if (initialDocId) setSelectedDocId(initialDocId);
  }, [initialDocId]);

  const loadDoc = useCallback(async (docId: number) => {
    setErr("");
    try {
      const [res, jobsRes] = await Promise.all([
        api.getDocumentPages(docId),
        api.listJobs({ document_id: docId }),
      ]);
      setDocData(res);
      const running = (jobsRes.jobs || []).find((j: any) => j.status === "queued" || j.status === "running");
      setActiveJob(running || null);
    } catch (e: any) {
      setErr(e.message);
    }
  }, []);

  useEffect(() => {
    api.listDocuments().then((docs) => {
      setAllDocs(docs);
      if (!selectedDocId && docs.length > 0) setSelectedDocId(docs[0].id);
    });
    api.listCategories(false).then(setCategories).catch(() => {});
  }, []);

  useEffect(() => {
    if (!selectedDocId) return;
    setCurrentPage(1);
    setSelectedCandidateId(null);
    setPageMetaEdit(null);
    loadDoc(selectedDocId);
  }, [selectedDocId, loadDoc]);

  // Poll live while an extraction job is queued or running on the viewed drawing
  useEffect(() => {
    if (!selectedDocId || !activeJob) return;
    const timer = window.setInterval(() => {
      loadDoc(selectedDocId);
    }, 2000);
    return () => window.clearInterval(timer);
  }, [selectedDocId, activeJob, loadDoc]);

  const activePageMeta = docData?.pages?.find((p: any) => p.page_number === currentPage) || null;

  const handleSelectCandidate = (c: CandidateItem) => {
    setSelectedCandidateId(c.id);
    setFocusRequestSeq((n) => n + 1);
    if (c.page_number !== currentPage) setCurrentPage(c.page_number);
    const card = cardRefs.current[c.id];
    if (card) {
      card.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  };

  const activeCandidates: CandidateItem[] = docData
    ? docData.candidates.filter((c: CandidateItem) => showExcluded || c.approval_status !== "Rejected")
    : [];

  const displayedCandidates: CandidateItem[] = onlyCurrentPage
    ? activeCandidates.filter((c: CandidateItem) => c.page_number === currentPage)
    : activeCandidates;

  const handleExtractOrReExtract = async () => {
    if (!docData?.document?.id || startingExtract || activeJob) return;
    setErr("");
    setMetaMsg("");
    setStartingExtract(true);
    try {
      const res = await api.startJob({
        document_id: docData.document.id,
        page_start: 1,
        page_end: docData.document.page_count,
        cloud_consent_confirmed: true,
        dpi: 0,
      });
      if (res.already_running) {
        setMetaMsg("Extraction is already running for this drawing.");
      }
      await loadDoc(docData.document.id);
    } catch (e: any) {
      setErr(e.message || "Failed to start extraction.");
    } finally {
      setStartingExtract(false);
    }
  };

  const handleCancelExtraction = async () => {
    if (!docData?.document?.id || cancelling) return;
    setErr("");
    setCancelling(true);
    try {
      if (activeJob?.job_uid) {
        await api.cancelJob(activeJob.job_uid);
      } else {
        await api.cancelDocumentJobs(docData.document.id);
      }
      setMetaMsg("Extraction cancelled.");
      await loadDoc(docData.document.id);
    } catch (e: any) {
      setErr(e.message || "Failed to cancel extraction.");
    } finally {
      setCancelling(false);
    }
  };

  const hasProcessedPages = Boolean(docData?.pages?.some((p: any) => p.page_status === "Processed"));

  return (
    <div
      ref={viewerRootRef}
      className={
        isFullScreenActive
          ? "fixed inset-0 z-50 bg-slate-50 p-3 md:p-4 h-screen w-screen flex flex-col gap-3 overflow-hidden"
          : "space-y-3 h-[calc(100vh-3.5rem)] flex flex-col"
      }
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Drawing & Comment Viewer (PDF.js)</h1>
          {!isFullScreenActive && (
            <p className="text-xs text-slate-500">
              Click any comment on the right to jump to its page & bounding box; click any box on the drawing to inspect it.
            </p>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {docData?.document?.id && activeJob ? (
            <>
              <span className="px-3 py-1.5 rounded-lg bg-blue-50 border border-blue-200 text-blue-800 text-xs font-medium inline-flex items-center gap-1.5">
                <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                Extracting ({activeJob.processed_pages}/{activeJob.total_pages})...
              </span>
              <button
                type="button"
                onClick={handleCancelExtraction}
                disabled={cancelling}
                className="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-700 disabled:opacity-60 text-white text-xs font-semibold inline-flex items-center gap-1.5"
              >
                <Square className="w-3 h-3" />
                {cancelling ? "Cancelling..." : "Cancel"}
              </button>
            </>
          ) : (
            docData?.document?.id && (
              <button
                type="button"
                onClick={handleExtractOrReExtract}
                disabled={startingExtract}
                className="px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white text-xs font-medium inline-flex items-center gap-1.5"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${startingExtract ? "animate-spin" : ""}`} />
                {startingExtract
                  ? "Starting..."
                  : hasProcessedPages
                  ? "Re-Extract Comments"
                  : "Extract Comments"}
              </button>
            )
          )}
          <select
            value={selectedDocId ?? ""}
            onChange={(e) => setSelectedDocId(Number(e.target.value))}
            className="px-3 py-1.5 border border-slate-300 rounded-lg text-xs bg-white"
          >
            {allDocs.length === 0 && <option value="">No uploaded drawings</option>}
            {allDocs.map((d) => (
              <option key={d.id} value={d.id}>
                {d.file_name} ({d.page_count}p)
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => setShowCommentsPanel((v) => !v)}
            className="px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-100 text-slate-700 text-xs font-medium inline-flex items-center gap-1.5"
            title={showCommentsPanel ? "Hide Extracted Comments panel to widen drawing" : "Show Extracted Comments panel"}
          >
            {showCommentsPanel ? <PanelRightClose className="w-3.5 h-3.5" /> : <PanelRightOpen className="w-3.5 h-3.5" />}
            {showCommentsPanel ? "Hide Comments" : "Show Comments"}
          </button>
          <button
            type="button"
            onClick={toggleFullscreen}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium inline-flex items-center gap-1.5 ${
              isFullScreenActive
                ? "bg-slate-800 hover:bg-slate-700 text-white"
                : "border border-slate-300 bg-white hover:bg-slate-100 text-slate-800"
            }`}
            title={isFullScreenActive ? "Exit full screen (Esc)" : "Open viewer in full screen"}
          >
            {isFullScreenActive ? <Shrink className="w-3.5 h-3.5" /> : <Expand className="w-3.5 h-3.5" />}
            {isFullScreenActive ? "Exit Full Screen" : "Full Screen"}
          </button>
        </div>
      </div>

      {err && <div className="p-3 bg-rose-50 border border-rose-200 text-rose-800 rounded-lg text-xs">{err}</div>}
      {metaMsg && <div className="p-2.5 bg-blue-50 border border-blue-200 text-blue-800 rounded-lg text-xs">{metaMsg}</div>}
      {docData?.latest_job &&
        ["failed", "completed_with_errors"].includes(docData.latest_job.status) &&
        docData.latest_job.error_message && (
          <ApiLimitAlert
            alert={{
              kind: docData.latest_job.error_kind,
              job_uid: docData.latest_job.job_uid,
              file_name: docData.document?.file_name,
              model_name: docData.latest_job.model_name,
              message: docData.latest_job.error_message,
            }}
            onOpenSettings={onNavigate ? () => onNavigate("settings") : undefined}
            onRetry={
              docData.latest_job.failed_pages?.length > 0
                ? async () => {
                    await api.retryFailedJob(docData.latest_job.job_uid);
                    await loadDoc(docData.document.id);
                  }
                : undefined
            }
          />
        )}

      {!docData ? (
        <div className="flex-1 bg-white rounded-xl border border-slate-200 flex items-center justify-center text-sm text-slate-500">
          Upload or select an engineering drawing to inspect.
        </div>
      ) : (
        <div className="flex-1 grid grid-cols-1 lg:grid-cols-12 lg:grid-rows-1 gap-4 min-h-0">
          {/* LEFT: Interactive PDF.js / Annotated Image Viewer */}
          <div className={`${showCommentsPanel ? "lg:col-span-8" : "lg:col-span-12"} h-full min-h-[520px] lg:min-h-0`}>
            <PdfAnnotationViewer
              documentId={docData.document.id}
              fileExt={docData.document.file_ext}
              pageCount={docData.document.page_count}
              currentPage={currentPage}
              onPageChange={setCurrentPage}
              candidates={activeCandidates}
              selectedCandidateId={selectedCandidateId}
              focusRequestSeq={focusRequestSeq}
              onSelectCandidate={handleSelectCandidate}
              isFullscreen={isFullScreenActive}
              onToggleFullscreen={toggleFullscreen}
            />
          </div>

          {/* RIGHT: Extracted Comments Panel */}
          {showCommentsPanel && (
            <div className="lg:col-span-4 bg-white rounded-xl border border-slate-200 flex flex-col min-h-0 shadow-xs">
            <div className="px-4 py-3 border-b border-slate-200 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <div className="text-sm font-semibold text-slate-800">
                    Extracted Comments ({displayedCandidates.length}/{activeCandidates.length})
                  </div>
                  <div className="text-[11px] text-slate-500">
                    Discipline: {docData.document.discipline}
                    {activePageMeta ? ` · ${activePageMeta.paper_size}` : ""}
                  </div>
                </div>
                <div className="flex flex-col items-end gap-1 text-[11px] text-slate-600">
                  <label className="flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={onlyCurrentPage}
                      onChange={(e) => setOnlyCurrentPage(e.target.checked)}
                    />
                    Page {currentPage} only
                  </label>
                  <label className="flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={showExcluded}
                      onChange={(e) => setShowExcluded(e.target.checked)}
                    />
                    Show rejected
                  </label>
                </div>
              </div>

              {activePageMeta && (
                <div className="bg-slate-50 border border-slate-200 rounded-lg p-2 text-[11px]">
                  {pageMetaEdit ? (
                    <div className="space-y-1.5">
                      <div className="grid grid-cols-3 gap-1.5">
                        <input
                          value={pageMetaEdit.drawing_number}
                          onChange={(e) => setPageMetaEdit({ ...pageMetaEdit, drawing_number: e.target.value })}
                          placeholder="Drawing #"
                          className="px-2 py-1 border rounded bg-white"
                        />
                        <input
                          value={pageMetaEdit.drawing_title}
                          onChange={(e) => setPageMetaEdit({ ...pageMetaEdit, drawing_title: e.target.value })}
                          placeholder="Drawing Title"
                          className="px-2 py-1 border rounded bg-white"
                        />
                        <input
                          value={pageMetaEdit.revision}
                          onChange={(e) => setPageMetaEdit({ ...pageMetaEdit, revision: e.target.value })}
                          placeholder="Rev"
                          className="px-2 py-1 border rounded bg-white"
                        />
                      </div>
                      <div className="flex gap-1.5">
                        <button
                          onClick={async () => {
                            await api.updatePageMetadata(docData.document.id, currentPage, pageMetaEdit);
                            setPageMetaEdit(null);
                            setMetaMsg(`Updated page ${currentPage} title-block metadata.`);
                            await loadDoc(docData.document.id);
                          }}
                          className="px-2 py-0.5 rounded bg-blue-600 text-white font-medium"
                        >
                          Save Page Metadata
                        </button>
                        <button
                          onClick={() => setPageMetaEdit(null)}
                          className="px-2 py-0.5 rounded bg-slate-200 text-slate-700"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  ) : (
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-slate-700">
                        <strong>Dwg:</strong> {activePageMeta.drawing_number} · <strong>Title:</strong> {activePageMeta.drawing_title}
                        {activePageMeta.revision ? ` · Rev ${activePageMeta.revision}` : ""}
                      </span>
                      <button
                        onClick={() =>
                          setPageMetaEdit({
                            drawing_number: activePageMeta.drawing_number || "",
                            drawing_title: activePageMeta.drawing_title || "",
                            revision: activePageMeta.revision || "",
                          })
                        }
                        className="shrink-0 text-blue-600 hover:underline font-medium"
                      >
                        Edit Title Block
                      </button>
                    </div>
                  )}
                  {metaMsg && <div className="text-emerald-700 mt-1">{metaMsg}</div>}
                </div>
              )}
            </div>

            <div className="flex-1 overflow-y-auto p-3 space-y-2.5">
              {displayedCandidates.length === 0 ? (
                <div className="text-xs text-slate-400 text-center py-8">
                  No extracted comments for this view. Run extraction in the Extraction section or uncheck "Page only".
                </div>
              ) : (
                displayedCandidates.map((c: CandidateItem) => {
                  const active = c.id === selectedCandidateId;
                  return (
                    <div
                      key={c.id}
                      ref={(el) => {
                        cardRefs.current[c.id] = el;
                      }}
                      onClick={() => handleSelectCandidate(c)}
                      className={`p-3 rounded-lg border cursor-pointer transition-all text-xs space-y-1.5 ${
                        active
                          ? "border-blue-500 bg-blue-50/60 ring-1 ring-blue-300"
                          : "border-slate-200 hover:border-slate-300 bg-white"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-slate-700">
                          #{c.id} · Page {c.page_number} · {c.drawing_number}
                        </span>
                        <StatusBadge status={c.approval_status} />
                      </div>
                      <div className="font-medium text-slate-900 bg-slate-50 p-2 rounded border border-slate-100">
                        “{c.original_comment}”
                      </div>
                      <div className="text-slate-600">
                        <strong>Interpretation:</strong> {c.normalized_interpretation || "—"}
                      </div>
                      {/* Highlighted Error Category */}
                      <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
                        <span className="inline-flex items-center px-2.5 py-1 rounded-md bg-amber-50 border border-amber-300 text-amber-950 font-semibold text-xs">
                          {c.error_code ? `${c.error_code}. ` : ""}{c.error_category_name || "Uncategorized"}
                        </span>
                        <span className="text-[11px] text-slate-500">
                          AI Confidence: <strong>{c.overall_confidence}%</strong>
                        </span>
                      </div>
                      {(c.detected_colour || c.markup_type || c.associated_symbol || c.referenced_element) && (
                        <div className="text-[11px] text-slate-500 flex flex-wrap items-center gap-x-2.5 gap-y-1">
                          {c.detected_colour && (
                            <span className="px-1.5 py-0.5 rounded border border-slate-200 bg-slate-100 text-slate-800 font-medium text-[10px] capitalize">
                              {c.detected_colour}
                            </span>
                          )}
                          {c.markup_type && <span>Markup: {c.markup_type}</span>}
                          {c.associated_symbol && <span>Symbol: {c.associated_symbol}</span>}
                          {c.referenced_element && <span>Element: {c.referenced_element}</span>}
                        </div>
                      )}
                      {c.reviewer_name && (
                        <div className="text-[11px] text-slate-500">Reviewer: {c.reviewer_name}</div>
                      )}
                      {c.uncertainty_reason && (
                        <div className="text-[11px] text-amber-700 bg-amber-50 px-2 py-1 rounded">
                          {c.uncertainty_reason}
                        </div>
                      )}
                      <div className="flex flex-wrap gap-1.5 pt-1" onClick={(e) => e.stopPropagation()}>
                        <button
                          onClick={async () => {
                            await api.reviewCandidate(c.id, { action: "approve" });
                            await loadDoc(docData.document.id);
                          }}
                          className="px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 hover:bg-emerald-100 text-[11px] font-medium"
                        >
                          Approve
                        </button>
                        <button
                          onClick={() => {
                            if (editingCandId === c.id) {
                              setEditingCandId(null);
                            } else {
                              setEditingCandId(c.id);
                              setCandEditForm({
                                original_comment: c.original_comment || "",
                                normalized_interpretation: c.normalized_interpretation || "",
                                error_category_name: c.error_category_name || "",
                                markup_type: c.markup_type || "",
                                notes: "",
                              });
                            }
                          }}
                          className="px-2 py-0.5 rounded bg-blue-50 text-blue-700 hover:bg-blue-100 text-[11px] font-medium inline-flex items-center gap-1"
                        >
                          <Edit3 className="w-3 h-3" /> Edit / Correct
                        </button>
                        <button
                          onClick={async () => {
                            await api.reviewCandidate(c.id, { action: "reject" });
                            await loadDoc(docData.document.id);
                          }}
                          className="px-2 py-0.5 rounded bg-rose-50 text-rose-700 hover:bg-rose-100 text-[11px] font-medium"
                        >
                          Reject
                        </button>
                        {(c.is_actionable_error === false || c.approval_status === "Rejected") && (
                          <button
                            onClick={async () => {
                              await api.reviewCandidate(c.id, { action: "convert_to_actionable" });
                              await loadDoc(docData.document.id);
                            }}
                            className="px-2 py-0.5 rounded bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-[11px] font-medium"
                          >
                            Convert to Actionable
                          </button>
                        )}
                      </div>
                      {editingCandId === c.id && (
                        <div
                          className="mt-2 p-2.5 rounded-lg bg-slate-50 border border-blue-200 space-y-2 text-[11px]"
                          onClick={(e) => e.stopPropagation()}
                        >
                          <label className="block space-y-0.5">
                            <span className="text-slate-600 font-medium">Observed Markup / Original Comment</span>
                            <textarea
                              rows={2}
                              value={candEditForm.original_comment}
                              onChange={(e) => setCandEditForm({ ...candEditForm, original_comment: e.target.value })}
                              className="w-full px-2 py-1 border border-slate-300 rounded bg-white"
                            />
                          </label>
                          <label className="block space-y-0.5">
                            <span className="text-slate-600 font-medium">Corrected Interpretation</span>
                            <textarea
                              rows={2}
                              value={candEditForm.normalized_interpretation}
                              onChange={(e) => setCandEditForm({ ...candEditForm, normalized_interpretation: e.target.value })}
                              className="w-full px-2 py-1 border border-slate-300 rounded bg-white"
                            />
                          </label>
                          <div className="grid grid-cols-2 gap-1.5">
                            <label className="block space-y-0.5">
                              <span className="text-slate-600 font-medium">Error Category</span>
                              <select
                                value={candEditForm.error_category_name}
                                onChange={(e) => setCandEditForm({ ...candEditForm, error_category_name: e.target.value })}
                                className="w-full px-1.5 py-1 border border-slate-300 rounded bg-white"
                              >
                                <option value={candEditForm.error_category_name}>{candEditForm.error_category_name}</option>
                                {categories
                                  .filter((cat) => (c.profile_key ? cat.profile_key === c.profile_key : true))
                                  .map((cat) => (
                                    <option key={cat.id} value={cat.name}>
                                      {cat.error_code ? `${cat.error_code}. ` : ""}{cat.name}
                                    </option>
                                  ))}
                              </select>
                            </label>
                            <label className="block space-y-0.5">
                              <span className="text-slate-600 font-medium">Markup Type</span>
                              <input
                                type="text"
                                value={candEditForm.markup_type}
                                onChange={(e) => setCandEditForm({ ...candEditForm, markup_type: e.target.value })}
                                className="w-full px-1.5 py-1 border border-slate-300 rounded bg-white"
                              />
                            </label>
                          </div>
                          <label className="block space-y-0.5">
                            <span className="text-slate-600 font-medium">Learning Note (Optional)</span>
                            <input
                              type="text"
                              placeholder="e.g. X marks cross brackets () around REF, not REF itself"
                              value={candEditForm.notes}
                              onChange={(e) => setCandEditForm({ ...candEditForm, notes: e.target.value })}
                              className="w-full px-2 py-1 border border-slate-300 rounded bg-white"
                            />
                          </label>
                          <div className="flex justify-end gap-1.5 pt-1">
                            <button
                              type="button"
                              onClick={() => setEditingCandId(null)}
                              className="px-2.5 py-1 rounded border border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
                            >
                              Cancel
                            </button>
                            <button
                              type="button"
                              onClick={async () => {
                                await api.reviewCandidate(c.id, {
                                  action: "edit_and_approve",
                                  original_comment: candEditForm.original_comment,
                                  normalized_interpretation: candEditForm.normalized_interpretation,
                                  error_category_name: candEditForm.error_category_name,
                                  markup_type: candEditForm.markup_type,
                                  notes: candEditForm.notes,
                                });
                                setEditingCandId(null);
                                await loadDoc(docData.document.id);
                              }}
                              className="px-2.5 py-1 rounded bg-blue-600 text-white hover:bg-blue-700 font-medium"
                            >
                              Save &amp; Approve (Learn)
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          </div>
          )}
        </div>
      )}
    </div>
  );
};
