import React, { useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { useViewportAnimationState } from '../../../hooks/useViewportAnimationState';

export interface AnimatedTypingEffectProps {
  text: string;
  speed?: number; // ms per character
  cursor?: boolean;
  className?: string;
  onComplete?: () => void;
}

export const AnimatedTypingEffect: React.FC<AnimatedTypingEffectProps> = ({
  text,
  speed = 25,
  cursor = true,
  className = '',
  onComplete,
}) => {
  const containerRef = useRef<HTMLSpanElement>(null);
  const { shouldAnimate, prefersReducedMotion } = useViewportAnimationState(containerRef, 0.05);
  const [displayedText, setDisplayedText] = useState(() => (prefersReducedMotion ? text : ''));
  const [isDone, setIsDone] = useState(prefersReducedMotion);
  const indexRef = useRef(0);
  const onCompleteRef = useRef(onComplete);
  const notifiedTextRef = useRef<string | null>(null);

  useEffect(() => {
    onCompleteRef.current = onComplete;
  }, [onComplete]);

  useEffect(() => {
    indexRef.current = 0;
    notifiedTextRef.current = null;
    if (prefersReducedMotion) {
      setDisplayedText(text);
      setIsDone(true);
      return;
    }
    setDisplayedText('');
    setIsDone(false);
  }, [text, prefersReducedMotion]);

  useEffect(() => {
    if (isDone && notifiedTextRef.current !== text) {
      notifiedTextRef.current = text;
      onCompleteRef.current?.();
    }
  }, [isDone, text]);

  useEffect(() => {
    if (prefersReducedMotion || isDone || !shouldAnimate) return;

    const timer = setInterval(() => {
      if (indexRef.current < text.length) {
        indexRef.current += 1;
        setDisplayedText(text.slice(0, indexRef.current));
      } else {
        setIsDone(true);
        clearInterval(timer);
      }
    }, speed);

    return () => clearInterval(timer);
  }, [text, speed, shouldAnimate, prefersReducedMotion, isDone]);

  return (
    <span ref={containerRef} className={`inline-block font-sans leading-relaxed ${className}`}>
      {displayedText}
      {cursor && !isDone && (
        <motion.span
          animate={shouldAnimate ? { opacity: [1, 0] } : { opacity: 1 }}
          transition={shouldAnimate ? { repeat: Infinity, duration: 0.7 } : { duration: 0 }}
          className="inline-block ml-0.5 font-semibold text-primary"
        >
          |
        </motion.span>
      )}
    </span>
  );
};

export default AnimatedTypingEffect;
