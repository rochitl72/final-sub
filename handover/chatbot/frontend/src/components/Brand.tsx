import { cx } from '../lib/format';

/** The DriveLegal mark: logo.png in a glossy white disc with an optional glow / halo. */
export function Logo({ size = 40, glow = false, halo = false, vanish = false, className }: { size?: number; glow?: boolean; halo?: boolean; vanish?: boolean; className?: string }) {
  const inner = Math.round(size * 0.8);
  return (
    <span className={cx(vanish && 'logo-vanish', 'relative inline-flex shrink-0 items-center justify-center', className)} style={{ width: size, height: size }}>
      {false && halo && (
        <span className="absolute inset-0 scale-[1.45] rounded-full" style={{ background: 'radial-gradient(circle, rgba(79,122,94,0.45), rgba(79,122,94,0) 70%)' }} />
      )}
      <span
        className={cx('relative flex items-center justify-center overflow-hidden rounded-full border-[1.5px] border-white/35 bg-white', false && glow && 'shadow-glow-lg')}
        style={{ width: size, height: size }}
      >
        <img src="/logo.png" alt="" width={inner} height={inner} className="rounded-full object-cover" draggable={false} />
      </span>
    </span>
  );
}

export function FloatingLogo({ size = 96 }: { size?: number }) {
  return (
    <span>
      <Logo size={size} glow halo />
    </span>
  );
}
