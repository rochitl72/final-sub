/** DriveLegal design tokens -- CSS variables so one class works in light and dark (see index.css). */
/** @type {import('tailwindcss').Config} */
const v = (n) => `rgb(var(--${n}) / <alpha-value>)`;
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: v('ink'),
        navy: { DEFAULT: v('navy'), mid: v('navy-mid'), light: v('navy-light'), card: v('navy-card'), border: v('navy-border') },
        brand: { DEFAULT: v('brand'), dark: v('brand-dark'), light: v('brand-light'), pale: v('brand-pale') },
        mist: { DEFAULT: v('mist'), soft: v('mist-soft'), dim: v('mist-dim') },
        accent: v('accent'),
      },
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'Noto Sans', 'sans-serif'],
        display: ['"Source Serif 4"', 'Georgia', 'Cambria', 'serif'],
      },
      boxShadow: {
        glow: '0 0 24px rgb(var(--brand) / 0.40)',
        'glow-lg': '0 0 36px rgb(var(--brand-light) / 0.55)',
        card: '0 6px 24px rgb(var(--brand) / 0.15)',
      },
      keyframes: {
        rise: { from: { opacity: '0', transform: 'translateY(8px)' }, to: { opacity: '1', transform: 'none' } },
        'slide-l': { from: { opacity: '0', transform: 'translateX(-14px)' }, to: { opacity: '1', transform: 'none' } },
        'slide-r': { from: { opacity: '0', transform: 'translateX(14px)' }, to: { opacity: '1', transform: 'none' } },
        float: { '0%,100%': { transform: 'translateY(0)' }, '50%': { transform: 'translateY(-8px)' } },
        dot: { '0%,80%,100%': { opacity: '0.3' }, '40%': { opacity: '1' } },
        sheet: { from: { transform: 'translateY(100%)' }, to: { transform: 'none' } },
        pop: { from: { opacity: '0', transform: 'scale(0.96)' }, to: { opacity: '1', transform: 'none' } },
        drift: { '0%': { transform: 'translate(0,0)' }, '100%': { transform: 'translate(-36px,-26px)' } },
      },
      animation: {
        rise: 'rise .28s ease-out both',
        'slide-l': 'slide-l .25s ease-out both',
        'slide-r': 'slide-r .25s ease-out both',
        float: 'float 3.6s ease-in-out infinite',
        dot: 'dot 1.2s infinite ease-in-out',
        sheet: 'sheet .28s cubic-bezier(.2,.8,.2,1) both',
        pop: 'pop .2s ease-out both',
        drift: 'drift 20s ease-in-out infinite alternate',
      },
    },
  },
  plugins: [],
};
