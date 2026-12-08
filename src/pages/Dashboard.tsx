import React, { useState, useMemo, useEffect, useCallback, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  DashboardData,
  AICallSnapshotData,
  PipelineSnapshotMetric,
  SalesFunnelStage,
  NextBestActionData,
} from '../data/dashboard';
import { DashboardHeader } from '../components/dashboard/DashboardHeader';
import { BusinessWorkspaceCard } from '../components/dashboard/BusinessWorkspaceCard';
import { PipelineSnapshot } from '../components/dashboard/PipelineSnapshot';
import { PriorityOpportunities } from '../components/dashboard/PriorityOpportunities';
import { NextBestAction } from '../components/dashboard/NextBestAction';
import { BuyingSignals, BuyingSignalItem } from '../components/dashboard/BuyingSignals';
import { FollowUpQueue } from '../components/dashboard/FollowUpQueue';
import { SalesFunnel } from '../components/dashboard/SalesFunnel';
import { AICallSnapshot } from '../components/dashboard/AICallSnapshot';
import { RecentActivity } from '../components/dashboard/RecentActivity';
import { CardSkeleton, MetricSkeleton } from '../components/feedback/Skeleton';
import { EmptyState } from '../components/feedback/EmptyState';
import { ErrorState } from '../components/feedback/ErrorState';
import { Zap, Activity, Compass } from 'lucide-react';
import { useI18n } from '../i18n/i18nContext';
import { useAuth } from '../context/AuthContext';
import { useBusiness } from '../context/BusinessContext';
import { Button } from '../components/ui/Button';
import { Opportunity } from '../types/sales';
import { BackendLead } from '../services/dataBackboneService';

const API_BASE = (import.meta.env.VITE_API_URL as string) || 'http://localhost:8000';

function buildEmptyDashboard(businessName: string, industry: string, description: string): DashboardData {
  const emptyMetrics: PipelineSnapshotMetric[] = [
    {
      id: 'metric-signals',
      label: 'Discovered Accounts',
      value: '0',
      trend: 'neutral',
      trendValue: 'Live DB',
      context: 'Total leads in active workspace',
    },
    {
      id: 'metric-high-intent',
      label: 'High-Intent Leads',
      value: '0',
      trend: 'neutral',
      trendValue: 'Score ≥ 80',
      context: 'Accounts ready for outreach',
      isAccent: true,
    },
    {
      id: 'metric-ai-calls',
      label: 'AI Calls Executed',
      value: '0',
      trend: 'neutral',
      trendValue: 'Voice Agent',
      context: 'Completed outbound calls',
    },
    {
      id: 'metric-pipeline-value',
      label: 'Qualified Opportunities',
      value: '0',
      trend: 'neutral',
      trendValue: 'Conversion',
      context: 'Qualified & meeting booked',
    },
  ];

  const emptyFunnel: SalesFunnelStage[] = [
    { id: 'f-1', name: 'Discovered', count: 0, conversionRate: '0%', value: '0 accounts' },
    { id: 'f-2', name: 'Contacted', count: 0, conversionRate: '0%', value: '0 calls' },
    { id: 'f-3', name: 'Interested', count: 0, conversionRate: '0%', value: '0 qualified' },
    { id: 'f-4', name: 'Meeting Booked', count: 0, conversionRate: '0%', value: '0 meetings' },
  ];

  const defaultAction: NextBestActionData = {
    opportunityId: '',
    companyName: businessName,
    industry: industry || 'B2B Sales',
    contactName: 'Lead Discovery',
    contactRole: 'Target Buyer',
    intentScore: 0,
    scoreDelta: 0,
    urgentReason: 'Discover matching target accounts for your registered business profile to populate your outreach queue.',
    suggestedOpeningHook: `Hi, reaching out from ${businessName}...`,
    primaryActionLabel: 'Discover Leads',
    primaryActionType: 'call',
    signalPlatform: 'Workspace Setup',
    signalDiscoveredAt: 'Now',
    estimatedValue: '—',
  };

  const defaultCall: AICallSnapshotData = {
    id: 'none',
    opportunityId: '',
    companyName: businessName,
    contactName: 'No calls recorded yet',
    contactRole: 'Launch a call from Leads or AI Calling',
    duration: '0m 00s',
    completedAt: '—',
    telephonyStatus: 'Standby',
    latencyMs: 0,
    sentimentScore: 0,
    qualificationStatus: 'NEEDS_FOLLOW_UP',
    qualificationCriteria: {
      budget: false,
      authority: false,
      need: false,
      timeline: false,
    },
    keyTakeaway: 'No AI voice calls have been recorded for this business workspace yet.',
    primaryObjection: '—',
    recommendedNextStep: 'Discover leads and place your first AI outbound call.',
  };

  return {
    workspace: {
      name: businessName,
      division: industry || 'Active Workspace',
      shiftBriefing: description || 'Live business workspace connected to backend database.',
    },
    metrics: emptyMetrics,
    nextBestAction: defaultAction,
    priorityOpportunities: [],
    funnelStages: emptyFunnel,
    recentAICall: defaultCall,
    urgentFollowUps: [],
    recentActivities: [],
  };
}

function mapLeadToOpportunity(lead: BackendLead): Opportunity {
  const score = Math.round(lead.intent_score ?? 65);
  const statusMap: Record<string, Opportunity['salesStatus']> = {
    new: score >= 80 ? 'high-intent' : 'discovered',
    contacted: 'contacted',
    qualified: 'qualified',
    interested: 'interested',
    meeting_booked: 'meeting',
    follow_up: 'follow-up',
  };
  return {
    id: lead.id,
    companyName: lead.company_name,
    industry: lead.industry || 'B2B',
    requirement: lead.requirement || 'Evaluating outbound solution fit',
    location: lead.location || 'Remote',
    intentScore: score,
    intentLevel: score >= 80 ? 'high' : score >= 50 ? 'medium' : 'low',
    buyingSignals: [
      {
        id: `sig-${lead.id}`,
        type: lead.source || 'Lead Record',
        description: lead.requirement || 'Matched workspace target criteria',
        timestamp: new Date(lead.created_at).toLocaleDateString(),
        impactScore: score,
      },
    ],
    signalSource: {
      platform: lead.source || 'Database',
      discoveredAt: new Date(lead.created_at).toLocaleDateString(),
      originalRequirement: lead.requirement || '',
      sourceUrl: lead.source_url || undefined,
    },
    salesStatus: statusMap[(lead.status || '').toLowerCase()] || 'discovered',
    estimatedValue: '—',
    contactName: lead.contact_name || undefined,
    callReady: Boolean(lead.contact_phone),
  };
}

export const Dashboard: React.FC = () => {
  const { t } = useI18n();
  const { token } = useAuth();
  const {
    businesses,
    activeBusiness,
    loading: bizLoading,
    setActiveBusinessId,
    retryAnalysis,
  } = useBusiness();
  const navigate = useNavigate();

  const [data, setData] = useState<DashboardData>(() =>
    buildEmptyDashboard('Sales Workspace', 'Active Workspace', '')
  );
  const [activeFilter, setActiveFilter] = useState<string>('all');
  const [viewState, setViewState] = useState<'normal' | 'loading' | 'empty' | 'error'>('normal');
  const [rightFeedTab, setRightFeedTab] = useState<'signals' | 'activity'>('signals');
  const [liveSignals, setLiveSignals] = useState<BuyingSignalItem[]>([]);
  const activeAbortRef = useRef<AbortController | null>(null);
  const loadedWorkspaceKeyRef = useRef<string | null>(null);

  const defaultDivisionLabel = t.businessRegistration?.activeWorkspace || 'Active Workspace';

  const loadWorkspaceData = useCallback(async (force = false) => {
    if (!activeBusiness || !token) return;

    const workspaceKey = `${token}:${activeBusiness.id}:${activeBusiness.analysis_status}`;
    if (!force && loadedWorkspaceKeyRef.current === workspaceKey) {
      return;
    }

    activeAbortRef.current?.abort();
    const controller = new AbortController();
    activeAbortRef.current = controller;
    const { signal } = controller;

    const base = buildEmptyDashboard(
      activeBusiness.name,
      activeBusiness.industry || defaultDivisionLabel,
      activeBusiness.description || activeBusiness.location || ''
    );

    const headers: HeadersInit = {
      Authorization: `Bearer ${token}`,
    };

    try {
      const [leadsSettled, metricsSettled, latestCallSettled] = await Promise.allSettled([
        fetch(
          `${API_BASE}/api/leads?business_id=${encodeURIComponent(activeBusiness.id)}&page=1&page_size=50`,
          { headers, signal }
        ),
        fetch(`${API_BASE}/api/analytics/metrics?date_range=30d`, { headers, signal }),
        fetch(`${API_BASE}/api/calls/latest`, { headers, signal }),
      ]);
      if (signal.aborted) return;

      const leadsRes = leadsSettled.status === 'fulfilled' ? leadsSettled.value : null;
      const metricsRes = metricsSettled.status === 'fulfilled' ? metricsSettled.value : null;
      const latestCallRes = latestCallSettled.status === 'fulfilled' ? latestCallSettled.value : null;

      const leadsOk = Boolean(leadsRes && leadsRes.ok);
      const metricsOk = Boolean(metricsRes && metricsRes.ok);

      // Surface error state if both primary workspace endpoints failed (HTTP >= 400 or network error)
      if (!leadsOk && !metricsOk) {
        setLiveSignals([]);
        setData(base);
        setViewState('error');
        return;
      }

      const [leadsJson, mJson, callJson] = await Promise.all([
        leadsOk && leadsRes ? leadsRes.json().catch(() => null) : Promise.resolve(null),
        metricsOk && metricsRes ? metricsRes.json().catch(() => null) : Promise.resolve(null),
        latestCallRes && latestCallRes.ok ? latestCallRes.json().catch(() => null) : Promise.resolve(null),
      ]);
      if (signal.aborted) return;

      let opportunities: Opportunity[] = [];
      if (leadsJson) {
        const items: BackendLead[] = Array.isArray(leadsJson?.items) ? leadsJson.items : [];
        opportunities = items.map(mapLeadToOpportunity);
      }

      const signalsFromLeads: BuyingSignalItem[] = opportunities.slice(0, 6).map((opp) => ({
        id: `bs-${opp.id}`,
        opportunityId: opp.id,
        companyName: opp.companyName,
        type: opp.signalSource.platform,
        description: opp.requirement,
        timestamp: opp.signalSource.discoveredAt,
        impactScore: opp.intentScore,
      }));

      if (mJson) {
        const discovered = Number(mJson?.discoveredCount ?? opportunities.length) || 0;
        const contacted = Number(mJson?.contactedCount ?? 0) || 0;
        const interested = Number(mJson?.interestedCount ?? 0) || 0;
        const converted = Number(mJson?.convertedCount ?? 0) || 0;
        const totalCalls = Number(mJson?.callPerformance?.totalCalls ?? 0) || 0;
        const highIntent = opportunities.filter((o) => o.intentScore >= 80).length;

        base.metrics = [
          {
            id: 'metric-signals',
            label: 'Discovered Accounts',
            value: String(discovered),
            trend: discovered > 0 ? 'up' : 'neutral',
            trendValue: 'Live DB',
            context: 'Leads linked to your businesses',
          },
          {
            id: 'metric-high-intent',
            label: 'High-Intent Leads',
            value: String(highIntent),
            trend: highIntent > 0 ? 'up' : 'neutral',
            trendValue: 'Score ≥ 80',
            context: 'Ready for outbound action',
            isAccent: true,
          },
          {
            id: 'metric-ai-calls',
            label: 'AI Calls Executed',
            value: String(totalCalls),
            trend: totalCalls > 0 ? 'up' : 'neutral',
            trendValue: `${mJson?.callPerformance?.qualificationRate ?? 0}% qual`,
            context: 'Completed AI voice calls',
          },
          {
            id: 'metric-pipeline-value',
            label: 'Qualified & Meetings',
            value: String(interested + converted),
            trend: interested + converted > 0 ? 'up' : 'neutral',
            trendValue: `${mJson?.conversionRate ?? 0}% conv`,
            context: 'Pipeline conversions',
          },
        ];

        if (Array.isArray(mJson?.funnelStages) && mJson.funnelStages.length > 0) {
          base.funnelStages = mJson.funnelStages.map((s: any, idx: number) => {
            const countVal = Number(s.count ?? 0);
            const safeCount = Number.isFinite(countVal) ? countVal : 0;
            return {
              id: `f-${idx + 1}`,
              name: s.label || s.stage || `Stage ${idx + 1}`,
              count: safeCount,
              conversionRate: `${s.conversionRate ?? 0}%`,
              value: `${safeCount} accounts`,
            };
          });
        } else {
          base.funnelStages = [
            { id: 'f-1', name: 'Discovered', count: discovered, conversionRate: '100%', value: `${discovered} accounts` },
            { id: 'f-2', name: 'Contacted', count: contacted, conversionRate: discovered ? `${Math.round((contacted / discovered) * 100)}%` : '0%', value: `${contacted} calls` },
            { id: 'f-3', name: 'Interested', count: interested, conversionRate: contacted ? `${Math.round((interested / contacted) * 100)}%` : '0%', value: `${interested} qualified` },
            { id: 'f-4', name: 'Converted', count: converted, conversionRate: interested ? `${Math.round((converted / interested) * 100)}%` : '0%', value: `${converted} meetings` },
          ];
        }
      } else if (opportunities.length > 0) {
        // Preserve lead-derived counts if /api/analytics/metrics failed while /api/leads succeeded
        const highIntent = opportunities.filter((o) => o.intentScore >= 80).length;
        base.metrics[0].value = String(opportunities.length);
        base.metrics[0].trend = 'up';
        base.metrics[1].value = String(highIntent);
        base.metrics[1].trend = highIntent > 0 ? 'up' : 'neutral';
      }

      if (opportunities.length > 0) {
        const top = opportunities[0];
        base.nextBestAction = {
          opportunityId: top.id,
          companyName: top.companyName,
          industry: top.industry,
          contactName: top.contactName || 'Decision Maker',
          contactRole: top.contactRole || 'Executive Contact',
          intentScore: top.intentScore,
          scoreDelta: 0,
          urgentReason: top.requirement || 'Lead ready for autonomous qualification.',
          suggestedOpeningHook: `Hi ${top.contactName || 'there'}, calling from ${activeBusiness.name}...`,
          primaryActionLabel: 'Dispatch AI Voice Call',
          primaryActionType: 'call',
          signalPlatform: top.signalSource.platform,
          signalDiscoveredAt: top.signalSource.discoveredAt,
          estimatedValue: top.estimatedValue,
        };
      }

      if (callJson?.call && callJson.call.companyName) {
        base.recentAICall = callJson.call;
      }

      base.priorityOpportunities = opportunities;
      base.recentActivities = [
        {
          id: `act-biz-${activeBusiness.id}`,
          timestamp: new Date(activeBusiness.created_at).toLocaleDateString(),
          title: `Registered ${activeBusiness.name}`,
          description: `AI analysis status: ${activeBusiness.analysis_status}`,
          category: 'status',
          status: activeBusiness.analysis_status,
        },
      ];

      loadedWorkspaceKeyRef.current = workspaceKey;
      setViewState('normal');
      setLiveSignals(signalsFromLeads);
      setData(base);
    } catch (err: unknown) {
      if (signal.aborted || (err instanceof DOMException && err.name === 'AbortError')) {
        return;
      }
      setLiveSignals([]);
      setData(base);
      setViewState('error');
    }
  }, [activeBusiness, token, defaultDivisionLabel]);

  useEffect(() => {
    if (!activeBusiness || !token) return;
    loadWorkspaceData();
    return () => {
      activeAbortRef.current?.abort();
      loadedWorkspaceKeyRef.current = null;
    };
  }, [activeBusiness, token, loadWorkspaceData]);

  const handleNavigateDiscover = useCallback(() => navigate('/leads/discover'), [navigate]);
  const handleNavigateOnboarding = useCallback(() => navigate('/business/onboarding'), [navigate]);
  const handleNavigateCalls = useCallback(() => navigate('/calls'), [navigate]);
  const handlePreviewBrief = useCallback((id: string) => navigate(`/leads/${id}`), [navigate]);
  const handleRetryLoad = useCallback(() => {
    setViewState('normal');
    loadWorkspaceData(true);
  }, [loadWorkspaceData]);

  const filterCounts = useMemo(() => {
    return {
      all: data.priorityOpportunities.length,
      callReady: data.priorityOpportunities.filter(
        (opp) =>
          opp.callReady ||
          opp.salesStatus === 'high-intent' ||
          opp.salesStatus === 'qualified' ||
          opp.salesStatus === 'meeting'
      ).length,
      followup: data.priorityOpportunities.filter(
        (opp) => Boolean(opp.followUpDue) || opp.salesStatus === 'follow-up' || opp.salesStatus === 'contacted'
      ).length,
    };
  }, [data.priorityOpportunities]);

  const displayedOpportunities = useMemo(() => {
    return data.priorityOpportunities.filter((opp) => {
      if (activeFilter === 'call-ready') {
        return (
          opp.callReady ||
          opp.salesStatus === 'high-intent' ||
          opp.salesStatus === 'qualified' ||
          opp.salesStatus === 'meeting'
        );
      }
      if (activeFilter === 'needs-followup') {
        return Boolean(opp.followUpDue) || opp.salesStatus === 'follow-up' || opp.salesStatus === 'contacted';
      }
      return true;
    });
  }, [data.priorityOpportunities, activeFilter]);

  if (bizLoading && !activeBusiness) {
    return (
      <div className="space-y-6 pb-8">
        <CardSkeleton className="h-32 w-full" />
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3.5">
          {[1, 2, 3, 4].map((i) => (
            <MetricSkeleton key={i} />
          ))}
        </div>
      </div>
    );
  }

  if (!activeBusiness) {
    return (
      <div className="max-w-3xl mx-auto py-12">
        <EmptyState
          title={t.businessRegistration?.noBusinessTitle || 'No Business Registered Yet'}
          description={
            t.businessRegistration?.noBusinessDesc ||
            'Register your business profile so Vidur can analyze your market, build your Ideal Customer Profile, and unlock your live sales dashboard.'
          }
          actionLabel={t.businessRegistration?.noBusinessCta || 'Register Your Business'}
          onAction={handleNavigateOnboarding}
        />
      </div>
    );
  }

  return (
    <div className="space-y-6 select-none pb-8">
      <DashboardHeader
        workspaceName={activeBusiness.name}
        division={activeBusiness.industry || defaultDivisionLabel}
        shiftBriefing={activeBusiness.description || activeBusiness.location || ''}
        activeFilter={activeFilter}
        onFilterChange={setActiveFilter}
        counts={filterCounts}
        onInstantScan={handleNavigateDiscover}
        isScanning={false}
      />

      {/* ACTIVE REGISTERED BUSINESS & AI ANALYSIS STATUS */}
      <BusinessWorkspaceCard
        business={activeBusiness}
        businesses={businesses}
        onSelectBusiness={setActiveBusinessId}
        onRetryAnalysis={retryAnalysis}
      />

      {viewState === 'error' && (
        <ErrorState
          title="Telemetry Stream Unavailable"
          message="Could not load live pipeline metrics."
          onRetry={handleRetryLoad}
        />
      )}

      {viewState === 'normal' && (
        <>
          <PipelineSnapshot metrics={data.metrics} />

          {data.priorityOpportunities.length === 0 && (
            <div className="p-4 rounded-xl bg-surface-1 border border-border-default flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <p className="text-xs text-foreground-secondary">
                {t.businessRegistration?.emptyLeadsNotice ||
                  'No leads or calls recorded for this business yet. Discover leads or launch an outreach campaign to see live pipeline metrics.'}
              </p>
              <div className="flex items-center gap-2 shrink-0">
                <Button
                  variant="primary"
                  size="sm"
                  onClick={handleNavigateDiscover}
                  leftIcon={<Compass className="w-3.5 h-3.5" />}
                >
                  {t.navigation?.discoverSignals || 'Discover Leads'}
                </Button>
              </div>
            </div>
          )}

          {data.priorityOpportunities.length > 0 && (
            <NextBestAction
              data={data.nextBestAction}
              onDispatchCall={handleNavigateCalls}
              onPreviewBrief={handlePreviewBrief}
            />
          )}

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
            <div className="lg:col-span-8 space-y-6">
              <PriorityOpportunities
                opportunities={displayedOpportunities}
                onCallOpportunity={handleNavigateCalls}
                activeFilter={activeFilter}
                onFilterChange={setActiveFilter}
                totalCounts={filterCounts}
              />

              <SalesFunnel stages={data.funnelStages} />
            </div>

            <div className="lg:col-span-4 space-y-6">
              <FollowUpQueue
                items={data.urgentFollowUps}
                isHighlighted={activeFilter === 'needs-followup'}
              />

              <AICallSnapshot call={data.recentAICall} />

              <div className="space-y-2">
                <div className="flex items-center justify-between px-1">
                  <div className="flex items-center gap-1 bg-surface-1 p-0.5 rounded-lg border border-border-subtle text-xs">
                    <button
                      type="button"
                      onClick={() => setRightFeedTab('signals')}
                      className={`flex items-center gap-1.5 px-2.5 py-1 rounded-md font-medium transition-colors ${
                        rightFeedTab === 'signals'
                          ? 'bg-surface-elevated text-foreground font-semibold shadow-xs'
                          : 'text-foreground-secondary hover:text-foreground'
                      }`}
                    >
                      <Zap className="w-3 h-3 text-signal-high" />
                      <span>{t.dashboard?.liveSignalsTab || 'Live Signals'} ({liveSignals.length})</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setRightFeedTab('activity')}
                      className={`flex items-center gap-1.5 px-2.5 py-1 rounded-md font-medium transition-colors ${
                        rightFeedTab === 'activity'
                          ? 'bg-surface-elevated text-foreground font-semibold shadow-xs'
                          : 'text-foreground-secondary hover:text-foreground'
                      }`}
                    >
                      <Activity className="w-3 h-3 text-primary" />
                      <span>{t.dashboard?.agentActivityTab || 'Agent Activity'}</span>
                    </button>
                  </div>
                </div>

                {rightFeedTab === 'signals' ? (
                  <BuyingSignals signals={liveSignals} />
                ) : (
                  <RecentActivity activities={data.recentActivities} />
                )}
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
};

export default Dashboard;
