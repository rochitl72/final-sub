import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ShieldCheck, ScrollText, Scale } from 'lucide-react';
import { useAuth } from '../lib/auth';
import { Button, Input, Label } from '../components/ui';
import ThemeToggle from '../components/ThemeToggle';

// Set VITE_SHOW_DEMO_ACCOUNTS=false at build time for a real deployment.
const SHOW_DEMO = (import.meta as any).env?.VITE_SHOW_DEMO_ACCOUNTS !== 'false';

const DEMO = [
  { u: 'central.admin', role: 'Central Admin' },
  { u: 'tn.transport.commr', role: 'Approver · Tamil Nadu' },
  { u: 'tn.rto.chennai', role: 'Contributor · Tamil Nadu' },
];

export default function Login() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await login(username, password);
      navigate('/');
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Login failed');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-screen grid lg:grid-cols-[1.05fr_1fr] app-backdrop">
      {/* Brand panel */}
      <section className="hero-gradient relative hidden lg:flex flex-col justify-between p-12 text-white overflow-hidden">
        <svg className="absolute inset-0 w-full h-full opacity-[0.12]" aria-hidden="true">
          <defs><pattern id="lg" width="48" height="48" patternUnits="userSpaceOnUse"><path d="M48 0H0V48" fill="none" stroke="white" strokeWidth="0.6" /></pattern></defs>
          <rect width="100%" height="100%" fill="url(#lg)" />
        </svg>
        <svg className="absolute -bottom-24 -left-24 w-[560px] h-[560px] opacity-20" viewBox="0 0 200 200" aria-hidden="true">
          {[95, 75, 55, 35, 15].map((r) => <circle key={r} cx="100" cy="100" r={r} fill="none" stroke="white" strokeWidth="0.6" />)}
        </svg>
        <div className="relative flex items-center gap-3">
          <img src="/logo.png" alt="DriveLegal" className="logo-vanish w-12 h-12 rounded-full bg-card p-0.5" />
          <div className="leading-tight">
            <div className="font-display text-xl font-bold">DriveLegal</div>
            <div className="text-[10px] uppercase tracking-[0.24em] text-white/70">Data Portal</div>
          </div>
        </div>
        <div className="relative max-w-md">
          <h2 className="font-display text-4xl font-bold leading-tight">The official record behind every fine the chatbot quotes.</h2>
          <p className="mt-4 text-white/80 leading-relaxed text-sm">
            Verify, correct and extend India&rsquo;s traffic-fine dataset with a gazette-backed paper trail and a second
            official&rsquo;s sign-off on every change.
          </p>
          <ul className="mt-8 space-y-4 text-sm">
            {[
              [ShieldCheck, 'Maker-checker approval', 'No one approves their own submission.'],
              [ScrollText, 'Mandatory provenance', 'Gazette number and date on every entry.'],
              [Scale, 'Statutory-ceiling guardrail', 'Fines above the Act’s maximum are blocked.'],
            ].map(([Icon, t, d]: any) => (
              <li key={t} className="flex gap-3">
                <span className="w-9 h-9 rounded-xl bg-card/10 ring-1 ring-white/15 grid place-items-center shrink-0"><Icon size={18} /></span>
                <span><span className="font-semibold">{t}</span><br /><span className="text-white/70">{d}</span></span>
              </li>
            ))}
          </ul>
        </div>
        <div className="relative text-[11px] text-white/60">Government of India · Ministry of Road Transport &amp; Highways (demo)</div>
      </section>

      {/* Form panel */}
      <section className="relative flex items-center justify-center px-5 py-10">
        <div className="absolute top-5 right-5"><ThemeToggle /></div>
        <div className="w-full max-w-md animate-rise">
          <div className="lg:hidden flex items-center gap-3 mb-8">
            <img src="/logo.png" alt="DriveLegal" className="logo-vanish w-11 h-11 rounded-full bg-card p-0.5 ring-2 ring-brand/20" />
            <div className="font-display text-xl font-bold text-ink">DriveLegal Data Portal</div>
          </div>
          <h1 className="font-display text-3xl font-bold text-ink">Official sign-in</h1>
          <p className="text-sm text-muted mt-2">Data entry and audit portal for government transport officials.</p>

          <form onSubmit={onSubmit} className="mt-8 bg-card rounded-2xl border border-surface-border shadow-card letterhead p-7 space-y-5">
            <div>
              <Label>Username</Label>
              <Input value={username} onChange={(e) => setUsername(e.target.value)} autoFocus autoComplete="username" placeholder="e.g. tn.rto.chennai" />
            </div>
            <div>
              <Label>Password</Label>
              <Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
            </div>
            {error && <div className="text-sm text-danger bg-danger-soft rounded-xl px-3.5 py-2.5">{error}</div>}
            <Button type="submit" disabled={busy} className="w-full">{busy ? 'Signing in…' : 'Sign in'}</Button>
          </form>

          {SHOW_DEMO && (
            <div className="mt-5 rounded-2xl border border-dashed border-surface-border bg-surface-raised p-4">
              <div className="text-[11px] font-semibold uppercase tracking-[0.14em] text-muted mb-2">Demo accounts · click to fill</div>
              <div className="flex flex-wrap gap-2">
                {DEMO.map((d) => (
                  <button key={d.u} type="button" onClick={() => { setUsername(d.u); setPassword('ChangeMe123!'); }}
                    className="text-left px-3 py-2 rounded-xl bg-card border border-surface-border hover:border-brand/60 hover:shadow-glow transition-all text-xs">
                    <div className="font-semibold text-ink">{d.u}</div>
                    <div className="text-muted">{d.role}</div>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
