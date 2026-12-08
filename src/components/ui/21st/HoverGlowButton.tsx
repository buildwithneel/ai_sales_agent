import React, { useEffect, useState } from 'react';
import { motion, HTMLMotionProps } from 'framer-motion';

export interface HoverGlowButtonProps extends HTMLMotionProps<'button'> {
  children: React.ReactNode;
  glowColor?: string;
  className?: string;
}

export const HoverGlowButton: React.FC<HoverGlowButtonProps> = ({
  children,
  glowColor = 'rgba(245, 158, 11, 0.4)',
  className = '',
  ...props
}) => {
  const [motionCaps, setMotionCaps] = useState<{ canHover: boolean; reducedMotion: boolean }>(() => {
    if (typeof window === 'undefined' || !window.matchMedia) {
      return { canHover: true, reducedMotion: false };
    }
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const canHover = window.matchMedia('(hover: hover) and (pointer: fine)').matches && !reducedMotion;
    return { canHover, reducedMotion };
  });

  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return;
    const hoverMq = window.matchMedia('(hover: hover) and (pointer: fine)');
    const motionMq = window.matchMedia('(prefers-reduced-motion: reduce)');
    const update = () => {
      const reducedMotion = motionMq.matches;
      setMotionCaps({ canHover: hoverMq.matches && !reducedMotion, reducedMotion });
    };
    hoverMq.addEventListener?.('change', update);
    motionMq.addEventListener?.('change', update);
    return () => {
      hoverMq.removeEventListener?.('change', update);
      motionMq.removeEventListener?.('change', update);
    };
  }, []);

  return (
    <motion.button
      whileHover={motionCaps.canHover ? { scale: 1.02 } : undefined}
      whileTap={motionCaps.reducedMotion ? undefined : { scale: 0.98 }}
      className={`relative inline-flex items-center justify-center rounded-xl font-bold transition-all duration-300 group overflow-hidden cursor-pointer ${className}`}
      {...props}
    >
      {/* Ambient Outer Glow (fine hover pointers only) */}
      <div
        className="hidden [@media(hover:hover)]:block absolute -inset-1 rounded-xl opacity-0 group-hover:opacity-100 transition-opacity duration-300 blur-md pointer-events-none"
        style={{ backgroundColor: glowColor }}
      />

      {/* Shimmering Border Animation (fine hover pointers only) */}
      <span className="hidden [@media(hover:hover)]:block absolute inset-0 rounded-xl bg-gradient-to-r from-transparent via-white/20 to-transparent -translate-x-full group-hover:translate-x-full transition-transform duration-1000 ease-in-out pointer-events-none" />

      <span className="relative z-10 flex items-center justify-center gap-2">{children}</span>
    </motion.button>
  );
};

export default HoverGlowButton;
