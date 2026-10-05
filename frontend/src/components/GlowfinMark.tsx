// The Glowfin mark: a friendly anglerfish whose glowing lure lights up the cited line.
// Drawn on a 64x64 grid; gradient ids come from useId so several marks can share a page.

import { useId } from "react";

export function GlowfinMark({
  size = 28,
  className,
}: {
  size?: number;
  className?: string;
}) {
  const id = useId().replace(/:/g, "");
  const body = `${id}-body`;
  const glow = `${id}-glow`;

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      className={className}
      aria-hidden="true"
      focusable="false"
    >
      <defs>
        <linearGradient id={body} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#7B61FF" />
          <stop offset="1" stopColor="#4C7DFF" />
        </linearGradient>
        <radialGradient
          id={glow}
          cx="52"
          cy="16.5"
          r="13"
          gradientUnits="userSpaceOnUse"
        >
          <stop offset="0" stopColor="#FFE27A" stopOpacity="0.8" />
          <stop offset="1" stopColor="#FFE27A" stopOpacity="0" />
        </radialGradient>
      </defs>
      <circle cx="52" cy="16.5" r="13" fill={`url(#${glow})`} />
      <path
        d="M18 34C12 29 6 28 4.5 31.5C3.5 34 5 36.5 6.5 38C5 39.5 3.5 42 4.5 44.5C6 48 12 47 18 42Z"
        fill="#6B63F5"
      />
      <path
        d="M16 33C22 24 32 21 40 23C47 25 51 32 50.5 38C50 45 45 51 37 52.5C28 54 20 49 16 43Z"
        fill={`url(#${body})`}
      />
      <path
        d="M22 47.5C27 52 33 53 38 52C44 50.6 48.4 46.6 49.2 42.2C44 46 33 48.5 22 47.5Z"
        fill="#D4DAFF"
        opacity="0.45"
      />
      <path
        d="M31 42.5C27 41.5 22 44 21.5 48.5C25.5 50 29.5 48.5 31.5 46.5Z"
        fill="#A8B6FF"
      />
      <circle cx="39.5" cy="33.5" r="5.6" fill="#FFFFFF" />
      <circle cx="40.6" cy="34.1" r="3.1" fill="#1A1240" />
      <circle cx="41.9" cy="32.6" r="1.25" fill="#FFFFFF" />
      <path
        d="M42 44.4Q45.2 46.8 47.8 43.8"
        fill="none"
        stroke="#1A1240"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
      <path
        d="M35 23C34 13 45 8 51 12"
        fill="none"
        stroke="#8E9BFF"
        strokeWidth="2.2"
        strokeLinecap="round"
      />
      <circle cx="52" cy="16.5" r="5.2" fill="#FFD45C" />
      <circle cx="52" cy="16.5" r="3.4" fill="#FFF7DC" />
      <path
        d="M49.7 16.5h4.6"
        stroke="#FF9F43"
        strokeWidth="1.5"
        strokeLinecap="round"
      />
    </svg>
  );
}
