/** @type {import('tailwindcss').Config} */
const v = (name) => `rgb(var(--${name}) / <alpha-value>)`;

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        // All colours are CSS variables (see index.css) so one class works in
        // both light and dark mode. Brand blue #4f7a5e is the same family as
        // the citizen PWA.
        brand: { DEFAULT: v('brand'), dark: v('brand-dark'), light: v('brand-light'), pale: v('brand-pale'), deep: v('brand-deep') },
        ink: v('ink'),
        card: v('card'),
        surface: { DEFAULT: v('surface'), card: v('card'), border: v('line'), raised: v('raised') },
        muted: v('muted'),
        accent: v('accent'),
        gold: v('gold'),
        ok: { DEFAULT: v('ok'), soft: v('ok-soft') },
        warn: { DEFAULT: v('warn'), soft: v('warn-soft') },
        danger: { DEFAULT: v('danger'), soft: v('danger-soft') },
      },
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        display: ['"Source Serif 4"', 'Georgia', 'Cambria', 'serif'],
      },
      boxShadow: {
        card: '0 1px 2px rgb(var(--shadow) / 0.06), 0 8px 24px -12px rgb(var(--shadow) / 0.12)',
        raised: '0 12px 40px -12px rgb(var(--brand) / 0.35)',
        glow: '0 0 0 1px rgb(var(--brand) / 0.35), 0 8px 30px -6px rgb(var(--brand) / 0.55)',
      },
      keyframes: {
        rise: { '0%': { opacity: 0, transform: 'translateY(8px)' }, '100%': { opacity: 1, transform: 'none' } },
        pulseSoft: { '0%,100%': { opacity: 1 }, '50%': { opacity: 0.45 } },
        glowPulse: { '0%,100%': { boxShadow: '0 0 0 0 rgb(var(--brand) / 0.55)' }, '50%': { boxShadow: '0 0 0 9px rgb(var(--brand) / 0)' } },
        drift: { '0%': { transform: 'translate(0,0)' }, '100%': { transform: 'translate(-40px,-30px)' } },
      },
      animation: {
        rise: 'rise .5s cubic-bezier(.2,.7,.2,1) both',
        pulseSoft: 'pulseSoft 2.2s ease-in-out infinite',
        glowPulse: 'glowPulse 2.4s ease-out infinite',
        drift: 'drift 18s ease-in-out infinite alternate',
      },
    },
  },
  plugins: [],
};
