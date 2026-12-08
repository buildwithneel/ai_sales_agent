import React, { useEffect, useState } from 'react';
import { RotateCcw, Save, ShieldCheck } from 'lucide-react';
import {
  CallerSafetySettings,
  CallerSafetySettingsUpdatePayload,
  SafetyLanguage,
} from '../../types/callerSafety';
import { Button } from '../ui/Button';
import { Modal } from '../ui/Modal';

interface SafetySettingsTabProps {
  settings: CallerSafetySettings | null;
  loading: boolean;
  saving: boolean;
  error: string | null;
  onSave: (payload: CallerSafetySettingsUpdatePayload) => Promise<void>;
}

const DEFAULT_SETTINGS: CallerSafetySettingsUpdatePayload = {
  enabled: true,
  monitor_caller: true,
  monitor_agent: true,
  supported_languages: ['en', 'hi', 'hinglish', 'gu'],
  warning_threshold: 1,
  block_threshold: 2,
  strike_window_days: 30,
  default_block_hours: 24,
  min_confidence: 0.85,
  severe_threat_immediate_block: true,
};

const ALL_LANGUAGES: Array<{ code: SafetyLanguage; label: string; desc: string }> = [
  { code: 'en', label: 'English', desc: 'Direct & masked English insults/threats' },
  { code: 'hi', label: 'Hindi (Devanagari)', desc: 'Devanagari script Hindi abuse & threats' },
  { code: 'hinglish', label: 'Hinglish', desc: 'Romanized Hindi & mixed English-Hindi' },
  { code: 'gu', label: 'Gujarati', desc: 'Gujarati script & Romanized Gujarati' },
];

export const SafetySettingsTab: React.FC<SafetySettingsTabProps> = ({
  settings,
  loading,
  saving,
  error,
  onSave,
}) => {
  const [form, setForm] = useState<CallerSafetySettingsUpdatePayload>(DEFAULT_SETTINGS);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [confirmResetOpen, setConfirmResetOpen] = useState(false);

  useEffect(() => {
    if (settings) {
      setForm({
        enabled: settings.enabled,
        monitor_caller: settings.monitor_caller,
        monitor_agent: settings.monitor_agent,
        supported_languages: (settings.supported_languages as SafetyLanguage[]) || ['en', 'hi', 'hinglish', 'gu'],
        warning_threshold: settings.warning_threshold,
        block_threshold: settings.block_threshold,
        strike_window_days: settings.strike_window_days,
        default_block_hours: settings.default_block_hours,
        min_confidence: settings.min_confidence,
        severe_threat_immediate_block: settings.severe_threat_immediate_block,
      });
    }
  }, [settings]);

  const toggleLanguage = (code: SafetyLanguage) => {
    const current = form.supported_languages || [];
    if (current.includes(code)) {
      if (current.length <= 1) {
        setValidationError('At least one monitored language must remain selected.');
        return;
      }
      setValidationError(null);
      setForm({ ...form, supported_languages: current.filter((l) => l !== code) });
    } else {
      setValidationError(null);
      setForm({ ...form, supported_languages: [...current, code] });
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if ((form.block_threshold ?? 2) < (form.warning_threshold ?? 1)) {
      setValidationError('Block strike threshold must be greater than or equal to warning threshold.');
      return;
    }
    setValidationError(null);
    await onSave(form);
  };

  const handleResetConfirmed = async () => {
    setForm(DEFAULT_SETTINGS);
    setValidationError(null);
    setConfirmResetOpen(false);
    await onSave(DEFAULT_SETTINGS);
  };

  if (loading && !settings) {
    return <div className="h-64 rounded-xl bg-surface-1 border border-border-subtle animate-pulse" />;
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-6">
      {(error || validationError) && (
        <div className="p-4 rounded-xl bg-danger-muted/30 border border-danger/30 text-danger text-small">
          {validationError || error}
        </div>
      )}

      {/* Master Protection Switches */}
      <div className="p-5 rounded-xl bg-surface-0 border border-border-default space-y-4">
        <div className="flex items-center gap-2">
          <ShieldCheck className="w-4 h-4 text-primary" />
          <h3 className="text-h4 font-semibold text-foreground">Protection & Monitoring Paths</h3>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <label className="flex items-start gap-3 p-3.5 rounded-lg bg-surface-1 border border-border-subtle cursor-pointer">
            <input
              type="checkbox"
              checked={!!form.enabled}
              onChange={(e) => setForm({ ...form, enabled: e.target.checked })}
              className="mt-1 rounded border-border-strong"
            />
            <div>
              <div className="text-small font-semibold text-foreground">Enable Caller Protection</div>
              <div className="text-caption text-foreground-tertiary">
                Master switch for workspace guardrails and blocklist enforcement.
              </div>
            </div>
          </label>

          <label className="flex items-start gap-3 p-3.5 rounded-lg bg-surface-1 border border-border-subtle cursor-pointer">
            <input
              type="checkbox"
              checked={!!form.monitor_caller}
              onChange={(e) => setForm({ ...form, monitor_caller: e.target.checked })}
              className="mt-1 rounded border-border-strong"
            />
            <div>
              <div className="text-small font-semibold text-foreground">Monitor Caller Speech</div>
              <div className="text-caption text-foreground-tertiary">
                Analyze finalized caller segments for targeted abuse and credible threats.
              </div>
            </div>
          </label>

          <label className="flex items-start gap-3 p-3.5 rounded-lg bg-surface-1 border border-border-subtle cursor-pointer">
            <input
              type="checkbox"
              checked={!!form.monitor_agent}
              onChange={(e) => setForm({ ...form, monitor_agent: e.target.checked })}
              className="mt-1 rounded border-border-strong"
            />
            <div>
              <div className="text-small font-semibold text-foreground">Monitor AI Agent Output</div>
              <div className="text-caption text-foreground-tertiary">
                Filter unsafe AI output before TTS without penalizing callers.
              </div>
            </div>
          </label>
        </div>
      </div>

      {/* Supported Languages */}
      <div className="p-5 rounded-xl bg-surface-0 border border-border-default space-y-4">
        <div>
          <h3 className="text-h4 font-semibold text-foreground">Supported Guardrail Languages</h3>
          <p className="text-caption text-foreground-tertiary">
            Context-aware normalization and classification active across selected languages.
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {ALL_LANGUAGES.map((lang) => {
            const active = (form.supported_languages || []).includes(lang.code);
            return (
              <label
                key={lang.code}
                className={`flex items-start gap-2.5 p-3 rounded-lg border cursor-pointer transition-colors ${
                  active
                    ? 'bg-primary-muted/20 border-primary/40'
                    : 'bg-surface-1 border-border-subtle opacity-75'
                }`}
              >
                <input
                  type="checkbox"
                  checked={active}
                  onChange={() => toggleLanguage(lang.code)}
                  className="mt-0.5 rounded border-border-strong"
                />
                <div>
                  <div className="text-small font-semibold text-foreground">{lang.label}</div>
                  <div className="text-[11px] text-foreground-tertiary">{lang.desc}</div>
                </div>
              </label>
            );
          })}
        </div>
      </div>

      {/* Policy Thresholds & Severe Threat Action */}
      <div className="p-5 rounded-xl bg-surface-0 border border-border-default space-y-4">
        <div>
          <h3 className="text-h4 font-semibold text-foreground">Strike Policy & Thresholds</h3>
          <p className="text-caption text-foreground-tertiary">
            High-precision thresholds prevent accidental penalties on ambiguous or casual expressions.
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div>
            <label className="block text-caption font-semibold text-foreground mb-1">
              Warning Strike Threshold
            </label>
            <input
              type="number"
              min={1}
              max={5}
              value={form.warning_threshold ?? 1}
              onChange={(e) => setForm({ ...form, warning_threshold: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-lg bg-surface-1 border border-border-default text-small text-foreground"
            />
          </div>

          <div>
            <label className="block text-caption font-semibold text-foreground mb-1">
              Block Strike Threshold
            </label>
            <input
              type="number"
              min={1}
              max={10}
              value={form.block_threshold ?? 2}
              onChange={(e) => setForm({ ...form, block_threshold: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-lg bg-surface-1 border border-border-default text-small text-foreground"
            />
          </div>

          <div>
            <label className="block text-caption font-semibold text-foreground mb-1">
              Strike Rolling Window (Days)
            </label>
            <input
              type="number"
              min={1}
              max={365}
              value={form.strike_window_days ?? 30}
              onChange={(e) => setForm({ ...form, strike_window_days: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-lg bg-surface-1 border border-border-default text-small text-foreground"
            />
          </div>

          <div>
            <label className="block text-caption font-semibold text-foreground mb-1">
              Temporary Block Duration (Hours)
            </label>
            <input
              type="number"
              min={1}
              max={8760}
              value={form.default_block_hours ?? 24}
              onChange={(e) => setForm({ ...form, default_block_hours: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-lg bg-surface-1 border border-border-default text-small text-foreground"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2">
          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="text-caption font-semibold text-foreground">
                Minimum Confidence Threshold
              </label>
              <span className="font-mono text-caption font-bold text-primary">
                {(form.min_confidence ?? 0.85).toFixed(2)}
              </span>
            </div>
            <input
              type="range"
              min={0.5}
              max={0.99}
              step={0.01}
              value={form.min_confidence ?? 0.85}
              onChange={(e) => setForm({ ...form, min_confidence: Number(e.target.value) })}
              className="w-full"
            />
            <p className="text-[11px] text-foreground-tertiary mt-1">
              Recommended: 0.85. Utterances below this confidence never trigger automatic strikes.
            </p>
          </div>

          <label className="flex items-start gap-3 p-3.5 rounded-lg bg-surface-1 border border-border-subtle cursor-pointer">
            <input
              type="checkbox"
              checked={!!form.severe_threat_immediate_block}
              onChange={(e) => setForm({ ...form, severe_threat_immediate_block: e.target.checked })}
              className="mt-1 rounded border-border-strong"
            />
            <div>
              <div className="text-small font-semibold text-foreground">
                Severe Threat Action: Immediate Terminate & Block
              </div>
              <div className="text-caption text-foreground-tertiary">
                Credible violent/physical threats immediately terminate the call, apply temporary block, and alert admins.
              </div>
            </div>
          </label>
        </div>
      </div>

      {/* Actions */}
      <div className="flex items-center justify-end gap-3">
        <Button
          type="button"
          variant="secondary"
          disabled={saving}
          onClick={() => setConfirmResetOpen(true)}
          leftIcon={<RotateCcw className="w-4 h-4" />}
        >
          Reset to Defaults
        </Button>
        <Button
          type="submit"
          variant="primary"
          isLoading={saving}
          leftIcon={<Save className="w-4 h-4" />}
        >
          Save Guardrail Settings
        </Button>
      </div>

      <Modal
        isOpen={confirmResetOpen}
        onClose={() => setConfirmResetOpen(false)}
        title="Reset Caller Protection Policy to Defaults?"
        subtitle="Restores default thresholds: 1st strike warning, 2nd strike block within 30 days, 24h block duration, 0.85 confidence, and all 4 languages enabled."
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirmResetOpen(false)}>
              Cancel
            </Button>
            <Button variant="danger" isLoading={saving} onClick={handleResetConfirmed}>
              Confirm Reset
            </Button>
          </>
        }
      >
        <p className="text-small text-foreground-secondary">
          This will immediately overwrite any customized thresholds or language toggles for the active workspace.
        </p>
      </Modal>
    </form>
  );
};
