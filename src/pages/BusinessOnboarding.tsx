import React, { useState, useEffect } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  ArrowLeft,
  ArrowRight,
  Sparkles,
  Zap,
  ShieldCheck,
  RotateCcw,
} from 'lucide-react';
import { toast } from 'sonner';
import {
  OnboardingFormData,
  OnboardingStepId,
  VoiceLanguage,
} from '../types/onboarding';
import {
  initialOnboardingData,
  sampleB2BProfileData,
} from '../data/mockOnboarding';
import { OnboardingProgress } from '../components/onboarding/OnboardingProgress';
import { Step1BusinessBasics } from '../components/onboarding/Step1BusinessBasics';
import { Step2ProductsServices } from '../components/onboarding/Step2ProductsServices';
import { Step3IdealCustomer } from '../components/onboarding/Step3IdealCustomer';
import { Step4TargetMarket } from '../components/onboarding/Step4TargetMarket';
import { Step5SalesPreferences } from '../components/onboarding/Step5SalesPreferences';
import { Step6Documents } from '../components/onboarding/Step6Documents';
import { Step9Review } from '../components/onboarding/Step9Review';
import { Button } from '../components/ui/Button';
import { useAuth } from '../context/AuthContext';
import { useBusiness } from '../context/BusinessContext';
import { useI18n } from '../i18n/i18nContext';
import { ApiRequestError } from '../services/businessService';
import { BusinessCreatePayload } from '../types/business';

const STORAGE_KEY_BASE = 'vidur_onboarding_draft_v1';

export interface ComplianceCheckResult {
  status: 'auto-approved' | 'needs-review' | 'rejected';
  isRegulated: boolean;
  inconclusive: boolean;
  category: string;
  reason: string;
  blockedCalling: boolean;
}

export function complianceCheck(productName: string, description: string): ComplianceCheckResult {
  const text = `${productName} ${description}`.toLowerCase();

  const prohibitedKeywords = [
    'payday loan', 'get rich quick', 'pyramid scheme', 'multilevel marketing', 'unlicensed gambling'
  ];

  const regulatedKeywords = [
    'financial investment', 'investment advisory', 'financial advisory', 'wealth management',
    'stock trading', 'crypto', 'telehealth', 'medical prescription', 'legal claims', 'mortgage broker'
  ];

  if (prohibitedKeywords.some((k) => text.includes(k))) {
    return {
      status: 'rejected',
      isRegulated: true,
      inconclusive: false,
      category: 'Prohibited Offering',
      reason: 'Product violates platform safety policies and cannot be dialed by AI.',
      blockedCalling: true,
    };
  }

  if (regulatedKeywords.some((k) => text.includes(k))) {
    return {
      status: 'needs-review',
      isRegulated: true,
      inconclusive: true,
      category: 'Regulated Financial / Healthcare / Legal Offering',
      reason: 'Regulated offering requires compliance certification & Admin queue approval before AI dialing.',
      blockedCalling: true,
    };
  }

  return {
    status: 'auto-approved',
    isRegulated: false,
    inconclusive: false,
    category: 'B2B Software & Professional Services',
    reason: 'Standard commercial offering passed automated compliance validation.',
    blockedCalling: false,
  };
}

function mapVoiceLangToName(code: VoiceLanguage): string {
  if (code.startsWith('hi')) return 'Hindi';
  if (code.startsWith('gu')) return 'Gujarati';
  if (code.startsWith('mr')) return 'Marathi';
  return 'English';
}

export const BusinessOnboarding: React.FC = () => {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { user } = useAuth();
  const { registerBusiness } = useBusiness();
  const { t } = useI18n();

  const storageKey = user?.user_id ? `${STORAGE_KEY_BASE}_${user.user_id}` : STORAGE_KEY_BASE;
  const initialCompanyName = searchParams.get('company')?.trim() || '';

  const [formData, setFormData] = useState<OnboardingFormData>(() => {
    try {
      const saved = localStorage.getItem(storageKey);
      if (saved) {
        const parsed = JSON.parse(saved) as OnboardingFormData;
        if (initialCompanyName && !parsed.business?.name) {
          return {
            ...parsed,
            business: { ...parsed.business, name: initialCompanyName },
          };
        }
        return parsed;
      }
    } catch {
      // Fallback on corrupt storage
    }
    return initialCompanyName
      ? {
          ...initialOnboardingData,
          business: { ...initialOnboardingData.business, name: initialCompanyName },
        }
      : initialOnboardingData;
  });

  const [currentStep, setCurrentStep] = useState<OnboardingStepId>(1);
  const [maxStepReached, setMaxStepReached] = useState<OnboardingStepId>(1);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [mobilePreviewOpen, setMobilePreviewOpen] = useState(false);
  const [isLaunching, setIsLaunching] = useState(false);

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }, [currentStep]);

  useEffect(() => {
    try {
      localStorage.setItem(storageKey, JSON.stringify(formData));
    } catch {
      // ignore storage quota errors
    }
  }, [formData, storageKey]);

  useEffect(() => {
    if (currentStep > maxStepReached) {
      setMaxStepReached(currentStep);
    }
  }, [currentStep, maxStepReached]);

  const handleLoadSample = () => {
    setFormData(sampleB2BProfileData);
    setErrors({});
    setSubmitError(null);
  };

  const handleResetForm = () => {
    setFormData(initialOnboardingData);
    setCurrentStep(1);
    setMaxStepReached(1);
    setErrors({});
    setSubmitError(null);
    localStorage.removeItem(storageKey);
  };

  const validateCurrentStep = (): boolean => {
    const errs: Record<string, string> = {};

    if (currentStep === 1) {
      if (!formData.business.name.trim()) errs.name = 'Business name is required.';
      if (!formData.business.website.trim()) {
        errs.website = 'Website URL is required.';
      } else if (!/^https?:\/\/.+/i.test(formData.business.website.trim())) {
        errs.website = 'Enter a valid URL starting with http:// or https://';
      }
      if (!formData.business.industry.trim()) errs.industry = 'Please select your industry.';
      if (!formData.business.location.trim()) errs.location = 'Headquarters location is required.';
      if (
        formData.business.contactEmail &&
        formData.business.contactEmail.trim() &&
        !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(formData.business.contactEmail.trim())
      ) {
        errs.contactEmail = 'Enter a valid contact email address.';
      }
      if (
        formData.business.contactPhone &&
        formData.business.contactPhone.trim() &&
        !/^[+\d\s().-]{7,25}$/.test(formData.business.contactPhone.trim())
      ) {
        errs.contactPhone = 'Enter a valid contact phone number.';
      }
      if (formData.business.operatingRegions.length === 0) {
        errs.operatingRegions = 'Select at least one operating region.';
      }
      if (!formData.business.description.trim()) {
        errs.description = 'Executive description is required.';
      }
    } else if (currentStep === 2) {
      if (formData.offerings.length === 0) {
        errs.offerings = 'Please add at least one product or service offering.';
      } else {
        formData.offerings.forEach((off, idx) => {
          if (!off.name.trim()) errs[`offering_${idx}_name`] = 'Offering name is required.';
          if (!off.customerProblem.trim())
            errs[`offering_${idx}_problem`] = 'Customer problem is required.';
          if (!off.usp.trim()) errs[`offering_${idx}_usp`] = 'USP is required.';
        });
      }
    } else if (currentStep === 3) {
      if (formData.idealCustomer.companySizes.length === 0) {
        errs.companySizes = 'Select at least one company size tier.';
      }
      if (formData.idealCustomer.roles.length === 0) {
        errs.roles = 'Specify at least one target decision-maker role.';
      }
      if (formData.idealCustomer.painPoints.length === 0) {
        errs.painPoints = 'Provide at least one customer pain point.';
      }
      if (formData.idealCustomer.buyingTriggers.length === 0) {
        errs.buyingTriggers = 'Select at least one high-momentum buying trigger.';
      }
    } else if (currentStep === 4) {
      if (formData.targetMarket.industries.length === 0) {
        errs.industries = 'Select at least one target industry.';
      }
      if (formData.targetMarket.regions.length === 0) {
        errs.regions = 'Select at least one target geography.';
      }
    }

    setErrors(errs);
    return Object.keys(errs).length === 0;
  };

  const handleNext = () => {
    setSubmitError(null);
    if (!validateCurrentStep()) return;

    if (currentStep < 7) {
      setCurrentStep((prev) => (prev + 1) as OnboardingStepId);
    }
  };

  const handleBack = () => {
    setSubmitError(null);
    if (currentStep > 1) {
      setCurrentStep((prev) => (prev - 1) as OnboardingStepId);
    }
  };

  const handleJumpToStep = (step: OnboardingStepId) => {
    if (step <= maxStepReached || step <= currentStep) {
      setCurrentStep(step);
    }
  };

  const buildPayload = (): BusinessCreatePayload => {
    const selectedLangCodes: VoiceLanguage[] = [
      formData.salesPreferences.primaryLanguage,
      ...formData.salesPreferences.supportedLanguages,
    ];
    const languageNames = Array.from(new Set(selectedLangCodes.map(mapVoiceLangToName)));

    const docSummary =
      formData.documents.length > 0
        ? `\n\nAttached Collateral: ${formData.documents.map((d) => d.name).join(', ')}`
        : '';
    const notesCombined = `${(formData.additionalContext || '').trim()}${docSummary}`.trim();

    return {
      name: formData.business.name.trim(),
      industry: formData.business.industry.trim() || null,
      description: formData.business.description.trim() || null,
      website: formData.business.website.trim() || null,
      location: formData.business.location.trim() || null,
      contact_email: formData.business.contactEmail?.trim() || null,
      contact_phone: formData.business.contactPhone?.trim() || null,
      company_size: formData.business.companySize || null,
      operating_regions: formData.business.operatingRegions,
      products_services: formData.offerings.map((off) => ({
        id: off.id,
        name: off.name.trim(),
        type: off.type,
        description: off.description.trim() || null,
        customer_problem: off.customerProblem.trim() || null,
        usp: off.usp.trim() || null,
        pricing_model: off.pricingModel,
        price_range: off.priceRange?.trim() || null,
      })),
      pricing_model: formData.offerings[0]?.pricingModel || null,
      ideal_customer: {
        company_sizes: formData.idealCustomer.companySizes,
        industries: formData.targetMarket.industries.length
          ? formData.targetMarket.industries
          : formData.idealCustomer.industries,
        buyer_personas: formData.idealCustomer.roles,
        target_regions: formData.targetMarket.regions.length
          ? formData.targetMarket.regions
          : formData.idealCustomer.locations,
        locations: formData.idealCustomer.locations,
        pain_points: formData.idealCustomer.painPoints,
        buying_triggers: formData.idealCustomer.buyingTriggers,
      },
      sales_preferences: {
        tone: formData.salesPreferences.agentDemeanor,
        languages: languageNames,
        primary_language: formData.salesPreferences.primaryLanguage,
        calling_preference: formData.salesPreferences.callingPreference,
        follow_up_preference: formData.salesPreferences.followUpPreference,
        business_hours_start: formData.salesPreferences.businessHoursStart,
        business_hours_end: formData.salesPreferences.businessHoursEnd,
        timezone: formData.salesPreferences.timezone,
      },
      additional_context: notesCombined || null,
    };
  };

  const handleConfirmAndLaunch = async () => {
    if (isLaunching) return;
    setSubmitError(null);
    setIsLaunching(true);

    try {
      const payload = buildPayload();
      await registerBusiness(payload);
      try {
        localStorage.removeItem(storageKey);
      } catch {
        // ignore
      }
      toast.success(
        `${payload.name} registered! AI business analysis is running in the background.`
      );
      navigate('/dashboard', { replace: true });
    } catch (err: unknown) {
      const apiErr = err as ApiRequestError;
      if (apiErr?.status === 409) {
        const msg =
          apiErr.message ||
          t.businessRegistration?.duplicateNameError ||
          'You already have a business with this name. Choose a different name.';
        setSubmitError(msg);
        setErrors((prev) => ({ ...prev, name: msg }));
        toast.error(msg);
      } else {
        const msg =
          apiErr?.message ||
          t.businessRegistration?.saveErrorFallback ||
          'Could not register business. Your entered details have been preserved.';
        setSubmitError(msg);
        toast.error(msg);
      }
    } finally {
      setIsLaunching(false);
    }
  };

  const currentOffering = formData.offerings[0];
  const primaryRole = formData.idealCustomer.roles[0] || 'Operations Leader';
  const primaryTrigger =
    formData.idealCustomer.buyingTriggers[0] || 'Facility expansion or leadership change';

  return (
    <div className="max-w-7xl mx-auto space-y-6 pb-12 select-none">
      {/* Top Application Context Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border-subtle pb-4">
        <div className="space-y-0.5">
          <div className="flex items-center gap-2">
            <span className="font-mono text-primary font-bold text-xs uppercase tracking-wider">
              {t.businessRegistration?.eyebrow || 'VIDUR AUTONOMOUS SALES PLATFORM'}
            </span>
            <span>·</span>
            <span className="text-xs text-foreground-tertiary">
              {t.businessRegistration?.wizardSubtitle || 'Business Registration & AI Calibration'}
            </span>
          </div>
          <h1 className="text-h2 font-bold text-foreground tracking-tight">
            {t.businessRegistration?.title || 'Register Your Business'}
          </h1>
        </div>

        {/* Action Shortcuts */}
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleLoadSample}
            className="text-xs px-2.5 py-1 rounded-md bg-surface-1 text-foreground-secondary hover:text-foreground border border-border-subtle hover:border-border-default transition-colors flex items-center gap-1.5"
            title={t.businessRegistration?.loadSample || 'Load Sample Profile'}
          >
            <Sparkles className="w-3.5 h-3.5 text-signal-high" />
            <span>{t.businessRegistration?.loadSample || 'Load Sample Profile'}</span>
          </button>
          <button
            type="button"
            onClick={handleResetForm}
            className="text-xs p-1.5 rounded-md text-foreground-tertiary hover:text-signal-urgent hover:bg-surface-elevated transition-colors"
            title={t.businessRegistration?.resetForm || 'Reset form'}
          >
            <RotateCcw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Persistent Linear Progress Indicator */}
      <OnboardingProgress
        currentStep={currentStep}
        maxStepReached={maxStepReached}
        onSelectStep={handleJumpToStep}
      />

      {/* Asymmetrical Layout Shell */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left Column: Form Workbench (Step Viewport) */}
        <div
          className={`${
            currentStep === 7 ? 'lg:col-span-12' : 'lg:col-span-8'
          } p-6 bg-surface-0 border border-border-default rounded-xl shadow-xs space-y-6`}
        >
          {/* Mobile Collapsible Live Calibration Bar (< 1024px) */}
          {currentStep <= 6 && (
            <div className="lg:hidden p-3 bg-surface-1 rounded-xl border border-border-default space-y-2">
              <button
                type="button"
                onClick={() => setMobilePreviewOpen((prev) => !prev)}
                className="w-full flex items-center justify-between text-xs text-foreground font-semibold"
              >
                <div className="flex items-center gap-2">
                  <div className="w-2 h-2 rounded-full bg-signal-high animate-pulse" />
                  <span>Live Agent Calibration ({formData.business.name || 'Your Agent'})</span>
                </div>
                <span className="text-[11px] text-primary font-mono font-normal">
                  {mobilePreviewOpen ? 'Hide ▲' : 'Peek ▼'}
                </span>
              </button>

              {mobilePreviewOpen && (
                <div className="pt-2 border-t border-border-subtle space-y-2 text-xs">
                  <div className="p-2.5 rounded bg-surface-elevated/70 border border-border-subtle italic text-[11px] text-foreground-secondary leading-relaxed">
                    "{formData.business.name ? `Hi David, calling from ${formData.business.name}. ` : 'Hi David, '}
                    Saw you're scaling operations at {formData.targetMarket.industries[0] || 'your facility'}..."
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-[11px] text-foreground-tertiary">
                    <div>Persona: <strong className="text-foreground">{primaryRole}</strong></div>
                    <div>Dialect: <strong className="text-primary font-mono">{formData.salesPreferences.primaryLanguage}</strong></div>
                  </div>
                </div>
              )}
            </div>
          )}

          {currentStep === 1 && (
            <Step1BusinessBasics
              data={formData.business}
              onChange={(up) => {
                setSubmitError(null);
                setFormData((prev) => ({ ...prev, business: { ...prev.business, ...up } }));
              }}
              errors={errors}
            />
          )}

          {currentStep === 2 && (
            <Step2ProductsServices
              offerings={formData.offerings}
              onChange={(offerings) => setFormData((prev) => ({ ...prev, offerings }))}
              errors={errors}
            />
          )}

          {currentStep === 3 && (
            <Step3IdealCustomer
              data={formData.idealCustomer}
              onChange={(up) =>
                setFormData((prev) => ({
                  ...prev,
                  idealCustomer: { ...prev.idealCustomer, ...up },
                }))
              }
              errors={errors}
            />
          )}

          {currentStep === 4 && (
            <Step4TargetMarket
              data={formData.targetMarket}
              onChange={(up) =>
                setFormData((prev) => ({
                  ...prev,
                  targetMarket: { ...prev.targetMarket, ...up },
                }))
              }
              errors={errors}
            />
          )}

          {currentStep === 5 && (
            <Step5SalesPreferences
              data={formData.salesPreferences}
              onChange={(up) =>
                setFormData((prev) => ({
                  ...prev,
                  salesPreferences: { ...prev.salesPreferences, ...up },
                }))
              }
              errors={errors}
            />
          )}

          {currentStep === 6 && (
            <Step6Documents
              documents={formData.documents}
              onChange={(documents) => setFormData((prev) => ({ ...prev, documents }))}
              additionalContext={formData.additionalContext || ''}
              onAdditionalContextChange={(additionalContext) =>
                setFormData((prev) => ({ ...prev, additionalContext }))
              }
              errors={errors}
            />
          )}

          {currentStep === 7 && (
            <Step9Review
              formData={formData}
              onEditStep={handleJumpToStep}
              onConfirmAndLaunch={handleConfirmAndLaunch}
              isLaunching={isLaunching}
              submitError={submitError}
            />
          )}

          {/* Form Step Navigation Footer (Steps 1 through 6) */}
          {currentStep <= 6 && (
            <div className="pt-6 border-t border-border-subtle flex items-center justify-between gap-3">
              <Button
                variant="secondary"
                size="md"
                disabled={currentStep === 1}
                onClick={handleBack}
                leftIcon={<ArrowLeft className="w-4 h-4" />}
              >
                {t.businessRegistration?.back || 'Back'}
              </Button>

              <div className="flex items-center gap-3">
                <span className="text-[11px] font-mono text-foreground-tertiary hidden sm:inline-block">
                  {t.businessRegistration?.autoSavedHint || 'Draft saved locally so your input is preserved'}
                </span>

                <Button
                  variant="primary"
                  size="md"
                  onClick={handleNext}
                  rightIcon={<ArrowRight className="w-4 h-4" />}
                >
                  {currentStep === 6
                    ? t.businessRegistration?.reviewStepCta || 'Review & Register'
                    : t.businessRegistration?.saveContinue || 'Save & Continue'}
                </Button>
              </div>
            </div>
          )}
        </div>

        {/* Right Column: Sticky Live Agent Calibration Preview (Steps 1 to 6) */}
        {currentStep <= 6 && (
          <aside className="lg:col-span-4 space-y-4 sticky top-6">
            <div className="p-5 bg-surface-0 border border-border-default rounded-xl space-y-4 shadow-xs">
              <div className="flex items-center justify-between border-b border-border-subtle pb-3">
                <div className="flex items-center gap-2">
                  <div className="w-2 h-2 rounded-full bg-signal-high animate-pulse" />
                  <span className="text-body font-bold text-foreground">Live Agent Calibration</span>
                </div>
                <span className="font-mono text-[10px] text-primary uppercase font-bold bg-primary-muted px-2 py-0.5 rounded border border-primary/30">
                  Real-Time
                </span>
              </div>

              <div className="space-y-1.5 p-3 rounded-lg bg-surface-1 border border-border-subtle text-xs">
                <div className="text-[10px] font-mono uppercase text-foreground-tertiary flex items-center gap-1">
                  <Zap className="w-3 h-3 text-signal-high" />
                  <span>Synthesized Voice Opening Hook</span>
                </div>
                <p className="text-caption text-foreground-secondary leading-relaxed italic">
                  "{formData.business.name ? `Hi David, calling from ${formData.business.name}. ` : 'Hi David, '}
                  Saw you're scaling operations at {formData.targetMarket.industries[0] || 'your facility'}. Are you still handling{' '}
                  {currentOffering?.customerProblem ? currentOffering.customerProblem.toLowerCase() : 'manual workflows'} internally?"
                </p>
              </div>

              <div className="space-y-2 text-xs">
                <div className="text-[10px] font-mono uppercase text-foreground-tertiary">
                  Target Account Archetype
                </div>
                <div className="space-y-1">
                  <div className="flex justify-between">
                    <span className="text-foreground-tertiary">Target Persona:</span>
                    <span className="font-semibold text-foreground truncate max-w-[150px]">
                      {primaryRole}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-foreground-tertiary">Primary Trigger:</span>
                    <span className="text-signal-high font-medium truncate max-w-[150px]">
                      {primaryTrigger}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-foreground-tertiary">Dialing Dialect:</span>
                    <span className="font-mono text-primary font-semibold">
                      {formData.salesPreferences.primaryLanguage}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-foreground-tertiary">Collateral Indexed:</span>
                    <span className="text-foreground font-mono">
                      {formData.documents.length} Files Ready
                    </span>
                  </div>
                </div>
              </div>

              <div className="p-3 bg-surface-1/60 rounded-lg border border-border-subtle flex items-center gap-2.5 text-xs text-foreground-secondary">
                <ShieldCheck className="w-4 h-4 text-signal-qualified shrink-0" />
                <span>
                  Complete steps 1–6 to register your business and start background AI analysis.
                </span>
              </div>
            </div>
          </aside>
        )}
      </div>
    </div>
  );
};

export default BusinessOnboarding;
