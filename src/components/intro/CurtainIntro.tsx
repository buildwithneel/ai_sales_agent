import React, { Suspense, lazy, useCallback, useEffect, useRef, useState } from 'react';
import {
  CurtainEvent,
  CurtainState,
  canAcceptUserControls,
  isDropSequenceActive,
  transitionCurtainState,
} from './curtainStateMachine';
import { IntroVideo } from './IntroVideo';
import { BrandLogo } from '../ui/BrandLogo';

const SilkCurtain = lazy(() =>
  import('./SilkCurtain').then((m) => ({ default: m.SilkCurtain }))
);

function shouldBypassWebGLCurtain(): boolean {
  if (typeof window === 'undefined' || typeof document === 'undefined') return true;
  if (window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches) return true;
  return !isWebGLSupported();
}

function isWebGLSupported(): boolean {
  if (typeof window === 'undefined' || typeof document === 'undefined') return false;
  try {
    const canvas = document.createElement('canvas');
    const gl =
      (canvas.getContext('webgl2') as WebGL2RenderingContext | null) ||
      (canvas.getContext('webgl') as WebGLRenderingContext | null);
    if (!gl) return false;
    gl.getExtension('WEBGL_lose_context')?.loseContext();
    return true;
  } catch {
    return false;
  }
}

const SilkReadyProbe: React.FC<{ onMount: () => void }> = ({ onMount }) => {
  useEffect(() => {
    onMount();
  }, [onMount]);
  return null;
};

class SilkCurtainErrorBoundary extends React.Component<
  { onError: () => void; children: React.ReactNode },
  { hasError: boolean }
> {
  state = { hasError: false };
  static getDerivedStateFromError() {
    return { hasError: true };
  }
  componentDidCatch(err: Error) {
    console.warn('[SilkCurtain] WebGL/Three error, falling back to non-WebGL curtain:', err);
    this.props.onError();
  }
  render() {
    return this.state.hasError ? null : this.props.children;
  }
}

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
  const [webglUnsupported, setWebglUnsupported] = useState(() => shouldBypassWebGLCurtain());
  const [silkChunkReady, setSilkChunkReady] = useState(webglUnsupported);
  const handleSilkMounted = useCallback(() => setSilkChunkReady(true), []);
  const [reducedMotion, setReducedMotion] = useState(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return false;
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  });

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const stateRef = useRef<CurtainState>('RAISED');
  const dropTriggeredRef = useRef(false);
  const dropRequestedRef = useRef(false);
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
    if (event === 'DROP_CURTAIN') {
      if (dropTriggeredRef.current || isDropSequenceActive(stateRef.current)) {
        return;
      }
      dropTriggeredRef.current = true;
      videoRef.current?.pause();
    }
    setState((prev) => {
      const next = transitionCurtainState(prev, event);
      stateRef.current = next;
      return next;
    });
  }, []);

  // A user can press Enter or finish the video while the lazy WebGL chunk is
  // still loading. Keep that intent until the curtain is mounted instead of
  // revealing the page immediately and skipping the transition.
  useEffect(() => {
    if (!dropRequestedRef.current || (!webglUnsupported && !silkChunkReady)) return;
    if (canAcceptUserControls(stateRef.current)) {
      dropRequestedRef.current = false;
      dispatch('DROP_CURTAIN');
    }
  }, [dispatch, silkChunkReady, webglUnsupported]);

  const triggerDrop = useCallback(() => {
    if (!canAcceptUserControls(stateRef.current)) return;
    dropRequestedRef.current = true;
    if (webglUnsupported || silkChunkReady) {
      dropRequestedRef.current = false;
      dispatch('DROP_CURTAIN');
    }
  }, [dispatch, webglUnsupported, silkChunkReady]);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable ||
          (e.key === 'Enter' && target.closest('[data-intro-audio-toggle="true"]')))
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
    if (state !== 'CURTAIN_DROPPING') return;

    const timeoutMs = webglUnsupported ? (reducedMotion ? 220 : 1020) : 3400;
    const timer = window.setTimeout(() => dispatch('CURTAIN_EXITED_BOTTOM'), timeoutMs);
    return () => window.clearTimeout(timer);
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

  const handleTouchCancel = () => {
    touchStartRef.current = null;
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
      className="intro-stage fixed inset-0 z-50 w-full overflow-hidden select-none touch-none overscroll-y-contain"
      role="region"
      aria-label="Vidur AI Sales OS White Silk Stage Introduction"
      onTouchStart={handleTouchStart}
      onTouchEnd={handleTouchEnd}
      onTouchCancel={handleTouchCancel}
    >
      {/* Single Video Controller supplying VideoTexture (or full-bleed sheet when WebGL is unsupported) */}
      <IntroVideo
        videoRef={videoRef}
        onVideoEnded={triggerDrop}
        onVideoReady={handleVideoReady}
        paused={!webglUnsupported && !silkChunkReady}
        showControls={showInteractiveControls}
        visualFallback={webglUnsupported}
        fallbackDropping={state === 'CURTAIN_DROPPING'}
      />

      {/* Minimal Floating White-Silk Brand Badge */}
      {showInteractiveControls && (
        <div className="fixed top-[max(0.75rem,env(safe-area-inset-top))] sm:top-6 left-3 sm:left-8 z-40 flex items-center px-2.5 py-1 sm:px-3 sm:py-1.5 rounded-full bg-white/95 border border-slate-200/80 backdrop-blur-md pointer-events-none shadow-lg">
          <BrandLogo variant="full" forceTheme="light" priority sizes="112px" className="h-5 sm:h-7 w-auto object-contain" />
        </div>
      )}

      {/* Full-Viewport Three.js White Silk Fabric with VideoTexture Mapped Directly to Mesh */}
      {!webglUnsupported && (
        <SilkCurtainErrorBoundary onError={handleWebGLUnsupported}>
          <Suspense fallback={<div className="fixed inset-0 z-20 bg-white pointer-events-none" aria-hidden="true" />}>
            <SilkReadyProbe onMount={handleSilkMounted} />
            <SilkCurtain
              state={state}
              videoRef={videoRef}
              videoReady={videoReady}
              onDispatch={dispatch}
              onWebGLUnsupported={handleWebGLUnsupported}
              reducedMotion={reducedMotion}
            />
          </Suspense>
        </SilkCurtainErrorBoundary>
      )}

      <div className="sr-only" aria-live="polite">
        {state === 'CURTAIN_DROPPING' &&
          'Dropping white silk curtain vertically out of the viewport to reveal Vidur.'}
      </div>
    </div>
  );
};
