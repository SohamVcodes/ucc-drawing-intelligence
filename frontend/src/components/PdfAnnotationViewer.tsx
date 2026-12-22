import React, { useEffect, useRef, useState } from "react";
import * as pdfjsLib from "pdfjs-dist";
import {
  ChevronLeft,
  ChevronRight,
  Crosshair,
  Expand,
  Eye,
  Maximize2,
  RotateCw,
  Shrink,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { CandidateItem } from "../types";

pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url
).toString();

interface PdfAnnotationViewerProps {
  documentId: number;
  fileExt: string;
  pageCount: number;
  currentPage: number;
  onPageChange: (page: number) => void;
  candidates: CandidateItem[];
  selectedCandidateId: number | null;
  focusRequestSeq: number;
  onSelectCandidate: (c: CandidateItem) => void;
  isFullscreen?: boolean;
  onToggleFullscreen?: () => void;
}

function rotateNormalizedBox(
  bbox: [number, number, number, number],
  rotationDeg: number
): { left: number; top: number; width: number; height: number } {
  const [x1, y1, x2, y2] = bbox;
  const rot = ((rotationDeg % 360) + 360) % 360;
  if (rot === 90) {
    return { left: (1 - y2) * 100, top: x1 * 100, width: (y2 - y1) * 100, height: (x2 - x1) * 100 };
  }
  if (rot === 180) {
    return { left: (1 - x2) * 100, top: (1 - y2) * 100, width: (x2 - x1) * 100, height: (y2 - y1) * 100 };
  }
  if (rot === 270) {
    return { left: y1 * 100, top: (1 - x2) * 100, width: (y2 - y1) * 100, height: (x2 - x1) * 100 };
  }
  return { left: x1 * 100, top: y1 * 100, width: (x2 - x1) * 100, height: (y2 - y1) * 100 };
}

export const PdfAnnotationViewer: React.FC<PdfAnnotationViewerProps> = ({
  documentId,
  fileExt,
  pageCount,
  currentPage,
  onPageChange,
  candidates,
  selectedCandidateId,
  focusRequestSeq,
  onSelectCandidate,
  isFullscreen = false,
  onToggleFullscreen,
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const renderTaskRef = useRef<pdfjsLib.RenderTask | null>(null);
  const [pdfDoc, setPdfDoc] = useState<pdfjsLib.PDFDocumentProxy | null>(null);
  const [zoom, setZoom] = useState<number>(1.0);
  const [rotation, setRotation] = useState<number>(0);
  const [autoFocus, setAutoFocus] = useState<boolean>(true);
  const [renderMode, setRenderMode] = useState<"pdfjs" | "pymupdf">("pdfjs");
  const [containerWidth, setContainerWidth] = useState<number>(800);
  const [canvasDims, setCanvasDims] = useState<{ w: number; h: number }>({ w: 800, h: 560 });
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string>("");
  const [isPanning, setIsPanning] = useState<boolean>(false);
  const panStateRef = useRef<{ startX: number; startY: number; scrollLeft: number; scrollTop: number } | null>(null);
  const pageFlipCooldownRef = useRef<number>(0);

  const isPdf = fileExt.toLowerCase() === "pdf";
  const effectiveImageMode = !isPdf || renderMode === "pymupdf";
  const fileUrl = `/api/documents/${documentId}/file`;
  const renderedPageUrl = isPdf
    ? `/api/documents/${documentId}/pages/${currentPage}/image?dpi=180`
    : fileUrl;

  // Track available container width cleanly (ignore tiny <=2px scrollbar jitter)
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const updateWidth = () => {
      const w = Math.max(320, el.clientWidth - 32);
      setContainerWidth((prev) => (Math.abs(w - prev) > 2 ? w : prev));
    };
    updateWidth();
    const ro = new ResizeObserver(updateWidth);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Load PDF document in PDF.js
  useEffect(() => {
    setError("");
    if (!isPdf) {
      setPdfDoc(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    const task = pdfjsLib.getDocument({ url: fileUrl, withCredentials: true });
    task.promise
      .then((doc) => {
        if (!cancelled) {
          setPdfDoc(doc);
          setLoading(false);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          // Automatic fallback to PyMuPDF rendered image if PDF.js fails to parse
          setRenderMode("pymupdf");
          setPdfDoc(null);
          setLoading(false);
          console.warn("PDF.js fallback to PyMuPDF render:", err);
        }
      });
    return () => {
      cancelled = true;
      task.destroy();
    };
  }, [documentId, isPdf, fileUrl]);

  // Render PDF.js page with hi-DPI crispness & strict renderTask cancellation
  useEffect(() => {
    if (effectiveImageMode || !pdfDoc || !canvasRef.current) return;
    let cancelled = false;
    setLoading(true);
    setError("");

    const renderPage = async () => {
      try {
        if (renderTaskRef.current) {
          try {
            renderTaskRef.current.cancel();
            await renderTaskRef.current.promise.catch(() => {});
          } catch {
            // ignore cancellation errors
          }
          renderTaskRef.current = null;
        }
        if (cancelled || !canvasRef.current) return;

        const page = await pdfDoc.getPage(Math.min(Math.max(1, currentPage), pdfDoc.numPages));
        if (cancelled || !canvasRef.current) return;

        const baseViewport = page.getViewport({ scale: 1, rotation: (page.rotate + rotation) % 360 });
        const fitScale = Math.min(4.0, Math.max(0.08, (containerWidth / baseViewport.width) * zoom));
        const cssW = Math.floor(baseViewport.width * fitScale);
        const cssH = Math.floor(baseViewport.height * fitScale);

        const rawDpr = Math.min(window.devicePixelRatio || 1, 2);
        const maxSide = Math.max(cssW, cssH);
        const dpr = maxSide * rawDpr > 4800 ? Math.max(1, 4800 / maxSide) : rawDpr;

        const viewport = page.getViewport({ scale: fitScale * dpr, rotation: (page.rotate + rotation) % 360 });
        const canvas = canvasRef.current;
        const ctx = canvas.getContext("2d");
        if (!ctx) return;

        canvas.width = Math.floor(viewport.width);
        canvas.height = Math.floor(viewport.height);
        setCanvasDims({ w: cssW, h: cssH });

        const task = page.render({
          canvasContext: ctx,
          viewport,
          annotationMode: pdfjsLib.AnnotationMode.ENABLE,
        });
        renderTaskRef.current = task;
        await task.promise;
        if (renderTaskRef.current === task) renderTaskRef.current = null;
        if (!cancelled) setLoading(false);
      } catch (err: any) {
        if (cancelled || err?.name === "RenderingCancelledException") return;
        setError(`Page render failed: ${err?.message || err}`);
        setLoading(false);
      }
    };

    renderPage();

    return () => {
      cancelled = true;
      if (renderTaskRef.current) {
        try {
          renderTaskRef.current.cancel();
        } catch {
          // ignore
        }
      }
    };
  }, [effectiveImageMode, pdfDoc, currentPage, zoom, rotation, containerWidth]);

  // Render PNG/JPG or PyMuPDF Annotated Page Image onto canvas with rotation + zoom
  useEffect(() => {
    if (!effectiveImageMode || !canvasRef.current) return;
    let cancelled = false;
    setLoading(true);
    setError("");
    const img = new Image();
    img.onload = () => {
      if (cancelled || !canvasRef.current) return;
      const rot = ((rotation % 360) + 360) % 360;
      const swapped = rot === 90 || rot === 270;
      const baseW = swapped ? img.height : img.width;
      const baseH = swapped ? img.width : img.height;
      const fitScale = Math.min(4.0, Math.max(0.08, (containerWidth / baseW) * zoom));
      const cssW = Math.floor(baseW * fitScale);
      const cssH = Math.floor(baseH * fitScale);

      const rawDpr = Math.min(window.devicePixelRatio || 1, 2);
      const maxSide = Math.max(cssW, cssH);
      const dpr = maxSide * rawDpr > 4800 ? Math.max(1, 4800 / maxSide) : rawDpr;

      const canvas = canvasRef.current;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;

      canvas.width = Math.floor(cssW * dpr);
      canvas.height = Math.floor(cssH * dpr);
      setCanvasDims({ w: cssW, h: cssH });

      ctx.save();
      ctx.scale(dpr, dpr);
      ctx.translate(cssW / 2, cssH / 2);
      ctx.rotate((rot * Math.PI) / 180);
      ctx.drawImage(
        img,
        -(img.width * fitScale) / 2,
        -(img.height * fitScale) / 2,
        img.width * fitScale,
        img.height * fitScale
      );
      ctx.restore();
      setLoading(false);
    };
    img.onerror = () => {
      if (!cancelled) {
        setError("Failed to load drawing image.");
        setLoading(false);
      }
    };
    img.src = renderedPageUrl;
    return () => {
      cancelled = true;
    };
  }, [effectiveImageMode, renderedPageUrl, zoom, rotation, containerWidth]);

  // Auto-zoom when a comment is clicked/selected
  const selectedCandidate = candidates.find((c) => c.id === selectedCandidateId) || null;
  useEffect(() => {
    if (!autoFocus || !selectedCandidate || focusRequestSeq === 0) return;
    const [x1, y1, x2, y2] = selectedCandidate.bbox;
    if (x2 <= x1 || y2 <= y1) return;
    const boxW = Math.max(0.03, x2 - x1);
    const boxH = Math.max(0.03, y2 - y1);
    // Zoom so the comment box occupies ~35% of viewport width/height, clamped [1.8x..3.2x]
    const idealZoom = Math.min(3.2, Math.max(1.8, Math.min(0.4 / boxW, 0.4 / boxH)));
    setZoom(Number(idealZoom.toFixed(2)));
  }, [selectedCandidateId, focusRequestSeq, autoFocus]);

  // Smoothly scroll viewport to center the selected candidate bounding box whenever canvasDims/selection updates
  useEffect(() => {
    if (!selectedCandidate || selectedCandidate.page_number !== currentPage) return;
    const [x1, y1, x2, y2] = selectedCandidate.bbox;
    if (x2 <= x1 || y2 <= y1) return;
    const container = containerRef.current;
    if (!container) return;

    const box = rotateNormalizedBox(selectedCandidate.bbox, rotation);
    const centerX = ((box.left + box.width / 2) / 100) * canvasDims.w + 16;
    const centerY = ((box.top + box.height / 2) / 100) * canvasDims.h + 16;

    const targetLeft = Math.max(0, centerX - container.clientWidth / 2);
    const targetTop = Math.max(0, centerY - container.clientHeight / 2);

    const raf = requestAnimationFrame(() => {
      container.scrollTo({ left: targetLeft, top: targetTop, behavior: "smooth" });
    });
    return () => cancelAnimationFrame(raf);
  }, [selectedCandidateId, focusRequestSeq, currentPage, canvasDims.w, canvasDims.h, rotation]);

  const pageCandidates = candidates.filter((c) => c.page_number === currentPage);

  // Mouse-wheel zoom (Ctrl/Cmd + Wheel) & multi-page boundary scroll
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      if (e.ctrlKey || e.metaKey) {
        e.preventDefault();
        const delta = e.deltaY < 0 ? 0.15 : -0.15;
        setZoom((z) => Math.min(5.0, Math.max(0.5, +(z + delta).toFixed(2))));
        return;
      }
      if (pageCount > 1 && Math.abs(e.deltaY) >= Math.abs(e.deltaX)) {
        const now = Date.now();
        if (now - pageFlipCooldownRef.current < 450) return;
        const atBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 2;
        const atTop = el.scrollTop <= 2;
        if (e.deltaY > 0 && atBottom && currentPage < pageCount) {
          pageFlipCooldownRef.current = now;
          onPageChange(currentPage + 1);
          requestAnimationFrame(() => el.scrollTo({ top: 0 }));
        } else if (e.deltaY < 0 && atTop && currentPage > 1) {
          pageFlipCooldownRef.current = now;
          onPageChange(currentPage - 1);
          requestAnimationFrame(() => el.scrollTo({ top: 0 }));
        }
      }
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [pageCount, currentPage, onPageChange]);

  const handleMouseDown = (e: React.MouseEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    if ((e.target as HTMLElement).closest("button")) return;
    const el = containerRef.current;
    if (!el) return;
    panStateRef.current = {
      startX: e.clientX,
      startY: e.clientY,
      scrollLeft: el.scrollLeft,
      scrollTop: el.scrollTop,
    };
    setIsPanning(true);
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const pan = panStateRef.current;
    const el = containerRef.current;
    if (!pan || !el) return;
    el.scrollLeft = pan.scrollLeft - (e.clientX - pan.startX);
    el.scrollTop = pan.scrollTop - (e.clientY - pan.startY);
  };

  const stopPanning = () => {
    if (panStateRef.current) {
      panStateRef.current = null;
      setIsPanning(false);
    }
  };
  const selectedHasBox =
    selectedCandidate &&
    selectedCandidate.page_number === currentPage &&
    selectedCandidate.bbox[2] > selectedCandidate.bbox[0] &&
    selectedCandidate.bbox[3] > selectedCandidate.bbox[1];

  return (
    <div className="flex flex-col h-full min-h-0 bg-slate-900 rounded-xl border border-slate-700 overflow-hidden">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 bg-slate-800 border-b border-slate-700 text-slate-200 text-xs">
        <div className="flex items-center gap-1.5">
          <button
            onClick={() => onPageChange(Math.max(1, currentPage - 1))}
            disabled={currentPage <= 1}
            className="p-1.5 rounded bg-slate-700 hover:bg-slate-600 disabled:opacity-40"
            title="Previous page"
          >
            <ChevronLeft className="w-4 h-4" />
          </button>
          <span className="px-2 font-medium">
            Page {currentPage} / {pageCount}
          </span>
          <button
            onClick={() => onPageChange(Math.min(pageCount, currentPage + 1))}
            disabled={currentPage >= pageCount}
            className="p-1.5 rounded bg-slate-700 hover:bg-slate-600 disabled:opacity-40"
            title="Next page"
          >
            <ChevronRight className="w-4 h-4" />
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {isPdf && (
            <button
              onClick={() => setRenderMode((m) => (m === "pdfjs" ? "pymupdf" : "pdfjs"))}
              className={`px-2 py-1 rounded flex items-center gap-1 text-[11px] font-medium ${
                renderMode === "pymupdf"
                  ? "bg-indigo-600 text-white"
                  : "bg-slate-700 hover:bg-slate-600 text-slate-200"
              }`}
              title="Toggle between PDF.js vector view and high-res PyMuPDF annotated render"
            >
              <Eye className="w-3.5 h-3.5" />
              {renderMode === "pymupdf" ? "Annotated PNG" : "Vector PDF"}
            </button>
          )}

          <button
            onClick={() => setAutoFocus((v) => !v)}
            className={`px-2 py-1 rounded flex items-center gap-1 text-[11px] font-medium ${
              autoFocus ? "bg-blue-600 text-white" : "bg-slate-700 hover:bg-slate-600 text-slate-300"
            }`}
            title="Automatically zoom & center drawing when a comment is clicked"
          >
            <Crosshair className="w-3.5 h-3.5" /> Auto-Zoom
          </button>

          <button
            onClick={() => setZoom((z) => Math.max(0.5, +(z - 0.25).toFixed(2)))}
            className="p-1.5 rounded bg-slate-700 hover:bg-slate-600"
            title="Zoom out"
          >
            <ZoomOut className="w-4 h-4" />
          </button>
          <span className="w-12 text-center font-mono">{Math.round(zoom * 100)}%</span>
          <button
            onClick={() => setZoom((z) => Math.min(5.0, +(z + 0.25).toFixed(2)))}
            className="p-1.5 rounded bg-slate-700 hover:bg-slate-600"
            title="Zoom in"
          >
            <ZoomIn className="w-4 h-4" />
          </button>
          <button
            onClick={() => {
              setZoom(1.0);
              containerRef.current?.scrollTo({ left: 0, top: 0, behavior: "smooth" });
            }}
            className="px-2 py-1 rounded bg-slate-700 hover:bg-slate-600 flex items-center gap-1"
            title="Fit drawing to view"
          >
            <Maximize2 className="w-3.5 h-3.5" /> Fit
          </button>
          <button
            onClick={() => setRotation((r) => (r + 90) % 360)}
            className="px-2 py-1 rounded bg-slate-700 hover:bg-slate-600 flex items-center gap-1"
            title="Rotate 90°"
          >
            <RotateCw className="w-3.5 h-3.5" /> {rotation}°
          </button>
          {onToggleFullscreen && (
            <button
              type="button"
              onClick={onToggleFullscreen}
              className={`px-2 py-1 rounded flex items-center gap-1 text-[11px] font-medium ${
                isFullscreen
                  ? "bg-amber-500 hover:bg-amber-400 text-slate-950"
                  : "bg-slate-700 hover:bg-slate-600 text-slate-200"
              }`}
              title={isFullscreen ? "Exit full screen (Esc)" : "View full screen"}
            >
              {isFullscreen ? <Shrink className="w-3.5 h-3.5" /> : <Expand className="w-3.5 h-3.5" />}
              {isFullscreen ? "Exit" : "Full Screen"}
            </button>
          )}
        </div>
      </div>

      {/* Selected comment location banner */}
      {selectedCandidate && selectedCandidate.page_number === currentPage && (
        <div className="px-3 py-1.5 bg-blue-950/90 border-b border-blue-800 text-blue-100 text-[11px] flex items-center justify-between gap-2">
          <span className="truncate">
            <strong>Focused Comment #{selectedCandidate.id}:</strong> “{selectedCandidate.original_comment}”
          </span>
          {!selectedHasBox && (
            <span className="shrink-0 text-amber-300 font-medium">
              (No exact bounding box coordinates stored for this record)
            </span>
          )}
        </div>
      )}

      {/* Scrollable Canvas & Overlays (non-clipping horizontal/vertical scroll + drag-to-pan) */}
      <div
        ref={containerRef}
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={stopPanning}
        onMouseLeave={stopPanning}
        className={`flex-1 min-h-0 min-w-0 overflow-auto p-4 bg-slate-950/80 relative select-none ${
          isPanning ? "cursor-grabbing" : "cursor-grab"
        }`}
      >
        {error ? (
          <div className="p-4 bg-rose-950/80 border border-rose-700 text-rose-200 rounded-lg text-sm">{error}</div>
        ) : (
          <div className="min-w-full flex">
            <div
              className="relative shadow-2xl bg-white mx-auto shrink-0"
              style={{ width: canvasDims.w, height: canvasDims.h }}
            >
              {loading && (
                <div className="absolute inset-0 bg-slate-900/50 flex items-center justify-center z-30 text-white text-xs">
                  Rendering drawing page...
                </div>
              )}

              <canvas
                ref={canvasRef}
                className="block"
                style={{ width: canvasDims.w, height: canvasDims.h }}
              />

              {/* Subtle dim layer when a specific comment with a valid bbox is focused */}
              {selectedHasBox && (
                <div className="absolute inset-0 bg-slate-950/20 pointer-events-none z-10" />
              )}

              {/* Bounding box overlays */}
              {pageCandidates.map((c) => {
                const [x1, y1, x2, y2] = c.bbox;
                if (x2 <= x1 || y2 <= y1) return null;
                const box = rotateNormalizedBox(c.bbox, rotation);
                const isSelected = c.id === selectedCandidateId;
                const colorClass = isSelected
                  ? "border-blue-600 bg-yellow-300/20 ring-4 ring-blue-500/80 shadow-[0_0_0_4px_rgba(255,255,255,0.9)] z-20"
                  : c.is_genuine_comment
                  ? "border-rose-500 bg-rose-500/10 hover:bg-rose-500/25 z-15"
                  : "border-slate-400 bg-slate-400/10 hover:bg-slate-400/20 z-15";

                return (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => onSelectCandidate(c)}
                    title={`#${c.id}: ${c.original_comment}`}
                    className={`absolute border-2 transition-all cursor-pointer ${colorClass}`}
                    style={{
                      left: `${Math.max(0, box.left)}%`,
                      top: `${Math.max(0, box.top)}%`,
                      width: `${Math.max(1.5, Math.min(100 - Math.max(0, box.left), box.width))}%`,
                      height: `${Math.max(1.5, Math.min(100 - Math.max(0, box.top), box.height))}%`,
                    }}
                  >
                    {isSelected && (
                      <span className="absolute -inset-1.5 border-2 border-dashed border-amber-400 rounded animate-pulse pointer-events-none" />
                    )}
                    <span
                      className={`absolute ${box.top < 3.5 ? "-bottom-6" : "-top-6"} left-0 px-1.5 py-0.5 text-[10px] font-bold rounded shadow whitespace-nowrap ${
                        isSelected ? "bg-blue-600 text-white" : "bg-rose-600 text-white"
                      }`}
                    >
                      #{c.id} ({Math.round(c.overall_confidence)}%)
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
