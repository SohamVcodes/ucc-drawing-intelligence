import React, { useEffect, useState } from "react";
import { AlertCircle, Building2, Lock, Mail, ShieldCheck, User, UserPlus } from "lucide-react";
import { api } from "../api/client";
import { AuthUser, UCC_DEPARTMENTS } from "../types";

interface AuthPageProps {
  onAuthenticated: (user: AuthUser) => void;
}

type AuthMode = "login" | "signup" | "bootstrap";

export const AuthPage: React.FC<AuthPageProps> = ({ onAuthenticated }) => {
  const [mode, setMode] = useState<AuthMode>("login");
  const [needsAdminSetup, setNeedsAdminSetup] = useState(false);
  const [departments, setDepartments] = useState<string[]>(UCC_DEPARTMENTS);
  const [checking, setChecking] = useState(true);

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [department, setDepartment] = useState(UCC_DEPARTMENTS[0]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const refreshSetupStatus = () =>
    api
      .getSetupStatus()
      .then((res) => {
        setNeedsAdminSetup(res.needs_admin_setup);
        if (Array.isArray(res.departments) && res.departments.length > 0) {
          setDepartments(res.departments);
          setDepartment((prev) => (res.departments.includes(prev) ? prev : res.departments[0]));
        }
        if (res.needs_admin_setup) {
          setMode("bootstrap");
        } else {
          setMode((prev) => (prev === "bootstrap" ? "login" : prev));
        }
      })
      .catch(() => {
        setNeedsAdminSetup(false);
        setMode((prev) => (prev === "bootstrap" ? "login" : prev));
      });

  useEffect(() => {
    refreshSetupStatus().finally(() => setChecking(false));
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      if (mode === "login") {
        const res = await api.login({ email, password });
        onAuthenticated(res.user);
      } else if (mode === "signup") {
        const res = await api.signup({
          full_name: fullName,
          email,
          password,
          department,
        });
        onAuthenticated(res.user);
      } else {
        const res = await api.bootstrapAdmin({
          full_name: fullName,
          email,
          password,
        });
        onAuthenticated(res.user);
      }
    } catch (err: any) {
      const msg = err?.message || "Authentication failed. Please try again.";
      if (mode === "bootstrap" && msg.toLowerCase().includes("already exists")) {
        setNeedsAdminSetup(false);
        setMode("login");
      }
      setError(msg);
    } finally {
      setSubmitting(false);
    }
  };

  if (checking) {
    return (
      <div className="min-h-screen bg-slate-900 flex items-center justify-center text-slate-300 text-sm">
        Loading UCC Drawing Intelligence...
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-950 via-slate-900 to-slate-800 flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-white rounded-2xl shadow-2xl overflow-hidden border border-slate-200">
        <div className="bg-slate-900 px-6 py-5 text-center border-b border-slate-800">
          <div className="bg-white rounded-lg px-3 py-2 inline-block shadow-xs mb-2.5">
            <img src="/ucc-logo.png" alt="UCC Environmental" className="h-9 w-auto object-contain mx-auto" />
          </div>
          <h1 className="text-sm font-semibold text-white tracking-wide">
            Drawing Intelligence · Department Portal
          </h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Secure role- &amp; department-scoped QA/QC workspace
          </p>
        </div>

        <div className="px-6 pt-5 pb-6">
          {needsAdminSetup ? (
            <div className="flex items-center justify-center gap-1.5 rounded-lg bg-slate-100 p-2 mb-5 text-xs font-semibold text-slate-900">
              <ShieldCheck className="w-4 h-4 text-blue-600" />
              Initial Admin Setup
            </div>
          ) : (
            <div className="flex rounded-lg bg-slate-100 p-1 mb-5 text-xs font-medium">
              <button
                type="button"
                onClick={() => {
                  setMode("login");
                  setError("");
                }}
                className={`flex-1 py-1.5 rounded-md transition-colors ${
                  mode === "login" ? "bg-white text-slate-900 shadow-xs" : "text-slate-600 hover:text-slate-900"
                }`}
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => {
                  setMode("signup");
                  setError("");
                }}
                className={`flex-1 py-1.5 rounded-md transition-colors flex items-center justify-center gap-1.5 ${
                  mode === "signup" ? "bg-white text-slate-900 shadow-xs" : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <UserPlus className="w-3.5 h-3.5" />
                Join Dept
              </button>
            </div>
          )}

          {mode === "bootstrap" && (
            <div className="mb-4 rounded-lg border border-blue-200 bg-blue-50 px-3.5 py-2.5 text-xs text-blue-900">
              No administrator exists yet. Create the initial <strong>Admin</strong> account to manage all 7 departments,
              configure join codes, and control settings. This one-time setup locks automatically afterward.
            </div>
          )}

          {error && (
            <div className="mb-4 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-700 flex items-start gap-2">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-3.5">
            {(mode === "signup" || mode === "bootstrap") && (
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Full Name</label>
                <div className="relative">
                  <User className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                  <input
                    type="text"
                    required
                    minLength={2}
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="e.g. Alex Johnson"
                    className="w-full pl-9 pr-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>
              </div>
            )}

            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Email Address</label>
              <div className="relative">
                <Mail className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@uccenv.com"
                  className="w-full pl-9 pr-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Password</label>
              <div className="relative">
                <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                <input
                  type="password"
                  required
                  minLength={mode === "login" ? 1 : 8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={mode === "login" ? "Enter your password" : "Minimum 8 characters"}
                  className="w-full pl-9 pr-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
            </div>

            {mode === "signup" && (
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Engineering Department</label>
                <div className="relative">
                  <Building2 className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                  <select
                    value={department}
                    onChange={(e) => setDepartment(e.target.value)}
                    className="w-full pl-9 pr-3 py-2 text-sm border border-slate-300 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-blue-500"
                  >
                    {departments.map((d) => (
                      <option key={d} value={d}>
                        {d}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="w-full py-2.5 px-4 bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white text-sm font-semibold rounded-lg transition-colors shadow-sm"
            >
              {submitting
                ? "Please wait..."
                : mode === "login"
                  ? "Sign In"
                  : mode === "signup"
                    ? "Create Department Account"
                    : "Create Admin Account"}
            </button>
          </form>

          <p className="mt-4 text-[11px] text-slate-500 text-center">
            Each department account can only access drawings, comments, analytics, and exports belonging to its assigned department.
          </p>
        </div>
      </div>
    </div>
  );
};
