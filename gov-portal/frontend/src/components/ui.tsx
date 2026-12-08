import React from 'react';

export function Card({ children, className = '', letterhead = false }: { children: React.ReactNode; className?: string; letterhead?: boolean }) {
  return (
    <div className={`bg-card rounded-2xl border border-surface-border shadow-card ${letterhead ? 'letterhead' : ''} ${className}`}>
      {children}
    </div>
  );
}

export function StatCard({
  label, value, hint, tone = 'default', icon,
}: { label: string; value: React.ReactNode; hint?: string; tone?: 'default' | 'warn' | 'ok' | 'danger'; icon?: React.ReactNode }) {
  const toneClass = { default: 'text-ink', warn: 'text-warn', ok: 'text-ok', danger: 'text-danger' }[tone];
  const bar = { default: 'from-brand to-accent', warn: 'from-warn to-gold', ok: 'from-ok to-accent', danger: 'from-danger to-warn' }[tone];
  return (
    <div className="group relative bg-card rounded-2xl border border-surface-border shadow-card p-5 overflow-hidden transition-all hover:-translate-y-0.5 hover:shadow-raised animate-rise">
      <div className={`absolute left-0 top-0 h-full w-1 bg-gradient-to-b ${bar}`} />
      <div className="flex items-start justify-between gap-3">
        <div className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">{label}</div>
        {icon && <div className="text-brand/70 group-hover:text-brand transition-colors">{icon}</div>}
      </div>
      <div className={`font-display text-3xl font-bold mt-2 tabular-nums ${toneClass}`}>{value}</div>
      {hint && <div className="text-xs text-muted mt-1.5 leading-snug">{hint}</div>}
    </div>
  );
}

export function Badge({ children, tone = 'default' }: { children: React.ReactNode; tone?: 'default' | 'warn' | 'ok' | 'danger' | 'brand' }) {
  const toneClass = {
    default: 'bg-surface-raised text-muted ring-1 ring-surface-border',
    warn: 'bg-warn-soft text-warn',
    ok: 'bg-ok-soft text-ok',
    danger: 'bg-danger-soft text-danger',
    brand: 'bg-brand-pale text-brand-dark',
  }[tone];
  return <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-semibold tracking-wide ${toneClass}`}>{children}</span>;
}

export function PageHeader({ title, subtitle, action }: { title: string; subtitle?: string; action?: React.ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 mb-7 animate-rise">
      <div>
        <h1 className="font-display text-[1.7rem] leading-tight font-bold text-ink">{title}</h1>
        <div className="mt-2 h-[3px] w-12 rounded-full bg-gradient-to-r from-brand to-accent" />
        {subtitle && <p className="text-sm text-muted mt-3 max-w-2xl leading-relaxed">{subtitle}</p>}
      </div>
      {action}
    </div>
  );
}

export function Button({
  children, variant = 'primary', className = '', ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'secondary' | 'danger' | 'ghost' }) {
  const variants = {
    primary: 'bg-gradient-to-b from-brand-light to-brand text-white shadow-[0_6px_16px_-6px_rgb(var(--brand)/0.7)] hover:brightness-110 active:brightness-95',
    secondary: 'bg-card text-ink border border-surface-border hover:border-brand/50 hover:text-brand',
    danger: 'bg-danger text-white hover:brightness-110',
    ghost: 'text-muted hover:text-ink hover:bg-surface-raised',
  };
  return (
    <button
      className={`px-4 py-2.5 rounded-xl text-sm font-semibold transition-all disabled:opacity-50 disabled:cursor-not-allowed focus-ring ${variants[variant]} ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}

const fieldCls = 'w-full px-3.5 py-2.5 rounded-xl border border-surface-border bg-surface-raised text-sm text-ink placeholder:text-muted/70 transition-colors focus:border-brand focus-ring';

export function Input(props: React.InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={`${fieldCls} ${props.className || ''}`} />;
}
export function Textarea(props: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...props} className={`${fieldCls} ${props.className || ''}`} />;
}
export function Select(props: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={`${fieldCls} ${props.className || ''}`} />;
}
export function Label({ children }: { children: React.ReactNode }) {
  return <label className="block text-[11px] font-semibold text-muted uppercase tracking-[0.12em] mb-1.5">{children}</label>;
}
