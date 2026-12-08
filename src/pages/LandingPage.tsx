import React, { Suspense, lazy, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AnimatedFeatureCarousel,
  HoverGlowButton,
  AnimatedCardDiagram,
  SpotlightCursor,
  AnimatedTabs,
  AnimatedContentReveal,
} from '../components/ui/21st';
import { VidurCrowdHero } from '../components/landing/VidurCrowdHero';
import { Bot, ArrowRight, PhoneCall, Sparkles, CheckCircle2 } from 'lucide-react';
import { useI18n } from '../i18n/i18nContext';
import { LanguageSelector } from '../components/ui/LanguageSelector';
import { useAuth } from '../context/AuthContext';
import { BrandLogo } from '../components/ui/BrandLogo';

const CurtainIntro = lazy(() =>
  import('../components/intro/CurtainIntro').then((m) => ({ default: m.CurtainIntro }))
);

class IntroFallbackBoundary extends React.Component<
  { onFail: () => void; children: React.ReactNode },
  { failed: boolean }
> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(err: Error) {
    console.warn('[CurtainIntro] Skipping intro after load/runtime error:', err);
    this.props.onFail();
  }
  render() {
    return this.state.failed ? null : this.props.children;
  }
}

// Resets automatically on browser refresh, while avoiding re-blocking SPA back navigation.
let introCompletedInSession = false;

export const LandingPage: React.FC = () => {
  const navigate = useNavigate();
  const { t } = useI18n();
  const { isAuthenticated } = useAuth();
  const [activeTab, setActiveTab] = useState('discovery');
  const [showIntro, setShowIntro] = useState(() => !introCompletedInSession);

  const handleIntroComplete = () => {
    introCompletedInSession = true;
    setShowIntro(false);
  };

  const handleLaunchWorkstation = (targetPath = '/dashboard') => {
    if (isAuthenticated) {
      navigate(targetPath);
    } else {
      navigate(`/login?redirect=${encodeURIComponent(targetPath)}`);
    }
  };

  return (
    <div className="min-h-screen bg-app text-foreground relative overflow-x-clip select-none">
      {showIntro && (
        <IntroFallbackBoundary onFail={handleIntroComplete}>
          <Suspense
            fallback={<div className="fixed inset-0 z-50 bg-white" aria-hidden="true" />}
          >
            <CurtainIntro onComplete={handleIntroComplete} />
          </Suspense>
        </IntroFallbackBoundary>
      )}

      <div aria-hidden={showIntro}>
      {/* Background Spotlight Beam */}
      <SpotlightCursor />

      {/* TOP MARKETING BAR */}
      <header className="border-b border-border-subtle bg-surface-0/80 backdrop-blur-md sticky top-0 z-40 px-4 sm:px-6 py-3 sm:py-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 sm:gap-3 cursor-pointer shrink-0" onClick={() => handleLaunchWorkstation('/dashboard')}>
          <BrandLogo
            variant="full"
            eager
            sizes="(max-width: 640px) 120px, 160px"
            pictureClassName="inline-flex items-center shrink-0 dark:bg-white/95 dark:px-2.5 dark:py-1 dark:rounded-xl"
            className="h-9 sm:h-10 w-auto object-contain"
          />
          <span className="hidden sm:inline-flex text-[9px] sm:text-[10px] bg-primary-muted text-primary font-semibold font-mono px-2 py-0.5 rounded border border-primary/30">
            PRO 3.0
          </span>
        </div>

        <div className="flex items-center gap-2 sm:gap-3">
          <LanguageSelector variant="minimal" />
          <HoverGlowButton
            type="button"
            onClick={() => navigate('/register')}
            className="px-3 sm:px-4 py-1.5 sm:py-2 text-[11px] sm:text-xs font-semibold rounded-xl border border-border-default bg-surface-1 hover:bg-surface-elevated text-foreground"
          >
            {t.landing?.registerBusiness || 'Register Your Business'}
          </HoverGlowButton>
          <HoverGlowButton
            onClick={() => handleLaunchWorkstation('/dashboard')}
            className="px-3 sm:px-4 py-1.5 sm:py-2 text-[11px] sm:text-xs text-primary-foreground bg-primary hover:bg-primary-hover rounded-xl font-semibold shadow-sm"
          >
            <span className="hidden sm:inline">Launch Workstation</span>
            <span className="sm:hidden">Launch</span>
            <ArrowRight className="w-3.5 h-3.5 sm:w-4 sm:h-4" />
          </HoverGlowButton>
        </div>
      </header>

      {/* HERO SECTION */}
      <VidurCrowdHero
        onExploreDashboard={() => handleLaunchWorkstation('/dashboard')}
        onRegisterBusiness={() => navigate('/register')}
      />

      {/* FEATURE INTERACTIVE TABS - Now below fold for clean hero */}
      <section className="py-16 sm:py-20 px-4 sm:px-6 max-w-5xl mx-auto border-t border-border-subtle/60">
        <AnimatedContentReveal direction="up">
          <div className="text-center mb-8 sm:mb-10 space-y-2">
            <h3 className="text-xl sm:text-2xl font-bold text-foreground">{t.landing.interactiveCapabilities}</h3>
            <p className="text-xs sm:text-sm text-foreground-secondary max-w-xl mx-auto">
              Explore our core capabilities powering autonomous B2B sales
            </p>
          </div>
          <AnimatedTabs
            activeTab={activeTab}
            onChange={setActiveTab}
            tabs={[
              {
                id: 'discovery',
                label: t.landing.capabilities.discovery.title,
                content: (
                  <div className="p-5 sm:p-7 rounded-2xl bg-surface-0 border border-icyBlue/30 text-left space-y-3">
                    <h4 className="text-sm sm:text-base font-bold text-foreground flex items-center gap-2">
                      <CheckCircle2 className="w-4 h-4 sm:w-5 sm:h-5 text-icyBlue" /> {t.landing.capabilities.discovery.heading}
                    </h4>
                    <p className="text-xs sm:text-sm text-foreground-secondary leading-relaxed">
                      {t.landing.capabilities.discovery.description}
                    </p>
                  </div>
                ),
              },
              {
                id: 'calling',
                label: t.landing.capabilities.calling.title,
                content: (
                  <div className="p-5 sm:p-7 rounded-2xl bg-surface-0 border border-pastelPetal/30 text-left space-y-3">
                    <h4 className="text-sm sm:text-base font-bold text-foreground flex items-center gap-2">
                      <PhoneCall className="w-4 h-4 sm:w-5 sm:h-5 text-pastelPetal" /> {t.landing.capabilities.calling.heading}
                    </h4>
                    <p className="text-xs sm:text-sm text-foreground-secondary leading-relaxed">
                      {t.landing.capabilities.calling.description}
                    </p>
                  </div>
                ),
              },
              {
                id: 'intelligence',
                label: t.landing.capabilities.intelligence.title,
                content: (
                  <div className="p-5 sm:p-7 rounded-2xl bg-surface-0 border border-skyBlue/30 text-left space-y-3">
                    <h4 className="text-sm sm:text-base font-bold text-foreground flex items-center gap-2">
                      <Sparkles className="w-4 h-4 sm:w-5 sm:h-5 text-skyBlue" /> {t.landing.capabilities.intelligence.heading}
                    </h4>
                    <p className="text-xs sm:text-sm text-foreground-secondary leading-relaxed">
                      {t.landing.capabilities.intelligence.description}
                    </p>
                  </div>
                ),
              },
            ]}
          />
        </AnimatedContentReveal>
      </section>

      {/* AUTONOMOUS SALES LOOP WORKFLOW */}
      <section className="py-16 sm:py-20 px-4 sm:px-6 max-w-7xl mx-auto border-t border-border-subtle/60">
        <AnimatedContentReveal direction="up">
          <div className="text-center mb-10 sm:mb-14 space-y-2 sm:space-y-3">
            <h2 className="text-xl sm:text-2xl lg:text-3xl font-bold text-foreground">{t.landing.workflow.title}</h2>
            <p className="text-xs sm:text-sm text-foreground-secondary max-w-2xl mx-auto">
              {t.landing.workflow.subtitle}
            </p>
          </div>

          <AnimatedCardDiagram className="max-w-5xl mx-auto shadow-2xl" />
        </AnimatedContentReveal>
      </section>

      {/* FEATURE CAROUSEL SHOWCASE */}
      <section className="py-16 sm:py-20 px-4 sm:px-6 max-w-7xl mx-auto border-t border-border-subtle/60">
        <AnimatedContentReveal direction="up">
          <div className="text-center mb-10 sm:mb-14 space-y-2 sm:space-y-3">
            <h2 className="text-xl sm:text-2xl lg:text-3xl font-bold text-foreground">{t.landing.features.title}</h2>
            <p className="text-xs sm:text-sm text-foreground-secondary max-w-2xl mx-auto">
              {t.landing.features.subtitle}
            </p>
          </div>

          <AnimatedFeatureCarousel className="max-w-5xl mx-auto" />
        </AnimatedContentReveal>
      </section>

      {/* CTA FOOTER STRIP */}
      <footer className="py-8 sm:py-12 px-4 sm:px-6 border-t border-border-subtle bg-surface-0 text-center space-y-4">
        <div className="text-xs font-mono text-foreground-secondary">
          VIDUR AI SALES PLATFORM
        </div>
        <div className="flex flex-wrap justify-center gap-3 sm:gap-4 text-xs text-foreground-secondary">
          <button onClick={() => handleLaunchWorkstation('/dashboard')} className="hover:text-foreground transition-colors">
            {t.navigation.dashboard}
          </button>
          <span>•</span>
          <button onClick={() => handleLaunchWorkstation('/leads/discover')} className="hover:text-foreground transition-colors">
            {t.navigation.leads}
          </button>
          <span>•</span>
          <button onClick={() => handleLaunchWorkstation('/calls')} className="hover:text-foreground transition-colors">
            {t.navigation.calls}
          </button>
          <span>•</span>
          <button onClick={() => handleLaunchWorkstation('/analytics')} className="hover:text-foreground transition-colors">
            {t.navigation.analytics}
          </button>
        </div>
      </footer>
      </div>
    </div>
  );
};

export default LandingPage;
