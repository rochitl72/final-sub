import React from 'react';

/** Animated progress ring with centre label. */
export function Ring({
  value, size = 132, stroke = 12, label, sub, tone = 'brand', onDark = false,
}: { onDark?: boolean; value: number; size?: number; stroke?: number; label: string; sub?: string; tone?: 'brand' | 'ok' | 'warn' | 'danger' }) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const pct = Math.max(0, Math.min(100, value));
  const colour = { brand: 'rgb(var(--brand))', ok: 'rgb(var(--ok))', warn: 'rgb(var(--warn))', danger: 'rgb(var(--danger))' }[tone];
  const gid = `ring-${tone}-${size}`;
  return (
    <div className="relative" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90">
        <defs>
          <linearGradient id={gid} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor={colour} />
            <stop offset="100%" stopColor="rgb(var(--accent))" />
          </linearGradient>
        </defs>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={onDark ? 'rgba(255,255,255,0.22)' : 'rgb(var(--line))'} strokeWidth={stroke} />
        <circle
          cx={size / 2} cy={size / 2} r={r} fill="none" stroke={`url(#${gid})`} strokeWidth={stroke}
          strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c - (c * pct) / 100}
          style={{ transition: 'stroke-dashoffset 1.1s cubic-bezier(.2,.7,.2,1)' }}
        />
      </svg>
      <div className="absolute inset-0 grid place-items-center text-center">
        <div>
          <div className={`font-display text-2xl font-bold tabular-nums leading-none ${onDark ? 'text-white' : 'text-ink'}`}>{label}</div>
          {sub && <div className={`text-[10px] uppercase tracking-[0.14em] mt-1 ${onDark ? 'text-white/70' : 'text-muted'}`}>{sub}</div>}
        </div>
      </div>
    </div>
  );
}

/** Horizontal gradient bar list (ranked). */
export function BarList({ items }: { items: { label: string; value: number; hint?: string; focus?: boolean }[] }) {
  const max = Math.max(...items.map((i) => i.value), 1);
  return (
    <div className="space-y-3">
      {items.map((i) => (
        <div key={i.label}>
          <div className="flex justify-between text-xs mb-1">
            <span className={`font-medium ${i.focus ? 'text-brand-dark' : 'text-ink'}`}>{i.label}</span>
            <span className="text-muted tabular-nums">{i.hint ?? i.value}</span>
          </div>
          <div className="h-2 rounded-full bg-surface-raised ring-1 ring-surface-border overflow-hidden">
            <div
              className="h-full rounded-full bg-gradient-to-r from-brand to-accent"
              style={{ width: `${Math.max(3, (100 * i.value) / max)}%`, transition: 'width 1s cubic-bezier(.2,.7,.2,1)' }}
            />
          </div>
        </div>
      ))}
    </div>
  );
}
