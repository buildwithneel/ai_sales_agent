import React, { useEffect, useRef, useState } from 'react';

export interface SpotlightCursorProps {
  className?: string;
  size?: number;
  color?: string;
}

function shouldDisableSpotlight(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return false;
  }
  return (
    window.matchMedia('(pointer: coarse)').matches ||
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  );
}

export const SpotlightCursor: React.FC<SpotlightCursorProps> = ({
  className = '',
  size = 500,
  color = 'rgba(59, 130, 246, 0.07)',
}) => {
  const overlayRef = useRef<HTMLDivElement | null>(null);
  const [disabled, setDisabled] = useState<boolean>(shouldDisableSpotlight);

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;

    const coarseQuery = window.matchMedia('(pointer: coarse)');
    const motionQuery = window.matchMedia('(prefers-reduced-motion: reduce)');

    const syncDisabled = () => {
      setDisabled(coarseQuery.matches || motionQuery.matches);
    };

    syncDisabled();
    coarseQuery.addEventListener?.('change', syncDisabled);
    motionQuery.addEventListener?.('change', syncDisabled);
    return () => {
      coarseQuery.removeEventListener?.('change', syncDisabled);
      motionQuery.removeEventListener?.('change', syncDisabled);
    };
  }, []);

  useEffect(() => {
    if (disabled) return;

    let rafId = 0;
    let pendingX = -1000;
    let pendingY = -1000;
    let isVisible = false;

    const commitFrame = () => {
      rafId = 0;
      const el = overlayRef.current;
      if (!el) return;
      el.style.setProperty('--spotlight-x', `${pendingX}px`);
      el.style.setProperty('--spotlight-y', `${pendingY}px`);
      el.style.opacity = isVisible ? '1' : '0';
    };

    const scheduleFrame = () => {
      if (rafId === 0) {
        rafId = window.requestAnimationFrame(commitFrame);
      }
    };

    const handleMouseMove = (e: MouseEvent) => {
      pendingX = e.clientX;
      pendingY = e.clientY;
      isVisible = true;
      scheduleFrame();
    };

    const handleMouseLeave = () => {
      isVisible = false;
      scheduleFrame();
    };

    window.addEventListener('mousemove', handleMouseMove, { passive: true });
    document.addEventListener('mouseleave', handleMouseLeave);

    return () => {
      if (rafId !== 0) {
        window.cancelAnimationFrame(rafId);
      }
      window.removeEventListener('mousemove', handleMouseMove);
      document.removeEventListener('mouseleave', handleMouseLeave);
    };
  }, [disabled]);

  if (disabled) return null;

  return (
    <div
      ref={overlayRef}
      aria-hidden="true"
      className={`fixed inset-0 pointer-events-none z-10 transition-opacity duration-300 ${className}`}
      style={{
        opacity: 0,
        background: `radial-gradient(${size}px circle at var(--spotlight-x, -1000px) var(--spotlight-y, -1000px), ${color}, transparent 80%)`,
      }}
    />
  );
};

export default SpotlightCursor;
