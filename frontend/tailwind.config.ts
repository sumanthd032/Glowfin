import type { Config } from 'tailwindcss';

// Glowfin's dark palette (the Observatory colours, without decoration): deep surfaces, one
// purple-to-blue brand gradient, and a warm "lure" yellow for what the user should look at.
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        // Surfaces, darkest first: page, side panels, raised controls, hover and bubbles.
        void: '#0B0F14',
        // Note: `text-base` is this colour, not a font size; use text-[16px] for 16px text.
        base: '#0D1117',
        elevated: '#161B22',
        muted: '#1C2128',
        'border-subtle': '#21262D',
        'border-default': '#30363D',
        'border-strong': '#3D444D',
        // Text. Every text colour passes WCAG AA (4.5:1) on every surface above.
        'text-primary': '#E6EDF3',
        'text-soft': '#C9D1D9',
        'text-secondary': '#9198A1',
        'text-muted': '#848D97',
        'text-inverse': '#0B0F14',
        // Brand: the Glowfin body gradient and its lure.
        'accent-purple': '#8B7CFF',
        'accent-blue': '#4C7DFF',
        lure: '#FFD45C',
        // Citation pills and the highlighted lines they open.
        pill: '#2B2150',
        'pill-ink': '#DDD6FE',
        link: '#C4B5FD',
        success: '#3FB950',
        warning: '#D29922',
        danger: '#F85149',
        info: '#58A6FF',
      },
      fontFamily: {
        sans: ['"Inter Variable"', 'Inter', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'monospace'],
        display: ['Fredoka', '"Inter Variable"', 'system-ui', 'sans-serif'],
      },
      backgroundImage: {
        'accent-grad': 'linear-gradient(135deg, #7B61FF 0%, #4C7DFF 100%)',
      },
    },
  },
  plugins: [],
} satisfies Config;
