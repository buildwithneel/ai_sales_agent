import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { ArrowRight, CheckCircle2, PhoneCall, Radio } from 'lucide-react';
import { useTheme } from '../../context/ThemeContext';
import { useI18n } from '../../i18n/i18nContext';
import { useAuth } from '../../context/AuthContext';
import { buildCrowdSpecs, VIDUR_SIGNAL_BEATS } from './crowdHeroData';
import { CrowdProspectAvatar } from './CrowdProspectAvatar';

export interface VidurCrowdHeroProps {
  onExploreDashboard?: () => void;
  onRegisterBusiness?: () => void;
  className?: string;
}

type TrajectoryPhase = 'signal' | 'outreach' | 'outcome';

const BEAT_DURATION_MS = 5200;
const CROWD_DESKTOP_COUNT = 18;
const CROWD_TABLET_COUNT = 12;

export const VidurCrowdHero: React.FC<VidurCrowdHeroProps> = ({
  onExploreDashboard,
  onRegisterBusiness,
  className = '',
}) => {
  const navigate = useNavigate();
  const { theme } = useTheme();
  const { language, t } = useI18n();
  const { isAuthenticated } = useAuth();
  const prefersReducedMotion = useReducedMotion();

  const sectionRef = useRef<HTMLElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const beaconRef = useRef<HTMLDivElement>(null);
  const crowdItemRefs = useRef<(HTMLDivElement | null)[]>([]);
  const bubbleAnchorRef = useRef<HTMLDivElement>(null);

  const stageSizeRef = useRef({ width: 0, height: 0 });
  const crowdXRef = useRef<number[]>([]);
  const targetIndexRef = useRef<number>(4);
  const phaseRef = useRef<TrajectoryPhase>('signal');
  const beatIndexRef = useRef<number>(0);

  const [isInView, setIsInView] = useState(true);
  const [isTabVisible, setIsTabVisible] = useState(
    typeof document !== 'undefined' ? !document.hidden : true
  );
  const [isTabletViewport, setIsTabletViewport] = useState(false);
  const [isDesktopStageVisible, setIsDesktopStageVisible] = useState(true);

  const [beatIndex, setBeatIndex] = useState(0);
  const [phase, setPhase] = useState<TrajectoryPhase>('signal');
  const [typedLength, setTypedLength] = useState(0);

  const crowdCount = isTabletViewport ? CROWD_TABLET_COUNT : CROWD_DESKTOP_COUNT;
  const crowdSpecs = useMemo(() => buildCrowdSpecs(crowdCount), [crowdCount]);
  const activeBeat = VIDUR_SIGNAL_BEATS[beatIndex % VIDUR_SIGNAL_BEATS.length];

  const handlePrimaryCTA = useCallback(() => {
    if (onExploreDashboard) {
      onExploreDashboard();
      return;
    }
    if (isAuthenticated) {
      navigate('/dashboard');
    } else {
      navigate('/login?redirect=%2Fdashboard');
    }
  }, [isAuthenticated, navigate, onExploreDashboard]);

  const handleSecondaryCTA = useCallback(() => {
    if (onRegisterBusiness) {
      onRegisterBusiness();
      return;
    }
    navigate('/register');
  }, [navigate, onRegisterBusiness]);

  // Track responsive breakpoints (sm >= 640px for stage, lg >= 1024px for full crowd)
  useEffect(() => {
    if (typeof window === 'undefined') return;
    const smQuery = window.matchMedia('(min-width: 640px)');
    const lgQuery = window.matchMedia('(min-width: 1024px)');

    const syncBreakpoints = () => {
      setIsDesktopStageVisible(smQuery.matches);
      setIsTabletViewport(!lgQuery.matches);
    };

    syncBreakpoints();
    smQuery.addEventListener('change', syncBreakpoints);
    lgQuery.addEventListener('change', syncBreakpoints);
    return () => {
      smQuery.removeEventListener('change', syncBreakpoints);
      lgQuery.removeEventListener('change', syncBreakpoints);
    };
  }, []);

  // Pause animations when scrolled out of viewport
  useEffect(() => {
    const el = sectionRef.current;
    if (!el || typeof IntersectionObserver === 'undefined') return;

    const observer = new IntersectionObserver(
      (entries) => {
        const entry = entries[0];
        if (entry) setIsInView(entry.isIntersecting);
      },
      { threshold: 0.05 }
    );

    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  // Pause animations when browser tab is backgrounded
  useEffect(() => {
    if (typeof document === 'undefined') return;
    const handleVisibility = () => setIsTabVisible(!document.hidden);
    document.addEventListener('visibilitychange', handleVisibility);
    return () => document.removeEventListener('visibilitychange', handleVisibility);
  }, []);

  // Typewriter effect for AI Reasoning / Opening Hook pill
  useEffect(() => {
    const fullLength = activeBeat.reasoningPrimary.length;
    if (prefersReducedMotion || !isInView || !isTabVisible) {
      setTypedLength(fullLength);
      return;
    }

    setTypedLength(0);
    const intervalId = window.setInterval(() => {
      setTypedLength((prev) => {
        if (prev >= fullLength) {
          window.clearInterval(intervalId);
          return prev;
        }
        return prev + 1;
      });
    }, 22);

    return () => window.clearInterval(intervalId);
  }, [activeBeat.reasoningPrimary, beatIndex, isInView, isTabVisible, prefersReducedMotion]);

  // Draw the trajectory, acoustic pulse, and target reticle onto Canvas 2D
  const drawCanvasFrame = useCallback(
    (progress: number, timeSec: number) => {
      const canvas = canvasRef.current;
      const stage = stageRef.current;
      if (!canvas || !stage) return;

      const ctx = canvas.getContext('2d');
      if (!ctx) return;

      const { width, height } = stageSizeRef.current;
      if (width <= 0 || height <= 0) return;

      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);

      const isDark = theme === 'dark';
      const primaryRgb = isDark ? '205, 180, 219' : '155, 126, 173';
      const accentRgb = isDark ? '189, 224, 254' : '135, 206, 235';
      const successRgb = isDark ? '16, 185, 129' : '5, 150, 105';
      const signalRgb = isDark ? '255, 175, 204' : '230, 137, 172';

      // Beacon origin point
      let originX = width * 0.5;
      let originY = 44;
      if (beaconRef.current) {
        const stageRect = stage.getBoundingClientRect();
        const beaconRect = beaconRef.current.getBoundingClientRect();
        originX = beaconRect.left - stageRect.left + beaconRect.width / 2;
        originY = beaconRect.top - stageRect.top + beaconRect.height / 2;
      }

      // Active prospect target coordinates
      const targetIdx = targetIndexRef.current;
      const rawTargetX = crowdXRef.current[targetIdx] ?? width * 0.65;
      const targetX = Math.max(72, Math.min(width - 72, rawTargetX));
      const spec = crowdSpecs[targetIdx];
      const layerOffset = spec ? (2 - spec.layer) * 20 : 12;
      const targetY = height - 68 - layerOffset;

      // Keep floating signal/outcome bubble anchored cleanly above target
      if (bubbleAnchorRef.current) {
        const clampedBubbleX = Math.max(128, Math.min(width - 128, targetX));
        const bubbleY = Math.max(126, targetY - 84);
        bubbleAnchorRef.current.style.transform = `translate3d(${clampedBubbleX}px, ${bubbleY}px, 0) translate(-50%, -100%)`;
      }

      // Quadratic curve control point sweeping smoothly outward
      const offsetSign = targetX >= originX ? 1 : -1;
      const ctrlX = (originX + targetX) / 2 + offsetSign * Math.min(90, width * 0.12);
      const ctrlY = Math.min(originY, targetY) + (targetY - originY) * 0.22;

      const evalQuad = (tVal: number) => {
        const inv = 1 - tVal;
        return {
          x: inv * inv * originX + 2 * inv * tVal * ctrlX + tVal * tVal * targetX,
          y: inv * inv * originY + 2 * inv * tVal * ctrlY + tVal * tVal * targetY,
        };
      };

      // Subtle base guide curve
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(originX, originY);
      ctx.quadraticCurveTo(ctrlX, ctrlY, targetX, targetY);
      ctx.setLineDash([5, 6]);
      ctx.strokeStyle = `rgba(${primaryRgb}, ${isDark ? 0.26 : 0.34})`;
      ctx.lineWidth = 1.5;
      ctx.stroke();
      ctx.restore();

      // Target reticle around selected B2B prospect
      const isOutcome = progress >= 0.7;
      const reticleColor = isOutcome ? successRgb : progress < 0.34 ? signalRgb : primaryRgb;
      const reticleRadius = 30 + Math.sin(timeSec * 3.2) * 2.5;

      ctx.save();
      ctx.beginPath();
      ctx.arc(targetX, targetY, reticleRadius, 0, Math.PI * 2);
      ctx.setLineDash(isOutcome ? [] : [4, 4]);
      ctx.strokeStyle = `rgba(${reticleColor}, ${isOutcome ? 0.72 : 0.58})`;
      ctx.lineWidth = isOutcome ? 2 : 1.5;
      ctx.stroke();

      ctx.beginPath();
      ctx.arc(targetX, targetY, reticleRadius + 7, 0, Math.PI * 2);
      ctx.setLineDash([]);
      ctx.strokeStyle = `rgba(${reticleColor}, 0.16)`;
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.restore();

      // Animated voice outreach signal arc + acoustic pulse
      if (progress >= 0.3) {
        const outreachT = Math.min(1, (progress - 0.3) / 0.42);

        // Glowing trail from origin up to outreachT
        ctx.save();
        ctx.beginPath();
        const steps = 28;
        const maxStep = Math.max(1, Math.floor(steps * outreachT));
        for (let s = 0; s <= maxStep; s++) {
          const pt = evalQuad((s / steps) * outreachT);
          if (s === 0) ctx.moveTo(pt.x, pt.y);
          else ctx.lineTo(pt.x, pt.y);
        }
        ctx.strokeStyle = `rgba(${isOutcome ? successRgb : accentRgb}, ${isDark ? 0.85 : 0.9})`;
        ctx.lineWidth = 2.4;
        ctx.lineCap = 'round';
        ctx.stroke();
        ctx.restore();

        // Acoustic voice pulse orb traveling along the arc
        if (outreachT < 1) {
          const head = evalQuad(outreachT);
          const ripple = 8 + ((timeSec * 18) % 10);

          ctx.save();
          ctx.beginPath();
          ctx.arc(head.x, head.y, ripple, 0, Math.PI * 2);
          ctx.strokeStyle = `rgba(${accentRgb}, ${Math.max(0, 0.55 - (ripple - 8) * 0.05)})`;
          ctx.lineWidth = 1.5;
          ctx.stroke();

          ctx.beginPath();
          ctx.arc(head.x, head.y, 5.5, 0, Math.PI * 2);
          ctx.fillStyle = `rgba(${primaryRgb}, 1)`;
          ctx.fill();

          ctx.beginPath();
          ctx.arc(head.x, head.y, 2.5, 0, Math.PI * 2);
          ctx.fillStyle = isDark ? '#F8FAFC' : '#FFFFFF';
          ctx.fill();
          ctx.restore();
        }
      }
    },
    [crowdSpecs, theme]
  );

  // Sync ResizeObserver for Canvas DPI & Crowd initial placement
  useEffect(() => {
    const stage = stageRef.current;
    const canvas = canvasRef.current;
    if (!stage || !canvas || !isDesktopStageVisible) return;

    const updateSize = () => {
      const rect = stage.getBoundingClientRect();
      const width = rect.width;
      const height = rect.height;
      stageSizeRef.current = { width, height };

      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.max(1, Math.floor(width * dpr));
      canvas.height = Math.max(1, Math.floor(height * dpr));

      crowdXRef.current = crowdSpecs.map((spec) => spec.initialXRatio * width);
      crowdSpecs.forEach((spec, idx) => {
        const node = crowdItemRefs.current[idx];
        if (!node) return;
        const x = crowdXRef.current[idx] ?? spec.initialXRatio * width;
        node.style.transform = `translate3d(${x}px, 0px, 0) translateX(-50%) scaleX(${spec.direction})`;
      });

      if (prefersReducedMotion) {
        drawCanvasFrame(0.85, 0);
      }
    };

    updateSize();

    let resizeObserver: ResizeObserver | null = null;
    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(updateSize);
      resizeObserver.observe(stage);
    }

    return () => {
      resizeObserver?.disconnect();
    };
  }, [crowdSpecs, drawCanvasFrame, isDesktopStageVisible, prefersReducedMotion]);

  // Main requestAnimationFrame loop (zero React state updates per frame)
  useEffect(() => {
    if (!isDesktopStageVisible) return;

    if (prefersReducedMotion) {
      phaseRef.current = 'outcome';
      setPhase('outcome');
      drawCanvasFrame(0.85, 0);
      return;
    }

    if (!isInView || !isTabVisible) return;

    let rafId = 0;
    let lastTs = performance.now();
    let elapsedInBeat = 0;

    const pickTargetInBounds = (width: number): number => {
      const candidates = crowdSpecs
        .map((spec, idx) => ({
          idx,
          layer: spec.layer,
          x: crowdXRef.current[idx] ?? spec.initialXRatio * width,
        }))
        .filter((item) => item.layer >= 1 && item.x >= width * 0.2 && item.x <= width * 0.8);

      if (candidates.length === 0) return Math.min(2, crowdSpecs.length - 1);
      const next = candidates[(beatIndexRef.current * 3 + 1) % candidates.length];
      return next.idx;
    };

    const tick = (now: number) => {
      const dt = Math.min(0.05, Math.max(0, (now - lastTs) / 1000));
      lastTs = now;
      elapsedInBeat += dt * 1000;

      const { width } = stageSizeRef.current;

      // Advance crowd horizontal positions in DOM refs directly
      if (width > 0) {
        const pad = 48;
        crowdSpecs.forEach((spec, idx) => {
          const prevX = crowdXRef.current[idx] ?? spec.initialXRatio * width;
          let nextX = prevX + spec.direction * spec.speedPxPerSec * dt;

          if (spec.direction === 1 && nextX > width + pad) {
            nextX = -pad;
          } else if (spec.direction === -1 && nextX < -pad) {
            nextX = width + pad;
          }

          crowdXRef.current[idx] = nextX;
          const node = crowdItemRefs.current[idx];
          if (node) {
            const bobY = Math.sin(now * 0.004 + spec.bobPhase) * (spec.layer === 2 ? 2.4 : 1.5);
            node.style.transform = `translate3d(${nextX}px, ${bobY}px, 0) translateX(-50%) scaleX(${spec.direction})`;
          }
        });
      }

      // Advance narrative beat & discrete phase state (only triggers React state on phase boundaries)
      if (elapsedInBeat >= BEAT_DURATION_MS) {
        elapsedInBeat = elapsedInBeat % BEAT_DURATION_MS;
        beatIndexRef.current = (beatIndexRef.current + 1) % VIDUR_SIGNAL_BEATS.length;
        targetIndexRef.current = pickTargetInBounds(width || 960);
        setBeatIndex(beatIndexRef.current);
      }

      const progress = elapsedInBeat / BEAT_DURATION_MS;
      const nextPhase: TrajectoryPhase =
        progress < 0.34 ? 'signal' : progress < 0.7 ? 'outreach' : 'outcome';

      if (nextPhase !== phaseRef.current) {
        phaseRef.current = nextPhase;
        setPhase(nextPhase);
      }

      drawCanvasFrame(progress, now * 0.001);
      rafId = window.requestAnimationFrame(tick);
    };

    targetIndexRef.current = pickTargetInBounds(stageSizeRef.current.width || 960);
    rafId = window.requestAnimationFrame(tick);

    return () => {
      window.cancelAnimationFrame(rafId);
    };
  }, [crowdSpecs, drawCanvasFrame, isDesktopStageVisible, isInView, isTabVisible, prefersReducedMotion]);

  const useEnglishCopy = language === 'en';
  const eyebrowText = useEnglishCopy
    ? 'AUTONOMOUS AI SALES INTELLIGENCE'
    : t.landing?.capabilities?.calling?.title || 'AUTONOMOUS AI SALES INTELLIGENCE';

  const headingFirstLine = useEnglishCopy ? 'Turn buying signals' : t.landing?.heroTitle || 'Turn buying signals';
  const headingSecondLine = useEnglishCopy ? 'into real conversations.' : '';
  const descriptionText = useEnglishCopy
    ? 'Discover high-intent prospects, understand why they are ready to buy, and let AI-powered voice agents turn opportunities into meaningful sales conversations.'
    : t.landing?.heroDescription ||
      'Discover high-intent prospects, understand why they are ready to buy, and let AI-powered voice agents turn opportunities into meaningful sales conversations.';

  const primaryCtaText = t.landing?.exploreDashboard || 'Explore Live Dashboard';
  const secondaryCtaText = t.landing?.registerBusiness || 'Register Your Business';

  const typedReasoning = prefersReducedMotion
    ? activeBeat.reasoningPrimary
    : activeBeat.reasoningPrimary.slice(0, typedLength);

  return (
    <section
      ref={sectionRef}
      aria-labelledby="vidur-hero-heading"
      className={`relative w-full overflow-hidden bg-background text-foreground transition-colors duration-300 ${className}`}
    >
      {/* Subtle Theme-Aware Atmospheric Backdrop (Decorative) */}
      <div className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden="true">
        <div
          className="absolute -top-24 left-1/2 -translate-x-1/2 w-[780px] h-[360px] rounded-full opacity-[0.14] dark:opacity-[0.12] blur-3xl"
          style={{
            background:
              'radial-gradient(circle at 35% 50%, var(--primary), transparent 65%), radial-gradient(circle at 70% 45%, var(--accent), transparent 65%)',
          }}
        />
        <div
          className="absolute inset-x-0 bottom-0 h-28"
          style={{
            background: 'linear-gradient(to top, var(--background), transparent)',
          }}
        />
      </div>

      {/* Hero Editorial Copy & Primary Actions */}
      <div className="relative z-20 max-w-4xl mx-auto px-4 sm:px-6 pt-12 sm:pt-16 lg:pt-20 pb-4 sm:pb-6 text-center">
        <motion.div
          initial={prefersReducedMotion ? false : { opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45, ease: 'easeOut' }}
          className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-surface border border-border-strong shadow-xs mb-5"
        >
          <span className="w-2 h-2 rounded-full bg-emerald-500 shrink-0" aria-hidden="true" />
          <span className="font-mono text-[10px] sm:text-[11px] font-semibold uppercase tracking-[0.16em] text-foreground-secondary">
            {eyebrowText}
          </span>
        </motion.div>

        <motion.h1
          id="vidur-hero-heading"
          initial={prefersReducedMotion ? false : { opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.55, delay: 0.06, ease: [0.16, 1, 0.3, 1] }}
          className="text-3xl sm:text-5xl lg:text-[3.5rem] font-bold tracking-tight leading-[1.08] text-foreground"
        >
          <span className="block">{headingFirstLine}</span>
          {headingSecondLine && (
            <span className="relative inline-block mt-1">
              <span className="relative z-10">{headingSecondLine}</span>
              <span
                aria-hidden="true"
                className="absolute inset-x-0 bottom-1 sm:bottom-1.5 h-2.5 sm:h-3 rounded-sm bg-primary/25 dark:bg-primary/25 -z-0"
              />
            </span>
          )}
        </motion.h1>

        <motion.p
          initial={prefersReducedMotion ? false : { opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.55, delay: 0.14, ease: [0.16, 1, 0.3, 1] }}
          className="mt-4 sm:mt-5 text-sm sm:text-base lg:text-[17px] text-foreground-secondary max-w-2xl mx-auto leading-relaxed"
        >
          {descriptionText}
        </motion.p>

        <motion.div
          initial={prefersReducedMotion ? false : { opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5, delay: 0.22, ease: [0.16, 1, 0.3, 1] }}
          className="mt-7 sm:mt-8 flex flex-col sm:flex-row items-stretch sm:items-center justify-center gap-3 sm:gap-4 max-w-md sm:max-w-none mx-auto"
        >
          <button
            type="button"
            onClick={handlePrimaryCTA}
            className="inline-flex items-center justify-center gap-2 px-6 py-3.5 rounded-xl text-sm font-semibold bg-[#9B7EAD] hover:bg-[#866D98] text-white dark:bg-[#CDB4DB] dark:hover:bg-[#D8C0E3] dark:text-[#0B0E14] shadow-md transition-colors duration-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-background"
          >
            <span>{primaryCtaText}</span>
            <ArrowRight className="w-4 h-4 shrink-0" aria-hidden="true" />
          </button>

          <button
            type="button"
            onClick={handleSecondaryCTA}
            className="inline-flex items-center justify-center gap-2 px-6 py-3.5 rounded-xl text-sm font-semibold bg-surface hover:bg-surface-hover text-foreground border border-border-strong shadow-xs transition-colors duration-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-background"
          >
            <span>{secondaryCtaText}</span>
          </button>
        </motion.div>
      </div>

      {/* Tablet & Desktop Interactive Visual Stage (Decorative) */}
      <div
        ref={stageRef}
        aria-hidden="true"
        className="hidden sm:block relative z-10 w-full max-w-6xl mx-auto h-[370px] md:h-[410px] lg:h-[440px] mt-3 px-4 overflow-hidden"
      >
        {/* Canvas 2D Trajectory, Reticle & Acoustic Voice Signal */}
        <canvas
          ref={canvasRef}
          className="absolute inset-0 w-full h-full pointer-events-none z-20"
        />

        {/* Central Vidur AI Beacon & Typewriter Intelligence Pill */}
        <div className="relative z-30 flex flex-col items-center pt-3">
          <div
            ref={beaconRef}
            className="relative w-14 h-14 rounded-2xl bg-[#0F172A] border border-primary/50 shadow-lg flex items-center justify-center"
          >
            {/* Subtle Concentric Pulse */}
            {!prefersReducedMotion && (
              <motion.span
                animate={{ scale: [1, 1.32, 1], opacity: [0.45, 0, 0.45] }}
                transition={{ duration: 2.8, repeat: Infinity, ease: 'easeInOut' }}
                className="absolute inset-0 rounded-2xl border border-primary/60 pointer-events-none"
              />
            )}

            {/* Vidur Geometric V + Voice Waveform (inspired by public/favicon.svg) */}
            <svg viewBox="0 0 100 100" fill="none" className="w-9 h-9">
              <defs>
                <linearGradient id="vidur-hero-beacon-grad" x1="22" y1="28" x2="78" y2="72" gradientUnits="userSpaceOnUse">
                  <stop stopColor="#CDB4DB" />
                  <stop offset="0.5" stopColor="#A2D2FF" />
                  <stop offset="1" stopColor="#818CF8" />
                </linearGradient>
              </defs>
              <path
                d="M 22 28 L 50 72 L 78 28"
                stroke="url(#vidur-hero-beacon-grad)"
                strokeWidth="7.5"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              <circle cx="22" cy="28" r="4.5" fill="#FFAFCC" />
              <circle cx="78" cy="28" r="4.5" fill="#A2D2FF" />
              <circle cx="50" cy="72" r="4.5" fill="#818CF8" />
              <line x1="38" y1="46" x2="38" y2="54" stroke="#F1F5F9" strokeWidth="3" strokeLinecap="round" />
              <line x1="44" y1="42" x2="44" y2="58" stroke="#F1F5F9" strokeWidth="3" strokeLinecap="round" />
              <line x1="50" y1="38" x2="50" y2="62" stroke="#F1F5F9" strokeWidth="3" strokeLinecap="round" />
              <line x1="56" y1="42" x2="56" y2="58" stroke="#F1F5F9" strokeWidth="3" strokeLinecap="round" />
              <line x1="62" y1="46" x2="62" y2="54" stroke="#F1F5F9" strokeWidth="3" strokeLinecap="round" />
            </svg>
          </div>

          {/* AI Reasoning / Voice Hook Typewriter Pill */}
          <div className="mt-3 w-full max-w-md rounded-xl bg-surface/95 border border-border-strong shadow-md px-3.5 py-2.5 text-left">
            <div className="flex items-center justify-between gap-2 mb-1">
              <span className="inline-flex items-center gap-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-primary">
                <Radio className="w-3 h-3 shrink-0" />
                <span>{activeBeat.reasoningTag}</span>
              </span>
              <span className="font-mono text-[10px] text-foreground-tertiary">
                {phase === 'signal'
                  ? 'Signal Match'
                  : phase === 'outreach'
                  ? 'Voice Dispatch'
                  : 'Qualified'}
              </span>
            </div>
            <p className="text-xs font-medium text-foreground leading-snug min-h-[1.25rem]">
              <span>{typedReasoning}</span>
              {!prefersReducedMotion && typedLength < activeBeat.reasoningPrimary.length && (
                <span className="inline-block w-1.5 h-3.5 ml-0.5 align-middle bg-primary animate-pulse" />
              )}
            </p>
            {activeBeat.reasoningSecondary && (
              <p className="mt-1 text-[11px] text-foreground-secondary leading-snug">
                {activeBeat.reasoningSecondary}
              </p>
            )}
          </div>
        </div>

        {/* Floating Signal / Outcome Bubble Locked to Active Prospect */}
        <div
          ref={bubbleAnchorRef}
          className="absolute top-0 left-0 z-30 pointer-events-none"
          style={{ transform: 'translate3d(50%, 240px, 0) translate(-50%, -100%)' }}
        >
          <AnimatePresence mode="wait">
            {phase === 'outcome' ? (
              <motion.div
                key={`outcome-${activeBeat.id}`}
                initial={prefersReducedMotion ? false : { opacity: 0, y: 6, scale: 0.94 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, y: -4, scale: 0.96 }}
                transition={{ duration: 0.25 }}
                className="inline-flex items-center gap-2 px-3 py-1.5 rounded-xl bg-surface border border-emerald-500/40 shadow-md whitespace-nowrap"
              >
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                <span className="text-xs font-semibold text-foreground">
                  {activeBeat.outcomeLabel}
                </span>
              </motion.div>
            ) : (
              <motion.div
                key={`signal-${activeBeat.id}`}
                initial={prefersReducedMotion ? false : { opacity: 0, y: 6, scale: 0.94 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, y: -4, scale: 0.96 }}
                transition={{ duration: 0.25 }}
                className="inline-flex items-center gap-2 px-3 py-1.5 rounded-xl bg-surface border border-border-strong shadow-md whitespace-nowrap"
              >
                <span
                  className={`px-1.5 py-0.5 rounded font-mono text-[10px] font-semibold ${
                    phase === 'outreach'
                      ? 'bg-accent/20 text-foreground'
                      : 'bg-warning/20 text-foreground'
                  }`}
                >
                  {phase === 'outreach' ? 'AI Voice' : 'Signal'}
                </span>
                <span className="text-xs font-medium text-foreground">
                  {phase === 'outreach' ? activeBeat.signalContext : activeBeat.signalLabel}
                </span>
              </motion.div>
            )}
          </AnimatePresence>
        </div>

        {/* Multi-Depth Moving B2B Prospect Crowd */}
        <div className="absolute inset-x-0 bottom-0 h-[190px] md:h-[210px] pointer-events-none">
          {crowdSpecs.map((spec, idx) => {
            const isTarget = idx === targetIndexRef.current;
            const isQualified = isTarget && phase === 'outcome';

            const layerStyles =
              spec.layer === 0
                ? 'bottom-12 w-12 md:w-14 opacity-45 blur-[1px] z-0 text-foreground-tertiary'
                : spec.layer === 1
                ? 'bottom-6 w-14 md:w-16 opacity-75 z-10 text-foreground-secondary'
                : 'bottom-0 w-16 md:w-[74px] opacity-95 z-20 text-foreground';

            return (
              <div
                key={spec.id}
                ref={(el) => {
                  crowdItemRefs.current[idx] = el;
                }}
                className={`absolute left-0 will-change-transform ${layerStyles}`}
                style={{
                  transform: `translate3d(${spec.initialXRatio * 960}px, 0px, 0) translateX(-50%) scaleX(${spec.direction})`,
                }}
              >
                <div className="relative">
                  <CrowdProspectAvatar variant={spec.variant} className="w-full h-auto drop-shadow-xs" />

                  {isQualified && (
                    <span
                      style={{ transform: `scaleX(${spec.direction})` }}
                      className="absolute -top-1 -right-1 w-5 h-5 rounded-full bg-emerald-500 text-white border-2 border-surface flex items-center justify-center shadow-sm"
                    >
                      <CheckCircle2 className="w-3 h-3" />
                    </span>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Mobile Compact Stacked Composition (< 640px — zero overlap, zero horizontal overflow) */}
      <div className="sm:hidden relative z-10 px-4 pt-4 pb-10 space-y-3" aria-hidden="true">
        <div className="rounded-xl bg-surface border border-border-strong p-4 shadow-sm space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="inline-flex items-center gap-2">
              <div className="w-8 h-8 rounded-lg bg-[#0F172A] border border-primary/40 flex items-center justify-center shrink-0">
                <PhoneCall className="w-4 h-4 text-[#CDB4DB]" />
              </div>
              <span className="font-mono text-[10px] font-semibold uppercase tracking-wider text-primary">
                {activeBeat.reasoningTag}
              </span>
            </div>
            <span className="px-2 py-0.5 rounded-md bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 font-mono text-[10px] font-semibold">
              {activeBeat.outcomeLabel}
            </span>
          </div>

          <p className="text-xs font-medium text-foreground leading-relaxed">
            {activeBeat.reasoningPrimary}
          </p>

          <div className="flex flex-wrap items-center gap-2 pt-1">
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-surface-elevated border border-border text-[11px] font-medium text-foreground-secondary">
              <span className="w-1.5 h-1.5 rounded-full bg-primary" />
              {activeBeat.signalLabel}
            </span>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-surface-elevated border border-border text-[11px] font-medium text-foreground-secondary">
              <CheckCircle2 className="w-3 h-3 text-emerald-500" />
              {activeBeat.outcomeLabel}
            </span>
          </div>
        </div>
      </div>
    </section>
  );
};

export default VidurCrowdHero;
