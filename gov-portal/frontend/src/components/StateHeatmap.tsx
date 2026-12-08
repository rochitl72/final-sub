import React, { useMemo, useState } from 'react';
import type { StateCoverage } from '../lib/api';

/**
 * Tile-grid cartogram of India: every state/UT is one equal tile placed at its
 * approximate geographic position, so all 36 are legible (an outline map makes
 * Goa, Delhi and Lakshadweep invisible). Colour = number of fine rows held;
 * a ring marks verified progress; the focus state glows.
 * Columns/rows are deliberately approximate -- it is a cartogram, not a map.
 */
const POS: Record<string, [number, number]> = {
  // [col, row]
  LA: [3, 0], JK: [3, 1], HP: [4, 1], PB: [3, 2], UK: [5, 2], CH: [4, 2], HR: [4, 3], DL: [5, 3],
  RJ: [3, 4], UP: [5, 4], BR: [7, 4], SK: [8, 3], AR: [10, 3], AS: [9, 4], NL: [10, 4], MN: [10, 5], ML: [9, 5],
  TR: [9, 6], MZ: [10, 6], GJ: [2, 5], MP: [4, 5], CG: [5, 5], JH: [7, 5], WB: [8, 5],
  DN: [2, 6], MH: [3, 6], TS: [4, 6], OD: [6, 6], GA: [3, 7], KA: [4, 7], AP: [5, 7],
  KL: [4, 8], TN: [5, 8], PY: [6, 8], LD: [2, 8], AN: [9, 8],
};

export default function StateHeatmap({ states }: { states: StateCoverage[] }) {
  const [hover, setHover] = useState<StateCoverage | null>(null);
  const max = Math.max(...states.map((s) => s.penalty_rows), 1);
  const byCode = useMemo(() => Object.fromEntries(states.map((s) => [s.state_code, s])), [states]);
  const placed = Object.keys(POS).filter((c) => byCode[c]);
  const cols = 11, rows = 9;

  function fill(s: StateCoverage) {
    const d = s.penalty_rows / max;
    const a = 0.16 + 0.78 * Math.sqrt(d);
    return `rgb(var(--brand) / ${a.toFixed(2)})`;
  }

  return (
    <div className="relative">
      <div className="overflow-x-auto scroll-thin">
        <div
          className="grid gap-1.5 min-w-[520px]"
          style={{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`, gridTemplateRows: `repeat(${rows}, minmax(0, 1fr))` }}
        >
          {placed.map((code) => {
            const s = byCode[code];
            const [c, r] = POS[code];
            return (
              <button
                key={code}
                onMouseEnter={() => setHover(s)}
                onFocus={() => setHover(s)}
                onMouseLeave={() => setHover(null)}
                title={`${s.state_name}: ${s.penalty_rows} fine rows`}
                className={`relative aspect-square rounded-lg text-[11px] font-bold tracking-wide transition-all hover:scale-110 hover:z-10 focus-ring ${
                  s.is_focus_state ? 'text-white shadow-glow ring-2 ring-brand animate-glowPulse' : 'text-ink'
                }`}
                style={{ gridColumn: c + 1, gridRow: r + 1, background: s.is_focus_state ? 'rgb(var(--brand))' : fill(s) }}
              >
                {code}
                {s.verified_pct > 0 && <span className="absolute bottom-1 left-1 right-1 h-[3px] rounded bg-ok" style={{ width: `${Math.min(100, s.verified_pct)}%` }} />}
              </button>
            );
          })}
        </div>
        <div className="flex items-center gap-2 mt-4 text-[11px] text-muted">
          <span>Fewer fine rows</span>
          <div className="h-2 w-28 rounded-full" style={{ background: 'linear-gradient(90deg, rgb(var(--brand)/.16), rgb(var(--brand)/.95))' }} />
          <span>More</span>
          <span className="ml-3 inline-block w-3 h-[3px] bg-ok rounded" /> <span>verified share</span>
        </div>
      </div>

      <div className="hidden md:block absolute top-0 right-0 w-[38%] rounded-xl border border-surface-border bg-surface-raised/90 backdrop-blur p-4">
        {hover ? (
          <div className="animate-rise">
            <div className="font-display text-lg font-bold text-ink leading-tight">{hover.state_name}</div>
            {hover.is_focus_state && <div className="text-[11px] font-semibold text-brand-dark uppercase tracking-wider mt-0.5">Focus state</div>}
            <dl className="mt-3 space-y-1.5 text-sm">
              <div className="flex justify-between"><dt className="text-muted">Fine rows</dt><dd className="font-semibold tabular-nums">{hover.penalty_rows}</dd></div>
              <div className="flex justify-between"><dt className="text-muted">Verified</dt><dd className="font-semibold tabular-nums">{hover.verified_pct}%</dd></div>
              <div className="flex justify-between"><dt className="text-muted">Open review items</dt><dd className="font-semibold tabular-nums">{hover.open_review_items}</dd></div>
            </dl>
          </div>
        ) : (
          <div className="text-xs text-muted leading-relaxed">
            Hover a tile to inspect a state. Tamil Nadu glows: it is the focus state taken end to end with officials.
            Every other state sits on the central fallback schedule.
          </div>
        )}
      </div>
    </div>
  );
}
