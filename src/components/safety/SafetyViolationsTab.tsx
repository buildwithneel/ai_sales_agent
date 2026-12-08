import React, { useState } from 'react';
import {
  Bot,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Eye,
  Search,
  ShieldAlert,
  XCircle,
} from 'lucide-react';
import { CallerViolation, PaginatedResult } from '../../types/callerSafety';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Modal } from '../ui/Modal';

interface SafetyViolationsTabProps {
  data: PaginatedResult<CallerViolation> | null;
  loading: boolean;
  error: string | null;
  incidentType: 'all' | 'caller_violation' | 'ai_output_incident';
  speakerFilter: string;
  languageFilter: string;
  severityFilter: string;
  reviewStatusFilter: string;
  dateFrom: string;
  dateTo: string;
  search: string;
  page: number;
  onIncidentTypeChange: (val: 'all' | 'caller_violation' | 'ai_output_incident') => void;
  onSpeakerChange: (val: string) => void;
  onLanguageChange: (val: string) => void;
  onSeverityChange: (val: string) => void;
  onReviewStatusChange: (val: string) => void;
  onDateFromChange: (val: string) => void;
  onDateToChange: (val: string) => void;
  onResetFilters: () => void;
  onSearchChange: (val: string) => void;
  onPageChange: (page: number) => void;
  onReview: (violationId: string, decision: 'confirmed' | 'dismissed', reason: string) => Promise<void>;
}

export const SafetyViolationsTab: React.FC<SafetyViolationsTabProps> = ({
  data,
  loading,
  error,
  incidentType,
  speakerFilter,
  languageFilter,
  severityFilter,
  reviewStatusFilter,
  dateFrom,
  dateTo,
  search,
  page,
  onIncidentTypeChange,
  onSpeakerChange,
  onLanguageChange,
  onSeverityChange,
  onReviewStatusChange,
  onDateFromChange,
  onDateToChange,
  onResetFilters,
  onSearchChange,
  onPageChange,
  onReview,
}) => {
  const [selected, setSelected] = useState<CallerViolation | null>(null);
  const [reviewDecision, setReviewDecision] = useState<'confirmed' | 'dismissed' | null>(null);
  const [reviewReason, setReviewReason] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);

  const openReviewModal = (viol: CallerViolation, decision: 'confirmed' | 'dismissed') => {
    setSelected(viol);
    setReviewDecision(decision);
    setReviewReason('');
    setReviewError(null);
  };

  const handleSubmitReview = async () => {
    if (!selected || !reviewDecision) return;
    if (reviewReason.trim().length < 3) {
      setReviewError('Please enter a review reason (at least 3 characters).');
      return;
    }
    setSubmitting(true);
    setReviewError(null);
    try {
      await onReview(selected.id, reviewDecision, reviewReason.trim());
      setSelected(null);
      setReviewDecision(null);
      setReviewReason('');
    } catch (err: unknown) {
      setReviewError(err instanceof Error ? err.message : 'Failed to submit review.');
    } finally {
      setSubmitting(false);
    }
  };

  const severityVariant = (sev: string) => {
    if (sev === 'critical' || sev === 'high') return 'urgent';
    if (sev === 'medium') return 'high-intent';
    return 'neutral';
  };

  const reviewVariant = (st: string) => {
    if (st === 'confirmed') return 'urgent';
    if (st === 'dismissed') return 'qualified';
    return 'neutral';
  };

  return (
    <div className="space-y-4">
      {/* Separation Toggle + Search */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div className="inline-flex rounded-lg bg-surface-1 p-1 border border-border-subtle">
          {[
            { id: 'caller_violation', label: 'Caller Violations', icon: <ShieldAlert className="w-3.5 h-3.5" /> },
            { id: 'ai_output_incident', label: 'AI Output Incidents', icon: <Bot className="w-3.5 h-3.5" /> },
            { id: 'all', label: 'All Logs', icon: null },
          ].map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => onIncidentTypeChange(opt.id as typeof incidentType)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-caption font-semibold transition-colors ${
                incidentType === opt.id
                  ? 'bg-surface-0 text-foreground shadow-xs border border-border-default'
                  : 'text-foreground-secondary hover:text-foreground'
              }`}
            >
              {opt.icon}
              <span>{opt.label}</span>
            </button>
          ))}
        </div>

        <div className="relative w-full md:w-72">
          <Search className="w-4 h-4 text-foreground-tertiary absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            aria-label="Search violations by phone, category, or excerpt"
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search phone, category, excerpt..."
            className="w-full pl-9 pr-3 py-2 rounded-lg bg-surface-1 border border-border-default text-caption text-foreground"
          />
        </div>
      </div>

      {/* Filters Row: Speaker, Language, Severity, Review Status, Date Range */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-7 gap-2.5 p-3 rounded-xl bg-surface-0 border border-border-default">
        <div>
          <label className="block text-[11px] font-mono text-foreground-tertiary mb-1">Speaker</label>
          <select
            aria-label="Filter by speaker"
            value={speakerFilter}
            onChange={(e) => onSpeakerChange(e.target.value)}
            className="w-full px-2.5 py-1.5 rounded-lg bg-surface-1 border border-border-default text-caption text-foreground"
          >
            <option value="all">All Speakers</option>
            <option value="caller">Caller</option>
            <option value="agent">AI Agent</option>
            <option value="unknown">Unknown</option>
          </select>
        </div>

        <div>
          <label className="block text-[11px] font-mono text-foreground-tertiary mb-1">Language</label>
          <select
            aria-label="Filter by language"
            value={languageFilter}
            onChange={(e) => onLanguageChange(e.target.value)}
            className="w-full px-2.5 py-1.5 rounded-lg bg-surface-1 border border-border-default text-caption text-foreground"
          >
            <option value="all">All Languages</option>
            <option value="en">English</option>
            <option value="hi">Hindi</option>
            <option value="hinglish">Hinglish</option>
            <option value="gu">Gujarati</option>
          </select>
        </div>

        <div>
          <label className="block text-[11px] font-mono text-foreground-tertiary mb-1">Severity</label>
          <select
            aria-label="Filter by severity"
            value={severityFilter}
            onChange={(e) => onSeverityChange(e.target.value)}
            className="w-full px-2.5 py-1.5 rounded-lg bg-surface-1 border border-border-default text-caption text-foreground"
          >
            <option value="all">All Severities</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
        </div>

        <div>
          <label className="block text-[11px] font-mono text-foreground-tertiary mb-1">Review Status</label>
          <select
            aria-label="Filter by review status"
            value={reviewStatusFilter}
            onChange={(e) => onReviewStatusChange(e.target.value)}
            className="w-full px-2.5 py-1.5 rounded-lg bg-surface-1 border border-border-default text-caption text-foreground"
          >
            <option value="all">All Statuses</option>
            <option value="pending">Pending</option>
            <option value="confirmed">Confirmed</option>
            <option value="dismissed">Dismissed</option>
          </select>
        </div>

        <div>
          <label className="block text-[11px] font-mono text-foreground-tertiary mb-1">From Date</label>
          <input
            type="date"
            aria-label="Filter from date"
            value={dateFrom}
            onChange={(e) => onDateFromChange(e.target.value)}
            className="w-full px-2.5 py-1.5 rounded-lg bg-surface-1 border border-border-default text-caption text-foreground"
          />
        </div>

        <div>
          <label className="block text-[11px] font-mono text-foreground-tertiary mb-1">To Date</label>
          <input
            type="date"
            aria-label="Filter to date"
            value={dateTo}
            onChange={(e) => onDateToChange(e.target.value)}
            className="w-full px-2.5 py-1.5 rounded-lg bg-surface-1 border border-border-default text-caption text-foreground"
          />
        </div>

        <div className="flex items-end">
          <Button variant="ghost" size="sm" onClick={onResetFilters} className="w-full">
            Clear Filters
          </Button>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-danger-muted/30 border border-danger/30 text-danger text-small">
          {error}
        </div>
      )}

      {/* Table */}
      <div className="bg-surface-0 border border-border-default rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-caption">
            <thead>
              <tr className="border-b border-border-subtle bg-surface-1 text-foreground-tertiary font-mono">
                <th className="py-3 px-4">Caller / Call</th>
                <th className="py-3 px-4">Speaker & Lang</th>
                <th className="py-3 px-4">Classification</th>
                <th className="py-3 px-4">Severity & Conf</th>
                <th className="py-3 px-4">Strike / Review</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border-subtle">
              {loading ? (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-foreground-tertiary">
                    Loading incidents...
                  </td>
                </tr>
              ) : !data || data.items.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-10 text-center text-foreground-tertiary">
                    No violations or incidents match the current filter.
                  </td>
                </tr>
              ) : (
                data.items.map((v) => {
                  const isAi = v.incident_type === 'ai_output_incident';
                  return (
                    <tr key={v.id} className="hover:bg-surface-hover/60 transition-colors">
                      <td className="py-3 px-4">
                        <div className="font-mono font-semibold text-foreground">
                          {v.caller_phone || 'Browser / No Phone'}
                        </div>
                        <div className="text-[11px] font-mono text-foreground-tertiary truncate max-w-[160px]">
                          {v.call_id || v.call_session_ref || 'N/A'}
                        </div>
                      </td>
                      <td className="py-3 px-4">
                        <Badge variant={isAi ? 'info' : 'neutral'}>
                          {isAi ? 'AI Agent' : v.speaker}
                        </Badge>
                        <div className="text-[11px] font-mono text-foreground-secondary mt-1 uppercase">
                          {v.language}
                        </div>
                      </td>
                      <td className="py-3 px-4">
                        <div className="font-semibold text-foreground">{v.category.replace(/_/g, ' ')}</div>
                        <div className="text-[11px] text-foreground-tertiary line-clamp-1 max-w-[220px]">
                          {v.transcript_excerpt}
                        </div>
                        {v.evidence && (
                          <div className="text-[10px] text-foreground-secondary line-clamp-1 max-w-[220px]">
                            {v.evidence}
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-4">
                        <Badge variant={severityVariant(v.severity)}>{v.severity}</Badge>
                        <div className="text-[11px] font-mono text-foreground-secondary mt-1">
                          {(v.confidence * 100).toFixed(0)}% conf
                        </div>
                      </td>
                      <td className="py-3 px-4 space-y-1">
                        <div>
                          <Badge variant={v.strike_status === 'active' ? 'urgent' : 'neutral'}>
                            Strike: {v.strike_status}
                          </Badge>
                        </div>
                        <div>
                          <Badge variant={reviewVariant(v.review_status)}>
                            {v.review_status}
                          </Badge>
                        </div>
                      </td>
                      <td className="py-3 px-4 text-right space-x-1.5 whitespace-nowrap">
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => {
                            setSelected(v);
                            setReviewDecision(null);
                          }}
                          leftIcon={<Eye className="w-3.5 h-3.5" />}
                        >
                          Evidence
                        </Button>
                        {v.review_status === 'pending' && (
                          <>
                            <Button
                              variant="secondary"
                              size="sm"
                              onClick={() => openReviewModal(v, 'confirmed')}
                              leftIcon={<CheckCircle2 className="w-3.5 h-3.5 text-danger" />}
                            >
                              Confirm
                            </Button>
                            <Button
                              variant="secondary"
                              size="sm"
                              onClick={() => openReviewModal(v, 'dismissed')}
                              leftIcon={<XCircle className="w-3.5 h-3.5 text-signal-qualified" />}
                            >
                              Dismiss
                            </Button>
                          </>
                        )}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        {data && data.total_pages > 1 && (
          <div className="px-4 py-3 border-t border-border-subtle flex items-center justify-between text-caption">
            <span className="text-foreground-tertiary font-mono">
              Page {data.page} of {data.total_pages} ({data.total} total)
            </span>
            <div className="flex items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={page <= 1}
                onClick={() => onPageChange(page - 1)}
                leftIcon={<ChevronLeft className="w-3.5 h-3.5" />}
              >
                Prev
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={page >= data.total_pages}
                onClick={() => onPageChange(page + 1)}
                rightIcon={<ChevronRight className="w-3.5 h-3.5" />}
              >
                Next
              </Button>
            </div>
          </div>
        )}
      </div>

      {/* Evidence & Review Modal */}
      <Modal
        isOpen={!!selected}
        onClose={() => {
          setSelected(null);
          setReviewDecision(null);
        }}
        maxWidth="xl"
        title={
          reviewDecision
            ? `${reviewDecision === 'confirmed' ? 'Confirm' : 'Dismiss'} Safety Incident`
            : 'Incident Evidence & Context'
        }
        subtitle={selected ? `${selected.category.replace(/_/g, ' ')} • ${selected.language.toUpperCase()}` : undefined}
        footer={
          reviewDecision ? (
            <>
              <Button variant="ghost" onClick={() => setReviewDecision(null)}>
                Cancel
              </Button>
              <Button
                variant={reviewDecision === 'confirmed' ? 'danger' : 'success'}
                isLoading={submitting}
                onClick={handleSubmitReview}
              >
                {reviewDecision === 'confirmed' ? 'Confirm Violation' : 'Dismiss & Revoke Strike'}
              </Button>
            </>
          ) : (
            <Button variant="secondary" onClick={() => setSelected(null)}>
              Close
            </Button>
          )
        }
      >
        {selected && (
          <div className="space-y-4 text-small">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 p-3 rounded-lg bg-surface-1 border border-border-subtle text-caption">
              <div>
                <div className="text-foreground-tertiary">Speaker</div>
                <div className="font-semibold text-foreground">{selected.speaker}</div>
              </div>
              <div>
                <div className="text-foreground-tertiary">Severity</div>
                <div className="font-semibold text-foreground">{selected.severity}</div>
              </div>
              <div>
                <div className="text-foreground-tertiary">Confidence</div>
                <div className="font-mono font-semibold text-foreground">{(selected.confidence * 100).toFixed(1)}%</div>
              </div>
              <div>
                <div className="text-foreground-tertiary">Enforcement</div>
                <div className="font-semibold text-foreground">{selected.enforcement_action}</div>
              </div>
            </div>

            <div>
              <div className="text-caption font-semibold text-foreground-secondary mb-1">Transcript Excerpt</div>
              <div className="p-3 rounded-lg bg-surface-1 border border-border-default text-foreground">
                {selected.transcript_excerpt}
              </div>
            </div>

            {selected.evidence && (
              <div>
                <div className="text-caption font-semibold text-foreground-secondary mb-1">Context Explanation & Classifier Evidence</div>
                <div className="p-3 rounded-lg bg-surface-1 border border-border-subtle text-caption text-foreground-secondary">
                  {selected.evidence}
                </div>
              </div>
            )}

            {selected.context_window && selected.context_window.length > 0 && (
              <div>
                <div className="text-caption font-semibold text-foreground-secondary mb-1">Context Window</div>
                <div className="space-y-1.5">
                  {selected.context_window.map((turn, idx) => (
                    <div key={idx} className="p-2 rounded bg-surface-1 border border-border-subtle text-caption">
                      <span className="font-mono font-bold uppercase text-foreground mr-2">
                        {turn.speaker || 'turn'}:
                      </span>
                      <span className="text-foreground-secondary">{turn.text}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {selected.review_reason && (
              <div className="p-3 rounded-lg bg-surface-1 border border-border-subtle text-caption">
                <span className="font-semibold text-foreground">Previous Review Reason: </span>
                <span className="text-foreground-secondary">{selected.review_reason}</span>
              </div>
            )}

            {reviewDecision && (
              <div className="pt-2 border-t border-border-subtle space-y-2">
                <label className="block text-caption font-semibold text-foreground">
                  Review Reason (Required)
                </label>
                <textarea
                  rows={3}
                  value={reviewReason}
                  onChange={(e) => setReviewReason(e.target.value)}
                  placeholder={
                    reviewDecision === 'dismissed'
                      ? 'Explain why this is a false positive (dismissing revokes any active strike and recalculates blocks)...'
                      : 'Confirm violation context for audit trail...'
                  }
                  className="w-full px-3 py-2 rounded-lg bg-surface-1 border border-border-default text-small text-foreground"
                />
                {reviewError && <div className="text-caption text-danger">{reviewError}</div>}
              </div>
            )}
          </div>
        )}
      </Modal>
    </div>
  );
};
