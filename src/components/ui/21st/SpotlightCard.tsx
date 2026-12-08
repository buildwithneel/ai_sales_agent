import React, { useEffect, useRef } from 'react';

export interface SpotlightCardProps extends React.HTMLAttributes<HTMLDivElement> {
  children: React.ReactNode;
  spotlightColor?: string;
  className?: string;
}

function isPointerSpotlightDisabled(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false;
  return (
    window.matchMedia('(pointer: coarse)').matches ||
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  );
}

export const SpotlightCard: React.FC<SpotlightCardProps> = ({
  children,
  spotlightColor = 'rgba(59, 130, 246, 0.15)',
  className = '',
  onMouseMove,
  onFocus,
  onBlur,
  onMouseEnter,
  onMouseLeave,
  ...props
}) => {
  const divRef = useRef<HTMLDivElement>(null);
  const glowPrimaryRef = useRef<HTMLDivElement>(null);
  const glowSecondaryRef = useRef<HTMLDivElement>(null);
  const rafIdRef = useRef(0);
  const coordsRef = useRef({ x: 0, y: 0, opacity: 0 });

  useEffect(() => {
    return () => {
      if (rafIdRef.current !== 0) {
        window.cancelAnimationFrame(rafIdRef.current);
        rafIdRef.current = 0;
      }
    };
  }, []);

  const scheduleUpdate = () => {
    if (rafIdRef.current !== 0) return;
    rafIdRef.current = window.requestAnimationFrame(() => {
      rafIdRef.current = 0;
      const { x, y, opacity } = coordsRef.current;
      const container = divRef.current;
      if (container) {
        container.style.setProperty('--sc-x', `${x}px`);
        container.style.setProperty('--sc-y', `${y}px`);
      }
      if (glowPrimaryRef.current) {
        glowPrimaryRef.current.style.opacity = String(opacity);
      }
      if (glowSecondaryRef.current) {
        glowSecondaryRef.current.style.opacity = String(opacity * 0.4);
      }
    });
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    onMouseMove?.(e);
    if (!divRef.current || isPointerSpotlightDisabled()) return;
    const rect = divRef.current.getBoundingClientRect();
    coordsRef.current.x = e.clientX - rect.left;
    coordsRef.current.y = e.clientY - rect.top;
    coordsRef.current.opacity = 1;
    scheduleUpdate();
  };

  const handleFocus = (e: React.FocusEvent<HTMLDivElement>) => {
    onFocus?.(e);
    if (isPointerSpotlightDisabled() || !divRef.current || e.target !== e.currentTarget) return;
    const rect = divRef.current.getBoundingClientRect();
    coordsRef.current.x = rect.width / 2;
    coordsRef.current.y = rect.height / 2;
    coordsRef.current.opacity = 1;
    scheduleUpdate();
  };

  const handleBlur = (e: React.FocusEvent<HTMLDivElement>) => {
    onBlur?.(e);
    if (e.target !== e.currentTarget) return;
    coordsRef.current.opacity = 0;
    scheduleUpdate();
  };

  const handleMouseEnter = (e: React.MouseEvent<HTMLDivElement>) => {
    onMouseEnter?.(e);
    if (isPointerSpotlightDisabled()) return;
    coordsRef.current.opacity = 1;
    scheduleUpdate();
  };

  const handleMouseLeave = (e: React.MouseEvent<HTMLDivElement>) => {
    onMouseLeave?.(e);
    coordsRef.current.opacity = 0;
    scheduleUpdate();
  };

  return (
    <div
      ref={divRef}
      onMouseMove={handleMouseMove}
      onFocus={handleFocus}
      onBlur={handleBlur}
      onMouseEnter={handleMouseEnter}
      onMouseLeave={handleMouseLeave}
      className={`relative rounded-xl border border-border-default bg-surface-0 overflow-hidden transition-colors duration-200 ${className}`}
      {...props}
    >
      <div
        ref={glowPrimaryRef}
        className="pointer-events-none absolute -inset-px opacity-0 transition-opacity duration-300 z-0"
        style={{
          background: `radial-gradient(600px circle at var(--sc-x, 50%) var(--sc-y, 50%), ${spotlightColor}, transparent 40%)`,
        }}
      />
      <div
        ref={glowSecondaryRef}
        className="pointer-events-none absolute inset-0 opacity-0 transition-opacity duration-300 z-0"
        style={{
          background: `radial-gradient(200px circle at var(--sc-x, 50%) var(--sc-y, 50%), rgba(255, 255, 255, 0.08), transparent 80%)`,
        }}
      />
      <div className="relative z-10">{children}</div>
    </div>
  );
};

export default SpotlightCard;
