/**
 * DescribeCase — Case Builder's free-text entry point: the citizen types or
 * speaks their story, sees exactly what we understood (who's involved, what
 * vehicle, which offences were detected) and can remove a wrong finding or
 * add/correct a fact BEFORE anything is answered. "Get my answer" commits
 * the reviewed draft via the same engine every other entry point uses, so
 * the result renders through the existing FineCard/ScenarioCards.
 */
import { useState } from 'react';
import { AlertTriangle, Loader2, Pencil, Sparkles, X } from 'lucide-react';
import { dialogApi, type DraftSummary, type TurnResponse } from '../lib/api';
import { cx } from '../lib/format';
import { toast } from './Toast';

interface Props {
  sessionId: string;
  onCommit: (result: TurnResponse) => void;
}

export function DescribeCase({ sessionId, onCommit }: Props) {
  const [story, setStory] = useState('');
  const [draft, setDraft] = useState<DraftSummary | null>(null);
  const [correction, setCorrection] = useState('');
  const [busy, setBusy] = useState(false);

  const extract = async () => {
    if (!story.trim() || busy) return;
    setBusy(true);
    try {
      const d = await dialogApi.describe(sessionId, story.trim());
      setDraft(d);
    } catch {
      toast("Couldn't read that — try describing it a bit differently.");
    } finally {
      setBusy(false);
    }
  };

  const removeEvent = async (eventId: string) => {
    if (busy) return;
    setBusy(true);
    try {
      const d = await dialogApi.describeUpdate(sessionId, { removeEventIds: [eventId] });
      setDraft(d);
    } catch {
      toast('Could not remove that — try again.');
    } finally {
      setBusy(false);
    }
  };

  const applyCorrection = async () => {
    if (!correction.trim() || busy) return;
    setBusy(true);
    try {
      const d = await dialogApi.describeUpdate(sessionId, { addText: correction.trim() });
      setDraft(d);
      setCorrection('');
    } catch {
      toast('Could not apply that correction — try again.');
    } finally {
      setBusy(false);
    }
  };

  const commit = async () => {
    if (busy) return;
    setBusy(true);
    try {
      const out = await dialogApi.describeCommit(sessionId);
      onCommit(out);
    } catch {
      toast('Could not finalise that case — try again.');
      setBusy(false);
    }
  };

  if (!draft) {
    return (
      <div className="animate-rise space-y-3">
        <div className="rounded-2xl border border-navy-border bg-navy-light p-4">
          <div className="mb-2 flex items-center gap-2 text-sm font-semibold text-white">
            <Sparkles size={14} className="text-brand-pale" /> Describe what happened
          </div>
          <p className="mb-3 text-xs text-mist-soft">
            Write it in your own words — who was involved, what vehicle, what went wrong. You'll get to
            check and correct what we understood before we answer.
          </p>
          <textarea
            value={story}
            onChange={(e) => setStory(e.target.value)}
            rows={5}
            placeholder="e.g. I was riding my friend's scooter without a helmet, and he doesn't have a licence either…"
            className="w-full resize-none rounded-xl border border-navy-border bg-navy-mid px-3 py-2.5 text-[13.5px] text-white placeholder:text-mist-dim focus:border-brand-light/70 focus:outline-none"
          />
          <button
            type="button"
            disabled={!story.trim() || busy}
            onClick={extract}
            className="mt-3 flex w-full items-center justify-center gap-2 rounded-xl bg-gloss px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-40"
          >
            {busy ? <Loader2 size={16} className="animate-spin" /> : null}
            See what we understood
          </button>
        </div>
      </div>
    );
  }

  const liveEvents = draft.events;

  return (
    <div className="animate-rise space-y-3">
      <div className="rounded-2xl border border-navy-border bg-navy-light p-4">
        <div className="mb-3 flex items-center justify-between">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <Pencil size={14} className="text-brand-pale" /> Check what we understood
          </div>
          <button
            type="button"
            onClick={() => { setDraft(null); setStory(''); }}
            className="text-xs text-mist-dim underline-offset-2 hover:text-mist-soft hover:underline"
          >
            Start over
          </button>
        </div>

        {liveEvents.length === 0 && (
          <div className="mb-3 flex items-center gap-2 rounded-xl border border-amber-400/30 bg-amber-400/10 px-3 py-2 text-xs text-amber-100">
            <AlertTriangle size={14} /> We didn't find a specific offence in that story yet — add detail below.
          </div>
        )}

        <div className="space-y-2">
          {liveEvents.map((e) => (
            <div key={e.id} className="flex items-start justify-between gap-3 rounded-xl border border-navy-border bg-navy-mid px-3 py-2.5">
              <div className="min-w-0">
                <div className="text-[11px] font-semibold uppercase tracking-wide text-mist-dim">{e.actor_label}</div>
                {e.offences.map((o) => (
                  <div key={o.code} className="text-[13px] font-semibold text-white">{o.name}</div>
                ))}
                {e.text && <div className="mt-0.5 truncate text-xs text-mist-soft">"{e.text}"</div>}
              </div>
              <button
                type="button"
                aria-label="This doesn't apply"
                onClick={() => removeEvent(e.id)}
                disabled={busy}
                className="shrink-0 rounded-full p-1.5 text-mist-dim hover:bg-navy-light hover:text-white disabled:opacity-40"
              >
                <X size={16} />
              </button>
            </div>
          ))}
        </div>

        {draft.actors.filter((a) => a.relation !== 'self').length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {draft.actors.map((a) => (
              <span key={a.id} className="rounded-full border border-navy-border bg-navy-mid px-2.5 py-1 text-[11px] text-mist-soft">
                {a.label}{a.age ? `, ${a.age}` : ''}{a.licence === 'none' ? ' · no licence' : ''}
                {a.vehicle?.label ? ` · ${a.vehicle.label}` : ''}
              </span>
            ))}
          </div>
        )}

        <div className="mt-3 flex gap-2">
          <input
            value={correction}
            onChange={(e) => setCorrection(e.target.value)}
            placeholder={'Anything to add or correct? e.g. “actually he’s 20”'}
            className="min-w-0 flex-1 rounded-xl border border-navy-border bg-navy-mid px-3 py-2 text-sm text-white placeholder:text-mist-dim focus:border-brand-light/70 focus:outline-none"
            onKeyDown={(e) => { if (e.key === 'Enter') applyCorrection(); }}
          />
          <button
            type="button"
            disabled={!correction.trim() || busy}
            onClick={applyCorrection}
            className={cx('shrink-0 rounded-xl border border-navy-border px-3 py-2 text-sm font-semibold text-mist-soft disabled:opacity-40',
              correction.trim() && 'hover:border-brand-light/60 hover:text-white')}
          >
            Apply
          </button>
        </div>
      </div>

      <button
        type="button"
        disabled={busy}
        onClick={commit}
        className="flex w-full items-center justify-center gap-2 rounded-xl bg-gloss px-4 py-3 text-[13.5px] font-semibold text-white disabled:opacity-40"
      >
        {busy ? <Loader2 size={16} className="animate-spin" /> : null}
        Get my answer
      </button>
    </div>
  );
}
