import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { toast } from 'sonner';
import {
  Ban,
  BarChart3,
  Building2,
  ChevronRight,
  Lock,
  RefreshCw,
  Settings as SettingsIcon,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useBusiness } from '../context/BusinessContext';
import { ApiHttpError, callerSafetyService } from '../services/callerSafetyService';
import {
  CallerBlocklistEntry,
  CallerSafetySettings,
  CallerSafetySettingsUpdatePayload,
  CallerSafetyStatistics,
  CallerViolation,
  PaginatedResult,
} from '../types/callerSafety';
import { Tabs } from '../components/ui/Tabs';
import { Button } from '../components/ui/Button';
import { Badge } from '../components/ui/Badge';
import { SafetyOverviewTab } from '../components/safety/SafetyOverviewTab';
import { SafetySettingsTab } from '../components/safety/SafetySettingsTab';
import { SafetyViolationsTab } from '../components/safety/SafetyViolationsTab';
import { SafetyBlocklistTab } from '../components/safety/SafetyBlocklistTab';

type GuardrailTab = 'overview' | 'settings' | 'violations' | 'blocklist';

export const CallerProtectionSettings: React.FC = () => {
  const { token, isAdmin } = useAuth();
  const { activeBusiness, loading: bizLoading } = useBusiness();

  const [activeTab, setActiveTab] = useState<GuardrailTab>('overview');
  const [permissionDenied, setPermissionDenied] = useState(false);

  // Overview stats
  const [stats, setStats] = useState<CallerSafetyStatistics | null>(null);
  const [statsLoading, setStatsLoading] = useState(false);
  const [statsError, setStatsError] = useState<string | null>(null);

  // Settings
  const [settings, setSettings] = useState<CallerSafetySettings | null>(null);
  const [settingsLoading, setSettingsLoading] = useState(false);
  const [settingsSaving, setSettingsSaving] = useState(false);
  const [settingsError, setSettingsError] = useState<string | null>(null);

  // Violations
  const [violationsData, setViolationsData] = useState<PaginatedResult<CallerViolation> | null>(null);
  const [violationsLoading, setViolationsLoading] = useState(false);
  const [violationsError, setViolationsError] = useState<string | null>(null);
  const [incidentType, setIncidentType] = useState<'all' | 'caller_violation' | 'ai_output_incident'>('caller_violation');
  const [speakerFilter, setSpeakerFilter] = useState('all');
  const [languageFilter, setLanguageFilter] = useState('all');
  const [severityFilter, setSeverityFilter] = useState('all');
  const [reviewStatusFilter, setReviewStatusFilter] = useState('all');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [violSearch, setViolSearch] = useState('');
  const [violPage, setViolPage] = useState(1);

  // Blocklist
  const [blocklistData, setBlocklistData] = useState<PaginatedResult<CallerBlocklistEntry> | null>(null);
  const [blocklistLoading, setBlocklistLoading] = useState(false);
  const [blocklistError, setBlocklistError] = useState<string | null>(null);
  const [blockStatus, setBlockStatus] = useState('active');
  const [blockSearch, setBlockSearch] = useState('');
  const [blockPage, setBlockPage] = useState(1);

  const businessId = activeBusiness?.id;

  const handleApiError = (err: unknown, setter: (msg: string) => void) => {
    if (err instanceof ApiHttpError && (err.status === 401 || err.status === 403)) {
      setPermissionDenied(true);
    }
    setter(err instanceof Error ? err.message : 'Unexpected error communicating with backend.');
  };

  const fetchStats = useCallback(async () => {
    if (!token || !businessId) return;
    setStatsLoading(true);
    setStatsError(null);
    try {
      const res = await callerSafetyService.getStatistics(token, businessId);
      setStats(res);
      setPermissionDenied(false);
    } catch (err) {
      handleApiError(err, setStatsError);
    } finally {
      setStatsLoading(false);
    }
  }, [token, businessId]);

  const fetchSettings = useCallback(async () => {
    if (!token || !businessId) return;
    setSettingsLoading(true);
    setSettingsError(null);
    try {
      const res = await callerSafetyService.getSettings(token, businessId);
      setSettings(res);
    } catch (err) {
      handleApiError(err, setSettingsError);
    } finally {
      setSettingsLoading(false);
    }
  }, [token, businessId]);

  const fetchViolations = useCallback(async () => {
    if (!token || !businessId) return;
    setViolationsLoading(true);
    setViolationsError(null);
    try {
      const res = await callerSafetyService.listViolations(token, {
        businessId,
        incidentType,
        speaker: speakerFilter,
        language: languageFilter,
        severity: severityFilter,
        reviewStatus: reviewStatusFilter,
        dateFrom: dateFrom ? `${dateFrom}T00:00:00Z` : undefined,
        dateTo: dateTo ? `${dateTo}T23:59:59Z` : undefined,
        search: violSearch,
        page: violPage,
        pageSize: 15,
      });
      setViolationsData(res);
    } catch (err) {
      handleApiError(err, setViolationsError);
    } finally {
      setViolationsLoading(false);
    }
  }, [
    token,
    businessId,
    incidentType,
    speakerFilter,
    languageFilter,
    severityFilter,
    reviewStatusFilter,
    dateFrom,
    dateTo,
    violSearch,
    violPage,
  ]);

  const fetchBlocklist = useCallback(async () => {
    if (!token || !businessId) return;
    setBlocklistLoading(true);
    setBlocklistError(null);
    try {
      const res = await callerSafetyService.listBlocklist(token, {
        businessId,
        status: blockStatus,
        search: blockSearch,
        page: blockPage,
        pageSize: 15,
      });
      setBlocklistData(res);
    } catch (err) {
      handleApiError(err, setBlocklistError);
    } finally {
      setBlocklistLoading(false);
    }
  }, [token, businessId, blockStatus, blockSearch, blockPage]);

  useEffect(() => {
    fetchStats();
    fetchSettings();
  }, [fetchStats, fetchSettings]);

  useEffect(() => {
    fetchViolations();
  }, [fetchViolations]);

  useEffect(() => {
    fetchBlocklist();
  }, [fetchBlocklist]);

  const handleSaveSettings = async (payload: CallerSafetySettingsUpdatePayload) => {
    if (!token || !businessId) return;
    setSettingsSaving(true);
    setSettingsError(null);
    try {
      const updated = await callerSafetyService.updateSettings(token, payload, businessId);
      setSettings(updated);
      toast.success('Caller protection settings saved');
      fetchStats();
    } catch (err) {
      handleApiError(err, setSettingsError);
      toast.error('Failed to save settings');
    } finally {
      setSettingsSaving(false);
    }
  };

  const handleReviewViolation = async (
    violationId: string,
    decision: 'confirmed' | 'dismissed',
    reason: string
  ) => {
    if (!token || !businessId) return;
    await callerSafetyService.reviewViolation(token, violationId, decision, reason, businessId);
    toast.success(
      decision === 'dismissed'
        ? 'Violation dismissed; associated strike revoked & block recalculated'
        : 'Violation confirmed'
    );
    await Promise.all([fetchViolations(), fetchBlocklist(), fetchStats()]);
  };

  const handleCreateBlock = async (payload: {
    caller_phone: string;
    block_type: 'temporary' | 'permanent';
    duration_hours?: number;
    reason: string;
  }) => {
    if (!token || !businessId) return;
    await callerSafetyService.createManualBlock(token, payload, businessId);
    toast.success('Caller added to workspace blocklist');
    await Promise.all([fetchBlocklist(), fetchStats()]);
  };

  const handleRevokeBlock = async (blockId: string, revokeReason: string) => {
    if (!token || !businessId) return;
    await callerSafetyService.revokeBlock(token, blockId, revokeReason, businessId);
    toast.success('Caller block revoked');
    await Promise.all([fetchBlocklist(), fetchStats()]);
  };

  // Empty state: user hasn't registered a business workspace yet
  if (!bizLoading && !activeBusiness) {
    return (
      <div className="p-8 rounded-xl bg-surface-0 border border-border-default text-center space-y-4">
        <Building2 className="w-10 h-10 text-primary mx-auto" />
        <h2 className="text-h3 font-bold text-foreground">Workspace Required for Caller Protection</h2>
        <p className="text-body text-foreground-secondary max-w-lg mx-auto">
          Caller safety policies, violations, and blocklists are strictly isolated per business workspace. Register or select a business first.
        </p>
        <Link to="/business/onboarding">
          <Button variant="primary">Register Your Business</Button>
        </Link>
      </div>
    );
  }

  if (permissionDenied) {
    return (
      <div className="p-8 rounded-xl bg-danger-muted/20 border border-danger/30 text-center space-y-3">
        <Lock className="w-10 h-10 text-danger mx-auto" />
        <h2 className="text-h3 font-bold text-foreground">Permission Denied</h2>
        <p className="text-body text-foreground-secondary max-w-md mx-auto">
          You do not have permission to view or modify Caller Protection settings for this workspace.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-6 pb-12">
      {/* Breadcrumb & Header */}
      <div className="bg-surface-0 border border-border-default rounded-xl p-5 md:p-6 space-y-4">
        <div className="flex flex-wrap items-center gap-1.5 text-caption text-foreground-tertiary">
          <Link to="/settings" className="hover:text-foreground transition-colors">
            Settings
          </Link>
          <ChevronRight className="w-3.5 h-3.5" />
          <span>AI Guardrails</span>
          <ChevronRight className="w-3.5 h-3.5" />
          <span className="text-foreground font-semibold">Caller Protection</span>
        </div>

        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-h2 font-bold text-foreground tracking-tight">
                Context-Aware Caller Protection & AI Guardrails
              </h1>
              <Badge variant={settings?.enabled === false ? 'neutral' : 'qualified'} leftDot>
                {settings?.enabled === false ? 'Paused' : 'Active'}
              </Badge>
            </div>
            <p className="text-small text-foreground-secondary max-w-3xl">
              Multilingual context-aware protection (English, Hindi, Hinglish, Gujarati) monitoring caller speech and AI output separately for{' '}
              <span className="font-semibold text-foreground">{activeBusiness?.name || 'Active Workspace'}</span>.
            </p>
          </div>

          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              fetchStats();
              fetchSettings();
              fetchViolations();
              fetchBlocklist();
            }}
            leftIcon={<RefreshCw className="w-3.5 h-3.5" />}
          >
            Refresh All
          </Button>
        </div>
      </div>

      {/* Sub-Navigation Tabs */}
      <Tabs
        activeTab={activeTab}
        onChange={(id) => setActiveTab(id as GuardrailTab)}
        tabs={[
          { id: 'overview', label: 'Safety Overview', icon: <BarChart3 className="w-4 h-4" /> },
          { id: 'settings', label: 'Policy Settings', icon: <SettingsIcon className="w-4 h-4" /> },
          {
            id: 'violations',
            label: 'Violations & AI Incidents',
            count: (stats?.caller_violations_count ?? 0) + (stats?.ai_output_incidents_count ?? 0),
            icon: <ShieldAlert className="w-4 h-4" />,
          },
          {
            id: 'blocklist',
            label: 'Caller Blocklist',
            count: stats?.active_blocks_count ?? 0,
            icon: <Ban className="w-4 h-4" />,
          },
        ]}
      />

      {activeTab === 'overview' && (
        <SafetyOverviewTab
          stats={stats}
          loading={statsLoading}
          error={statsError}
          onRefresh={fetchStats}
          onNavigateTab={(tab) => setActiveTab(tab)}
        />
      )}

      {activeTab === 'settings' && (
        <SafetySettingsTab
          settings={settings}
          loading={settingsLoading}
          saving={settingsSaving}
          error={settingsError}
          onSave={handleSaveSettings}
        />
      )}

      {activeTab === 'violations' && (
        <SafetyViolationsTab
          data={violationsData}
          loading={violationsLoading}
          error={violationsError}
          incidentType={incidentType}
          speakerFilter={speakerFilter}
          languageFilter={languageFilter}
          severityFilter={severityFilter}
          reviewStatusFilter={reviewStatusFilter}
          dateFrom={dateFrom}
          dateTo={dateTo}
          search={violSearch}
          page={violPage}
          onIncidentTypeChange={(val) => {
            setIncidentType(val);
            setViolPage(1);
          }}
          onSpeakerChange={(val) => {
            setSpeakerFilter(val);
            setViolPage(1);
          }}
          onLanguageChange={(val) => {
            setLanguageFilter(val);
            setViolPage(1);
          }}
          onSeverityChange={(val) => {
            setSeverityFilter(val);
            setViolPage(1);
          }}
          onReviewStatusChange={(val) => {
            setReviewStatusFilter(val);
            setViolPage(1);
          }}
          onDateFromChange={(val) => {
            setDateFrom(val);
            setViolPage(1);
          }}
          onDateToChange={(val) => {
            setDateTo(val);
            setViolPage(1);
          }}
          onResetFilters={() => {
            setSpeakerFilter('all');
            setLanguageFilter('all');
            setSeverityFilter('all');
            setReviewStatusFilter('all');
            setDateFrom('');
            setDateTo('');
            setViolSearch('');
            setViolPage(1);
          }}
          onSearchChange={(val) => {
            setViolSearch(val);
            setViolPage(1);
          }}
          onPageChange={setViolPage}
          onReview={handleReviewViolation}
        />
      )}

      {activeTab === 'blocklist' && (
        <SafetyBlocklistTab
          data={blocklistData}
          loading={blocklistLoading}
          error={blocklistError}
          isAdmin={isAdmin}
          statusFilter={blockStatus}
          search={blockSearch}
          page={blockPage}
          onStatusChange={(st) => {
            setBlockStatus(st);
            setBlockPage(1);
          }}
          onSearchChange={(val) => {
            setBlockSearch(val);
            setBlockPage(1);
          }}
          onPageChange={setBlockPage}
          onCreateBlock={handleCreateBlock}
          onRevokeBlock={handleRevokeBlock}
        />
      )}
    </div>
  );
};

export default CallerProtectionSettings;
