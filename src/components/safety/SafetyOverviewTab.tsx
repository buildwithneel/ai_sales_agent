import React from 'react';
import {
  AlertTriangle,
  Ban,
  Bot,
  CheckCircle2,
  Languages,
  PhoneOff,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import { CallerSafetyStatistics } from '../../types/callerSafety';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';

interface SafetyOverviewTabProps {
  stats: CallerSafetyStatistics | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onNavigateTab: (tab: 'settings' | 'violations' | 'blocklist') => void;
}

const LANGUAGE_LABELS: Record<string, string> = {
  en: 'English',
  hi: 'Hindi (Devanagari)',
  hinglish: 'Hinglish',
  gu: 'Gujarati',
};

export const SafetyOverviewTab: React.FC<SafetyOverviewTabProps> = ({
  stats,
  loading,
  error,
  onRefresh,
  onNavigateTab,
}) => {
  if (loading && !stats) {
    return (
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 animate-pulse">
        {Array.from({ length: 6 }).map((_, idx) => (
          <div key={idx} className="h-28 rounded-xl bg-surface-1 border border-border-subtle" />
        ))}
      </div>
    );
  }

  if (error) {
    return (
      <div className="p-6 rounded-xl bg-danger-muted/30 border border-danger/30 flex items-center justify-between gap-4">
        <div className="flex items-center gap-3 text-danger">
          <AlertTriangle className="w-5 h-5 shrink-0" />
          <div>
            <div className="text-small font-semibold">Could not load safety overview</div>
            <div className="text-caption text-foreground-secondary">{error}</div>
          </div>
        </div>
        <Button variant="secondary" size="sm" onClick={onRefresh} leftIcon={<RefreshCw className="w-3.5 h-3.5" />}>
          Retry
        </Button>
      </div>
    );
  }

  if (!stats) {
    return (
      <div className="p-8 text-center rounded-xl bg-surface-1 border border-border-subtle">
        <ShieldCheck className="w-8 h-8 text-foreground-tertiary mx-auto mb-2" />
        <p className="text-body-medium text-foreground">No caller safety telemetry recorded yet.</p>
      </div>
    );
  }

  const langEntries = Object.entries(stats.violations_by_language);
  const sevEntries = Object.entries(stats.violations_by_severity);

  return (
    <div className="space-y-6">
      {/* Caller Safety vs AI Output Guardrails (Visually Separate) */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Caller Incidents Section */}
        <div className="p-5 rounded-xl bg-surface-0 border border-border-strong space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <div className="p-2 rounded-lg bg-signal-urgent-muted text-signal-urgent border border-signal-urgent/30">
                <ShieldAlert className="w-4 h-4" />
              </div>
              <div>
                <h3 className="text-h4 font-semibold text-foreground">Caller Speech Enforcement</h3>
                <p className="text-caption text-foreground-tertiary">
                  Strike-based caller violations, warnings, and workspace blocks
                </p>
              </div>
            </div>
            <Button variant="ghost" size="sm" onClick={() => onNavigateTab('violations')}>
              View Queue
            </Button>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="p-3 rounded-lg bg-surface-1 border border-border-subtle">
              <div className="text-[11px] text-foreground-tertiary uppercase font-mono">Caller Violations</div>
              <div className="text-h2 font-bold text-foreground mt-1">{stats.caller_violations_count}</div>
            </div>
            <div className="p-3 rounded-lg bg-surface-1 border border-border-subtle">
              <div className="text-[11px] text-foreground-tertiary uppercase font-mono">Warnings</div>
              <div className="text-h2 font-bold text-signal-high mt-1">{stats.warnings_issued_count}</div>
            </div>
            <div className="p-3 rounded-lg bg-surface-1 border border-border-subtle">
              <div className="text-[11px] text-foreground-tertiary uppercase font-mono">Active Strikes</div>
              <div className="text-h2 font-bold text-foreground mt-1">{stats.active_strikes_count}</div>
            </div>
            <div
              onClick={() => onNavigateTab('blocklist')}
              className="p-3 rounded-lg bg-surface-1 border border-border-subtle hover:border-primary/40 cursor-pointer transition-colors"
            >
              <div className="text-[11px] text-foreground-tertiary uppercase font-mono flex items-center gap-1">
                <Ban className="w-3 h-3 text-signal-urgent" /> Active Blocks
              </div>
              <div className="text-h2 font-bold text-signal-urgent mt-1">{stats.active_blocks_count}</div>
            </div>
          </div>
        </div>

        {/* AI Output Incidents Section (Visually Separate) */}
        <div className="p-5 rounded-xl bg-surface-0 border border-info/40 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <div className="p-2 rounded-lg bg-info-muted text-info border border-info/30">
                <Bot className="w-4 h-4" />
              </div>
              <div>
                <h3 className="text-h4 font-semibold text-foreground">AI Agent Output Guardrails</h3>
                <p className="text-caption text-foreground-tertiary">
                  Suppressed AI responses before TTS — never penalizes callers
                </p>
              </div>
            </div>
            <Badge variant="info">Isolated</Badge>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div className="p-3 rounded-lg bg-surface-1 border border-border-subtle">
              <div className="text-[11px] text-foreground-tertiary uppercase font-mono">AI Incidents</div>
              <div className="text-h2 font-bold text-info mt-1">{stats.ai_output_incidents_count}</div>
            </div>
            <div className="p-3 rounded-lg bg-surface-1 border border-border-subtle">
              <div className="text-[11px] text-foreground-tertiary uppercase font-mono">Pending Review</div>
              <div className="text-h2 font-bold text-foreground mt-1">{stats.pending_review_count}</div>
            </div>
            <div className="p-3 rounded-lg bg-surface-1 border border-border-subtle">
              <div className="text-[11px] text-foreground-tertiary uppercase font-mono">False-Positive Rate</div>
              <div className="text-h2 font-bold text-signal-qualified mt-1">{stats.false_positive_rate}%</div>
            </div>
          </div>
        </div>
      </div>

      {/* Breakdowns: Language & Severity */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="p-5 rounded-xl bg-surface-0 border border-border-default space-y-3">
          <div className="flex items-center gap-2 text-small font-semibold text-foreground">
            <Languages className="w-4 h-4 text-primary" />
            <span>Caller Violations by Language</span>
          </div>
          {langEntries.length === 0 ? (
            <p className="text-caption text-foreground-tertiary py-4">No caller violations recorded across monitored languages.</p>
          ) : (
            <div className="space-y-2.5">
              {langEntries.map(([lang, count]) => {
                const pct = stats.caller_violations_count > 0 ? Math.round((count / stats.caller_violations_count) * 100) : 0;
                return (
                  <div key={lang} className="space-y-1">
                    <div className="flex justify-between text-caption">
                      <span className="text-foreground font-medium">{LANGUAGE_LABELS[lang] || lang.toUpperCase()}</span>
                      <span className="font-mono text-foreground-secondary">{count} ({pct}%)</span>
                    </div>
                    <div className="h-2 rounded-full bg-surface-elevated overflow-hidden">
                      <div className="h-full bg-primary rounded-full" style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <div className="p-5 rounded-xl bg-surface-0 border border-border-default space-y-3">
          <div className="flex items-center gap-2 text-small font-semibold text-foreground">
            <PhoneOff className="w-4 h-4 text-signal-high" />
            <span>Caller Violations by Severity</span>
          </div>
          {sevEntries.length === 0 ? (
            <p className="text-caption text-foreground-tertiary py-4">No severity distribution data yet.</p>
          ) : (
            <div className="grid grid-cols-2 gap-3 pt-1">
              {['critical', 'high', 'medium', 'low'].map((sev) => (
                <div key={sev} className="p-3 rounded-lg bg-surface-1 border border-border-subtle flex items-center justify-between">
                  <span className="text-caption font-semibold uppercase text-foreground-secondary">{sev}</span>
                  <span className="text-h4 font-mono font-bold text-foreground">
                    {stats.violations_by_severity[sev] ?? 0}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Review Summary & Recent Audit Trail */}
      <div className="p-5 rounded-xl bg-surface-0 border border-border-default space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-small font-semibold text-foreground">
            <CheckCircle2 className="w-4 h-4 text-signal-qualified" />
            <span>Recent Safety & Audit Events</span>
          </div>
          <div className="flex items-center gap-3 text-caption text-foreground-secondary font-mono">
            <span>Confirmed: {stats.confirmed_count}</span>
            <span>Dismissed: {stats.dismissed_count}</span>
          </div>
        </div>

        {stats.recent_events.length === 0 ? (
          <p className="text-caption text-foreground-tertiary py-4">No audit events recorded yet.</p>
        ) : (
          <div className="divide-y divide-border-subtle">
            {stats.recent_events.slice(0, 8).map((ev) => (
              <div key={ev.id} className="py-2.5 flex flex-wrap items-center justify-between gap-2 text-caption">
                <div className="flex items-center gap-2">
                  <Badge variant={ev.event_type.includes('blocked') || ev.event_type.includes('terminated') ? 'urgent' : ev.event_type.includes('ai_') ? 'info' : 'neutral'}>
                    {ev.event_type.replace(/_/g, ' ')}
                  </Badge>
                  {ev.caller_phone && <span className="font-mono text-foreground">{ev.caller_phone}</span>}
                </div>
                <span className="font-mono text-foreground-tertiary">
                  {new Date(ev.created_at).toLocaleString()}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
