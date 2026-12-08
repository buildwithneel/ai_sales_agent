import React, { useCallback, useEffect, useState } from 'react';
import { Play, Volume2, VolumeX } from 'lucide-react';
import introVideoSrc from '../../../video/index.mp4';

interface IntroVideoProps {
  videoRef: React.RefObject<HTMLVideoElement>;
  onVideoEnded: () => void;
  onVideoReady: () => void;
  paused?: boolean;
  showControls?: boolean;
}

/**
 * Headless HTMLVideoElement controller feeding "video/index.mp4" into Three.js VideoTexture.
 * Starts unmuted with default audio enabled; if strict browser policy blocks cold unmuted autoplay,
 * falls back seamlessly to muted playback and unmutes immediately on the first user interaction.
 */
export const IntroVideo: React.FC<IntroVideoProps> = ({
  videoRef,
  onVideoEnded,
  onVideoReady,
  paused = false,
  showControls = true,
}) => {
  const [autoplayBlocked, setAutoplayBlocked] = useState(false);
  const [isMuted, setIsMuted] = useState(false);
  const [policyMutedFallback, setPolicyMutedFallback] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);

  const attemptUnmutedPlay = useCallback(() => {
    const el = videoRef.current;
    if (!el) return;
    el.muted = false;
    setIsMuted(false);
    setPolicyMutedFallback(false);
    const p = el.play();
    if (p && typeof p.catch === 'function') {
      p.catch(() => {
        el.muted = true;
        setIsMuted(true);
        setPolicyMutedFallback(true);
        el.play().catch(() => {
          setAutoplayBlocked(true);
        });
      });
    }
  }, [videoRef]);

  useEffect(() => {
    const el = videoRef.current;
    if (!el) return;

    if (paused) {
      el.pause();
      return;
    }

    attemptUnmutedPlay();
  }, [videoRef, paused, attemptUnmutedPlay]);

  // If browser policy forced temporary mute on cold load, automatically restore audio on first interaction
  useEffect(() => {
    if (!policyMutedFallback) return;

    const unlockAudio = () => {
      const el = videoRef.current;
      if (!el) return;
      el.muted = false;
      setIsMuted(false);
      setPolicyMutedFallback(false);
      el.play().catch(() => {
        // Keep current playback running if still blocked
      });
    };

    window.addEventListener('pointerdown', unlockAudio, { once: true, capture: true });
    window.addEventListener('keydown', unlockAudio, { once: true, capture: true });
    return () => {
      window.removeEventListener('pointerdown', unlockAudio, { capture: true });
      window.removeEventListener('keydown', unlockAudio, { capture: true });
    };
  }, [policyMutedFallback, videoRef]);

  const handleManualPlay = () => {
    const el = videoRef.current;
    if (!el) return;
    el.muted = false;
    setIsMuted(false);
    setPolicyMutedFallback(false);
    el.play()
      .then(() => setAutoplayBlocked(false))
      .catch(() => {
        el.muted = true;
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
    el.muted = nextMuted;
    setIsMuted(nextMuted);
    setPolicyMutedFallback(false);
    if (!nextMuted && el.paused) {
      el.play().catch(() => {});
    }
  };

  return (
    <>
      {/* Hidden non-display-none video decoder supplying THREE.VideoTexture */}
      <video
        ref={videoRef}
        src={introVideoSrc}
        autoPlay
        muted={isMuted}
        playsInline
        preload="auto"
        crossOrigin="anonymous"
        onLoadedMetadata={onVideoReady}
        onCanPlay={onVideoReady}
        onEnded={onVideoEnded}
        onError={() => setLoadFailed(true)}
        style={{
          position: 'fixed',
          top: '-4px',
          left: '-4px',
          width: '2px',
          height: '2px',
          opacity: 0.001,
          pointerEvents: 'none',
        }}
        aria-hidden="true"
      />

      {/* Minimal white-frosted audio toggle pill in top-right corner */}
      {showControls && !autoplayBlocked && !loadFailed && (
        <button
          type="button"
          onClick={handleToggleMute}
          aria-label={isMuted ? 'Enable intro audio' : 'Mute intro audio'}
          className="fixed top-4 right-4 sm:top-6 sm:right-6 z-40 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-white/85 hover:bg-white text-slate-900 border border-slate-200/80 backdrop-blur-md text-xs font-medium shadow-lg transition-colors"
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
