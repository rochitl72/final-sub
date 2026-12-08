import React from 'react';
import { Sun, Moon } from 'lucide-react';
import { useTheme } from '../lib/theme';

export default function ThemeToggle({ className = '' }: { className?: string }) {
  const { theme, toggle } = useTheme();
  const dark = theme === 'dark';
  return (
    <button
      onClick={toggle}
      aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'}
      title={dark ? 'Light mode' : 'Dark mode'}
      className={`relative w-10 h-10 grid place-items-center rounded-xl border border-surface-border bg-card text-muted hover:text-brand hover:border-brand/50 hover:shadow-glow transition-all focus-ring ${className}`}
    >
      <Sun size={18} className={`absolute transition-all duration-300 ${dark ? 'opacity-0 rotate-90 scale-50' : 'opacity-100'}`} />
      <Moon size={18} className={`absolute transition-all duration-300 ${dark ? 'opacity-100' : 'opacity-0 -rotate-90 scale-50'}`} />
    </button>
  );
}
