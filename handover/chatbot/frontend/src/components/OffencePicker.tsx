import { useEffect, useMemo, useState } from 'react';
import { ChevronRight, Loader2, Scale, Search } from 'lucide-react';
import { catalogsApi, type ViolationEntry } from '../lib/api';
import { cx } from '../lib/format';
import { Sheet } from './Sheet';

/**
 * Searchable list over the full 131-violation / 530-alias catalogue, grouped
 * by taxonomy group. Unlike free-text entry, a pick here goes straight to
 * `violation_code` with zero keyword scoring — the ViolationResolver's
 * false-positive risk (V49 / O50, flagged in the Phase 2 writeup) never
 * enters this path.
 */
export function OffencePicker({ open, onClose, onPick }: {
  open: boolean;
  onClose: () => void;
  onPick: (code: string, name: string) => void;
}) {
  const [all, setAll] = useState<ViolationEntry[] | null>(null);
  const [error, setError] = useState(false);
  const [query, setQuery] = useState('');

  useEffect(() => {
    if (!open) { setQuery(''); return; }
    if (all) return;
    catalogsApi.violations().then(setAll).catch(() => setError(true));
  }, [open, all]);

  const q = query.trim().toLowerCase();
  const filtered = useMemo(() => {
    if (!all) return [];
    if (!q) return all;
    return all.filter((v) =>
      v.name.toLowerCase().includes(q)
      || (v.group_label || '').toLowerCase().includes(q)
      || v.aliases.some((a) => a.toLowerCase().includes(q)),
    );
  }, [all, q]);

  const groups = useMemo(() => {
    const by = new Map<string, ViolationEntry[]>();
    for (const v of filtered) {
      const key = v.group_label || 'Other';
      if (!by.has(key)) by.set(key, []);
      by.get(key)!.push(v);
    }
    return Array.from(by.entries()).sort((a, b) => a[0].localeCompare(b[0]));
  }, [filtered]);

  return (
    <Sheet open={open} onClose={onClose} title="What happened?" icon={<Scale size={18} className="text-brand-pale" />} width="max-w-2xl">
      <div className="relative mb-3">
        <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-mist-dim" />
        <input
          autoFocus={window.matchMedia('(pointer: fine)').matches}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search 131 offences — try “no helmet”, “overload”, “signal”…"
          aria-label="Search offences"
          className="w-full rounded-xl border border-navy-border bg-navy-mid py-2.5 pl-9 pr-3 text-sm text-white placeholder:text-mist-dim focus:border-brand focus:outline-none"
        />
      </div>
      <div className="scroll-thin h-[min(55vh,480px)] overflow-y-auto pb-2">
        {error && !all && <p className="py-10 text-center text-sm text-mist-soft">Offence list needs the server once. Try again when online.</p>}
        {!error && !all && <div className="flex items-center justify-center gap-2 py-10 text-sm text-mist-soft"><Loader2 size={16} className="animate-spin" /> Loading offences…</div>}
        {all && filtered.length === 0 && <div className="py-10 text-center text-sm text-mist-soft">No match for “{query}”.</div>}
        {groups.map(([label, vios]) => (
          <div key={label} className="mb-1">
            <div className="px-1 pb-1.5 pt-3 text-[11px] font-semibold uppercase tracking-widest text-mist-dim">{label}</div>
            {vios.map((v) => (
              <button
                key={v.code}
                type="button"
                onClick={() => { onPick(v.code, v.name); onClose(); }}
                className="flex w-full items-center justify-between gap-3 rounded-xl border border-transparent px-2.5 py-2.5 text-left text-[13.5px] text-mist hover:border-navy-border hover:bg-white/[0.03] hover:text-white"
              >
                <span className="min-w-0">
                  <span className="block truncate">{v.name}</span>
                  {v.severity && <span className={cx('text-[11px]', v.severity === 'criminal' ? 'text-red-400' : 'text-mist-dim')}>{v.severity}</span>}
                </span>
                <ChevronRight size={16} className="shrink-0 text-mist-dim" />
              </button>
            ))}
          </div>
        ))}
      </div>
    </Sheet>
  );
}
