import React from "react";

const STATUS_STYLES: Record<string, string> = {
  "AI Approved": "bg-emerald-50 text-emerald-700 border-emerald-200",
  "Human Approved": "bg-blue-50 text-blue-700 border-blue-200",
  "Human Modified - Approved": "bg-indigo-50 text-indigo-700 border-indigo-200",
  "Pending Review": "bg-amber-50 text-amber-800 border-amber-200",
  "Human Modified - Pending Approval": "bg-orange-50 text-orange-800 border-orange-200",
  "Reopened - Pending Review": "bg-purple-50 text-purple-800 border-purple-200",
  Rejected: "bg-rose-50 text-rose-700 border-rose-200",
};

export const StatusBadge: React.FC<{ status: string }> = ({ status }) => {
  const cls = STATUS_STYLES[status] || "bg-slate-100 text-slate-700 border-slate-200";
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-md text-xs font-medium border ${cls}`}>
      {status}
    </span>
  );
};
