import React, { useEffect, useState } from "react";
import { Eye, EyeOff, KeyRound, RefreshCw, Save } from "lucide-react";
import { api } from "../api/client";
import { AppSettings } from "../types";

type ProviderId = "gemini" | "openai" | "anthropic" | "openai_compatible";

const FALLBACK_GEMINI_OPTIONS = [
  "gemini-3.6-flash",
  "gemini-2.5-flash",
  "gemini-3.8-flash",
  "gemini-3.5-flash",
  "gemini-3.7-flash",
  "gemini-3.5-flash-lite",
  "gemini-3.1-flash-lite",
];

const OPENAI_MODEL_PRESETS = ["gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini", "gpt-4.1-nano"];
const ANTHROPIC_MODEL_PRESETS = [
  "claude-sonnet-4-20250514",
  "claude-3-7-sonnet-latest",
  "claude-3-5-sonnet-latest",
  "claude-3-5-haiku-latest",
  "claude-opus-4-20250514",
];

const PROVIDER_META: Record<
  ProviderId,
  {
    label: string;
    shortLabel: string;
    envVar: string;
    keyField: "gemini_api_key" | "openai_api_key" | "anthropic_api_key" | "custom_api_key";
    configuredKey:
      | "api_key_configured"
      | "openai_api_key_configured"
      | "anthropic_api_key_configured"
      | "custom_api_key_configured";
    maskedKey: "api_key_masked" | "openai_api_key_masked" | "anthropic_api_key_masked" | "custom_api_key_masked";
    placeholder: string;
  }
> = {
  gemini: {
    label: "Google Gemini API (Cloud Multimodal)",
    shortLabel: "Gemini",
    envVar: "GEMINI_API_KEY",
    keyField: "gemini_api_key",
    configuredKey: "api_key_configured",
    maskedKey: "api_key_masked",
    placeholder: "Enter new Gemini API key to update backend .env...",
  },
  openai: {
    label: "OpenAI API (GPT-4o / GPT-4.1 Vision)",
    shortLabel: "OpenAI",
    envVar: "OPENAI_API_KEY",
    keyField: "openai_api_key",
    configuredKey: "openai_api_key_configured",
    maskedKey: "openai_api_key_masked",
    placeholder: "Enter OpenAI API key (sk-...) to update backend .env...",
  },
  anthropic: {
    label: "Anthropic Claude API (Messages Vision)",
    shortLabel: "Anthropic",
    envVar: "ANTHROPIC_API_KEY",
    keyField: "anthropic_api_key",
    configuredKey: "anthropic_api_key_configured",
    maskedKey: "anthropic_api_key_masked",
    placeholder: "Enter Anthropic API key (sk-ant-...) to update backend .env...",
  },
  openai_compatible: {
    label: "Custom OpenAI-Compatible API (OpenRouter, Groq, Together, etc.)",
    shortLabel: "Custom API",
    envVar: "CUSTOM_API_KEY",
    keyField: "custom_api_key",
    configuredKey: "custom_api_key_configured",
    maskedKey: "custom_api_key_masked",
    placeholder: "Enter API key (optional for keyless endpoints)...",
  },
};

export const SettingsPage: React.FC = () => {
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [disciplines, setDisciplines] = useState<any[]>([]);
  const [geminiModels, setGeminiModels] = useState<string[]>(FALLBACK_GEMINI_OPTIONS);
  const [liveModelsLoaded, setLiveModelsLoaded] = useState(false);
  const [refreshingModels, setRefreshingModels] = useState(false);
  const [newApiKeys, setNewApiKeys] = useState<Record<ProviderId, string>>({
    gemini: "",
    openai: "",
    anthropic: "",
    openai_compatible: "",
  });
  const [showKey, setShowKey] = useState(false);
  const [msg, setMsg] = useState("");
  const [errorMsg, setErrorMsg] = useState("");
  const [scopeText, setScopeText] = useState("");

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

  const activeProvider: ProviderId =
    settings.ai_provider in PROVIDER_META ? (settings.ai_provider as ProviderId) : "gemini";
  const activeMeta = PROVIDER_META[activeProvider];
  const activeKeyInput = newApiKeys[activeProvider] || "";
  const activeKeyConfigured = Boolean(settings[activeMeta.configuredKey]);
  const activeKeyMasked = settings[activeMeta.maskedKey];

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg("");
    setMsg("");
    try {
      const payload: any = {
        auto_approval_threshold: settings.auto_approval_threshold,
        discipline_thresholds: settings.discipline_thresholds,
        confidence_weights: settings.confidence_weights,
        ai_provider: activeProvider,
        gemini_model: settings.gemini_model,
        openai_model: settings.openai_model,
        anthropic_model: settings.anthropic_model,
        custom_api_base_url: settings.custom_api_base_url,
        custom_api_model: settings.custom_api_model,
        cloud_consent_required: settings.cloud_consent_required,
        retention_days: settings.retention_days,
        scope_options: scopeText.split("\n").map((s) => s.trim()).filter(Boolean),
      };
      const updatedEnvLabels: string[] = [];
      (Object.keys(PROVIDER_META) as ProviderId[]).forEach((pid) => {
        const val = (newApiKeys[pid] || "").trim();
        if (val) {
          payload[PROVIDER_META[pid].keyField] = val;
          updatedEnvLabels.push(PROVIDER_META[pid].envVar);
        }
      });
      const updated = await api.updateSettings(payload);
      setSettings(updated);
      setNewApiKeys({ gemini: "", openai: "", anthropic: "", openai_compatible: "" });
      setShowKey(false);
      setMsg(
        updatedEnvLabels.length
          ? `Updated ${updatedEnvLabels.join(", ")} in backend .env and saved settings.`
          : "Saved configuration settings."
      );
      if (updatedEnvLabels.includes("GEMINI_API_KEY")) refreshModels();
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to save settings.");
    }
  };

  const handleUpdateKeyOnly = async () => {
    const trimmed = activeKeyInput.trim();
    if (!trimmed) return;
    setErrorMsg("");
    setMsg("");
    try {
      const updated = await api.updateSettings({ [activeMeta.keyField]: trimmed });
      setSettings(updated);
      setNewApiKeys((prev) => ({ ...prev, [activeProvider]: "" }));
      setShowKey(false);
      setMsg(`Updated ${activeMeta.envVar} in backend .env (${updated[activeMeta.maskedKey]}).`);
      if (activeProvider === "gemini") refreshModels();
    } catch (err: any) {
      setErrorMsg(err?.message || `Failed to update ${activeMeta.envVar}.`);
    }
  };

  const handleCleanup = async () => {
    const res = await api.cleanupExpiredDocuments();
    setMsg(`Retention cleanup complete (${res.retention_days}d): removed ${res.deleted_documents} expired document(s).`);
  };

  return (
    <form onSubmit={handleSave} className="space-y-5 max-w-3xl">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">System & AI Engine Settings</h1>
        <p className="text-xs text-slate-500">
          Configure AI provider APIs (Google Gemini, OpenAI, Anthropic Claude, or a custom OpenAI-compatible endpoint), confidence thresholds, scope options, and privacy retention.
        </p>
      </div>

      {msg && <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs">{msg}</div>}
      {errorMsg && <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-xs">{errorMsg}</div>}

      <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-4 text-xs shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-slate-800">AI Provider & Model Configuration</h2>
          <div className="flex flex-wrap gap-1.5">
            {(Object.keys(PROVIDER_META) as ProviderId[]).map((pid) => {
              const meta = PROVIDER_META[pid];
              const isConfigured = Boolean(settings[meta.configuredKey]);
              const isActive = activeProvider === pid;
              return (
                <button
                  key={pid}
                  type="button"
                  onClick={() => {
                    setSettings({ ...settings, ai_provider: pid });
                    setShowKey(false);
                  }}
                  className={`px-2 py-0.5 rounded-full border text-[11px] font-medium inline-flex items-center gap-1.5 transition-colors ${
                    isActive
                      ? "bg-slate-900 text-white border-slate-900"
                      : "bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100"
                  }`}
                >
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${
                      isConfigured ? "bg-emerald-500" : isActive ? "bg-slate-400" : "bg-slate-300"
                    }`}
                  />
                  {meta.shortLabel}
                </button>
              );
            })}
          </div>
        </div>

        <label className="block space-y-1">
          <span className="text-slate-600">Active AI Provider</span>
          <select
            value={activeProvider}
            onChange={(e) => {
              setSettings({ ...settings, ai_provider: e.target.value });
              setShowKey(false);
            }}
            className="w-full px-2.5 py-1.5 border rounded-lg bg-white"
          >
            {(Object.keys(PROVIDER_META) as ProviderId[]).map((pid) => (
              <option key={pid} value={pid}>
                {PROVIDER_META[pid].label}
              </option>
            ))}
          </select>
        </label>

        <div className="p-3 rounded-lg bg-slate-50 border border-slate-200 space-y-2.5">
          <div className="flex justify-between items-center gap-2">
            <span>
              Backend `.env` <code>{activeMeta.envVar}</code> Status:
            </span>
            <strong className={activeKeyConfigured ? "text-emerald-700" : "text-rose-700"}>
              {activeKeyConfigured ? `Configured (${activeKeyMasked})` : "Not Configured"}
            </strong>
          </div>
          <div className="flex flex-wrap gap-2 items-center">
            <div className="relative flex-1 min-w-60">
              <input
                type={showKey ? "text" : "password"}
                value={activeKeyInput}
                onChange={(e) => setNewApiKeys((prev) => ({ ...prev, [activeProvider]: e.target.value }))}
                placeholder={activeMeta.placeholder}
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
              disabled={!activeKeyInput.trim()}
              className="px-3 py-1.5 rounded-lg bg-slate-900 text-white font-semibold hover:bg-slate-800 disabled:opacity-40 inline-flex items-center gap-1.5"
            >
              <KeyRound className="w-3.5 h-3.5" /> Update API Key
            </button>
          </div>
          <p className="text-[11px] text-slate-500">
            API keys are stored only in your local root <code>.env</code> file (never in the database).
          </p>
        </div>

        {activeProvider === "gemini" && (
          <label className="block space-y-1">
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
        )}

        {activeProvider === "openai" && (
          <label className="block space-y-1">
            <span className="text-slate-600">
              OpenAI Vision Model (<code>OPENAI_MODEL</code>)
            </span>
            <input
              list="openai-model-presets"
              value={settings.openai_model}
              onChange={(e) => setSettings({ ...settings, openai_model: e.target.value })}
              placeholder="gpt-4o"
              className="w-full px-2.5 py-1.5 border rounded-lg bg-white font-mono"
            />
            <datalist id="openai-model-presets">
              {OPENAI_MODEL_PRESETS.map((m) => (
                <option key={m} value={m} />
              ))}
            </datalist>
            <p className="text-[11px] text-slate-500">Pick a preset or type any vision-capable OpenAI model ID.</p>
          </label>
        )}

        {activeProvider === "anthropic" && (
          <label className="block space-y-1">
            <span className="text-slate-600">
              Anthropic Claude Model (<code>ANTHROPIC_MODEL</code>)
            </span>
            <input
              list="anthropic-model-presets"
              value={settings.anthropic_model}
              onChange={(e) => setSettings({ ...settings, anthropic_model: e.target.value })}
              placeholder="claude-sonnet-4-20250514"
              className="w-full px-2.5 py-1.5 border rounded-lg bg-white font-mono"
            />
            <datalist id="anthropic-model-presets">
              {ANTHROPIC_MODEL_PRESETS.map((m) => (
                <option key={m} value={m} />
              ))}
            </datalist>
            <p className="text-[11px] text-slate-500">Pick a preset or type any vision-capable Claude model ID.</p>
          </label>
        )}

        {activeProvider === "openai_compatible" && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <label className="space-y-1">
              <span className="text-slate-600">
                Base URL (<code>CUSTOM_API_BASE_URL</code>)
              </span>
              <input
                value={settings.custom_api_base_url}
                onChange={(e) => setSettings({ ...settings, custom_api_base_url: e.target.value })}
                placeholder="https://openrouter.ai/api/v1"
                className="w-full px-2.5 py-1.5 border rounded-lg bg-white font-mono"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-600">
                Model ID (<code>CUSTOM_API_MODEL</code>)
              </span>
              <input
                value={settings.custom_api_model}
                onChange={(e) => setSettings({ ...settings, custom_api_model: e.target.value })}
                placeholder="e.g. qwen/qwen2.5-vl-72b-instruct"
                className="w-full px-2.5 py-1.5 border rounded-lg bg-white font-mono"
              />
            </label>
            <p className="md:col-span-2 text-[11px] text-slate-500">
              Works with any OpenAI-compatible <code>/chat/completions</code> vision API (OpenRouter, Groq, Together, Fireworks, Azure, vLLM, etc.). Make sure the selected model supports image inputs and JSON output.
            </p>
          </div>
        )}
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

        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={settings.cloud_consent_required}
            onChange={(e) => setSettings({ ...settings, cloud_consent_required: e.target.checked })}
          />
          Require explicit user cloud-processing confirmation before sending drawings to the configured AI provider API
        </label>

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

        <div className="flex flex-wrap gap-3 pt-2">
          <button type="submit" className="px-4 py-2 rounded-lg bg-blue-600 text-white font-semibold hover:bg-blue-700 inline-flex items-center gap-1.5">
            <Save className="w-4 h-4" /> Save Settings
          </button>
          <button type="button" onClick={handleCleanup} className="px-4 py-2 rounded-lg bg-slate-100 text-slate-700 font-semibold hover:bg-slate-200">
            Run Retention Cleanup Now
          </button>
        </div>
      </div>
    </form>
  );
};
