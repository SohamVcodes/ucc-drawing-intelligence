import React, { useEffect, useState } from "react";
import { ChevronDown, ChevronRight, Eye, EyeOff, KeyRound, RefreshCw, Save, ShieldAlert } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { AppSettings } from "../types";

const FALLBACK_GEMINI_OPTIONS = [
  "gemini-3.6-flash",
  "gemini-2.5-flash",
  "gemini-3.8-flash",
  "gemini-3.5-flash",
  "gemini-3.7-flash",
  "gemini-3.5-flash-lite",
  "gemini-3.1-flash-lite",
];

export const SettingsPage: React.FC = () => {
  const { setUser } = useAuth();
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [disciplines, setDisciplines] = useState<any[]>([]);
  const [geminiModels, setGeminiModels] = useState<string[]>(FALLBACK_GEMINI_OPTIONS);
  const [liveModelsLoaded, setLiveModelsLoaded] = useState(false);
  const [refreshingModels, setRefreshingModels] = useState(false);
  const [newApiKey, setNewApiKey] = useState("");
  const [showKey, setShowKey] = useState(false);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);
  const [scopeText, setScopeText] = useState("");
  const [showAdminReset, setShowAdminReset] = useState(false);
  const [resetForm, setResetForm] = useState({
    current_password: "",
    new_full_name: "",
    new_email: "",
    new_password: "",
    confirm_password: "",
    confirm_phrase: "",
  });
  const [resetErr, setResetErr] = useState("");
  const [resettingAdmin, setResettingAdmin] = useState(false);

  const refreshModels = async () => {
    setRefreshingModels(true);
    try {
      const mRes = await api.listGeminiModels();
      if (mRes?.models?.length) {
        setGeminiModels(mRes.models);
        setLiveModelsLoaded(Boolean(mRes.live_fetched));
      }
    } catch {
      // Keep fallback options silently if offline
    } finally {
      setRefreshingModels(false);
    }
  };

  useEffect(() => {
    Promise.all([api.getSettings(), api.listDisciplines()]).then(([s, discs]) => {
      setSettings(s);
      setDisciplines(discs);
      setScopeText((s.scope_options || []).join("\n"));
    });
    refreshModels();
  }, []);

  if (!settings) return <div className="text-xs text-slate-500">Loading settings...</div>;

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg("");
    setErr("");
    setSaving(true);
    try {
      const payload: any = {
        auto_approval_threshold: settings.auto_approval_threshold,
        discipline_thresholds: settings.discipline_thresholds,
        confidence_weights: settings.confidence_weights,
        ai_provider: settings.ai_provider,
        gemini_model: settings.gemini_model,
        ollama_base_url: settings.ollama_base_url,
        ollama_model: settings.ollama_model,
        cloud_consent_required: true,
        retention_days: settings.retention_days,
        scope_options: scopeText.split("\n").map((s) => s.trim()).filter(Boolean),
      };
      if (newApiKey.trim()) {
        payload.gemini_api_key = newApiKey.trim();
      }
      const updated = await api.updateSettings(payload);
      setSettings(updated);
      setScopeText((updated.scope_options || []).join("\n"));
      setNewApiKey("");
      setShowKey(false);
      setMsg(payload.gemini_api_key ? "Updated Gemini API key in backend .env and saved settings." : "Saved configuration settings.");
      if (payload.gemini_api_key) {
        refreshModels();
      }
    } catch (error: any) {
      setErr(error?.message || "Failed to save settings.");
    } finally {
      setSaving(false);
    }
  };

  const handleUpdateKeyOnly = async () => {
    if (!newApiKey.trim()) return;
    setMsg("");
    setErr("");
    try {
      const updated = await api.updateSettings({ gemini_api_key: newApiKey.trim() });
      setSettings(updated);
      setNewApiKey("");
      setShowKey(false);
      setMsg(`Updated Gemini API key in backend .env (${updated.api_key_masked}).`);
      refreshModels();
    } catch (error: any) {
      setErr(error?.message || "Failed to update Gemini API key.");
    }
  };

  const handleCleanup = async () => {
    setMsg("");
    setErr("");
    try {
      const res = await api.cleanupExpiredDocuments();
      setMsg(`Retention cleanup complete (${res.retention_days}d): removed ${res.deleted_documents} expired document(s).`);
    } catch (error: any) {
      setErr(error?.message || "Failed to run retention cleanup.");
    }
  };

  const handleResetAdminCredentials = async () => {
    setResetErr("");
    if (resetForm.new_password.length < 8) {
      setResetErr("New password must be at least 8 characters.");
      return;
    }
    if (resetForm.new_password !== resetForm.confirm_password) {
      setResetErr("New password and confirm password do not match.");
      return;
    }
    if (resetForm.confirm_phrase.trim() !== "RESET ADMIN") {
      setResetErr("Type RESET ADMIN exactly to confirm.");
      return;
    }
    if (!window.confirm("Replace the current Admin credentials and sign out now? Employees and uploaded drawings will not be affected.")) {
      return;
    }
    setResettingAdmin(true);
    try {
      await api.adminResetCredentials({
        current_password: resetForm.current_password,
        new_full_name: resetForm.new_full_name,
        new_email: resetForm.new_email,
        new_password: resetForm.new_password,
        confirm_phrase: resetForm.confirm_phrase.trim(),
      });
      setUser(null);
    } catch (error: any) {
      setResetErr(error?.message || "Failed to reset admin credentials.");
    } finally {
      setResettingAdmin(false);
    }
  };

  return (
    <form onSubmit={handleSave} className="space-y-5 max-w-3xl">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">System & AI Engine Settings</h1>
        <p className="text-xs text-slate-500">
          Configure AI providers (Google Gemini cloud or future local Ollama Gemma 4), confidence thresholds, scope options, and privacy retention.
        </p>
      </div>

      {msg && <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs">{msg}</div>}
      {err && <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-xs">{err}</div>}

      <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-4 text-xs shadow-xs">
        <h2 className="text-sm font-semibold text-slate-800">AI Provider & Model Configuration</h2>
        <div className="p-3 rounded-lg bg-slate-50 border border-slate-200 space-y-2.5">
          <div className="flex justify-between items-center">
            <span>Backend `.env` Gemini API Key Status:</span>
            <strong className={settings.api_key_configured ? "text-emerald-700" : "text-rose-700"}>
              {settings.api_key_configured ? `Configured (${settings.api_key_masked})` : "Not Configured"}
            </strong>
          </div>
          <div className="flex flex-wrap gap-2 items-center">
            <div className="relative flex-1 min-w-60">
              <input
                type={showKey ? "text" : "password"}
                value={newApiKey}
                onChange={(e) => setNewApiKey(e.target.value)}
                placeholder="Enter new Gemini API key to update backend .env..."
                autoComplete="off"
                className="w-full pl-3 pr-9 py-1.5 border border-slate-300 rounded-lg bg-white font-mono"
              />
              <button
                type="button"
                onClick={() => setShowKey((v) => !v)}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700"
                title={showKey ? "Hide key" : "Show key"}
              >
                {showKey ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
            <button
              type="button"
              onClick={handleUpdateKeyOnly}
              disabled={!newApiKey.trim()}
              className="px-3 py-1.5 rounded-lg bg-slate-900 text-white font-semibold hover:bg-slate-800 disabled:opacity-40 inline-flex items-center gap-1.5"
            >
              <KeyRound className="w-3.5 h-3.5" /> Update API Key
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <label className="space-y-1">
            <span className="text-slate-600">Active AI Provider</span>
            <select
              value={settings.ai_provider}
              onChange={(e) => setSettings({ ...settings, ai_provider: e.target.value })}
              className="w-full px-2.5 py-1.5 border rounded-lg"
            >
              <option value="gemini">Google Gemini API (Cloud Multimodal)</option>
              <option value="ollama">Ollama Local Vision (Future Gemma 4)</option>
            </select>
          </label>
          <label className="space-y-1">
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-600">
                Gemini Model (<code>GEMINI_MODEL</code>)
              </span>
              <button
                type="button"
                onClick={refreshModels}
                disabled={refreshingModels}
                className="text-[11px] text-blue-600 hover:underline inline-flex items-center gap-1"
              >
                <RefreshCw className={`w-3 h-3 ${refreshingModels ? "animate-spin" : ""}`} />
                {liveModelsLoaded ? `Live (${geminiModels.length})` : "Refresh Models"}
              </button>
            </div>
            <select
              value={settings.gemini_model.trim()}
              onChange={(e) => setSettings({ ...settings, gemini_model: e.target.value })}
              className="w-full px-2.5 py-1.5 border rounded-lg bg-white"
            >
              {(geminiModels.includes(settings.gemini_model.trim())
                ? geminiModels
                : [settings.gemini_model.trim(), ...geminiModels].filter(Boolean)
              ).map((m) => (
                <option key={m} value={m}>
                  {m}
                  {m === "gemini-3.6-flash"
                    ? " (Recommended Fast Flash)"
                    : m === "gemini-2.5-flash"
                      ? " (Recommended Stable Flash)"
                      : m === "gemini-3.8-flash"
                        ? " (Deep Reasoning Flash)"
                        : ""}
                </option>
              ))}
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-slate-600">Ollama Base URL</span>
            <input
              value={settings.ollama_base_url}
              onChange={(e) => setSettings({ ...settings, ollama_base_url: e.target.value })}
              className="w-full px-2.5 py-1.5 border rounded-lg"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-600">Ollama Local Model (e.g. gemma4:latest)</span>
            <input
              value={settings.ollama_model}
              onChange={(e) => setSettings({ ...settings, ollama_model: e.target.value })}
              className="w-full px-2.5 py-1.5 border rounded-lg"
            />
          </label>
        </div>
      </div>

      <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-4 text-xs shadow-xs">
        <h2 className="text-sm font-semibold text-slate-800">Confidence Threshold, Scope Options & Data Privacy</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <label className="space-y-1">
            <span className="text-slate-600">AI Auto-Approval Threshold (0–100, default 90%)</span>
            <input
              type="number"
              min={50}
              max={100}
              value={settings.auto_approval_threshold}
              onChange={(e) => setSettings({ ...settings, auto_approval_threshold: Number(e.target.value) })}
              className="w-full px-2.5 py-1.5 border rounded-lg"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-600">Document Retention Period (Days)</span>
            <input
              type="number"
              min={1}
              max={3650}
              value={settings.retention_days}
              onChange={(e) => setSettings({ ...settings, retention_days: Number(e.target.value) })}
              className="w-full px-2.5 py-1.5 border rounded-lg"
            />
          </label>
        </div>

        <label className="block space-y-1">
          <span className="text-slate-600">Scope of Work Options (one per line)</span>
          <textarea
            rows={4}
            value={scopeText}
            onChange={(e) => setScopeText(e.target.value)}
            className="w-full px-2.5 py-1.5 border rounded-lg font-mono"
          />
        </label>

        <div className="space-y-2 pt-2 border-t border-slate-100">
          <div className="text-slate-700 font-semibold">Confidence Component Weights</div>
          <div className="grid grid-cols-2 md:grid-cols-5 gap-2">
            {["genuine_detection", "transcription", "classification", "discipline_symbol", "element_association"].map((wk) => (
              <label key={wk} className="space-y-1">
                <span className="text-[11px] text-slate-500">{wk.replace("_", " ")}</span>
                <input
                  type="number"
                  step="0.05"
                  min={0}
                  max={1}
                  value={settings.confidence_weights?.[wk] ?? 0.2}
                  onChange={(e) =>
                    setSettings({
                      ...settings,
                      confidence_weights: { ...settings.confidence_weights, [wk]: Number(e.target.value) },
                    })
                  }
                  className="w-full px-2 py-1 border rounded"
                />
              </label>
            ))}
          </div>
        </div>

        <div className="space-y-2 pt-2 border-t border-slate-100">
          <div className="text-slate-700 font-semibold">Discipline-Specific Auto-Approval Threshold Overrides (%)</div>
          <div className="grid grid-cols-2 md:grid-cols-3 gap-2">
            {disciplines.map((d) => (
              <label key={d.id} className="space-y-1">
                <span className="text-[11px] text-slate-500">{d.name}</span>
                <input
                  type="number"
                  min={50}
                  max={100}
                  placeholder={`Global (${settings.auto_approval_threshold}%)`}
                  value={settings.discipline_thresholds?.[d.name] ?? ""}
                  onChange={(e) => {
                    const next = { ...(settings.discipline_thresholds || {}) };
                    if (e.target.value === "") delete next[d.name];
                    else next[d.name] = Number(e.target.value);
                    setSettings({ ...settings, discipline_thresholds: next });
                  }}
                  className="w-full px-2 py-1 border rounded"
                />
              </label>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3 pt-2">
          <button
            type="submit"
            disabled={saving}
            className="px-4 py-2 rounded-lg bg-blue-600 text-white font-semibold hover:bg-blue-700 disabled:opacity-50 inline-flex items-center gap-1.5"
          >
            <Save className="w-4 h-4" /> {saving ? "Saving..." : "Save Settings"}
          </button>
          <button type="button" onClick={handleCleanup} className="px-4 py-2 rounded-lg bg-slate-100 text-slate-700 font-semibold hover:bg-slate-200">
            Run Retention Cleanup Now
          </button>
          {msg && <span className="text-xs font-medium text-emerald-700">{msg}</span>}
          {err && <span className="text-xs font-medium text-rose-700">{err}</span>}
        </div>
      </div>

      {/* Collapsed Danger Zone: Transfer / Reset Admin Credentials */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-xs text-xs overflow-hidden">
        <button
          type="button"
          onClick={() => {
            setShowAdminReset((v) => !v);
            setResetErr("");
          }}
          className="w-full px-4 py-3 flex items-center justify-between text-left hover:bg-slate-50 transition-colors"
        >
          <span className="inline-flex items-center gap-2 font-semibold text-slate-700">
            <ShieldAlert className="w-4 h-4 text-rose-600" />
            Advanced Admin Security (Reset / Transfer Admin Credentials)
          </span>
          {showAdminReset ? <ChevronDown className="w-4 h-4 text-slate-400" /> : <ChevronRight className="w-4 h-4 text-slate-400" />}
        </button>

        {showAdminReset && (
          <div className="px-4 pb-4 pt-2 border-t border-slate-200 bg-rose-50/40 space-y-3">
            <p className="text-slate-600">
              Updates the Admin account name, email, and password and signs out all Admin sessions.{" "}
              <strong>Registered employees, department join codes, uploaded drawings, and counts are preserved.</strong>
            </p>
            {resetErr && (
              <div className="p-2.5 rounded-lg bg-rose-100 border border-rose-300 text-rose-800">{resetErr}</div>
            )}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <label className="space-y-1">
                <span className="text-slate-700 font-medium">Current Admin Password</span>
                <input
                  type="password"
                  value={resetForm.current_password}
                  onChange={(e) => setResetForm({ ...resetForm, current_password: e.target.value })}
                  className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-700 font-medium">New Admin Full Name</span>
                <input
                  type="text"
                  value={resetForm.new_full_name}
                  onChange={(e) => setResetForm({ ...resetForm, new_full_name: e.target.value })}
                  placeholder="e.g. New UCC Admin"
                  className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-700 font-medium">New Admin Email</span>
                <input
                  type="email"
                  value={resetForm.new_email}
                  onChange={(e) => setResetForm({ ...resetForm, new_email: e.target.value })}
                  placeholder="newadmin@ucc.com"
                  className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-700 font-medium">New Admin Password (min 8 chars)</span>
                <input
                  type="password"
                  value={resetForm.new_password}
                  onChange={(e) => setResetForm({ ...resetForm, new_password: e.target.value })}
                  className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-700 font-medium">Confirm New Password</span>
                <input
                  type="password"
                  value={resetForm.confirm_password}
                  onChange={(e) => setResetForm({ ...resetForm, confirm_password: e.target.value })}
                  className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-700 font-medium">
                  Type <code className="px-1 py-0.5 bg-rose-100 rounded text-rose-800">RESET ADMIN</code> to confirm
                </span>
                <input
                  type="text"
                  value={resetForm.confirm_phrase}
                  onChange={(e) => setResetForm({ ...resetForm, confirm_phrase: e.target.value })}
                  placeholder="RESET ADMIN"
                  className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white font-mono"
                />
              </label>
            </div>
            <button
              type="button"
              onClick={handleResetAdminCredentials}
              disabled={
                resettingAdmin ||
                !resetForm.current_password ||
                !resetForm.new_full_name.trim() ||
                !resetForm.new_email.trim() ||
                !resetForm.new_password ||
                resetForm.confirm_phrase.trim() !== "RESET ADMIN"
              }
              className="px-4 py-2 rounded-lg bg-rose-600 hover:bg-rose-700 disabled:opacity-40 text-white font-semibold"
            >
              {resettingAdmin ? "Resetting Admin..." : "Reset Admin Credentials & Sign Out"}
            </button>
          </div>
        )}
      </div>
    </form>
  );
};
