import React, { useState } from 'react';
import {
  Ban,
  ChevronLeft,
  ChevronRight,
  Plus,
  Search,
  Unlock,
} from 'lucide-react';
import { CallerBlocklistEntry, PaginatedResult } from '../../types/callerSafety';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Modal } from '../ui/Modal';

interface SafetyBlocklistTabProps {
  data: PaginatedResult<CallerBlocklistEntry> | null;
  loading: boolean;
  error: string | null;
  isAdmin: boolean;
  statusFilter: string;
  search: string;
  page: number;
  onStatusChange: (status: string) => void;
  onSearchChange: (search: string) => void;
  onPageChange: (page: number) => void;
  onCreateBlock: (payload: {
    caller_phone: string;
    block_type: 'temporary' | 'permanent';
    duration_hours?: number;
    reason: string;
  }) => Promise<void>;
  onRevokeBlock: (blockId: string, revokeReason: string) => Promise<void>;
}

export const SafetyBlocklistTab: React.FC<SafetyBlocklistTabProps> = ({
  data,
  loading,
  error,
  isAdmin,
  statusFilter,
  search,
  page,
  onStatusChange,
  onSearchChange,
  onPageChange,
  onCreateBlock,
  onRevokeBlock,
}) => {
  const [isAddOpen, setIsAddOpen] = useState(false);
  const [phone, setPhone] = useState('');
  const [blockType, setBlockType] = useState<'temporary' | 'permanent'>('temporary');
  const [durationHours, setDurationHours] = useState(24);
  const [reason, setReason] = useState('');
  const [formErr, setFormErr] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const [revokeTarget, setRevokeTarget] = useState<CallerBlocklistEntry | null>(null);
  const [revokeReason, setRevokeReason] = useState('');
  const [revokeErr, setRevokeErr] = useState<string | null>(null);

  const handleAddSubmit = async () => {
    if (!phone.trim() || reason.trim().length < 3) {
      setFormErr('Phone number and a valid reason (min 3 characters) are required.');
      return;
    }
    setSubmitting(true);
    setFormErr(null);
    try {
      await onCreateBlock({
        caller_phone: phone.trim(),
        block_type: blockType,
        duration_hours: blockType === 'temporary' ? durationHours : undefined,
        reason: reason.trim(),
      });
      setIsAddOpen(false);
      setPhone('');
      setReason('');
      setBlockType('temporary');
      setDurationHours(24);
    } catch (err: unknown) {
      setFormErr(err instanceof Error ? err.message : 'Could not add block entry.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleRevokeSubmit = async () => {
    if (!revokeTarget) return;
    if (revokeReason.trim().length < 3) {
      setRevokeErr('Please provide a reason to revoke this block.');
      return;
    }
    setSubmitting(true);
    setRevokeErr(null);
    try {
      await onRevokeBlock(revokeTarget.id, revokeReason.trim());
      setRevokeTarget(null);
      setRevokeReason('');
    } catch (err: unknown) {
      setRevokeErr(err instanceof Error ? err.message : 'Could not revoke block.');
    } finally {
      setSubmitting(false);
    }
  };

  const statusBadge = (st: string) => {
    if (st === 'active') return 'urgent';
    if (st === 'revoked') return 'qualified';
    return 'neutral';
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div className="inline-flex rounded-lg bg-surface-1 p-1 border border-border-subtle">
          {['active', 'expired', 'revoked', 'all'].map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => onStatusChange(st)}
              className={`px-3 py-1.5 rounded-md text-caption font-semibold capitalize transition-colors ${
                statusFilter === st
                  ? 'bg-surface-0 text-foreground shadow-xs border border-border-default'
                  : 'text-foreground-secondary hover:text-foreground'
              }`}
            >
              {st}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2">
          <div className="relative w-60">
            <Search className="w-4 h-4 text-foreground-tertiary absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Search phone or reason..."
              className="w-full pl-9 pr-3 py-2 rounded-lg bg-surface-1 border border-border-default text-caption text-foreground"
            />
          </div>
          <Button
            variant="primary"
            size="sm"
            onClick={() => {
              setFormErr(null);
              setIsAddOpen(true);
            }}
            leftIcon={<Plus className="w-4 h-4" />}
          >
            Manual Block
          </Button>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-danger-muted/30 border border-danger/30 text-danger text-small">
          {error}
        </div>
      )}

      <div className="bg-surface-0 border border-border-default rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-caption">
            <thead>
              <tr className="border-b border-border-subtle bg-surface-1 text-foreground-tertiary font-mono">
                <th className="py-3 px-4">Caller Phone (E.164)</th>
                <th className="py-3 px-4">Type & Source</th>
                <th className="py-3 px-4">Violations</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4">Reason</th>
                <th className="py-3 px-4">Expiry</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border-subtle">
              {loading ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-foreground-tertiary">
                    Loading caller blocklist...
                  </td>
                </tr>
              ) : !data || data.items.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-10 text-center text-foreground-tertiary">
                    No blocklist entries found for this workspace.
                  </td>
                </tr>
              ) : (
                data.items.map((blk) => (
                  <tr key={blk.id} className="hover:bg-surface-hover/60 transition-colors">
                    <td className="py-3 px-4 font-mono font-semibold text-foreground">
                      <div className="flex items-center gap-1.5">
                        <Ban className="w-3.5 h-3.5 text-signal-urgent" />
                        <span>{blk.caller_phone}</span>
                      </div>
                    </td>
                    <td className="py-3 px-4">
                      <div className="font-semibold text-foreground capitalize">{blk.block_type}</div>
                      <div className="text-[11px] font-mono text-foreground-tertiary">{blk.source}</div>
                    </td>
                    <td className="py-3 px-4 font-mono font-semibold text-foreground">
                      {blk.violation_count ?? 0}
                    </td>
                    <td className="py-3 px-4">
                      <Badge variant={statusBadge(blk.status)}>{blk.status}</Badge>
                    </td>
                    <td className="py-3 px-4 max-w-[260px]">
                      <div className="text-foreground-secondary line-clamp-2">{blk.reason}</div>
                      {blk.revoke_reason && (
                        <div className="text-[11px] text-signal-qualified mt-0.5">
                          Revoked: {blk.revoke_reason}
                        </div>
                      )}
                    </td>
                    <td className="py-3 px-4 font-mono text-[11px] text-foreground-secondary">
                      {blk.block_type === 'permanent'
                        ? 'Never (Permanent)'
                        : blk.expires_at
                        ? new Date(blk.expires_at).toLocaleString()
                        : '—'}
                    </td>
                    <td className="py-3 px-4 text-right">
                      {blk.status === 'active' && (
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => {
                            setRevokeTarget(blk);
                            setRevokeReason('');
                            setRevokeErr(null);
                          }}
                          leftIcon={<Unlock className="w-3.5 h-3.5" />}
                        >
                          Revoke
                        </Button>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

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

      {/* Manual Block Modal */}
      <Modal
        isOpen={isAddOpen}
        onClose={() => setIsAddOpen(false)}
        title="Add Manual Caller Safety Block"
        subtitle="Blocks outbound calls to this number inside the current business workspace only."
        footer={
          <>
            <Button variant="ghost" onClick={() => setIsAddOpen(false)}>
              Cancel
            </Button>
            <Button variant="danger" isLoading={submitting} onClick={handleAddSubmit}>
              Block Caller
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div>
            <label className="block text-caption font-semibold text-foreground mb-1">
              Caller Phone Number (E.164)
            </label>
            <input
              type="text"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="+919876543210"
              className="w-full px-3 py-2 rounded-lg bg-surface-1 border border-border-default text-small text-foreground font-mono"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-caption font-semibold text-foreground mb-1">Block Type</label>
              <select
                value={blockType}
                onChange={(e) => setBlockType(e.target.value as 'temporary' | 'permanent')}
                className="w-full px-3 py-2 rounded-lg bg-surface-1 border border-border-default text-small text-foreground"
              >
                <option value="temporary">Temporary</option>
                <option value="permanent" disabled={!isAdmin}>
                  Permanent {isAdmin ? '' : '(Admin Only)'}
                </option>
              </select>
            </div>

            {blockType === 'temporary' && (
              <div>
                <label className="block text-caption font-semibold text-foreground mb-1">
                  Duration (Hours)
                </label>
                <input
                  type="number"
                  min={1}
                  max={8760}
                  value={durationHours}
                  onChange={(e) => setDurationHours(Number(e.target.value))}
                  className="w-full px-3 py-2 rounded-lg bg-surface-1 border border-border-default text-small text-foreground"
                />
              </div>
            )}
          </div>

          <div>
            <label className="block text-caption font-semibold text-foreground mb-1">
              Reason (Required)
            </label>
            <textarea
              rows={3}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Document why this caller is being blocked..."
              className="w-full px-3 py-2 rounded-lg bg-surface-1 border border-border-default text-small text-foreground"
            />
          </div>

          {formErr && <div className="text-caption text-danger">{formErr}</div>}
        </div>
      </Modal>

      {/* Revoke Block Modal */}
      <Modal
        isOpen={!!revokeTarget}
        onClose={() => setRevokeTarget(null)}
        title="Revoke Caller Block"
        subtitle={revokeTarget ? `Restore outbound calling for ${revokeTarget.caller_phone}` : undefined}
        footer={
          <>
            <Button variant="ghost" onClick={() => setRevokeTarget(null)}>
              Cancel
            </Button>
            <Button variant="primary" isLoading={submitting} onClick={handleRevokeSubmit}>
              Confirm Revoke
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <label className="block text-caption font-semibold text-foreground">
            Revoke Reason (Required for Audit Trail)
          </label>
          <textarea
            rows={3}
            value={revokeReason}
            onChange={(e) => setRevokeReason(e.target.value)}
            placeholder="Reason for lifting block..."
            className="w-full px-3 py-2 rounded-lg bg-surface-1 border border-border-default text-small text-foreground"
          />
          {revokeErr && <div className="text-caption text-danger">{revokeErr}</div>}
        </div>
      </Modal>
    </div>
  );
};
