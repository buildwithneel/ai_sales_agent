import React from 'react';

export interface RouteLoadingFallbackProps {
  fullScreen?: boolean;
  label?: string;
}

/**
 * Minimal theme-aware loading fallback rendered while lazy route chunks load.
 */
export const RouteLoadingFallback: React.FC<RouteLoadingFallbackProps> = ({
  fullScreen = false,
  label = 'Loading workspace...',
}) => {
  return (
    <div
      role="status"
      aria-live="polite"
      aria-label={label}
      className={
        fullScreen
          ? 'min-h-[100dvh] w-full bg-background text-foreground flex items-center justify-center p-6'
          : 'w-full min-h-[50vh] flex items-center justify-center p-8 text-foreground'
      }
    >
      <div className="flex flex-col items-center gap-3">
        <div
          className="w-7 h-7 rounded-full border-2 border-primary/25 border-t-primary animate-spin"
          aria-hidden="true"
        />
        <span className="text-xs font-medium text-foreground-secondary tracking-wide">
          {label}
        </span>
      </div>
    </div>
  );
};

export default RouteLoadingFallback;
