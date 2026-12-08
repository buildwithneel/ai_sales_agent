import React from 'react';

export interface BrandLogoProps {
  variant?: 'full' | 'icon';
  forceTheme?: 'light' | 'dark';
  alt?: string;
  className?: string;
  pictureClassName?: string;
  priority?: boolean;
  eager?: boolean;
  sizes?: string;
}

/**
 * Responsive, transparent WebP + PNG brand logo with explicit dimensions
 * and automatic light/dark contrasting variants without opaque box backgrounds.
 */
export const BrandLogo: React.FC<BrandLogoProps> = ({
  variant = 'full',
  forceTheme,
  alt = 'Vidur AI Sales Agent',
  className = '',
  pictureClassName = 'inline-flex items-center shrink-0',
  priority = false,
  eager = false,
  sizes = '(max-width: 640px) 150px, 220px',
}) => {
  const isIcon = variant === 'icon';
  const fetchPriorityAttr = priority
    ? ({ fetchpriority: 'high' } as React.ImgHTMLAttributes<HTMLImageElement>)
    : undefined;
  const imgLoading = priority || eager ? 'eager' : 'lazy';

  if (isIcon) {
    return (
      <picture className={pictureClassName}>
        <source type="image/webp" srcSet="/logo-icon-96.webp" />
        <img
          src="/logo-icon-96.png"
          alt={alt}
          width={96}
          height={96}
          loading={imgLoading}
          decoding="async"
          {...fetchPriorityAttr}
          className={className}
        />
      </picture>
    );
  }

  const renderPicture = (mode: 'light' | 'dark', extraVisibilityClass = '') => {
    const isDark = mode === 'dark';
    return (
      <picture className={`${pictureClassName}${extraVisibilityClass ? ` ${extraVisibilityClass}` : ''}`}>
        <source
          type="image/webp"
          srcSet={
            isDark
              ? '/logo-dark-320.webp 320w, /logo-dark-480.webp 480w'
              : '/logo-320.webp 320w, /logo-480.webp 480w'
          }
          sizes={sizes}
        />
        <img
          src={isDark ? '/logo-dark.png' : '/logo.png'}
          alt={alt}
          width={480}
          height={150}
          loading={imgLoading}
          decoding="async"
          {...fetchPriorityAttr}
          className={className}
        />
      </picture>
    );
  };

  if (forceTheme === 'light' || forceTheme === 'dark') {
    return renderPicture(forceTheme);
  }

  return (
    <>
      {renderPicture('light', 'dark:hidden')}
      {renderPicture('dark', 'hidden dark:inline-flex')}
    </>
  );
};

export default BrandLogo;
