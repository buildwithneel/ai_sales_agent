import { useEffect, useState } from 'react';

export interface ViewportAnimationState {
  isInView: boolean;
  isTabVisible: boolean;
  prefersReducedMotion: boolean;
  shouldAnimate: boolean;
}

/**
 * Shared hook tracking IntersectionObserver visibility, document tab visibility,
 * and prefers-reduced-motion so off-screen or backgrounded animations pause cleanly.
 */
export function useViewportAnimationState(
  ref: React.RefObject<HTMLElement | null>,
  threshold = 0.05
): ViewportAnimationState {
  const [isInView, setIsInView] = useState(true);
  const [isTabVisible, setIsTabVisible] = useState<boolean>(() =>
    typeof document !== 'undefined' ? !document.hidden : true
  );
  const [prefersReducedMotion, setPrefersReducedMotion] = useState<boolean>(() =>
    typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      ? window.matchMedia('(prefers-reduced-motion: reduce)').matches
      : false
  );

  useEffect(() => {
    const el = ref.current;
    if (!el || typeof IntersectionObserver === 'undefined') return;

    const observer = new IntersectionObserver(
      (entries) => {
        const entry = entries[0];
        if (entry) {
          setIsInView(entry.isIntersecting);
        }
      },
      { threshold }
    );

    observer.observe(el);
    return () => observer.disconnect();
  }, [ref, threshold]);

  useEffect(() => {
    if (typeof document === 'undefined') return;
    const handleVisibility = () => setIsTabVisible(!document.hidden);
    document.addEventListener('visibilitychange', handleVisibility);
    return () => document.removeEventListener('visibilitychange', handleVisibility);
  }, []);

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    setPrefersReducedMotion(mq.matches);
    const onChange = (e: MediaQueryListEvent) => setPrefersReducedMotion(e.matches);
    mq.addEventListener?.('change', onChange);
    return () => mq.removeEventListener?.('change', onChange);
  }, []);

  return {
    isInView,
    isTabVisible,
    prefersReducedMotion,
    shouldAnimate: isInView && isTabVisible && !prefersReducedMotion,
  };
}
