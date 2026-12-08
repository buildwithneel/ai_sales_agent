import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Sparkles } from 'lucide-react';
import {
  CurtainEvent,
  CurtainState,
  canAcceptUserControls,
  isDropSequenceActive,
  transitionCurtainState,
} from './curtainStateMachine';
import { IntroVideo } from './IntroVideo';
import { SilkCurtain } from './SilkCurtain';
import introVideoSrc from '../../../video/index.mp4';

interface CurtainIntroProps {
  onComplete: () => void;
}

/**
 * Full-Screen White Silk-Video Landing Curtain Controller (19:10 calibrated).
 *
 * The Vidur landing page sits mounted directly underneath. Initially, a full-screen (100vw x 100vh)
 * Three.js white silk fabric sheet textured with "video/index.mp4" plays unmuted by default.
 * When the video finishes (or via Right Arrow / Enter / downward swipe), the entire white silk
 * curtain drops vertically downward out the bottom of the screen to reveal the live Vidur website.
 */
export const CurtainIntro: React.FC<CurtainIntroProps> = ({ onComplete }) => {
  const [state, setState] = useState<CurtainState>('RAISED');
  const [videoReady, setVideoReady] = useState(false);
  const [webglUnsupported, setWebglUnsupported] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return false;
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  });

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const stateRef = useRef<CurtainState>('RAISED');
  const dropTriggeredRef = useRef(false);
  const touchStartRef = useRef<{ x: number; y: number } | null>(null);
  const completedCallbackRef = useRef(onComplete);

  useEffect(() => {
    completedCallbackRef.current = onComplete;
  }, [onComplete]);

  useEffect(() => {
    stateRef.current = state;
    if (state === 'COMPLETED') {
      completedCallbackRef.current();
    }
  }, [state]);

  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return;
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    const onChange = (e: MediaQueryListEvent) => setReducedMotion(e.matches);
    mq.addEventListener?.('change', onChange);
    return () => mq.removeEventListener?.('change', onChange);
  }, []);

  useEffect(() => {
    const prevHtmlOverflow = document.documentElement.style.overflow;
    const prevBodyOverflow = document.body.style.overflow;
    document.documentElement.style.overflow = 'hidden';
    document.body.style.overflow = 'hidden';
    return () => {
      document.documentElement.style.overflow = prevHtmlOverflow;
      document.body.style.overflow = prevBodyOverflow;
    };
  }, []);

  const dispatch = useCallback((event: CurtainEvent) => {
    setState((prev) => {
      if (event === 'DROP_CURTAIN') {
        if (dropTriggeredRef.current || isDropSequenceActive(prev)) {
          return prev;
        }
        dropTriggeredRef.current = true;
      }
      const next = transitionCurtainState(prev, event);
      stateRef.current = next;
      return next;
    });
  }, []);

  const triggerDrop = useCallback(() => {
    if (!canAcceptUserControls(stateRef.current)) return;
    dispatch('DROP_CURTAIN');
  }, [dispatch]);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable)
      ) {
        return;
      }

      if (!canAcceptUserControls(stateRef.current)) {
        if (e.key === 'ArrowRight') {
          e.preventDefault();
        }
        return;
      }

      if (e.key === 'ArrowRight' || e.key === 'Enter' || e.key === 'Escape') {
        e.preventDefault();
        triggerDrop();
      }
    };

    window.addEventListener('keydown', handleKeyDown, { passive: false });
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [triggerDrop]);

  useEffect(() => {
    if (!webglUnsupported) return;

    if (state === 'CURTAIN_DROPPING') {
      const timer = window.setTimeout(() => dispatch('CURTAIN_EXITED_BOTTOM'), reducedMotion ? 220 : 950);
      return () => window.clearTimeout(timer);
    }
  }, [webglUnsupported, state, reducedMotion, dispatch]);

  const handleTouchStart = (e: React.TouchEvent) => {
    if (!canAcceptUserControls(stateRef.current) || e.touches.length === 0) return;
    touchStartRef.current = {
      x: e.touches[0].clientX,
      y: e.touches[0].clientY,
    };
  };

  const handleTouchEnd = (e: React.TouchEvent) => {
    const start = touchStartRef.current;
    touchStartRef.current = null;
    if (!start || !canAcceptUserControls(stateRef.current) || e.changedTouches.length === 0) return;

    const dx = e.changedTouches[0].clientX - start.x;
    const dy = e.changedTouches[0].clientY - start.y;

    if (dy > 48 || (Math.abs(dx) > Math.abs(dy) && dx > 48)) {
      triggerDrop();
    }
  };

  const handleWebGLUnsupported = useCallback(() => {
    setWebglUnsupported(true);
  }, []);

  const handleVideoReady = useCallback(() => {
    setVideoReady(true);
  }, []);

  if (state === 'COMPLETED') {
    return null;
  }

  const showInteractiveControls = canAcceptUserControls(state);

  return (
    <div
      className="fixed inset-0 z-50 overflow-hidden select-none"
      role="region"
      aria-label="Vidur AI Sales OS White Silk Stage Introduction"
      onTouchStart={handleTouchStart}
      onTouchEnd={handleTouchEnd}
    >
      {/* Headless Video Controller supplying unmuted THREE.VideoTexture ("video/index.mp4") */}
      <IntroVideo
        videoRef={videoRef}
        onVideoEnded={triggerDrop}
        onVideoReady={handleVideoReady}
        paused={false}
        showControls={showInteractiveControls}
      />

      {/* Minimal Floating White-Silk Brand Badge */}
      {showInteractiveControls && (
        <div className="fixed top-4 sm:top-6 left-4 sm:left-8 z-40 flex items-center gap-2.5 px-3 py-1.5 rounded-full bg-white/85 border border-slate-200/80 backdrop-blur-md pointer-events-none shadow-lg">
          <Sparkles className="w-3.5 h-3.5 text-slate-800" />
          <span className="text-xs font-bold tracking-[0.18em] text-slate-900 font-mono">
            VIDUR
          </span>
        </div>
      )}

      {/* Full-Viewport Three.js White Silk Fabric with VideoTexture Mapped Directly to Mesh */}
      {!webglUnsupported ? (
        <SilkCurtain
          state={state}
          videoRef={videoRef}
          videoReady={videoReady}
          onDispatch={dispatch}
          onWebGLUnsupported={handleWebGLUnsupported}
          reducedMotion={reducedMotion}
        />
      ) : (
        /* Graceful Non-WebGL Fallback: Full-screen white silk sheet that translates downward out bottom */
        <div
          className="fixed inset-0 z-20 pointer-events-none transition-transform duration-1000 ease-in overflow-hidden bg-white"
          style={{
            transform: state === 'CURTAIN_DROPPING' ? 'translateY(105%)' : 'translateY(0%)',
          }}
          aria-hidden="true"
        >
          <video
            src={introVideoSrc}
            autoPlay
            playsInline
            className="w-full h-full object-cover"
          />
        </div>
      )}

      <div className="sr-only" aria-live="polite">
        {state === 'CURTAIN_DROPPING' &&
          'Dropping white silk curtain vertically out of the viewport to reveal Vidur.'}
      </div>
    </div>
  );
};
