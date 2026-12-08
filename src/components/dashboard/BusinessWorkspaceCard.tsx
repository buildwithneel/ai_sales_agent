import React, { useState } from 'react';
import {
  Building2,
  CheckCircle2,
  AlertTriangle,
  Loader2,
  RefreshCw,
  Globe,
  MapPin,
  Mail,
  Phone,
  Sparkles,
  Plus,
  Languages,
  MessageSquare,
  Target,
  Edit3,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { BackendBusiness } from '../../types/business';
import { Button } from '../ui/Button';
import { useI18n } from '../../i18n/i18nContext';

export interface BusinessWorkspaceCardProps {
  business: BackendBusiness;
  businesses: BackendBusiness[];
  onSelectBusiness: (businessId: string) => void;
  onRetryAnalysis: (businessId: string) => Promise<unknown>;
}

export const BusinessWorkspaceCard: React.FC<BusinessWorkspaceCardProps> = React.memo(({
  business,
  businesses,
  onSelectBusiness,
  onRetryAnalysis,
}) => {
  const navigate = useNavigate();
  const { t } = useI18n();
  const [isRetrying, setIsRetrying] = useState(false);

  const status = business.analysis_status || 'pending';
  const analysis = business.analysis_result;

  const handleRetry = async () => {
    if (isRetrying) return;
    setIsRetrying(true);
    try {
      await onRetryAnalysis(business.id);
    } finally {
      setIsRetrying(false);
    }
  };

  const statusBadge = () => {
    if (status === 'analyzing') {
      return (
        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-mono font-semibold bg-primary/15 text-primary border border-primary/30">
          <Loader2 className="w-3.5 h-3.5 animate-spin" />
          <span>{t.businessRegistration?.statusAnalyzing || 'Analyzing'}</span>
        </span>
      );
    }
    if (status === 'ready') {
      return (
        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-mono font-semibold bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-300 dark:border-emerald-500/30">
          <CheckCircle2 className="w-3.5 h-3.5" />
          <span>{t.businessRegistration?.statusReady || 'Ready'}</span>
        </span>
      );
    }
    if (status === 'failed') {
      return (
        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-mono font-semibold bg-red-50 dark:bg-red-500/15 text-red-700 dark:text-red-300 border border-red-300 dark:border-red-500/30">
          <AlertTriangle className="w-3.5 h-3.5" />
          <span>{t.businessRegistration?.statusFailed || 'Failed'}</span>
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-mono font-semibold bg-surface-elevated text-foreground-secondary border border-border-default">
        <span>{t.businessRegistration?.statusPending || 'Pending'}</span>
      </span>
    );
  };

  return (
    <div className="p-5 bg-surface-0 border border-border-default rounded-xl shadow-xs space-y-5">
      {/* Top Row: Business Identity + Workspace Switcher + Analysis Status */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-b border-border-subtle pb-4">
        <div className="flex items-start gap-3 min-w-0">
          <div className="w-10 h-10 rounded-xl bg-primary-muted border border-primary/30 flex items-center justify-center shrink-0">
            <Building2 className="w-5 h-5 text-primary" />
          </div>
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[10px] font-mono uppercase tracking-wider font-semibold text-primary bg-primary-muted px-2 py-0.5 rounded border border-primary/20">
                {t.businessRegistration?.activeWorkspace || 'Active Workspace'}
              </span>
              <h2 className="text-h3 font-bold text-foreground truncate">{business.name}</h2>
              {business.industry && (
                <span className="text-xs text-foreground-secondary">· {business.industry}</span>
              )}
            </div>

            {business.description && (
              <p className="text-caption text-foreground-secondary line-clamp-2 max-w-3xl">
                {business.description}
              </p>
            )}

            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-foreground-secondary pt-1">
              {business.website && (
                <span className="inline-flex items-center gap-1 font-mono">
                  <Globe className="w-3.5 h-3.5" />
                  {business.website}
                </span>
              )}
              {business.location && (
                <span className="inline-flex items-center gap-1">
                  <MapPin className="w-3.5 h-3.5" />
                  {business.location}
                </span>
              )}
              {business.contact_email && (
                <span className="inline-flex items-center gap-1">
                  <Mail className="w-3.5 h-3.5" />
                  {business.contact_email}
                </span>
              )}
              {business.contact_phone && (
                <span className="inline-flex items-center gap-1">
                  <Phone className="w-3.5 h-3.5" />
                  {business.contact_phone}
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Right Controls: Workspace Selector + Register Another */}
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          {businesses.length > 1 && (
            <select
              aria-label={t.businessRegistration?.switchWorkspace || 'Switch Business Workspace'}
              value={business.id}
              onChange={(e) => onSelectBusiness(e.target.value)}
              className="px-3 py-1.5 rounded-lg bg-surface-1 border border-border-default text-xs font-medium text-foreground focus:outline-none focus:border-primary"
            >
              {businesses.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
          )}

          <Button
            variant="secondary"
            size="sm"
            onClick={() => navigate(`/business/onboarding?edit=${encodeURIComponent(business.id)}`)}
            leftIcon={<Edit3 className="w-3.5 h-3.5" />}
          >
            {t.businessRegistration?.editBusiness || 'Edit Business'}
          </Button>

          <Button
            variant="secondary"
            size="sm"
            onClick={() => navigate('/business/onboarding')}
            leftIcon={<Plus className="w-3.5 h-3.5" />}
          >
            {t.businessRegistration?.registerAnother || 'Register New Business'}
          </Button>
        </div>
      </div>

      {/* Saved Business Configuration Summary */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
        <div className="p-3 rounded-lg bg-surface-1 border border-border-default space-y-1">
          <div className="text-[10px] font-mono uppercase text-foreground-secondary font-semibold">
            {t.businessRegistration?.productsLabel || 'Products & Services'}
          </div>
          <div className="font-semibold text-foreground">
            {business.products_services && business.products_services.length > 0
              ? business.products_services.map((p) => p.name).join(', ')
              : '—'}
          </div>
          {business.pricing_model && (
            <div className="text-foreground-secondary capitalize">
              {t.businessRegistration?.pricingLabel || 'Pricing Model'}: {business.pricing_model}
            </div>
          )}
        </div>

        <div className="p-3 rounded-lg bg-surface-1 border border-border-default space-y-1">
          <div className="text-[10px] font-mono uppercase text-foreground-secondary font-semibold flex items-center gap-1">
            <Target className="w-3 h-3 text-primary" />
            <span>{t.businessRegistration?.targetRegionsLabel || 'Target Regions'}</span>
          </div>
          <div className="font-semibold text-foreground">
            {business.ideal_customer?.target_regions?.length
              ? business.ideal_customer.target_regions.join(', ')
              : business.operating_regions?.join(', ') || '—'}
          </div>
          {business.ideal_customer?.buyer_personas?.length ? (
            <div className="text-foreground-secondary truncate">
              {business.ideal_customer.buyer_personas.join(', ')}
            </div>
          ) : null}
        </div>

        <div className="p-3 rounded-lg bg-surface-1 border border-border-default space-y-1">
          <div className="text-[10px] font-mono uppercase text-foreground-secondary font-semibold flex items-center gap-1">
            <Languages className="w-3 h-3 text-primary" />
            <span>{t.businessRegistration?.languagesLabel || 'Languages'} & {t.businessRegistration?.salesToneLabel || 'Sales Tone'}</span>
          </div>
          <div className="font-semibold text-foreground capitalize">
            {business.sales_preferences?.tone || 'consultative'}
          </div>
          <div className="text-foreground-secondary flex items-center gap-1">
            <MessageSquare className="w-3 h-3 shrink-0" />
            <span>
              {business.sales_preferences?.languages?.length
                ? business.sales_preferences.languages.join(', ')
                : 'English'}
            </span>
          </div>
        </div>
      </div>

      {/* AI Business Analysis Status & Result */}
      <div className="p-4 rounded-xl bg-surface-1 border border-border-default space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-primary" />
            <span className="text-body font-semibold text-foreground">
              {t.businessRegistration?.analysisTitle || 'AI Business Analysis'}
            </span>
            {statusBadge()}
          </div>

          <div className="flex items-center gap-2">
            {status === 'failed' && (
              <Button
                variant="primary"
                size="sm"
                onClick={handleRetry}
                isLoading={isRetrying}
                leftIcon={<RefreshCw className="w-3.5 h-3.5" />}
              >
                {isRetrying
                  ? t.businessRegistration?.retrying || 'Retrying...'
                  : t.businessRegistration?.retryAnalysis || 'Retry Analysis'}
              </Button>
            )}
            {status === 'ready' && (
              <Button
                variant="ghost"
                size="sm"
                onClick={handleRetry}
                isLoading={isRetrying}
                leftIcon={<RefreshCw className="w-3.5 h-3.5" />}
              >
                {t.businessRegistration?.reanalyze || 'Re-analyze'}
              </Button>
            )}
          </div>
        </div>

        {status === 'analyzing' && (
          <p className="text-xs text-foreground-secondary leading-relaxed">
            {t.businessRegistration?.analyzingDesc ||
              'Running AI business analysis in the background to generate your ICP, buyer personas, and value propositions...'}
          </p>
        )}

        {status === 'failed' && (
          <p className="text-xs text-red-500 dark:text-red-400 leading-relaxed">
            {business.analysis_error ||
              t.businessRegistration?.failedDesc ||
              'AI business analysis could not be completed right now. Your business is saved and you can retry anytime.'}
          </p>
        )}

        {status === 'ready' && analysis && (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 pt-1 text-xs">
            <div className="p-3 rounded-lg bg-surface-0 border border-border-subtle space-y-1.5">
              <div className="text-[10px] font-mono uppercase text-foreground-secondary font-semibold">
                {t.businessRegistration?.idealCustomerLabel || 'Ideal Customer Profile'}
              </div>
              <p className="text-foreground-secondary leading-relaxed">
                {[
                  analysis.icp?.industries?.join(', '),
                  analysis.icp?.company_size,
                  analysis.icp?.geography,
                ]
                  .filter(Boolean)
                  .join(' · ') ||
                  analysis.icp?.reasoning ||
                  analysis.reasoning ||
                  '—'}
              </p>
            </div>

            <div className="p-3 rounded-lg bg-surface-0 border border-border-subtle space-y-1.5">
              <div className="text-[10px] font-mono uppercase text-foreground-secondary font-semibold">
                {t.businessRegistration?.buyerPersonasLabel || 'Buyer Personas'}
              </div>
              <ul className="space-y-1 text-foreground-secondary">
                {(analysis.buyer_personas || []).slice(0, 3).map((p, idx) => (
                  <li key={idx} className="truncate">
                    • <strong className="text-foreground">{p.role}</strong>
                    {p.decision_authority && p.decision_authority !== 'UNKNOWN'
                      ? ` (${p.decision_authority})`
                      : ''}
                  </li>
                ))}
              </ul>
            </div>

            <div className="p-3 rounded-lg bg-surface-0 border border-border-subtle space-y-1.5">
              <div className="text-[10px] font-mono uppercase text-foreground-secondary font-semibold">
                {t.businessRegistration?.valuePropsLabel || 'Value Propositions'}
              </div>
              <ul className="space-y-1 text-foreground-secondary">
                {(analysis.value_propositions || []).slice(0, 3).map((vp, idx) => (
                  <li key={idx} className="line-clamp-2">
                    • <strong className="text-foreground">{vp.proposed_value || vp.business_outcome || vp.customer_problem}</strong>
                  </li>
                ))}
              </ul>
            </div>

            {(analysis.positive_buying_signals || []).length > 0 && (
              <div className="p-3 rounded-lg bg-surface-0 border border-border-subtle space-y-1.5">
                <div className="text-[10px] font-mono uppercase text-foreground-secondary font-semibold">
                  {t.businessRegistration?.buyingSignalsLabel || 'Buying Signals'}
                </div>
                <ul className="space-y-1 text-foreground-secondary">
                  {(analysis.positive_buying_signals || []).slice(0, 3).map((sig, idx) => (
                    <li key={idx} className="line-clamp-1">• {sig.signal}</li>
                  ))}
                </ul>
              </div>
            )}

            {(analysis.customer_pain_points || []).length > 0 && (
              <div className="p-3 rounded-lg bg-surface-0 border border-border-subtle space-y-1.5">
                <div className="text-[10px] font-mono uppercase text-foreground-secondary font-semibold">
                  {t.businessRegistration?.painPointsLabel || 'Customer Pain Points'}
                </div>
                <ul className="space-y-1 text-foreground-secondary">
                  {(analysis.customer_pain_points || []).slice(0, 3).map((pp, idx) => (
                    <li key={idx} className="line-clamp-1">• {pp.pain_point}</li>
                  ))}
                </ul>
              </div>
            )}

            {(analysis.recommended_discovery_questions || []).length > 0 && (
              <div className="p-3 rounded-lg bg-surface-0 border border-border-subtle space-y-1.5">
                <div className="text-[10px] font-mono uppercase text-foreground-secondary font-semibold">
                  {t.businessRegistration?.discoveryQuestionsLabel || 'Discovery Questions'}
                </div>
                <ul className="space-y-1 text-foreground-secondary">
                  {(analysis.recommended_discovery_questions || []).slice(0, 2).map((q, idx) => (
                    <li key={idx} className="line-clamp-2">• {q.question}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
});
