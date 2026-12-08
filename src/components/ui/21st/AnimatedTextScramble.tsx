import React, { useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { useViewportAnimationState } from '../../../hooks/useViewportAnimationState';

export interface AnimatedTextScrambleProps {
  text: string;
  speed?: number;
  scrambleChars?: string;
  className?: string;
  onComplete?: () => void;
}

export const AnimatedTextScramble: React.FC<AnimatedTextScrambleProps> = ({
  text,
  speed = 30,
  scrambleChars = 'ABCDEFGHJKMNOPQRSTUVWXYZ0123456789!@#$%^&*',
  className = '',
  onComplete,
}) => {
  const containerRef = useRef<HTMLSpanElement>(null);
  const { shouldAnimate, prefersReducedMotion } = useViewportAnimationState(containerRef, 0.05);
  const [displayedText, setDisplayedText] = useState(() => (prefersReducedMotion ? text : ''));
  const [isCompleted, setIsCompleted] = useState(prefersReducedMotion);
  const iterationRef = useRef(0);
  const onCompleteRef = useRef(onComplete);
  const notifiedTextRef = useRef<string | null>(null);

  useEffect(() => {
    onCompleteRef.current = onComplete;
  }, [onComplete]);

  useEffect(() => {
    iterationRef.current = 0;
    notifiedTextRef.current = null;
    if (prefersReducedMotion) {
      setDisplayedText(text);
      setIsCompleted(true);
    } else {
      setDisplayedText('');
      setIsCompleted(false);
    }
  }, [text, prefersReducedMotion]);

  useEffect(() => {
    if (isCompleted && notifiedTextRef.current !== text) {
      notifiedTextRef.current = text;
      onCompleteRef.current?.();
    }
  }, [isCompleted, text]);

  useEffect(() => {
    if (prefersReducedMotion || isCompleted || !shouldAnimate) return;

    const maxIterations = text.length;

    const interval = setInterval(() => {
      const iter = iterationRef.current;
      setDisplayedText(
        text
          .split('')
          .map((char, index) => {
            if (char === ' ') return ' ';
            if (index < iter) return text[index];
            return scrambleChars[Math.floor(Math.random() * scrambleChars.length)];
          })
          .join('')
      );

      iterationRef.current += 0.5;

      if (iterationRef.current >= maxIterations) {
        setDisplayedText(text);
        clearInterval(interval);
        setIsCompleted(true);
      }
    }, speed);

    return () => clearInterval(interval);
  }, [text, speed, scrambleChars, shouldAnimate, prefersReducedMotion, isCompleted]);

  return (
    <motion.span
      ref={containerRef}
      initial={prefersReducedMotion ? false : { opacity: 0.7 }}
      animate={{ opacity: 1 }}
      className={`font-mono leading-relaxed ${className}`}
    >
      {displayedText}
    </motion.span>
  );
};

export default AnimatedTextScramble;
