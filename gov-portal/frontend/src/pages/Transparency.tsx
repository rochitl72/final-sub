import React, { useEffect, useState } from 'react';
import axios from 'axios';
import { Link } from 'react-router-dom';
import { Card, StatCard, PageHeader } from '../components/ui';
import ThemeToggle from '../components/ThemeToggle';

interface PublicState { state_code: string; state_name: string; penalty_rows: number; verified_pct: number; is_focus_state: boolean }
interface PublicCoverage { as_of: string; totals: any; states: PublicState[]; note: string }

// Uses a bare axios instance, not the authenticated `api` client: this page
// must work with no token and must never redirect to /login on a 401.
const publicClient = axios.create({ baseURL: '/api' });

export default function Transparency() {
  const [data, setData] = useState<PublicCoverage | null>(null);

  useEffect(() => {
    publicClient.get('/public/coverage').then((res) => setData(res.data));
  }, []);

  return (
    <div className="min-h-screen app-backdrop">
      <header className="glass border-b border-surface-border sticky top-0 z-30">
        <div className="max-w-4xl mx-auto px-6 py-5 flex items-center gap-3">
          <img src="/logo.png" alt="DriveLegal" className="logo-vanish w-10 h-10 rounded object-contain" />
          <div>
            <div className="font-display font-bold text-ink text-lg">DriveLegal Data Portal</div>
            <div className="text-xs text-muted uppercase tracking-wide">Public transparency page</div>
          </div>
          <Link to="/login" className="ml-auto text-sm text-brand font-semibold hover:underline">Official sign-in →</Link>
          <ThemeToggle />
        </div>
      </header>

      <main className="max-w-4xl mx-auto px-6 py-8">
        <PageHeader
          title="How complete is this dataset, really?"
          subtitle="DriveLegal's citizen chatbot answers questions about traffic fines across India. This page publishes the same coverage numbers our own internal audit found, updated as government officials verify more of the dataset here — not a rosier version for the public."
        />

        {data && (
          <>
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
              <StatCard label="States with any data" value={`${data.totals.total_states_tracked}/${data.totals.total_states_in_india}`} />
              <StatCard
                label="Fine rows verified"
                value={`${data.totals.total_verified_rows}/${data.totals.total_penalty_rows}`}
                tone="warn"
              />
              <StatCard label="Violations with a verified MV Act section" value={`${data.totals.violations_with_verified_section}/${data.totals.violations_total}`} />
              <StatCard label="Changes approved by officials" value={data.totals.approved_submissions} tone="ok" />
            </div>

            <Card className="p-4 mb-6 letterhead">
              <p className="text-sm text-ink">{data.note}</p>
            </Card>

            <h2 className="text-sm font-bold uppercase tracking-wide text-muted mb-3">State-by-state</h2>
            <Card>
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted uppercase border-b border-surface-border">
                    <th className="px-4 py-3">State</th>
                    <th className="px-4 py-3">Fine rows on file</th>
                    <th className="px-4 py-3">Verified</th>
                  </tr>
                </thead>
                <tbody>
                  {data.states.map((s) => (
                    <tr key={s.state_code} className={`border-b border-surface-border last:border-0 ${s.is_focus_state ? 'bg-brand-pale' : ''}`}>
                      <td className="px-4 py-2.5 font-medium text-ink">{s.state_name}{s.is_focus_state ? ' ★ (focus state)' : ''}</td>
                      <td className="px-4 py-2.5">{s.penalty_rows}</td>
                      <td className="px-4 py-2.5">{s.verified_pct}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          </>
        )}
      </main>
    </div>
  );
}
