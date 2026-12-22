import React, { useCallback, useEffect, useMemo, useState } from "react";
import { RotateCcw } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";

function toUtcIso(localDateTime: string): string | undefined {
  if (!localDateTime) return undefined;
  const d = new Date(localDateTime);
  if (Number.isNaN(d.getTime())) return undefined;
  return d.toISOString();
}

export const AnalyticsParetoPage: React.FC = () => {
  const { user, isAdmin } = useAuth();
  const lockedDept = !isAdmin && user?.department ? user.department : "";
  const [department, setDepartment] = useState<string>(lockedDept);
  const [contractNumber, setContractNumber] = useState<string>("");
  const [datetimeFrom, setDatetimeFrom] = useState<string>("");
  const [datetimeTo, setDatetimeTo] = useState<string>("");
  const [categoryName, setCategoryName] = useState<string>("");
  const [recentMode, setRecentMode] = useState<string>("all");
  const [selectedDocIds, setSelectedDocIds] = useState<number[]>([]);
  const [includeZeroCategories, setIncludeZeroCategories] = useState<boolean>(false);

  const [filterOptions, setFilterOptions] = useState<{
    departments: string[];
    contracts: string[];
    categories: Array<{ id: number; error_code: number | null; name: string; label: string }>;
    documents: Array<{
      id: number;
      file_name: string;
      discipline: string;
      contract_number: string;
      drawing_numbers: string[];
      approved_error_count: number;
      created_at: string | null;
    }>;
    recent_options: Array<{ value: string; label: string }>;
  }>({
    departments: [],
    contracts: [],
    categories: [],
    documents: [],
    recent_options: [],
  });

  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [validationError, setValidationError] = useState<string>("");

  const rangeValid = useMemo(() => {
    if (!datetimeFrom || !datetimeTo) return true;
    return new Date(datetimeFrom).getTime() <= new Date(datetimeTo).getTime();
  }, [datetimeFrom, datetimeTo]);

  const loadFilters = useCallback(async () => {
    try {
      const opts = await api.getAnalyticsFilters({
        department: department || undefined,
        contract_number: contractNumber || undefined,
      });
      setFilterOptions(opts);
      const validDocIds = new Set((opts.documents || []).map((d: any) => d.id));
      setSelectedDocIds((prev) => prev.filter((id) => validDocIds.has(id)));
    } catch {
      // handled below if analytics fails
    }
  }, [department, contractNumber]);

  useEffect(() => {
    loadFilters();
  }, [loadFilters]);

  const loadAnalytics = useCallback(async () => {
    if (!rangeValid) {
      setValidationError("Start date & time must be earlier than or equal to End date & time.");
      return;
    }
    setValidationError("");
    setLoading(true);
    try {
      const res = await api.getAnalytics({
        scope: "approved",
        department: department || undefined,
        contract_number: contractNumber || undefined,
        datetime_from: toUtcIso(datetimeFrom),
        datetime_to: toUtcIso(datetimeTo),
        category_name: categoryName || undefined,
        recent_mode: recentMode,
        document_ids: selectedDocIds.length > 0 ? selectedDocIds.join(",") : undefined,
        include_zero_categories: includeZeroCategories,
      });
      setData(res);
    } catch (e: any) {
      setValidationError(e.message || "Failed to load analytics.");
    } finally {
      setLoading(false);
    }
  }, [
    rangeValid,
    department,
    contractNumber,
    datetimeFrom,
    datetimeTo,
    categoryName,
    recentMode,
    selectedDocIds,
    includeZeroCategories,
  ]);

  useEffect(() => {
    loadAnalytics();
  }, [loadAnalytics]);

  const handleResetFilters = () => {
    setDepartment(lockedDept);
    setContractNumber("");
    setDatetimeFrom("");
    setDatetimeTo("");
    setCategoryName("");
    setRecentMode("all");
    setSelectedDocIds([]);
    setIncludeZeroCategories(false);
    setValidationError("");
  };

  const toggleDocSelection = (docId: number) => {
    setSelectedDocIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]
    );
  };

  const bars: any[] = data?.frequency_bars || [];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Analytics &amp; Repetitive Error Reporting</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Displays approved actionable errors only (AI-approved &amp; human-approved; rejected, pending, non-actionable, green checkmarks, and duplicates excluded).
          </p>
        </div>
        <button
          type="button"
          onClick={handleResetFilters}
          className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-xs font-medium text-slate-700 inline-flex items-center gap-1.5"
        >
          <RotateCcw className="w-3.5 h-3.5" /> Reset Filters
        </button>
      </div>

      {/* Simplified 6 Functional Filters */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-3 shadow-xs text-xs">
        <div className="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-6 gap-3">
          {/* 1. Engineering Department */}
          <label className="space-y-1">
            <span className="text-slate-600 font-medium">Engineering Department</span>
            <select
              value={lockedDept || department}
              disabled={Boolean(lockedDept)}
              onChange={(e) => {
                setDepartment(e.target.value);
                setCategoryName("");
              }}
              className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white disabled:bg-slate-100 disabled:text-slate-700"
            >
              {lockedDept ? (
                <option value={lockedDept}>{lockedDept}</option>
              ) : (
                <>
                  <option value="">All Departments</option>
                  {filterOptions.departments.map((d) => (
                    <option key={d} value={d}>{d}</option>
                  ))}
                </>
              )}
            </select>
          </label>

          {/* 2. Contract */}
          <label className="space-y-1">
            <span className="text-slate-600 font-medium">Contract</span>
            <select
              value={contractNumber}
              onChange={(e) => setContractNumber(e.target.value)}
              className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white"
            >
              <option value="">All Contracts</option>
              {filterOptions.contracts.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </label>

          {/* 3A. Start Date & Time */}
          <label className="space-y-1">
            <span className="text-slate-600 font-medium">Start Date &amp; Time</span>
            <input
              type="datetime-local"
              value={datetimeFrom}
              onChange={(e) => setDatetimeFrom(e.target.value)}
              className="w-full px-2 py-1.5 border border-slate-300 rounded-lg"
            />
          </label>

          {/* 3B. End Date & Time */}
          <label className="space-y-1">
            <span className="text-slate-600 font-medium">End Date &amp; Time</span>
            <input
              type="datetime-local"
              value={datetimeTo}
              onChange={(e) => setDatetimeTo(e.target.value)}
              className="w-full px-2 py-1.5 border border-slate-300 rounded-lg"
            />
          </label>

          {/* 4. Error Category (Dynamic per Selected Department) */}
          <label className="space-y-1">
            <span className="text-slate-600 font-medium">Error Category</span>
            <select
              value={categoryName}
              onChange={(e) => setCategoryName(e.target.value)}
              className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white"
            >
              <option value="">All Categories</option>
              {filterOptions.categories.map((c) => (
                <option key={c.id} value={c.name}>{c.label}</option>
              ))}
            </select>
          </label>

          {/* 5. Recent Records */}
          <label className="space-y-1">
            <span className="text-slate-600 font-medium">Recent Records</span>
            <select
              value={recentMode}
              onChange={(e) => setRecentMode(e.target.value)}
              className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white"
            >
              <option value="all">All Available Records</option>
              <option value="recent_drawings">Recently Processed Drawings</option>
              <option value="last_7_days">Last 7 Days</option>
              <option value="last_30_days">Last 30 Days</option>
            </select>
          </label>
        </div>

        {/* 6. PDF Multi-Selection & Timestamp Metadata Note */}
        <div className="pt-2 border-t border-slate-100 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-slate-600 font-medium">
              PDF Selection ({selectedDocIds.length === 0 ? `All Eligible (${filterOptions.documents.length})` : `${selectedDocIds.length} selected`})
            </span>
            <div className="flex flex-wrap items-center gap-2">
              {filterOptions.documents.length > 0 && (
                <>
                  <button
                    type="button"
                    onClick={() => setSelectedDocIds([filterOptions.documents[0].id])}
                    className="px-2 py-0.5 rounded bg-slate-100 hover:bg-slate-200 text-slate-700"
                  >
                    Latest PDF
                  </button>
                  <button
                    type="button"
                    onClick={() => setSelectedDocIds(filterOptions.documents.map((d) => d.id))}
                    className="px-2 py-0.5 rounded bg-slate-100 hover:bg-slate-200 text-slate-700"
                  >
                    Select All ({filterOptions.documents.length})
                  </button>
                  {selectedDocIds.length > 0 && (
                    <button
                      type="button"
                      onClick={() => setSelectedDocIds([])}
                      className="px-2 py-0.5 rounded bg-slate-100 hover:bg-slate-200 text-slate-700"
                    >
                      All Eligible PDFs
                    </button>
                  )}
                </>
              )}
              <label className="inline-flex items-center gap-1.5 text-slate-600 ml-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={includeZeroCategories}
                  onChange={(e) => setIncludeZeroCategories(e.target.checked)}
                />
                Show 0-count department categories
              </label>
            </div>
          </div>

          {filterOptions.documents.length > 0 && (
            <div className="flex flex-wrap gap-1.5 max-h-28 overflow-y-auto p-1">
              {filterOptions.documents.map((doc) => {
                const checked = selectedDocIds.includes(doc.id);
                const dwgs = doc.drawing_numbers.length > 0 ? doc.drawing_numbers.join(", ") : "No Drawing #";
                return (
                  <label
                    key={doc.id}
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border cursor-pointer transition-colors ${
                      checked
                        ? "bg-blue-50 border-blue-400 text-blue-900 font-medium"
                        : "bg-slate-50 border-slate-200 text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleDocSelection(doc.id)}
                    />
                    <span>{doc.file_name}</span>
                    <span className="text-[10px] text-slate-500">
                      [{dwgs} · {doc.discipline} · {doc.approved_error_count} err]
                    </span>
                  </label>
                );
              })}
            </div>
          )}

          <div className="text-[11px] text-slate-500">
            Date/Time filter evaluates stored comment extraction timestamp (<code>created_at</code>, converted to UTC).
          </div>
        </div>
      </div>

      {validationError && (
        <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-xs font-medium">
          {validationError}
        </div>
      )}

      {data?.range_conflict_note && (
        <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-amber-800 text-xs">
          {data.range_conflict_note}
        </div>
      )}

      {/* Summary Strip */}
      {data && !validationError && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
          <div className="bg-white rounded-xl border border-slate-200 p-3">
            <div className="text-slate-500">Approved Actionable Errors</div>
            <div className="text-2xl font-bold text-slate-900 mt-0.5">{data.total_records}</div>
          </div>
          <div className="bg-white rounded-xl border border-slate-200 p-3">
            <div className="text-slate-500">PDFs in Scope</div>
            <div className="text-2xl font-bold text-slate-900 mt-0.5">{data.selected_pdf_count}</div>
          </div>
          <div className="bg-white rounded-xl border border-slate-200 p-3">
            <div className="text-slate-500">Department Scope</div>
            <div className="text-sm font-semibold text-slate-800 mt-1 truncate">
              {department || "All Departments"}
            </div>
          </div>
          <div className="bg-white rounded-xl border border-slate-200 p-3">
            <div className="text-slate-500">Top Category (Current Filter)</div>
            <div className="text-sm font-semibold text-slate-800 mt-1 truncate">
              {bars.length > 0
                ? (() => {
                    const top = [...bars].sort((a, b) => b.count - a.count)[0];
                    return top && top.count > 0 ? `${top.category} (${top.count})` : "—";
                  })()
                : "—"}
            </div>
          </div>
        </div>
      )}

      {/* Primary Chart: Frequency of Repetitive Errors */}
      {!data || (data.total_records === 0 && bars.length === 0) ? (
        <div className="bg-white rounded-xl border border-slate-200 p-10 text-center text-sm text-slate-500">
          {loading
            ? "Calculating analytics..."
            : "No approved actionable error records match the selected filters."}
        </div>
      ) : (
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-xs space-y-4">
          <div className="text-center">
            <h2 className="text-base font-bold text-slate-800">Frequency of Repetitive Errors</h2>
            {department && (
              <div className="text-xs text-slate-500 mt-0.5">Engineering Department: {department}</div>
            )}
          </div>
          <div className="h-[420px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={bars} margin={{ top: 24, right: 24, left: 12, bottom: 95 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis
                  dataKey="category"
                  tick={{ fontSize: 11, fill: "#334155" }}
                  angle={-35}
                  textAnchor="end"
                  interval={0}
                  height={95}
                  label={{
                    value: "Repetitive Error Categories",
                    position: "insideBottom",
                    offset: -10,
                    style: { fontSize: 12, fontWeight: 600, fill: "#334155" },
                  }}
                />
                <YAxis
                  allowDecimals={false}
                  tick={{ fontSize: 11, fill: "#334155" }}
                  label={{
                    value: "Frequency of Error",
                    angle: -90,
                    position: "insideLeft",
                    style: { fontSize: 12, fontWeight: 600, fill: "#334155" },
                  }}
                />
                <Tooltip formatter={(value: any) => [value, "Frequency of Error"]} />
                <Bar dataKey="count" name="Frequency of Error" fill="#2563EB" maxBarSize={44} radius={[3, 3, 0, 0]}>
                  <LabelList dataKey="count" position="top" style={{ fontSize: 11, fontWeight: 700, fill: "#0F172A" }} />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}
    </div>
  );
};
