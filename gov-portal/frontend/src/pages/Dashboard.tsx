import React, { useEffect, useState } from 'react';
import { MapPinned, BadgeCheck, ClipboardList, Hourglass } from 'lucide-react';
import { api, type StateCoverage, type CoverageTotals } from '../lib/api';
import { StatCard, Card } from '../components/ui';
import StateHeatmap from '../components/StateHeatmap';
import { Ring, BarList } from '../components/Charts';
import { useAuth } from '../lib/auth';

export default function Dashboard() {
  const { user } = useAuth();
  const [states, setStates] = useState<StateCoverage[]>([]);
  const [totals, setTotals] = useState<CoverageTotals | null>(null);

  useEffect(() => {
    api.get('/stats/coverage').then((res) => {
      setStates(res.data.states);
      setTotals(res.data.totals);
    });
  }, []);

  const verifiedPct = totals ? Math.round((100 * totals.total_verified_rows) / Math.max(1, totals.total_penalty_rows)) : 0;
  const reviewedPct = totals ? Math.round(100 * (1 - totals.open_review_queue_items / Math.max(1, totals.total_review_queue_items))) : 0;
  const top = [...states].sort((a, b) => b.penalty_rows - a.penalty_rows).slice(0, 8);

  return (
    <div className="space-y-7">
      {/* Hero */}
      <section className="hero-gradient relative overflow-hidden rounded-3xl p-7 lg:p-9 text-white shadow-raised animate-rise">
        <svg className="absolute inset-0 w-full h-full opacity-[0.13] animate-drift" aria-hidden="true">
          <defs>
            <pattern id="g" width="44" height="44" patternUnits="userSpaceOnUse"><path d="M44 0H0V44" fill="none" stroke="white" strokeWidth="0.6" /></pattern>
          </defs>
          <rect width="100%" height="100%" fill="url(#g)" />
        </svg>
        <svg className="absolute -right-16 -top-16 w-[420px] h-[420px] opacity-25" viewBox="0 0 200 200" aria-hidden="true">
          {[90, 70, 50, 30].map((r) => <circle key={r} cx="100" cy="100" r={r} fill="none" stroke="white" strokeWidth="0.7" />)}
          <path d="M100 10 V190 M10 100 H190" stroke="white" strokeWidth="0.5" />
        </svg>
        <div className="relative grid md:grid-cols-[1fr_auto] gap-8 items-center">
          <div>
            <div className="text-[11px] uppercase tracking-[0.22em] text-white/70 font-semibold">Dataset audit · National overview</div>
            <h1 className="font-display text-3xl lg:text-4xl font-bold mt-2 leading-tight">Welcome, {user?.full_name}</h1>
            <p className="mt-3 text-white/80 max-w-xl text-sm leading-relaxed">
              National coverage of the traffic-fine dataset, and what still needs an official&rsquo;s verification.
              {totals && <> <strong className="text-white">{totals.focus_state_name}</strong> is the focus state, taken end to end with government officials.</>}
            </p>
          </div>
          {totals && (
            <div className="flex items-center gap-6 bg-card/10 backdrop-blur rounded-2xl px-6 py-5 ring-1 ring-white/15">
              <Ring value={verifiedPct} label={`${verifiedPct}%`} sub="verified" onDark tone="ok" size={112} stroke={10} />
              <Ring value={reviewedPct} label={`${reviewedPct}%`} sub="reviewed" onDark size={112} stroke={10} />
            </div>
          )}
        </div>
      </section>

      {totals && (
        <div className="grid grid-cols-2 xl:grid-cols-4 gap-4">
          <StatCard icon={<MapPinned size={20} />} label="States with any data" value={`${totals.total_states_tracked}/${totals.total_states_in_india}`} hint="States and UTs holding at least some fine rows" />
          <StatCard
            icon={<BadgeCheck size={20} />}
            label="Verified fine rows"
            value={`${totals.total_verified_rows}/${totals.total_penalty_rows}`}
            tone={totals.total_verified_rows / Math.max(1, totals.total_penalty_rows) < 0.3 ? 'danger' : 'ok'}
            hint="Nationally, verified against a primary source"
          />
          <StatCard icon={<ClipboardList size={20} />} label="Open review items" value={totals.open_review_queue_items} hint={`of ${totals.total_review_queue_items} total`} />
          <StatCard
            icon={<Hourglass size={20} />}
            label="Pending approvals"
            value={totals.pending_submissions}
            tone={totals.pending_submissions > 0 ? 'warn' : 'default'}
            hint={`${totals.approved_submissions} approved so far`}
          />
        </div>
      )}

      <div className="grid xl:grid-cols-[1.6fr_1fr] gap-6">
        <Card className="p-6 letterhead">
          <div className="flex items-baseline justify-between mb-5">
            <h2 className="font-display text-lg font-bold text-ink">Coverage map</h2>
            <span className="text-[11px] uppercase tracking-[0.16em] text-muted">36 states &amp; UTs</span>
          </div>
          <StateHeatmap states={states} />
        </Card>
        <Card className="p-6 letterhead">
          <h2 className="font-display text-lg font-bold text-ink mb-5">Most fine rows held</h2>
          <BarList items={top.map((s) => ({ label: s.state_name, value: s.penalty_rows, hint: `${s.penalty_rows} rows · ${s.verified_pct}% verified`, focus: s.is_focus_state }))} />
        </Card>
      </div>
    </div>
  );
}
