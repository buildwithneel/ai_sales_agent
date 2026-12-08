import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowRight, Play, Volume2, VolumeX } from 'lucide-react';
import introVideoSrc from '../../../video/index.mp4';

interface IntroVideoProps {
  videoRef: React.RefObject<HTMLVideoElement>;
  onVideoEnded: () => void;
  onVideoReady: () => void;
  paused?: boolean;
  showControls?: boolean;
  visualFallback?: boolean;
  fallbackDropping?: boolean;
}

/**
 * Single HTMLVideoElement controller feeding "video/index.mp4" into THREE.VideoTexture
 * (or rendering full-bleed inside the descending curtain when WebGL is unsupported).
 * Starts unmuted with default audio enabled; falls back seamlessly to muted autoplay if blocked
 * and unlocks audio on first user interaction.
 */
export const IntroVideo: React.FC<IntroVideoProps> = ({
  videoRef,
  onVideoEnded,
  onVideoReady,
  paused = false,
  showControls = true,
  visualFallback = false,
  fallbackDropping = false,
}) => {
  const [autoplayBlocked, setAutoplayBlocked] = useState(false);
  const [isMuted, setIsMuted] = useState(false);
  const [policyMutedFallback, setPolicyMutedFallback] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const userMutedRef = useRef(false);
  const policyMutedRef = useRef(false);
  const preferMetadataPreload =
    typeof window !== 'undefined' &&
    (window.innerWidth < 768 ||
      Boolean((navigator as Navigator & { connection?: { saveData?: boolean } }).connection?.saveData));

  // Pause playback cleanly on cleanup without stripping src during React 18 StrictMode remounts
  useEffect(() => {
    const el = videoRef.current;
    if (!el) return;
    return () => {
      el.pause();
    };
  }, [videoRef]);

  const attemptPlay = useCallback(
    (isCancelled: () => boolean) => {
      const el = videoRef.current;
      if (!el || isCancelled()) return;

      const preferMuted = userMutedRef.current || policyMutedRef.current;
      el.muted = preferMuted;
      setIsMuted(preferMuted);
      if (!preferMuted) {
        setPolicyMutedFallback(false);
      }

      const p = el.play();
      if (p && typeof p.catch === 'function') {
        p.catch((err: unknown) => {
          if (isCancelled()) return;
          if (err instanceof DOMException && err.name === 'AbortError') {
            return;
          }
          el.muted = true;
          setIsMuted(true);
          if (!userMutedRef.current) {
            policyMutedRef.current = true;
            setPolicyMutedFallback(true);
          }
          el.play().catch((innerErr: unknown) => {
            if (isCancelled()) return;
            if (innerErr instanceof DOMException && innerErr.name === 'AbortError') {
              return;
            }
            setAutoplayBlocked(true);
          });
        });
      }
    },
    [videoRef]
  );

  useEffect(() => {
    const el = videoRef.current;
    if (!el) return;

    let cancelled = false;
    let wasPlayingBeforeHide = false;
    let pendingInitialPlay = !paused && document.hidden;
    const isCancelled = () => cancelled;

    const handleVisibility = () => {
      if (cancelled) return;
      if (document.hidden) {
        if (!el.paused) {
          wasPlayingBeforeHide = true;
          el.pause();
        }
      } else if (!paused && (wasPlayingBeforeHide || visualFallback || pendingInitialPlay)) {
        wasPlayingBeforeHide = false;
        pendingInitialPlay = false;
        attemptPlay(isCancelled);
      }
    };

    if (visualFallback) {
      document.addEventListener('visibilitychange', handleVisibility);
    }

    if (paused || document.hidden) {
      el.pause();
      if (!paused && document.hidden && !visualFallback) {
        document.addEventListener('visibilitychange', handleVisibility, { once: true });
      }
      return () => {
        cancelled = true;
        document.removeEventListener('visibilitychange', handleVisibility);
      };
    }

    attemptPlay(isCancelled);
    return () => {
      cancelled = true;
      document.removeEventListener('visibilitychange', handleVisibility);
    };
  }, [videoRef, paused, visualFallback, attemptPlay]);

  // If browser policy forced temporary mute on cold load, automatically restore audio on first interaction
  useEffect(() => {
    if (!policyMutedFallback) return;

    const unlockAudio = (event: Event) => {
      if (
        event.target instanceof Element &&
        event.target.closest('[data-intro-audio-toggle="true"], [data-intro-continue="true"]')
      ) {
        return;
      }
      if (
        event instanceof KeyboardEvent &&
        (event.key === 'Enter' || event.key === 'ArrowRight' || event.key === 'Escape')
      ) {
        return;
      }
      window.removeEventListener('pointerdown', unlockAudio, { capture: true });
      window.removeEventListener('keydown', unlockAudio, { capture: true });

      const el = videoRef.current;
      if (!el || userMutedRef.current) return;
      el.muted = false;
      policyMutedRef.current = false;
      setIsMuted(false);
      setPolicyMutedFallback(false);
      el.play().catch(() => {
        // Keep current playback running if still blocked
      });
    };

    window.addEventListener('pointerdown', unlockAudio, { capture: true });
    window.addEventListener('keydown', unlockAudio, { capture: true });
    return () => {
      window.removeEventListener('pointerdown', unlockAudio, { capture: true });
      window.removeEventListener('keydown', unlockAudio, { capture: true });
    };
  }, [policyMutedFallback, videoRef]);

  const handleManualPlay = () => {
    const el = videoRef.current;
    if (!el) return;
    userMutedRef.current = false;
    policyMutedRef.current = false;
    el.muted = false;
    setIsMuted(false);
    setPolicyMutedFallback(false);
    el.play()
      .then(() => setAutoplayBlocked(false))
      .catch(() => {
        el.muted = true;
        policyMutedRef.current = true;
        setIsMuted(true);
        el.play()
          .then(() => setAutoplayBlocked(false))
          .catch(() => setAutoplayBlocked(true));
      });
  };

  const handleToggleMute = () => {
    const el = videoRef.current;
    if (!el) return;
    const nextMuted = !isMuted;
    userMutedRef.current = nextMuted;
    policyMutedRef.current = false;
    el.muted = nextMuted;
    setIsMuted(nextMuted);
    setPolicyMutedFallback(false);
    if (!nextMuted && el.paused && !paused) {
      el.play().catch(() => {});
    }
  };

  const videoEl = (
    <video
      ref={videoRef}
      src={introVideoSrc}
      autoPlay={!paused}
      muted={isMuted}
      playsInline
      preload={paused || preferMetadataPreload ? 'metadata' : 'auto'}
      crossOrigin="anonymous"
      onLoadedData={onVideoReady}
      onCanPlay={onVideoReady}
      onEnded={onVideoEnded}
      onError={() => {
        setLoadFailed(true);
        onVideoEnded();
      }}
      className={
        visualFallback
          ? 'w-full max-h-full aspect-video object-contain landscape:w-full landscape:h-full landscape:aspect-auto landscape:object-cover'
          : undefined
      }
      style={
        visualFallback
          ? undefined
          : {
              position: 'fixed',
              top: '-4px',
              left: '-4px',
              width: '2px',
              height: '2px',
              opacity: 0.001,
              pointerEvents: 'none',
            }
      }
      aria-hidden={!visualFallback}
    />
  );

  return (
    <>
      {visualFallback ? (
        <div
          className="intro-video-fallback absolute inset-0 z-20 flex items-center justify-center pointer-events-none transition-transform duration-1000 ease-in overflow-hidden bg-white"
          style={{
            transform: fallbackDropping ? 'translateY(105%)' : 'translateY(0%)',
          }}
          aria-hidden="true"
        >
          {videoEl}
        </div>
      ) : (
        videoEl
      )}

      {/* Minimal white-frosted audio toggle pill in top-right corner */}
      {showControls && !autoplayBlocked && !loadFailed && (
        <button
          type="button"
          data-intro-audio-toggle="true"
          onClick={handleToggleMute}
          aria-label={isMuted ? 'Enable intro audio' : 'Mute intro audio'}
          className="fixed top-[max(0.75rem,env(safe-area-inset-top))] right-3 sm:top-6 sm:right-6 z-40 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-white/85 hover:bg-white text-slate-900 border border-slate-200/80 backdrop-blur-md text-xs font-medium shadow-lg transition-colors"
        >
          {isMuted ? (
            <>
              <VolumeX className="w-3.5 h-3.5 text-slate-700" />
              <span>{policyMutedFallback ? 'Tap for Audio' : 'Muted'}</span>
            </>
          ) : (
            <>
              <Volume2 className="w-3.5 h-3.5 text-slate-800" />
              <span>Audio On</span>
            </>
          )}
        </button>
      )}

      {showControls && (
        <button
          type="button"
          data-intro-continue="true"
          onClick={onVideoEnded}
          aria-label="Continue to Vidur"
          className="intro-continue-button fixed bottom-[max(1rem,env(safe-area-inset-bottom))] right-3 sm:bottom-6 sm:right-6 z-50 inline-flex items-center justify-center rounded-full bg-white/90 hover:bg-white p-3 text-slate-900 border border-slate-200/80 shadow-lg backdrop-blur-md transition-transform hover:scale-105 active:scale-95 cursor-pointer"
        >
          <ArrowRight className="h-5 w-5" aria-hidden="true" />
        </button>
      )}

      {/* Graceful Autoplay Recovery Overlay if browser blocks playback altogether */}
      {showControls && autoplayBlocked && !loadFailed && (
        <div className="fixed inset-0 z-40 flex items-center justify-center pointer-events-auto bg-white/30 backdrop-blur-[2px]">
          <button
            type="button"
            onClick={handleManualPlay}
            className="inline-flex items-center gap-2.5 px-6 py-3 rounded-full bg-white hover:bg-slate-50 text-slate-900 font-semibold border border-slate-200 shadow-xl transition-all active:scale-95"
          >
            <Play className="w-4 h-4 fill-current" />
            <span>Play Vidur Intro</span>
          </button>
        </div>
      )}
    </>
  );
};
