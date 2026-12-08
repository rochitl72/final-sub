import { useEffect, useState } from 'react';
import { Copy, FileText, Loader2 } from 'lucide-react';
import { dialogApi, type ContestGround, type ContestLetterResult } from '../lib/api';
import { Sheet } from './Sheet';
import { MultiSelect } from './MultiSelect';
import { toast } from './Toast';

// The "other reason" ground reuses MultiSelect's built-in free-text chip
// (id "clarify:other") so the citizen gets the usual "Something else" box
// — we just map it back to the backend's "other" ground id on submit.
const OTHER_CHIP_ID = 'clarify:other';

/**
 * "Contest this fine" — a draft representation letter, generated entirely
 * server-side from this session's own already-computed, verified fine data
 * (see backend/contest_letter.py). Explicitly framed throughout as a draft
 * the citizen should review (not legal advice, no outcome guarantee) — the
 * backend's own disclaimer is shown with the letter, never summarised away.
 */
export function ContestLetterSheet({ open, onClose, sessionId }: {
  open: boolean;
  onClose: () => void;
  sessionId: string | null;
}) {
  const [step, setStep] = useState<'grounds' | 'details' | 'result'>('grounds');
  const [grounds, setGrounds] = useState<ContestGround[]>([]);
  const [loadingGrounds, setLoadingGrounds] = useState(false);
  const [groundIds, setGroundIds] = useState<string[]>([]);
  const [otherText, setOtherText] = useState<string | undefined>(undefined);

  const [citizenName, setCitizenName] = useState('');
  const [vehicleNumber, setVehicleNumber] = useState('');
  const [challanNumber, setChallanNumber] = useState('');
  const [challanDate, setChallanDate] = useState('');
  const [address, setAddress] = useState('');

  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ContestLetterResult | null>(null);

  useEffect(() => {
    if (!open || !sessionId) return;
    setStep('grounds');
    setGroundIds([]);
    setOtherText(undefined);
    setResult(null);
    setLoadingGrounds(true);
    dialogApi.contestGrounds(sessionId)
      .then((r) => setGrounds(r.grounds))
      .catch(() => toast('Could not load reasons — try again.'))
      .finally(() => setLoadingGrounds(false));
  }, [open, sessionId]);

  const chips = grounds.map((g) => ({
    id: g.id === 'other' ? OTHER_CHIP_ID : g.id,
    label: g.suggested ? `${g.label} (likely applies here)` : g.label,
  }));

  const onGroundsSubmit = (ids: string[], freeText?: string) => {
    setGroundIds(ids.map((id) => (id === OTHER_CHIP_ID ? 'other' : id)));
    setOtherText(freeText);
    setStep('details');
  };

  const generate = async () => {
    if (!sessionId) return;
    setBusy(true);
    try {
      const r = await dialogApi.contestLetter(sessionId, {
        groundIds: groundIds,
        otherText,
        citizenName: citizenName.trim() || undefined,
        vehicleNumber: vehicleNumber.trim() || undefined,
        challanNumber: challanNumber.trim() || undefined,
        challanDate: challanDate.trim() || undefined,
        address: address.trim() || undefined,
      });
      setResult(r);
      setStep('result');
    } catch (e: any) {
      toast(e?.response?.data?.detail || 'Could not generate the letter — try again.');
    }
    setBusy(false);
  };

  const copyLetter = async () => {
    if (!result) return;
    try {
      await navigator.clipboard.writeText(result.letter_text);
      toast('Letter copied.');
    } catch {
      toast('Could not copy — select and copy the text manually.');
    }
  };

  return (
    <Sheet open={open} onClose={onClose} title="Contest this fine" icon={<FileText size={16} />}>
      {step === 'grounds' && (
        <div className="space-y-3">
          <p className="text-sm text-mist-soft">
            Pick what applies to your situation. This builds a draft letter you can review, edit, and submit yourself — it
            isn't legal advice and doesn't guarantee an outcome.
          </p>
          {loadingGrounds ? (
            <div className="flex items-center gap-2 py-3 text-sm text-mist-soft"><Loader2 size={16} className="animate-spin" /> Loading…</div>
          ) : (
            <MultiSelect options={chips} mode="multi" allowOther onSubmit={onGroundsSubmit} />
          )}
        </div>
      )}

      {step === 'details' && (
        <div className="space-y-3">
          <p className="text-sm text-mist-soft">Add your details for the letter (all optional — leave blank and fill in later).</p>
          <div className="space-y-2.5">
            <input value={citizenName} onChange={(e) => setCitizenName(e.target.value)} placeholder="Your full name"
              className="w-full rounded-xl border border-navy-border bg-navy-mid p-2.5 text-sm text-white placeholder:text-mist-dim focus:border-brand focus:outline-none" />
            <input value={vehicleNumber} onChange={(e) => setVehicleNumber(e.target.value)} placeholder="Vehicle registration number"
              className="w-full rounded-xl border border-navy-border bg-navy-mid p-2.5 text-sm text-white placeholder:text-mist-dim focus:border-brand focus:outline-none" />
            <div className="flex gap-2.5">
              <input value={challanNumber} onChange={(e) => setChallanNumber(e.target.value)} placeholder="Challan number"
                className="w-1/2 rounded-xl border border-navy-border bg-navy-mid p-2.5 text-sm text-white placeholder:text-mist-dim focus:border-brand focus:outline-none" />
              <input value={challanDate} onChange={(e) => setChallanDate(e.target.value)} placeholder="Challan date"
                className="w-1/2 rounded-xl border border-navy-border bg-navy-mid p-2.5 text-sm text-white placeholder:text-mist-dim focus:border-brand focus:outline-none" />
            </div>
            <textarea value={address} onChange={(e) => setAddress(e.target.value)} placeholder="Your address" rows={2}
              className="w-full resize-none rounded-xl border border-navy-border bg-navy-mid p-2.5 text-sm text-white placeholder:text-mist-dim focus:border-brand focus:outline-none" />
          </div>
          <div className="flex gap-2">
            <button type="button" onClick={() => setStep('grounds')} className="flex-1 rounded-xl border border-navy-border py-2.5 text-sm font-semibold text-mist hover:border-brand-light/60">
              Back
            </button>
            <button type="button" disabled={busy} onClick={generate}
              className="flex flex-1 items-center justify-center gap-2 rounded-xl bg-brand py-2.5 text-sm font-semibold text-white disabled:opacity-60">
              {busy && <Loader2 size={15} className="animate-spin" />} Generate letter
            </button>
          </div>
        </div>
      )}

      {step === 'result' && result && (
        <div className="space-y-3">
          {result.non_compoundable_warning && (
            <div className="rounded-xl border border-amber-400/30 bg-amber-400/10 p-3 text-xs leading-relaxed text-amber-100">
              {result.non_compoundable_warning}
            </div>
          )}
          <pre className="max-h-80 overflow-y-auto whitespace-pre-wrap rounded-xl border border-navy-border bg-navy-mid p-3 text-xs leading-relaxed text-mist">
            {result.letter_text}
          </pre>
          <div className="flex gap-2">
            <button type="button" onClick={() => setStep('details')} className="flex-1 rounded-xl border border-navy-border py-2.5 text-sm font-semibold text-mist hover:border-brand-light/60">
              Edit details
            </button>
            <button type="button" onClick={copyLetter}
              className="flex flex-1 items-center justify-center gap-2 rounded-xl bg-brand py-2.5 text-sm font-semibold text-white">
              <Copy size={15} /> Copy letter
            </button>
          </div>
        </div>
      )}
    </Sheet>
  );
}
