import { useEffect, useMemo, useState } from 'react';
import { Car, ChevronRight, Loader2, Search } from 'lucide-react';
import { catalogsApi, type VehicleClassEntry } from '../lib/api';
import { titleCase } from '../lib/format';
import { Sheet } from './Sheet';

const SEGMENT_LABEL: Record<string, string> = {
  two_wheeler: 'Bike / Scooter', three_wheeler: 'Auto-rickshaw', four_wheeler: 'Car / SUV',
  four_wheeler_plus: 'Bus / Minibus', heavy_vehicle: 'Truck / LCV', special: 'Tractor / Special', emergency: 'Emergency',
};

/**
 * Picks one of the 26 vehicle_class rows directly (`vehicle_class_code`
 * slot) instead of a 5-segment bucket. The old bucket picker always
 * resolved a segment to one representative fine_class (SEGMENT_FINE_CLASS)
 * — for a violation whose penalty genuinely differs within a segment (a
 * private car vs. a taxi under SPEED_OVER_LMV: ₹1,000 vs ₹2,000), that
 * silently gave the wrong amount. This picker exposes the exact class.
 */
export function VehiclePicker({ open, onClose, onPick }: {
  open: boolean;
  onClose: () => void;
  onPick: (code: string, name: string) => void;
}) {
  const [all, setAll] = useState<VehicleClassEntry[] | null>(null);
  const [error, setError] = useState(false);
  const [query, setQuery] = useState('');

  useEffect(() => {
    if (!open) { setQuery(''); return; }
    if (all) return;
    catalogsApi.vehicleClasses().then(setAll).catch(() => setError(true));
  }, [open, all]);

  const q = query.trim().toLowerCase();
  const filtered = useMemo(() => {
    if (!all) return [];
    if (!q) return all;
    return all.filter((v) =>
      v.name.toLowerCase().includes(q)
      || v.aliases.some((a) => a.toLowerCase().includes(q))
      || (SEGMENT_LABEL[v.segment] || v.segment).toLowerCase().includes(q),
    );
  }, [all, q]);

  const groups = useMemo(() => {
    const by = new Map<string, VehicleClassEntry[]>();
    for (const v of filtered) {
      const key = v.segment;
      if (!by.has(key)) by.set(key, []);
      by.get(key)!.push(v);
    }
    return Array.from(by.entries());
  }, [filtered]);

  return (
    <Sheet open={open} onClose={onClose} title="What vehicle?" icon={<Car size={18} className="text-brand-pale" />} width="max-w-2xl">
      <div className="relative mb-3">
        <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-mist-dim" />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search vehicle types — try “taxi”, “truck”, “auto”…"
          aria-label="Search vehicle types"
          className="w-full rounded-xl border border-navy-border bg-navy-mid py-2.5 pl-9 pr-3 text-sm text-white placeholder:text-mist-dim focus:border-brand focus:outline-none"
        />
      </div>
      <div className="scroll-thin h-[min(55vh,480px)] overflow-y-auto pb-2">
        {error && !all && <p className="py-10 text-center text-sm text-mist-soft">Vehicle list needs the server once. Try again when online.</p>}
        {!error && !all && <div className="flex items-center justify-center gap-2 py-10 text-sm text-mist-soft"><Loader2 size={16} className="animate-spin" /> Loading vehicle types…</div>}
        {all && filtered.length === 0 && <div className="py-10 text-center text-sm text-mist-soft">No match for “{query}”.</div>}
        {groups.map(([seg, vs]) => (
          <div key={seg} className="mb-1">
            <div className="px-1 pb-1.5 pt-3 text-[11px] font-semibold uppercase tracking-widest text-mist-dim">{SEGMENT_LABEL[seg] || titleCase(seg)}</div>
            {vs.map((v) => (
              <button
                key={v.code}
                type="button"
                onClick={() => { onPick(v.code, v.name); onClose(); }}
                className="flex w-full items-center justify-between gap-3 rounded-xl border border-transparent px-2.5 py-2.5 text-left text-[13.5px] text-mist hover:border-navy-border hover:bg-white/[0.03] hover:text-white"
              >
                <span className="min-w-0">
                  <span className="block truncate">{v.name}</span>
                  <span className="text-[11px] text-mist-dim">{v.fine_class}{v.permit_required ? ' · permit required' : ''}</span>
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
