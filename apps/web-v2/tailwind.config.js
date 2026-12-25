/** @type {import('tailwindcss').Config} */
const v = (name) => `rgb(var(--${name}) / <alpha-value>)`;

export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        bg: v('bg'),
        surface: v('surface'),
        raised: v('raised'),
        line: v('line'),
        ink: v('ink'),
        dim: v('dim'),
        faint: v('faint'),
        accent: { DEFAULT: v('accent'), soft: v('accent-soft') },
        cyan: v('cyan'),
        violet: v('violet'),
        ok: v('ok'),
        warn: v('warn'),
        err: v('err'),
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
        display: ['"Space Grotesk"', 'Inter', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'monospace'],
      },
      fontSize: {
        micro: ['10.5px', { lineHeight: '14px', letterSpacing: '0.06em' }],
      },
      transitionTimingFunction: {
        out: 'cubic-bezier(0.16, 1, 0.3, 1)',
        spring: 'cubic-bezier(0.34, 1.56, 0.64, 1)',
      },
      keyframes: {
        rise: { from: { opacity: 0, transform: 'translateY(8px)' }, to: { opacity: 1, transform: 'none' } },
        fade: { from: { opacity: 0 }, to: { opacity: 1 } },
        pop: { from: { opacity: 0, transform: 'scale(0.97)' }, to: { opacity: 1, transform: 'none' } },
        pulseDot: { '0%,100%': { opacity: 0.35 }, '50%': { opacity: 1 } },
        shimmer: { from: { backgroundPosition: '200% 0' }, to: { backgroundPosition: '-200% 0' } },
        dash: { to: { strokeDashoffset: '-14' } },
        blink: { '0%,92%,100%': { transform: 'scaleY(1)' }, '96%': { transform: 'scaleY(0.1)' } },
      },
      animation: {
        rise: 'rise 260ms cubic-bezier(0.16,1,0.3,1) both',
        fade: 'fade 200ms ease-out both',
        pop: 'pop 240ms cubic-bezier(0.16,1,0.3,1) both',
        pulseDot: 'pulseDot 1.2s ease-in-out infinite',
        shimmer: 'shimmer 2.2s linear infinite',
        blink: 'blink 3.2s ease-in-out infinite',
      },
    },
  },
  plugins: [],
};
