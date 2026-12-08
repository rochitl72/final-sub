import React, { useEffect, useState } from 'react';
import { api } from '../lib/api';
import { PageHeader, Card, Button, Input, Textarea, Label, Select, Badge } from '../components/ui';
import { useAuth } from '../lib/auth';

interface Violation { code: string; name: string; mv_section: string | null; section_status: string }
interface VehicleClass { code: string; name: string; segment: string }
interface StateOpt { code: string; name: string; is_focus_state: boolean }

const ENTRY_TYPES = [
  { value: 'new_fine', label: 'New / corrected fine amount for an existing violation' },
  { value: 'new_violation', label: 'A missed violation (not in the dataset at all)' },
  { value: 'new_alias', label: 'A local phrasing / alias citizens use for a violation' },
  { value: 'new_provision', label: 'A missed MV Act / CMVR section reference' },
];

export default function NewEntry() {
  const { user } = useAuth();
  const [violations, setViolations] = useState<Violation[]>([]);
  const [vehicleClasses, setVehicleClasses] = useState<VehicleClass[]>([]);
  const [states, setStates] = useState<StateOpt[]>([]);

  const [submissionType, setSubmissionType] = useState('new_fine');
  const [stateCode, setStateCode] = useState(user?.state_code || '');
  const [violationCode, setViolationCode] = useState('');
  const [vehicleClass, setVehicleClass] = useState('');
  const [newFineFirst, setNewFineFirst] = useState('');
  const [newFineRepeat, setNewFineRepeat] = useState('');
  const [newViolationName, setNewViolationName] = useState('');
  const [newViolationDesc, setNewViolationDesc] = useState('');
  const [newAliasPhrase, setNewAliasPhrase] = useState('');
  const [ruleSummary, setRuleSummary] = useState('');

  const [instrument, setInstrument] = useState('');
  const [date, setDate] = useState('');
  const [sourceUrl, setSourceUrl] = useState('');
  const [quote, setQuote] = useState('');

  const [ceilingCheck, setCeilingCheck] = useState<{ ok: boolean; flag: string | null } | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    api.get('/catalog/violations').then((res) => setViolations(res.data));
    api.get('/catalog/vehicle-classes').then((res) => setVehicleClasses(res.data));
    api.get('/catalog/states').then((res) => setStates(res.data));
  }, []);

  useEffect(() => {
    if (submissionType === 'new_fine' && violationCode && newFineFirst) {
      const t = setTimeout(() => {
        api
          .get(`/submissions/check-ceiling/${violationCode}`, { params: { new_fine_first: newFineFirst } })
          .then((res) => setCeilingCheck({ ok: res.data.ok, flag: res.data.flag }));
      }, 400);
      return () => clearTimeout(t);
    }
    setCeilingCheck(null);
  }, [submissionType, violationCode, newFineFirst]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setErr(null); setMsg(null);
    let payload: Record<string, any> = {};
    if (submissionType === 'new_fine') {
      payload = { violation_code: violationCode, vehicle_class: vehicleClass || undefined, new_fine_first: newFineFirst, new_fine_repeat: newFineRepeat || undefined, rule_summary: ruleSummary || undefined };
    } else if (submissionType === 'new_violation') {
      payload = { name: newViolationName, description: newViolationDesc, state_code: stateCode };
    } else if (submissionType === 'new_alias') {
      payload = { violation_code: violationCode, phrase: newAliasPhrase };
    } else if (submissionType === 'new_provision') {
      payload = { violation_code: violationCode, rule_summary: ruleSummary };
    }
    try {
      const res = await api.post('/submissions', {
        submission_type: submissionType,
        state_code: stateCode || undefined,
        payload,
        provenance_instrument: instrument,
        provenance_date: date,
        provenance_source_url: sourceUrl || undefined,
        provenance_quote: quote || undefined,
      });
      setMsg(
        res.data.statutory_ceiling_flag
          ? `Submitted, but flagged for the approver's attention: ${res.data.statutory_ceiling_flag}`
          : 'Submitted for approval.',
      );
      setViolationCode(''); setNewFineFirst(''); setNewFineRepeat(''); setNewViolationName(''); setNewViolationDesc('');
      setNewAliasPhrase(''); setRuleSummary(''); setInstrument(''); setDate(''); setSourceUrl(''); setQuote('');
    } catch (e: any) {
      const d = e?.response?.data?.detail;
      setErr(typeof d === 'string' ? d : d?.detail || 'Submission failed');
    }
  }

  return (
    <div className="max-w-2xl">
      <PageHeader
        title="New Entry"
        subtitle="Add a fine, a missed violation, a local phrasing, or a missed statutory reference. Every entry needs the gazette/notification it comes from — no exceptions."
      />

      <Card className="p-5">
        <form onSubmit={submit} className="space-y-5">
          <div>
            <Label>What are you adding?</Label>
            <Select value={submissionType} onChange={(e) => setSubmissionType(e.target.value)}>
              {ENTRY_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
            </Select>
          </div>

          <div>
            <Label>State / jurisdiction</Label>
            <Select value={stateCode} onChange={(e) => setStateCode(e.target.value)}>
              <option value="">India (central)</option>
              {states.map((s) => <option key={s.code} value={s.code}>{s.name}{s.is_focus_state ? ' ★' : ''}</option>)}
            </Select>
          </div>

          {(submissionType === 'new_fine' || submissionType === 'new_alias' || submissionType === 'new_provision') && (
            <div>
              <Label>Violation</Label>
              <Select value={violationCode} onChange={(e) => setViolationCode(e.target.value)} required>
                <option value="">Select a violation…</option>
                {violations.map((v) => (
                  <option key={v.code} value={v.code}>{v.name} ({v.mv_section || 'no section on file'})</option>
                ))}
              </Select>
            </div>
          )}

          {submissionType === 'new_fine' && (
            <>
              <div>
                <Label>Vehicle class (optional)</Label>
                <Select value={vehicleClass} onChange={(e) => setVehicleClass(e.target.value)}>
                  <option value="">All classes</option>
                  {vehicleClasses.map((v) => <option key={v.code} value={v.code}>{v.name}</option>)}
                </Select>
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <Label>Fine — first offence (₹)</Label>
                  <Input type="number" value={newFineFirst} onChange={(e) => setNewFineFirst(e.target.value)} required />
                </div>
                <div>
                  <Label>Fine — repeat offence (₹, optional)</Label>
                  <Input type="number" value={newFineRepeat} onChange={(e) => setNewFineRepeat(e.target.value)} />
                </div>
              </div>
              {ceilingCheck?.flag && (
                <div className={`text-sm rounded-lg px-3 py-2 ${ceilingCheck.ok ? 'bg-warn-soft text-warn' : 'bg-danger-soft text-danger'}`}>
                  <Badge tone={ceilingCheck.ok ? 'warn' : 'danger'}>{ceilingCheck.ok ? 'Note' : 'Blocked'}</Badge>
                  <span className="ml-2">{ceilingCheck.flag}</span>
                </div>
              )}
            </>
          )}

          {submissionType === 'new_violation' && (
            <>
              <div>
                <Label>Violation name</Label>
                <Input value={newViolationName} onChange={(e) => setNewViolationName(e.target.value)} required />
              </div>
              <div>
                <Label>Description</Label>
                <Textarea value={newViolationDesc} onChange={(e) => setNewViolationDesc(e.target.value)} rows={3} required />
              </div>
            </>
          )}

          {submissionType === 'new_alias' && (
            <div>
              <Label>Local phrase citizens use</Label>
              <Input value={newAliasPhrase} onChange={(e) => setNewAliasPhrase(e.target.value)} placeholder="e.g. a regional-language term for this offence" required />
            </div>
          )}

          {submissionType === 'new_provision' && (
            <div>
              <Label>Section text / summary</Label>
              <Textarea value={ruleSummary} onChange={(e) => setRuleSummary(e.target.value)} rows={3} required />
            </div>
          )}

          <div className="pt-2 border-t border-surface-border" />

          <div className="grid grid-cols-2 gap-4">
            <div>
              <Label>Gazette / notification number</Label>
              <Input value={instrument} onChange={(e) => setInstrument(e.target.value)} required placeholder="e.g. G.O. (2D) No. 14" />
            </div>
            <div>
              <Label>Notification date</Label>
              <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} required />
            </div>
          </div>
          <div>
            <Label>Source URL (optional)</Label>
            <Input value={sourceUrl} onChange={(e) => setSourceUrl(e.target.value)} placeholder="https://…" />
          </div>
          <div>
            <Label>Verbatim quote (optional)</Label>
            <Textarea value={quote} onChange={(e) => setQuote(e.target.value)} rows={2} />
          </div>

          {err && <div className="text-sm text-danger bg-danger-soft rounded-lg px-3 py-2">{err}</div>}
          {msg && <div className="text-sm text-ok bg-ok-soft rounded-lg px-3 py-2">{msg}</div>}

          <Button type="submit" disabled={!ceilingCheck?.ok && ceilingCheck !== null && submissionType === 'new_fine'}>
            Submit for approval
          </Button>
        </form>
      </Card>
    </div>
  );
}
