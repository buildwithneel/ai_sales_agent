import React from 'react';

export interface BrandLogoProps {
  variant?: 'full' | 'icon';
  alt?: string;
  className?: string;
  pictureClassName?: string;
  priority?: boolean;
  eager?: boolean;
  sizes?: string;
}

/**
 * Responsive, transparent WebP + PNG brand logo with explicit dimensions
 * to prevent layout shifts and minimize transfer bytes across viewports.
 */
export const BrandLogo: React.FC<BrandLogoProps> = ({
  variant = 'full',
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

  return (
    <picture className={pictureClassName}>
      {isIcon ? (
        <source type="image/webp" srcSet="/logo-icon-96.webp" />
      ) : (
        <source
          type="image/webp"
          srcSet="/logo-320.webp 320w, /logo-480.webp 480w"
          sizes={sizes}
        />
      )}
      <img
        src={isIcon ? '/logo-icon-96.png' : '/logo.png'}
        alt={alt}
        width={isIcon ? 96 : 480}
        height={isIcon ? 96 : 150}
        loading={priority || eager ? 'eager' : 'lazy'}
        decoding="async"
        {...fetchPriorityAttr}
        className={className}
      />
    </picture>
  );
};

export default BrandLogo;
