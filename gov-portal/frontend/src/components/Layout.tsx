import React, { useState } from 'react';
import { Link, NavLink, Outlet } from 'react-router-dom';
import { LayoutDashboard, ClipboardList, FilePlus2, ScrollText, ShieldCheck, LogOut, Globe, Menu, X } from 'lucide-react';
import { useAuth } from '../lib/auth';
import ThemeToggle from './ThemeToggle';

const navItems = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, roles: ['contributor', 'approver', 'central_admin'] },
  { to: '/review-queue', label: 'Review Queue', icon: ClipboardList, roles: ['contributor', 'approver', 'central_admin'] },
  { to: '/new-entry', label: 'New Entry', icon: FilePlus2, roles: ['contributor', 'approver', 'central_admin'] },
  { to: '/submissions', label: 'Submissions', icon: ScrollText, roles: ['contributor', 'approver', 'central_admin'] },
  { to: '/audit-log', label: 'Audit Log', icon: ShieldCheck, roles: ['approver', 'central_admin'] },
];

const ROLE_LABEL: Record<string, string> = { contributor: 'Contributor', approver: 'Approver', central_admin: 'Central Admin' };

function initials(name: string) {
  return name.split(/\s+/).map((w) => w[0]).filter(Boolean).slice(0, 2).join('').toUpperCase();
}

export default function Layout() {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);

  const sidebar = (
    <aside className="w-72 h-full shrink-0 bg-card border-r border-surface-border flex flex-col">
      <Link to="/" onClick={() => setOpen(false)} className="relative flex items-center gap-3 px-6 py-6 border-b border-surface-border">
        <img src="/logo.png" alt="DriveLegal" className="logo-vanish w-11 h-11 rounded-full object-contain ring-2 ring-brand/20 bg-white p-0.5" />
        <div className="leading-tight">
          <div className="font-display font-bold text-ink text-lg">DriveLegal</div>
          <div className="text-[10px] text-brand-dark tracking-[0.2em] uppercase font-semibold">Data Portal</div>
        </div>
      </Link>

      <nav className="flex-1 px-4 py-5 space-y-1">
        <div className="px-3 pb-2 text-[10px] uppercase tracking-[0.18em] text-muted font-semibold">Workspace</div>
        {navItems
          .filter((item) => !user || item.roles.includes(user.role))
          .map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              onClick={() => setOpen(false)}
              className={({ isActive }) =>
                `group relative flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium transition-all ${
                  isActive ? 'bg-brand-pale text-brand-dark shadow-card' : 'text-muted hover:bg-surface-raised hover:text-ink'
                }`
              }
            >
              {({ isActive }) => (
                <>
                  {isActive && <span className="absolute -left-4 top-2 bottom-2 w-1 rounded-r bg-brand" />}
                  <Icon size={18} strokeWidth={2} />
                  {label}
                </>
              )}
            </NavLink>
          ))}
        <div className="px-3 pt-5 pb-2 text-[10px] uppercase tracking-[0.18em] text-muted font-semibold">Public</div>
        <Link
          to="/transparency"
          className="flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium text-muted hover:bg-surface-raised hover:text-ink transition-colors"
        >
          <Globe size={18} />
          Transparency Page
        </Link>
      </nav>

      {user && (
        <div className="m-4 p-4 rounded-2xl bg-surface-raised border border-surface-border">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-full bg-gradient-to-br from-brand to-accent text-white grid place-items-center text-sm font-bold">
              {initials(user.full_name)}
            </div>
            <div className="min-w-0">
              <div className="text-sm font-semibold text-ink truncate">{user.full_name}</div>
              <div className="text-xs text-muted truncate">{user.designation || ROLE_LABEL[user.role]}</div>
            </div>
          </div>
          <div className="mt-3 flex items-center justify-between text-[11px]">
            <span className="px-2 py-0.5 rounded-full bg-brand-pale text-brand-dark font-semibold">{ROLE_LABEL[user.role]}</span>
            <span className="text-muted">
              {user.state_code ? `${user.state_code}${user.district_code ? ` / ${user.district_code}` : ''}` : 'All India'}
            </span>
          </div>
          <button onClick={logout} className="mt-3 flex items-center gap-2 text-xs text-muted hover:text-danger transition-colors">
            <LogOut size={14} /> Sign out
          </button>
        </div>
      )}
    </aside>
  );

  return (
    <div className="min-h-screen flex app-backdrop">
      <div className="hidden lg:block sticky top-0 h-screen">{sidebar}</div>

      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/50" onClick={() => setOpen(false)} />
          <div className="absolute inset-y-0 left-0 shadow-2xl">{sidebar}</div>
        </div>
      )}

      <div className="flex-1 flex flex-col min-w-0">
        <header className="sticky top-0 z-30 h-16 glass border-b border-surface-border flex items-center justify-between px-4 lg:px-8">
          <div className="flex items-center gap-3 min-w-0">
            <button className="lg:hidden w-10 h-10 grid place-items-center rounded-xl border border-surface-border text-muted" onClick={() => setOpen((o) => !o)} aria-label="Menu">
              {open ? <X size={18} /> : <Menu size={18} />}
            </button>
            <div className="text-[13px] text-muted truncate">
              <span className="font-semibold text-ink">Government of India</span>
              <span className="mx-2 text-surface-border">|</span>
              Ministry of Road Transport &amp; Highways <span className="text-muted/70">(demo)</span>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <div className="hidden sm:flex items-center gap-2 text-xs font-medium px-3 py-1.5 rounded-full bg-ok-soft text-ok">
              <span className="w-2 h-2 rounded-full bg-ok animate-pulseSoft" /> Portal online
            </div>
            <ThemeToggle />
          </div>
        </header>
        <main className="flex-1 p-4 lg:p-8 max-w-[1400px] w-full mx-auto">
          <Outlet />
        </main>
        <footer className="px-8 py-4 text-[11px] text-muted border-t border-surface-border">
          DriveLegal Data Portal · Every change is attributed, sourced and audited.
        </footer>
      </div>
    </div>
  );
}
