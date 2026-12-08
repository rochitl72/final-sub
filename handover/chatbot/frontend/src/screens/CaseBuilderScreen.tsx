/**
 * CaseBuilderScreen — the primary, zero-LLM, zero-keyword-matching surface.
 *
 * A citizen picks the offence, vehicle, jurisdiction and road type from exact
 * catalogues (131 violations / 530 aliases, 26 vehicle classes, 36 states +
 * cities) instead of typing a free-text story that has to be matched by the
 * keyword ViolationResolver or narrated by the LLM. Every pick is sent to the
 * existing dialog_manager as an explicit slot (`/api/session/{id}/slot`,
 * `/geo/manual`, `/geo/pin`) — the same deterministic rule engine the chat
 * flow uses, just addressed directly instead of through fuzzy text matching.
 * Free-text chat remains available (see HomeScreen's mode switch) for a
 * story that doesn't fit a quick pick.
 */
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Car, Check, ChevronLeft, ChevronRight, ListChecks, Loader2, MapPin, PenLine, Route, Scale, Sparkles } from 'lucide-react';
import { dialogApi, sessionsApi, type FineCard as FineCardData, type Scenario, type TurnResponse } from '../lib/api';
import { cx } from '../lib/format';
import { FineCard } from '../components/FineCard';
import { ScenarioCards } from '../components/ScenarioCards';
import { OffencePicker } from '../components/OffencePicker';
import { VehiclePicker } from '../components/VehiclePicker';
import { LocationModal, type LocTab } from '../components/LocationModal';
import { MultiSelect } from '../components/MultiSelect';
import { DescribeCase } from '../components/DescribeCase';
import { toast } from '../components/Toast';
import { ContestLetterSheet } from '../components/ContestLetterSheet';

const ROAD_BUCKETS: { id: string; label: string; hint: string }[] = [
  { id: 'highway', label: 'Highway / Expressway', hint: 'NH, SH, expressway, toll road' },
  { id: 'main_road', label: 'Main / District Road', hint: 'Arterial city road, MDR, ODR' },
  { id: 'street', label: 'City Street / Residential', hint: 'Lanes, school / hospital zones' },
];

const CTX_OPTIONS = [
  { id: 'ctx_no_licence', label: 'No valid driving licence' },
  { id: 'ctx_repeat', label: 'This is a repeat offence' },
  { id: 'ctx_minor', label: 'Driver is under 18' },
];

interface StepButtonProps {
  icon: React.ReactNode;
  label: string;
  value?: string;
  done: boolean;
  onClick: () => void;
}
function StepButton({ icon, label, value, done, onClick }: StepButtonProps) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cx(
        'flex w-full items-center gap-3 rounded-2xl border px-4 py-3.5 text-left transition',
        done ? 'border-brand/50 bg-brand/10' : 'border-navy-border bg-navy-light hover:border-brand-light/60',
      )}
    >
      <span className={cx('flex h-9 w-9 shrink-0 items-center justify-center rounded-xl', done ? 'bg-gloss text-white' : 'bg-navy-mid text-mist-soft')}>
        {done ? <Check size={16} /> : icon}
      </span>
      <span className="min-w-0 flex-1">
        <div className="text-xs font-semibold uppercase tracking-wide text-mist-dim">{label}</div>
        <div className={cx('truncate text-[13.5px] font-semibold', done ? 'text-white' : 'text-mist-soft')}>{value || 'Tap to choose'}</div>
      </span>
      <ChevronRight size={18} className="shrink-0 text-mist-dim" />
    </button>
  );
}

export default function CaseBuilderScreen() {
  const navigate = useNavigate();
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [booting, setBooting] = useState(true);

  const [violation, setViolation] = useState<{ code: string; name: string } | null>(null);
  const [vehicle, setVehicle] = useState<{ code: string; name: string } | null>(null);
  const [place, setPlace] = useState<string | null>(null);
  const [roadBucket, setRoadBucket] = useState<string | null>(null);

  const [offenceOpen, setOffenceOpen] = useState(false);
  const [vehicleOpen, setVehicleOpen] = useState(false);
  const [locOpen, setLocOpen] = useState(false);

  const [result, setResult] = useState<TurnResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [ctxDone, setCtxDone] = useState(false);
  // A question specific to the picked offence (e.g. "did the driver flee the
  // scene" for a hit-and-run pick, "day or night" for a no-headlights pick)
  // — separate from the universal CTX_OPTIONS checklist above, which covers
  // age / licence / repeat for (almost) any offence.
  const [contestOpen, setContestOpen] = useState(false);
  const [extraQ, setExtraQ] = useState<TurnResponse | null>(null);
  const [extraQChecked, setExtraQChecked] = useState(false);
  const [extraQAnswered, setExtraQAnswered] = useState(false);
  const [extraQNote, setExtraQNote] = useState<string | null>(null);
  // 'pick' = the four-step picker flow; 'describe' = free-text with a review step.
  const [entryMode, setEntryMode] = useState<'pick' | 'describe'>('pick');
  const [describedAnswer, setDescribedAnswer] = useState(false);

  useEffect(() => {
    sessionsApi.create('static')
      .then((r) => setSessionId(r.session_id))
      .catch(() => toast('Could not start — is the backend running?'))
      .finally(() => setBooting(false));
  }, []);

  const allPicked = !!(violation && vehicle && place && roadBucket);
  const resolved = allPicked || describedAnswer;
  const hasAnswer = resolved && !!result?.fine_card;

  const after = (r: TurnResponse) => { setResult(r); setBusy(false); };

  // Once the picker flow has a fine card, ask whether the SPECIFIC offence
  // picked depends on a fact the four picks don't already cover. Most
  // offences have no such condition and this comes back empty — harmless.
  useEffect(() => {
    if (!sessionId || !hasAnswer || !violation || entryMode !== 'pick' || extraQChecked) return;
    setExtraQChecked(true);
    dialogApi.pickedCase(sessionId, violation.code, vehicle?.code)
      .then((r) => { if (r?.chips?.length) setExtraQ(r); })
      .catch(() => {});
  }, [sessionId, hasAnswer, violation, vehicle, entryMode, extraQChecked]);

  const applyExtraQ = async (ids: string[], otherText?: string) => {
    if (!sessionId) return;
    setBusy(true);
    try {
      // Unlike the CTX checklist, this answer can introduce a genuinely new
      // finding (e.g. a hit-and-run charge the base fine card never had) —
      // show the Scenario Engine's own full explanation rather than trying
      // to extract just an "extra" fragment out of it.
      const r = await dialogApi.turnMulti(sessionId, ids, otherText);
      setExtraQNote((r.reply || '').trim() || null);
    } catch { toast('Could not apply that — try again.'); }
    setExtraQAnswered(true);
    setBusy(false);
  };

  const resetExtraQ = () => { setExtraQ(null); setExtraQChecked(false); setExtraQAnswered(false); setExtraQNote(null); };

  const pickOffence = async (code: string, name: string) => {
    if (!sessionId) return;
    setViolation({ code, name });
    resetExtraQ();
    setBusy(true);
    try { after(await dialogApi.setSlot(sessionId, 'violation_code', code)); }
    catch { setBusy(false); toast('Could not set the offence — try again.'); }
  };

  const pickVehicle = async (code: string, name: string) => {
    if (!sessionId) return;
    setVehicle({ code, name });
    resetExtraQ();
    setBusy(true);
    try { after(await dialogApi.setSlot(sessionId, 'vehicle_class_code', code)); }
    catch { setBusy(false); toast('Could not set the vehicle — try again.'); }
  };

  const pickRoad = async (id: string) => {
    if (!sessionId) return;
    setRoadBucket(id);
    setBusy(true);
    try { after(await dialogApi.setSlot(sessionId, 'road_bucket', id)); }
    catch { setBusy(false); toast('Could not set the road type — try again.'); }
  };

  const onManualLocation = async (stateCode?: string, cityCode?: string, label?: string) => {
    if (!sessionId) return;
    setPlace(label || stateCode || null);
    setBusy(true);
    try { after(await dialogApi.manualLocation(sessionId, { state_code: stateCode, city_code: cityCode })); }
    catch { setBusy(false); toast('Could not set the location — try again.'); }
  };
  const onPinLocation = async (lat: number, lng: number, label?: string) => {
    if (!sessionId) return;
    setPlace(label || `${lat.toFixed(3)}, ${lng.toFixed(3)}`);
    setBusy(true);
    try { after(await dialogApi.pinDrop(sessionId, lat, lng)); }
    catch { setBusy(false); toast('Could not set the location — try again.'); }
  };

  const applyContext = async (ids: string[]) => {
    if (!sessionId || ids.length === 0) { setCtxDone(true); return; }
    setBusy(true);
    try { after(await dialogApi.turnMulti(sessionId, ids)); }
    catch { setBusy(false); toast('Could not apply that — try again.'); }
    setCtxDone(true);
  };

  // The backend's driver-context turn (no-licence / repeat / under-18) often
  // appends a human-readable extra note to `reply` — e.g. "that's a separate
  // ₹5,000 offence (MV Act §3/§181)." — on top of the fine_card/detail_table
  // it already returns. The fine_card/ScenarioCards above never carry that
  // text, so without this it was being silently dropped. We only show it
  // once a context answer has actually been applied (ctxDone), and only the
  // paragraph(s) beyond the base fine summary (which the fine_card already
  // covers), split on the blank line the backend uses to join them.
  const extraNote = (() => {
    if (!ctxDone || !result?.reply) return null;
    const paras = result.reply.split(/\n\n+/).map((p) => p.trim()).filter(Boolean);
    return paras.length > 1 ? paras.slice(1).join('\n\n') : null;
  })();

  // The server may still ask for something our four pickers don't cover
  // (an edge case in `next_turn`'s slot order) — fall back to its own
  // question/chips rather than silently failing.
  const serverPending = resolved && result && !result.fine_card && result.question;

  if (booting) {
    return <div className="flex h-full items-center justify-center"><Loader2 className="animate-spin text-brand-pale" size={28} /></div>;
  }

  return (
    <div className="bg-deep flex h-full flex-col">
      <header className="safe-top flex items-center gap-2 px-4 pb-3 pt-2">
        <button type="button" onClick={() => navigate(-1)} aria-label="Back" className="flex h-9 w-9 items-center justify-center rounded-full bg-navy-mid text-mist-soft hover:text-white">
          <ChevronLeft size={18} />
        </button>
        <div className="min-w-0">
          <div className="text-[16px] font-bold text-white">Build your case</div>
          <div className="truncate text-xs text-mist-soft">Pick exact details — no typing needed</div>
        </div>
      </header>

      <div className="scroll-thin min-h-0 flex-1 space-y-3 overflow-y-auto px-4 pb-10">
        {!hasAnswer && (
          <div className="mb-1 flex gap-2 rounded-xl border border-navy-border bg-navy-mid p-1">
            <button
              type="button"
              onClick={() => setEntryMode('pick')}
              className={cx('flex flex-1 items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-semibold transition',
                entryMode === 'pick' ? 'bg-gloss text-white' : 'text-mist-soft hover:text-white')}
            >
              <ListChecks size={14} /> Pick the details
            </button>
            <button
              type="button"
              onClick={() => setEntryMode('describe')}
              className={cx('flex flex-1 items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-semibold transition',
                entryMode === 'describe' ? 'bg-gloss text-white' : 'text-mist-soft hover:text-white')}
            >
              <PenLine size={14} /> Describe what happened
            </button>
          </div>
        )}

        {entryMode === 'describe' && !hasAnswer && sessionId && (
          <DescribeCase
            sessionId={sessionId}
            onCommit={(r) => { setDescribedAnswer(true); setResult(r); }}
          />
        )}

        {entryMode === 'pick' && (
          <>
            <StepButton icon={<Scale size={16} />} label="Offence" value={violation?.name} done={!!violation} onClick={() => setOffenceOpen(true)} />
            <StepButton icon={<Car size={16} />} label="Vehicle" value={vehicle?.name} done={!!vehicle} onClick={() => setVehicleOpen(true)} />
            <StepButton icon={<MapPin size={16} />} label="Location" value={place ?? undefined} done={!!place} onClick={() => setLocOpen(true)} />

            <div>
              <div className="mb-2 flex items-center gap-2 px-1 text-xs font-semibold uppercase tracking-widest text-mist-dim">
                <Route size={13} /> Road type
              </div>
              <div className="grid grid-cols-1 gap-2">
                {ROAD_BUCKETS.map((b) => (
                  <button
                    key={b.id}
                    type="button"
                    onClick={() => pickRoad(b.id)}
                    className={cx(
                      'flex items-center justify-between rounded-xl border px-3.5 py-2.5 text-left text-sm transition',
                      roadBucket === b.id ? 'border-brand bg-brand/10 font-semibold text-white' : 'border-navy-border bg-navy-light text-mist hover:border-brand-light/60 hover:text-white',
                    )}
                  >
                    <span>
                      {b.label}
                      <span className="block text-[11px] font-normal text-mist-dim">{b.hint}</span>
                    </span>
                    {roadBucket === b.id && <Check size={16} className="text-brand-pale" />}
                  </button>
                ))}
              </div>
            </div>
          </>
        )}

        {busy && (
          <div className="flex items-center justify-center gap-2 py-3 text-sm text-mist-soft"><Loader2 size={16} className="animate-spin" /> Working it out…</div>
        )}

        {serverPending && !busy && (
          <div className="animate-rise rounded-2xl border border-navy-border bg-navy-light p-4">
            <div className="mb-3 text-[13.5px] font-semibold text-white">{result!.question}</div>
            <MultiSelect
              options={result!.chips || []}
              mode={(result!.selection_mode as 'single' | 'multi') || 'single'}
              onSubmit={(ids, otherText) => {
                setBusy(true);
                (ids.length > 1 ? dialogApi.turnMulti(sessionId!, ids, otherText) : dialogApi.turn(sessionId!, undefined, ids[0]))
                  .then(after).catch(() => setBusy(false));
              }}
            />
          </div>
        )}

        {hasAnswer && !busy && (
          <div className="animate-rise space-y-3 pt-2">
            <FineCard card={result!.fine_card as FineCardData} detailTable={result!.detail_table} />
            {result!.scenario && <ScenarioCards scenario={result!.scenario as Scenario} />}

            {extraNote && (
              <div className="rounded-2xl border border-amber-400/30 bg-amber-400/10 p-4 text-sm leading-relaxed text-amber-100">
                {extraNote}
              </div>
            )}

            {extraQ && !extraQAnswered && (
              <div className="animate-rise rounded-2xl border border-navy-border bg-navy-light p-4">
                <div className="mb-3 text-[13.5px] font-semibold text-white">{extraQ.reply}</div>
                <MultiSelect
                  options={extraQ.chips || []}
                  mode={(extraQ.selection_mode as 'single' | 'multi') || 'single'}
                  allowOther={false}
                  onSubmit={applyExtraQ}
                />
              </div>
            )}

            {extraQNote && (
              <div className="rounded-2xl border border-amber-400/30 bg-amber-400/10 p-4 text-sm leading-relaxed text-amber-100 whitespace-pre-line">
                {extraQNote}
              </div>
            )}

            {(!extraQ || extraQAnswered) && !ctxDone && (
              <div className="rounded-2xl border border-navy-border bg-navy-light p-4">
                <div className="mb-1 flex items-center gap-2 text-sm font-semibold text-white"><Sparkles size={14} className="text-brand-pale" /> Does any of this apply?</div>
                <p className="mb-3 text-xs text-mist-soft">These can change the fine or add a separate offence.</p>
                <MultiSelect options={CTX_OPTIONS} mode="multi" allowOther={false} onSubmit={applyContext} />
                <button type="button" onClick={() => setCtxDone(true)} className="mt-2 w-full text-center text-xs text-mist-dim underline-offset-2 hover:text-mist-soft hover:underline">
                  None of these apply
                </button>
              </div>
            )}

            {(!extraQ || extraQAnswered) && ctxDone && (
              <button
                type="button"
                onClick={() => setContestOpen(true)}
                className="flex w-full items-center justify-center gap-2 rounded-2xl border border-navy-border bg-navy-light py-3 text-sm font-semibold text-mist hover:border-brand-light/60 hover:text-white"
              >
                <Scale size={15} /> Contest this fine
              </button>
            )}
          </div>
        )}
      </div>

      <OffencePicker open={offenceOpen} onClose={() => setOffenceOpen(false)} onPick={pickOffence} />
      <VehiclePicker open={vehicleOpen} onClose={() => setVehicleOpen(false)} onPick={pickVehicle} />
      <LocationModal open={locOpen} initialTab={'gps' as LocTab} onClose={() => setLocOpen(false)} onManual={onManualLocation} onPin={onPinLocation} />
      <ContestLetterSheet open={contestOpen} onClose={() => setContestOpen(false)} sessionId={sessionId} />
    </div>
  );
}
