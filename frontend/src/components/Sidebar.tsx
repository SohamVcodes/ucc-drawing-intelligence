import React from "react";
import {
  BarChart3,
  CheckSquare,
  Cpu,
  FileSpreadsheet,
  FileText,
  FolderPlus,
  History,
  LayoutDashboard,
  LogOut,
  Settings,
  ShieldCheck,
  Tags,
} from "lucide-react";
import { AuthUser, NavSection } from "../types";

interface SidebarProps {
  active: NavSection;
  onNavigate: (sec: NavSection) => void;
  pendingCount: number;
  approvedCount: number;
  totalCount: number;
  user: AuthUser;
  onLogout: () => void;
}

const NAV_ITEMS: Array<{
  id: NavSection;
  label: string;
  icon: React.FC<{ className?: string }>;
  adminOnly?: boolean;
}> = [
  { id: "dashboard", label: "Dashboard", icon: LayoutDashboard },
  { id: "projects", label: "Drawing Upload", icon: FolderPlus },
  { id: "extraction", label: "Extraction", icon: Cpu },
  { id: "viewer", label: "Drawing & Comment Viewer", icon: FileText },
  { id: "review", label: "Human Review & Approval", icon: CheckSquare },
  { id: "categories", label: "Error Category & Symbol Manager", icon: Tags },
  { id: "history", label: "Historical Error Intelligence", icon: History },
  { id: "analytics", label: "Analytics & Pareto", icon: BarChart3 },
  { id: "exports", label: "Export Error Tracker", icon: FileSpreadsheet },
  { id: "admin", label: "Users", icon: ShieldCheck, adminOnly: true },
  { id: "settings", label: "Settings", icon: Settings, adminOnly: true },
];

export const Sidebar: React.FC<SidebarProps> = ({
  active,
  onNavigate,
  pendingCount,
  approvedCount,
  totalCount,
  user,
  onLogout,
}) => {
  const progressPct = totalCount > 0 ? Math.round((approvedCount / totalCount) * 100) : 0;
  const visibleItems = NAV_ITEMS.filter((item) => !item.adminOnly || user.role === "admin");

  return (
    <aside className="w-68 shrink-0 bg-slate-900 text-slate-100 flex flex-col min-h-screen border-r border-slate-800">
      <div className="px-3.5 py-3.5 border-b border-slate-800 space-y-1.5">
        <div className="bg-white rounded-lg px-2.5 py-1.5 shadow-xs">
          <img
            src="/ucc-logo.png"
            alt="UCC Environmental"
            className="w-full h-auto max-h-10 object-contain mx-auto"
          />
        </div>
        <div className="text-[11px] text-slate-400 text-center tracking-wide">
          Drawing Intelligence · QA/QC
        </div>
      </div>

      <nav className="flex-1 px-2.5 py-3 space-y-1 overflow-y-auto">
        {visibleItems.map((item) => {
          const Icon = item.icon;
          const isActive = active === item.id;
          return (
            <button
              key={item.id}
              onClick={() => onNavigate(item.id)}
              className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-left text-xs font-medium transition-colors ${
                isActive
                  ? "bg-blue-600 text-white shadow-sm"
                  : "text-slate-300 hover:bg-slate-800 hover:text-white"
              }`}
            >
              <span className="flex items-center gap-2.5 truncate">
                <Icon className="w-4 h-4 shrink-0" />
                <span className="truncate">{item.label}</span>
              </span>
              {item.id === "review" && pendingCount > 0 && (
                <span className="ml-2 px-1.5 py-0.5 text-[10px] font-semibold rounded-full bg-amber-500 text-slate-950">
                  {pendingCount}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      <div className="p-3.5 border-t border-slate-800 bg-slate-950/50 space-y-3">
        <div>
          <div className="flex items-center justify-between text-[11px] text-slate-400 mb-1.5">
            <span>Approval Progress</span>
            <span className="font-semibold text-slate-200">
              {approvedCount}/{totalCount} ({progressPct}%)
            </span>
          </div>
          <div className="w-full bg-slate-800 h-1.5 rounded-full overflow-hidden">
            <div className="bg-emerald-500 h-full transition-all" style={{ width: `${progressPct}%` }} />
          </div>
          <div className="mt-1.5 text-[11px] text-slate-400">
            Pending Review: <span className="text-amber-400 font-semibold">{pendingCount}</span>
          </div>
        </div>

        <div className="pt-2.5 border-t border-slate-800 space-y-2.5">
          <div className="min-w-0">
            <div className="text-xs font-semibold text-white truncate">{user.full_name}</div>
            <div className="text-[10px] text-blue-300 truncate">
              {user.role === "admin" ? "Admin · All 7 Departments" : user.department}
            </div>
          </div>
          <button
            type="button"
            onClick={onLogout}
            className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-lg text-xs font-semibold bg-slate-800 text-rose-300 hover:bg-rose-600 hover:text-white border border-slate-700 hover:border-rose-500 transition-colors cursor-pointer"
          >
            <LogOut className="w-4 h-4 shrink-0" />
            <span>Log Out</span>
          </button>
        </div>
      </div>
    </aside>
  );
};
