import React, { useEffect, useState } from "react";
import {
  LogOut,
  Plus,
  RefreshCw,
  ShieldCheck,
  Trash2,
  UserCheck,
  UserX,
  Users,
} from "lucide-react";
import { api } from "../api/client";
import { PasswordInput } from "../components/PasswordInput";
import { useAuth } from "../context/AuthContext";
import { AuthUser, UCC_DEPARTMENTS } from "../types";

export const AdminUsersPage: React.FC = () => {
  const { user: currentUser, departments } = useAuth();
  const deptList = departments.length > 0 ? departments : UCC_DEPARTMENTS;

  const [users, setUsers] = useState<AuthUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [banner, setBanner] = useState("");

  // Create user form
  const [newName, setNewName] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<"member" | "admin">("member");
  const [newDept, setNewDept] = useState(deptList[0]);
  const [creating, setCreating] = useState(false);

  const loadAll = async () => {
    setLoading(true);
    setError("");
    try {
      const uRes = await api.adminListUsers();
      setUsers(uRes);
    } catch (err: any) {
      setError(err?.message || "Failed to load admin data.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setError("");
    setBanner("");
    try {
      await api.adminCreateUser({
        full_name: newName,
        email: newEmail,
        password: newPassword,
        role: newRole,
        department: newRole === "member" ? newDept : null,
      });
      setNewName("");
      setNewEmail("");
      setNewPassword("");
      setBanner("User account created.");
      await loadAll();
    } catch (err: any) {
      setError(err?.message || "Failed to create user.");
    } finally {
      setCreating(false);
    }
  };

  const handleChangeDept = async (u: AuthUser, dept: string) => {
    try {
      await api.adminUpdateUser(u.id, { department: dept });
      setBanner(`Updated department for ${u.full_name} to ${dept} and revoked active sessions.`);
      await loadAll();
    } catch (err: any) {
      setError(err?.message || "Failed to update department.");
    }
  };

  const handleToggleActive = async (u: AuthUser) => {
    try {
      await api.adminUpdateUser(u.id, { is_active: !u.is_active });
      await loadAll();
    } catch (err: any) {
      setError(err?.message || "Failed to toggle user status.");
    }
  };

  const handleToggleRole = async (u: AuthUser) => {
    const nextRole = u.role === "admin" ? "member" : "admin";
    try {
      await api.adminUpdateUser(u.id, {
        role: nextRole,
        department: nextRole === "member" ? u.department || deptList[0] : null,
      });
      await loadAll();
    } catch (err: any) {
      setError(err?.message || "Failed to change role.");
    }
  };

  const handleRevoke = async (u: AuthUser) => {
    try {
      const res = await api.adminRevokeSessions(u.id);
      setBanner(`Revoked ${res.revoked_sessions} session(s) for ${u.full_name}.`);
    } catch (err: any) {
      setError(err?.message || "Failed to revoke sessions.");
    }
  };

  const handleDelete = async (u: AuthUser) => {
    if (!window.confirm(`Delete user '${u.full_name}' (${u.email})?`)) return;
    try {
      await api.adminDeleteUser(u.id);
      await loadAll();
    } catch (err: any) {
      setError(err?.message || "Failed to delete user.");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900 flex items-center gap-2">
            <ShieldCheck className="w-5 h-5 text-blue-600" />
            User &amp; Department Management
          </h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Manage user accounts, department assignments, roles, and active sessions across all 7 UCC departments.
          </p>
        </div>
        <button
          onClick={loadAll}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-white border border-slate-300 rounded-lg hover:bg-slate-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-xs text-red-700">{error}</div>
      )}
      {banner && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-800">
          {banner}
        </div>
      )}

      {/* Create User Form */}
      <section className="bg-white rounded-xl border border-slate-200 shadow-xs p-5">
        <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2 mb-3">
          <Plus className="w-4 h-4 text-blue-600" />
          Add User Directly
        </h2>
        <form onSubmit={handleCreateUser} className="grid grid-cols-1 md:grid-cols-6 gap-2.5 items-end">
          <div>
            <label className="block text-[11px] text-slate-600 mb-1">Full Name</label>
            <input
              required
              minLength={2}
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              className="w-full px-2.5 py-1.5 text-xs border border-slate-300 rounded-lg"
            />
          </div>
          <div>
            <label className="block text-[11px] text-slate-600 mb-1">Email</label>
            <input
              required
              type="email"
              value={newEmail}
              onChange={(e) => setNewEmail(e.target.value)}
              className="w-full px-2.5 py-1.5 text-xs border border-slate-300 rounded-lg"
            />
          </div>
          <div>
            <label className="block text-[11px] text-slate-600 mb-1">Password</label>
            <PasswordInput
              required
              minLength={8}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="Min 8 chars"
              className="w-full px-2.5 py-1.5 text-xs border border-slate-300 rounded-lg"
            />
          </div>
          <div>
            <label className="block text-[11px] text-slate-600 mb-1">Role</label>
            <select
              value={newRole}
              onChange={(e) => setNewRole(e.target.value as "member" | "admin")}
              className="w-full px-2.5 py-1.5 text-xs border border-slate-300 rounded-lg bg-white"
            >
              <option value="member">Department Member</option>
              <option value="admin">Admin (All 7 Depts)</option>
            </select>
          </div>
          <div>
            <label className="block text-[11px] text-slate-600 mb-1">Department</label>
            <select
              value={newDept}
              disabled={newRole === "admin"}
              onChange={(e) => setNewDept(e.target.value)}
              className="w-full px-2.5 py-1.5 text-xs border border-slate-300 rounded-lg bg-white disabled:bg-slate-100"
            >
              {deptList.map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>
          </div>
          <button
            type="submit"
            disabled={creating}
            className="px-4 py-1.5 bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold rounded-lg disabled:opacity-60"
          >
            {creating ? "Creating..." : "Create User"}
          </button>
        </form>
      </section>

      {/* Users List */}
      <section className="bg-white rounded-xl border border-slate-200 shadow-xs overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-200 flex items-center gap-2">
          <Users className="w-4 h-4 text-blue-600" />
          <h2 className="text-sm font-semibold text-slate-900">Registered Users ({users.length})</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-slate-50 text-slate-600 uppercase text-[10px] tracking-wider">
              <tr>
                <th className="text-left px-5 py-2.5">Name</th>
                <th className="text-left px-4 py-2.5">Email</th>
                <th className="text-left px-4 py-2.5">Role</th>
                <th className="text-left px-4 py-2.5">Department Access</th>
                <th className="text-left px-4 py-2.5">Status</th>
                <th className="text-right px-5 py-2.5">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {users.map((u) => {
                const isSelf = currentUser?.id === u.id;
                return (
                  <tr key={u.id} className="hover:bg-slate-50/70">
                    <td className="px-5 py-3 font-medium text-slate-900">
                      {u.full_name} {isSelf && <span className="text-[10px] text-blue-600 font-semibold">(You)</span>}
                    </td>
                    <td className="px-4 py-3 text-slate-600">{u.email}</td>
                    <td className="px-4 py-3">
                      <button
                        onClick={() => handleToggleRole(u)}
                        className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                          u.role === "admin" ? "bg-indigo-100 text-indigo-800" : "bg-slate-100 text-slate-700"
                        }`}
                        title="Click to toggle role"
                      >
                        {u.role === "admin" ? "Admin" : "Member"}
                      </button>
                    </td>
                    <td className="px-4 py-3">
                      {u.role === "admin" ? (
                        <span className="text-indigo-700 font-medium">All 7 Departments</span>
                      ) : (
                        <select
                          value={u.department || deptList[0]}
                          onChange={(e) => handleChangeDept(u, e.target.value)}
                          className="px-2 py-1 text-xs border border-slate-300 rounded bg-white"
                        >
                          {deptList.map((d) => (
                            <option key={d} value={d}>
                              {d}
                            </option>
                          ))}
                        </select>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <span
                        className={`inline-flex px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                          u.is_active ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-800"
                        }`}
                      >
                        {u.is_active ? "Active" : "Disabled"}
                      </span>
                    </td>
                    <td className="px-5 py-3 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        <button
                          onClick={() => handleToggleActive(u)}
                          className="p-1 rounded hover:bg-slate-200 text-slate-600"
                          title={u.is_active ? "Deactivate user" : "Activate user"}
                        >
                          {u.is_active ? <UserX className="w-3.5 h-3.5" /> : <UserCheck className="w-3.5 h-3.5" />}
                        </button>
                        <button
                          onClick={() => handleRevoke(u)}
                          className="p-1 rounded hover:bg-amber-100 text-amber-700"
                          title="Force sign-out"
                        >
                          <LogOut className="w-3.5 h-3.5" />
                        </button>
                        {!isSelf && (
                          <button
                            onClick={() => handleDelete(u)}
                            className="p-1 rounded hover:bg-red-100 text-red-600"
                            title="Delete user"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};
