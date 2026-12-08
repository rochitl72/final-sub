import { Moon, Sun } from 'lucide-react';
import { useTheme } from '../lib/theme';
import { cx } from '../lib/format';

/** Sun/moon switch. The icon shows the mode you will switch TO's opposite: sun while dark. */
export function ThemeToggle({ className }: { className?: string }) {
  const theme = useTheme((s) => s.theme);
  const toggle = useTheme((s) => s.toggle);
  const dark = theme === 'dark';
  return (
    <button
      type="button" onClick={toggle}
      aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'}
      title={dark ? 'Light mode' : 'Dark mode'}
      className={cx('icon-btn relative !h-9 !w-9', className)}
    >
      <Sun size={17} className={cx('absolute transition-all duration-300', dark ? 'rotate-0 opacity-100' : 'rotate-90 scale-50 opacity-0')} />
      <Moon size={17} className={cx('absolute transition-all duration-300', dark ? '-rotate-90 scale-50 opacity-0' : 'rotate-0 opacity-100')} />
    </button>
  );
}
