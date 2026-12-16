import React from "react";
import { AlertOctagon, KeyRound, RefreshCw } from "lucide-react";

export interface ApiLimitAlertData {
  kind?: "quota_limit" | "auth_error" | "provider_error" | string | null;
  job_uid?: string;
  file_name?: string;
  model_name?: string;
  message?: string;
  updated_at?: string | null;
}

export const ApiLimitAlert: React.FC<{
  alert: ApiLimitAlertData | null | undefined;
  onOpenSettings?: () => void;
  onRetry?: () => void;
}> = ({ alert, onOpenSettings, onRetry }) => {
  if (!alert || !alert.message) return null;
  const isQuota = alert.kind === "quota_limit";
  const isAuth = alert.kind === "auth_error";
  const isBusy = alert.kind === "service_busy";

  const title = isQuota
    ? "Gemini API Limit / Quota Finished"
    : isAuth
      ? "Gemini API Key Invalid or Rejected"
      : isBusy
        ? "Gemini Servers Temporarily Overloaded / Timed Out (503/504)"
        : "Gemini Extraction Error";

  const boxStyle = isBusy
    ? "bg-amber-50 border-2 border-amber-500 text-amber-950"
    : "bg-rose-50 border-2 border-rose-500 text-rose-950";
  const iconStyle = isBusy ? "bg-amber-600 text-white" : "bg-rose-600 text-white";

  return (
    <div
      role="alert"
      className={`p-3.5 rounded-xl shadow-sm flex flex-wrap items-start justify-between gap-3 ${boxStyle}`}
    >
      <div className="flex items-start gap-2.5 min-w-0 flex-1">
        <span className={`p-1.5 rounded-lg shrink-0 mt-0.5 ${iconStyle}`}>
          <AlertOctagon className="w-4 h-4" />
        </span>
        <div className="space-y-0.5 text-xs min-w-0">
          <div className="font-bold text-rose-900 flex flex-wrap items-center gap-2">
            <span>{title}</span>
            {alert.file_name && (
              <span className="px-2 py-0.5 rounded bg-rose-200/80 text-rose-900 font-semibold text-[11px]">
                {alert.file_name}
              </span>
            )}
            {alert.model_name && (
              <span className="px-1.5 py-0.5 rounded bg-white border border-rose-300 text-rose-800 font-mono text-[10px]">
                {alert.model_name}
              </span>
            )}
          </div>
          <p className="text-rose-900 break-words">{alert.message}</p>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2 shrink-0 text-xs">
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="px-3 py-1.5 rounded-lg bg-white border border-rose-400 text-rose-900 hover:bg-rose-100 font-semibold inline-flex items-center gap-1.5"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Retry Failed
          </button>
        )}
        {onOpenSettings && (
          <button
            type="button"
            onClick={onOpenSettings}
            className="px-3 py-1.5 rounded-lg bg-rose-700 hover:bg-rose-800 text-white font-semibold inline-flex items-center gap-1.5"
          >
            <KeyRound className="w-3.5 h-3.5" /> Change API Key / Model
          </button>
        )}
      </div>
    </div>
  );
};
