const BASE = "/api";

let onUnauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(fn: (() => void) | null) {
  onUnauthorizedHandler = fn;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    credentials: "include",
    ...init,
  });
  if (!res.ok) {
    if (res.status === 401 && !path.startsWith("/auth/")) {
      onUnauthorizedHandler?.();
    }
    let detail = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (data?.detail) detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getSetupStatus: () =>
    request<{ needs_admin_setup: boolean; departments: string[] }>(
      "/auth/setup-status",
      { cache: "no-store" }
    ),
  getMe: () => request<{ user: any; departments: string[] }>("/auth/me"),
  login: (payload: { email: string; password: string }) =>
    request<{ user: any }>("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  signup: (payload: { full_name: string; email: string; password: string; department: string }) =>
    request<{ user: any }>("/auth/signup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  bootstrapAdmin: (payload: { full_name: string; email: string; password: string }) =>
    request<{ user: any }>("/auth/bootstrap-admin", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  logout: () => request<{ ok: boolean }>("/auth/logout", { method: "POST" }),

  adminListUsers: () => request<any[]>("/admin/users"),
  adminCreateUser: (payload: any) =>
    request<any>("/admin/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  adminUpdateUser: (userId: number, payload: any) =>
    request<any>(`/admin/users/${userId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  adminDeleteUser: (userId: number) => request<any>(`/admin/users/${userId}`, { method: "DELETE" }),
  adminRevokeSessions: (userId: number) =>
    request<any>(`/admin/users/${userId}/revoke-sessions`, { method: "POST" }),
  adminListJoinCodes: () => request<any[]>("/admin/join-codes"),
  adminSetJoinCode: (department: string, payload: { join_code?: string; generate?: boolean }) =>
    request<any>(`/admin/join-codes/${encodeURIComponent(department)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  adminResetCredentials: (payload: {
    current_password: string;
    new_full_name: string;
    new_email: string;
    new_password: string;
    confirm_phrase: string;
  }) =>
    request<{ ok: boolean; email: string; full_name: string }>("/admin/reset-credentials", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  getDashboard: () => request<any>("/dashboard"),
  listProjects: () => request<any[]>("/projects"),
  createProject: (payload: any) =>
    request<any>("/projects", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  updateProjectHeader: (projectId: number, payload: any) =>
    request<any>(`/projects/${projectId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  deleteProject: (projectId: number) => request<any>(`/projects/${projectId}`, { method: "DELETE" }),
  listDocuments: () => request<any[]>("/documents"),
  uploadDrawings: (files: FileList | File[], cloudConsent: boolean) => {
    const fd = new FormData();
    Array.from(files).forEach((f) => fd.append("files", f));
    fd.append("cloud_consent", String(cloudConsent));
    return request<any>("/upload", { method: "POST", body: fd });
  },
  uploadProjectFiles: (projectId: number, files: FileList, cloudConsent: boolean) => {
    const fd = new FormData();
    Array.from(files).forEach((f) => fd.append("files", f));
    fd.append("cloud_consent", String(cloudConsent));
    return request<any>(`/projects/${projectId}/upload`, { method: "POST", body: fd });
  },
  listLocalDatasetFiles: (source: "all" | "original" | "new" = "all") =>
    request<any>(`/dataset/local-files?source=${encodeURIComponent(source)}`),
  importLocalFileDirect: (relativePath: string, cloudConsent: boolean) => {
    const fd = new FormData();
    fd.append("relative_path", relativePath);
    fd.append("cloud_consent", String(cloudConsent));
    return request<any>("/dataset/import-local-file", { method: "POST", body: fd });
  },
  importLocalDatasetFile: (projectId: number, relativePath: string, cloudConsent: boolean) => {
    const fd = new FormData();
    fd.append("relative_path", relativePath);
    fd.append("cloud_consent", String(cloudConsent));
    return request<any>(`/projects/${projectId}/import-local-dataset-file`, { method: "POST", body: fd });
  },
  updateDocument: (docId: number, payload: any) =>
    request<any>(`/documents/${docId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  deleteDocument: (docId: number) => request<any>(`/documents/${docId}`, { method: "DELETE" }),

  startJob: (payload: any) =>
    request<any>("/jobs/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  listJobs: (params?: { project_id?: number; document_id?: number }) => {
    const qs = new URLSearchParams();
    if (params?.project_id !== undefined) qs.set("project_id", String(params.project_id));
    if (params?.document_id !== undefined) qs.set("document_id", String(params.document_id));
    const q = qs.toString();
    return request<any>(`/jobs${q ? `?${q}` : ""}`);
  },
  getTokenUsage: (params?: { project_id?: number; document_id?: number }) => {
    const qs = new URLSearchParams();
    if (params?.project_id !== undefined) qs.set("project_id", String(params.project_id));
    if (params?.document_id !== undefined) qs.set("document_id", String(params.document_id));
    const q = qs.toString();
    return request<any>(`/usage${q ? `?${q}` : ""}`);
  },
  pauseJob: (jobUid: string) => request<any>(`/jobs/${jobUid}/pause`, { method: "POST" }),
  resumeJob: (jobUid: string) => request<any>(`/jobs/${jobUid}/resume`, { method: "POST" }),
  cancelJob: (jobUid: string) => request<any>(`/jobs/${jobUid}/cancel`, { method: "POST" }),
  cancelDocumentJobs: (docId: number) => request<any>(`/documents/${docId}/cancel-jobs`, { method: "POST" }),
  retryFailedJob: (jobUid: string) => request<any>(`/jobs/${jobUid}/retry-failed`, { method: "POST" }),

  getDocumentPages: (docId: number) => request<any>(`/documents/${docId}/pages`),
  updatePageMetadata: (docId: number, pageNumber: number, payload: any) =>
    request<any>(`/documents/${docId}/pages/${pageNumber}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  listCandidates: (params: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    return request<any[]>(`/candidates?${qs.toString()}`);
  },
  reviewCandidate: (id: number, payload: any) =>
    request<any>(`/candidates/${id}/review`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  bulkApprove: (candidateIds: number[], reviewer = "Engineer") =>
    request<any>("/candidates/bulk-approve", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ candidate_ids: candidateIds, reviewer }),
    }),
  mergeCandidates: (primaryId: number, duplicateIds: number[], reviewer = "Engineer") =>
    request<any>("/candidates/merge", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ primary_id: primaryId, duplicate_ids: duplicateIds, reviewer }),
    }),
  createManualCandidate: (payload: any) =>
    request<any>("/candidates/manual", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  getCandidateHistory: (id: number) => request<any[]>(`/candidates/${id}/history`),

  listCategories: (includeInactive = true, profileKey?: string, tier?: string) => {
    const qs = new URLSearchParams({ include_inactive: String(includeInactive) });
    if (profileKey) qs.set("profile_key", profileKey);
    if (tier) qs.set("tier", tier);
    return request<any[]>(`/categories?${qs.toString()}`);
  },
  listColourProfiles: () => request<any[]>("/colour-profiles"),
  createColourProfile: (payload: any) =>
    request<any>("/colour-profiles", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  toggleColourProfile: (profileId: number) => request<any>(`/colour-profiles/${profileId}/toggle`, { method: "PATCH" }),
  createColourRule: (profileId: number, payload: any) =>
    request<any>(`/colour-profiles/${profileId}/rules`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  updateColourRule: (ruleId: number, payload: any) =>
    request<any>(`/colour-rules/${ruleId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  deleteColourRule: (ruleId: number) => request<any>(`/colour-rules/${ruleId}`, { method: "DELETE" }),
  listCorrectiveActions: (profileKey?: string) =>
    request<any[]>(`/corrective-actions${profileKey ? `?profile_key=${encodeURIComponent(profileKey)}` : ""}`),
  createCorrectiveAction: (payload: any) =>
    request<any>("/corrective-actions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  updateCorrectiveAction: (id: number, payload: any) =>
    request<any>(`/corrective-actions/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  listBroadClassifications: () => request<any[]>("/broad-classifications"),
  createCategory: (payload: any) =>
    request<any>("/categories", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  updateCategory: (id: number, payload: any) =>
    request<any>(`/categories/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  getCategoryAuditLogs: () => request<any[]>("/categories/audit-logs"),

  listSymbols: (discipline?: string) =>
    request<any[]>(`/symbols${discipline ? `?discipline=${encodeURIComponent(discipline)}` : ""}`),
  createSymbol: (payload: any) =>
    request<any>("/symbols", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  updateSymbol: (id: number, payload: any) =>
    request<any>(`/symbols/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  uploadSymbolImage: (id: number, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<any>(`/symbols/${id}/image`, { method: "POST", body: fd });
  },
  toggleSymbol: (id: number) => request<any>(`/symbols/${id}/toggle`, { method: "PATCH" }),
  listReferenceDocs: (discipline?: string) =>
    request<any[]>(`/reference-docs${discipline ? `?discipline=${encodeURIComponent(discipline)}` : ""}`),
  uploadReferenceDoc: (discipline: string, title: string, docType: string, notes: string, file: File) => {
    const fd = new FormData();
    fd.append("discipline", discipline);
    fd.append("title", title);
    fd.append("doc_type", docType);
    fd.append("notes", notes);
    fd.append("file", file);
    return request<any>("/reference-docs", { method: "POST", body: fd });
  },
  toggleReferenceDoc: (id: number) => request<any>(`/reference-docs/${id}/toggle`, { method: "PATCH" }),
  listDisciplines: () => request<any[]>("/disciplines"),

  previewWorkbookImport: (profileKey?: string) =>
    request<any>(`/history/workbook-preview${profileKey ? `?profile_key=${encodeURIComponent(profileKey)}` : ""}`),
  confirmWorkbookImport: (confirmedMappings?: Record<string, number>, includeRaw = true, profileKey?: string) =>
    request<any>(
      `/history/workbook-import?include_raw_pipesupport=${includeRaw}${profileKey ? `&profile_key=${encodeURIComponent(profileKey)}` : ""}`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(confirmedMappings || null),
      }
    ),
  previewProfileImport: (profileKey: string) =>
    request<any>(`/history/profile-preview?profile_key=${encodeURIComponent(profileKey)}`),
  confirmProfileImport: (profileKey: string, confirmedMappings?: Record<string, number>) =>
    request<any>(`/history/profile-import?profile_key=${encodeURIComponent(profileKey)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(confirmedMappings || null),
    }),
  listGpdRepetitive: () => request<any[]>("/history/gpd-repetitive"),
  syncPdfsLearning: () => request<any>("/history/sync-pdfs", { method: "POST" }),
  getLearningStats: (discipline?: string) =>
    request<any>(`/history/learning-stats${discipline ? `?discipline=${encodeURIComponent(discipline)}` : ""}`),
  listHistoricalExamples: (params: Record<string, string | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v) qs.set(k, v);
    });
    return request<any>(`/history/examples?${qs.toString()}`);
  },
  listRepetitiveGroups: (rebuild = false) => request<any[]>(`/history/repetitive-groups?rebuild=${rebuild}`),
  confirmRepetitiveGroup: (groupId: number) =>
    request<any>(`/history/repetitive-groups/${groupId}/confirm`, { method: "POST" }),

  getAnalyticsFilters: (params?: { department?: string; contract_number?: string }) => {
    const qs = new URLSearchParams();
    if (params?.department) qs.set("department", params.department);
    if (params?.contract_number) qs.set("contract_number", params.contract_number);
    const q = qs.toString();
    return request<any>(`/analytics/filters${q ? `?${q}` : ""}`);
  },
  getAnalytics: (params: Record<string, string | number | boolean | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    return request<any>(`/analytics?${qs.toString()}`);
  },

  previewExport: (payload: any) =>
    request<any>("/exports/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  generateExport: (payload: any) =>
    request<any>("/exports/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  listExports: () => request<any[]>("/exports/history"),
  deleteExport: (exportId: number) => request<any>(`/exports/${exportId}`, { method: "DELETE" }),

  getSettings: () => request<any>("/settings"),
  listGeminiModels: () => request<{ models: string[]; live_fetched: boolean }>("/gemini-models"),
  updateSettings: (payload: any) =>
    request<any>("/settings", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  cleanupExpiredDocuments: () => request<any>("/settings/cleanup-expired", { method: "POST" }),
};
