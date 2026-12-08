import React from 'react';

export interface CrowdProspectAvatarProps {
  variant: number;
  className?: string;
}

/**
 * Self-contained editorial SVG prospect silhouettes themed via currentColor
 * and CSS variables to eliminate external image dependencies.
 */
export const CrowdProspectAvatar: React.FC<CrowdProspectAvatarProps> = ({
  variant,
  className = '',
}) => {
  const v = ((variant % 6) + 6) % 6;

  return (
    <svg
      viewBox="0 0 88 128"
      fill="none"
      className={className}
      aria-hidden="true"
    >
      {/* Shoulders / Jacket */}
      <path
        d="M14 128 C14 96, 26 84, 44 84 C62 84, 74 96, 74 128 Z"
        fill="var(--surface)"
        stroke="currentColor"
        strokeWidth="2.4"
        strokeLinejoin="round"
      />
      {/* Subtle Collar / Lapel */}
      {v % 2 === 0 ? (
        <path
          d="M34 86 L44 102 L54 86"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      ) : (
        <path
          d="M35 88 Q44 96 53 88"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
        />
      )}

      {/* Neck */}
      <rect
        x="38"
        y="72"
        width="12"
        height="14"
        rx="4"
        fill="var(--surface)"
        stroke="currentColor"
        strokeWidth="2.2"
      />

      {/* Head */}
      <circle
        cx="44"
        cy="50"
        r="22"
        fill="var(--surface)"
        stroke="currentColor"
        strokeWidth="2.4"
      />

      {/* Hair Variations */}
      {v === 0 && (
        <path
          d="M22 47 C22 28, 36 22, 50 24 C61 26, 66 35, 66 47 C61 38, 52 34, 41 35 C32 36, 26 41, 22 47 Z"
          fill="currentColor"
        />
      )}
      {v === 1 && (
        <>
          <path
            d="M21 50 C20 27, 36 18, 52 21 C64 24, 68 37, 67 52 C62 40, 52 34, 38 35 C29 36, 24 42, 21 50 Z"
            fill="currentColor"
          />
          <circle cx="44" cy="18" r="8" fill="currentColor" />
        </>
      )}
      {v === 2 && (
        <path
          d="M22 44 C24 27, 38 22, 53 25 C61 27, 65 34, 66 44 C59 37, 50 35, 38 36 C30 37, 25 40, 22 44 Z"
          fill="currentColor"
        />
      )}
      {v === 3 && (
        <path
          d="M21 56 C19 32, 32 20, 46 21 C60 22, 69 34, 67 56 C63 40, 56 33, 44 33 C32 33, 25 41, 21 56 Z"
          fill="currentColor"
        />
      )}
      {v === 4 && (
        <>
          <path
            d="M24 38 C26 26, 38 21, 50 23 C58 24, 63 30, 64 38"
            stroke="currentColor"
            strokeWidth="4.5"
            strokeLinecap="round"
          />
          <path
            d="M36 24 L42 17 L48 23 L54 18"
            stroke="currentColor"
            strokeWidth="2.4"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </>
      )}
      {v === 5 && (
        <path
          d="M22 46 C23 29, 34 22, 46 22 C58 22, 65 30, 66 46 C61 36, 51 32, 40 34 C31 35, 25 40, 22 46 Z"
          fill="currentColor"
        />
      )}

      {/* Glasses on select variants */}
      {(v === 1 || v === 3 || v === 5) && (
        <g stroke="currentColor" strokeWidth="1.9">
          <circle cx="37" cy="51" r="5.5" fill="none" />
          <circle cx="52" cy="51" r="5.5" fill="none" />
          <line x1="42.5" y1="51" x2="46.5" y2="51" />
        </g>
      )}

      {/* Eyes */}
      <circle cx="37" cy="51" r="1.8" fill="currentColor" />
      <circle cx="52" cy="51" r="1.8" fill="currentColor" />

      {/* Expression */}
      {v % 3 === 0 ? (
        <path
          d="M39 60 Q44.5 64 50 60"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
        />
      ) : (
        <path
          d="M40 60.5 Q44.5 63 49 59.5"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
        />
      )}

      {/* Phone / Headset indicator on select prospects */}
      {(v === 2 || v === 4) && (
        <path
          d="M65 44 C70 46, 71 56, 66 60"
          stroke="var(--primary)"
          strokeWidth="2.4"
          strokeLinecap="round"
        />
      )}
    </svg>
  );
};
