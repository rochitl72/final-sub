import React, { useEffect, useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import { api, type ReviewItem, type Submission } from '../lib/api';
import { PageHeader, Card, Badge, Button, Input, Textarea, Label } from '../components/ui';
import { useAuth } from '../lib/auth';
import { ArrowLeft } from 'lucide-react';

export default function ReviewItemDetail() {
  const { id } = useParams();
  const { user } = useAuth();
  const [item, setItem] = useState<(ReviewItem & { submissions: Submission[] }) | null>(null);
  const [correctedValue, setCorrectedValue] = useState('');
  const [instrument, setInstrument] = useState('');
  const [date, setDate] = useState('');
  const [sourceUrl, setSourceUrl] = useState('');
  const [quote, setQuote] = useState('');
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  function load() {
    api.get(`/review-items/${id}`).then((res) => setItem(res.data));
  }
  useEffect(load, [id]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setErr(null);
    setMsg(null);
    try {
      await api.post('/submissions', {
        review_item_id: Number(id),
        submission_type: 'correction',
        state_code: item?.state_code,
        payload: { field: item?.field, node_id: item?.node_id, corrected_value: correctedValue },
        provenance_instrument: instrument,
        provenance_date: date,
        provenance_source_url: sourceUrl || undefined,
        provenance_quote: quote || undefined,
      });
      setMsg('Correction submitted for approval.');
      setCorrectedValue(''); setInstrument(''); setDate(''); setSourceUrl(''); setQuote('');
      load();
    } catch (e: any) {
      setErr(e?.response?.data?.detail?.detail || e?.response?.data?.detail || 'Submission failed');
    }
  }

  async function decide(submissionId: number, action: 'approve' | 'reject') {
    const note = prompt(action === 'reject' ? 'Reason for rejection (required):' : 'Optional approval note:');
    if (action === 'reject' && !note) return;
    try {
      await api.post(`/submissions/${submissionId}/${action}`, { note: note || undefined });
      load();
    } catch (e: any) {
      alert(e?.response?.data?.detail?.message || e?.response?.data?.detail || 'Action failed');
    }
  }

  if (!item) return <div className="text-muted text-sm">Loading…</div>;

  return (
    <div className="max-w-3xl">
      <Link to="/review-queue" className="inline-flex items-center gap-1 text-sm text-muted hover:text-ink mb-4">
        <ArrowLeft size={16} /> Back to review queue
      </Link>

      <PageHeader
        title={item.subject || item.node_id || `Item #${item.id}`}
        action={<Badge tone={item.workflow_status === 'open' ? 'default' : 'brand'}>{item.workflow_status}</Badge>}
      />

      <Card className="p-5 mb-5 letterhead">
        <dl className="grid grid-cols-2 gap-4 text-sm">
          <div><dt className="text-xs text-muted uppercase">Node</dt><dd className="font-mono">{item.node_id}</dd></div>
          <div><dt className="text-xs text-muted uppercase">Field</dt><dd>{item.field}</dd></div>
          <div><dt className="text-xs text-muted uppercase">Jurisdiction</dt><dd>{item.jurisdiction || 'India (central)'}</dd></div>
          <div><dt className="text-xs text-muted uppercase">Current value</dt><dd className="font-mono">{item.current_value}</dd></div>
        </dl>
        {item.why_it_failed && (
          <div className="mt-4 pt-4 border-t border-surface-border">
            <div className="text-xs font-semibold text-muted uppercase mb-1">Why this failed the audit</div>
            <p className="text-sm text-ink">{item.why_it_failed}</p>
          </div>
        )}
        {item.where_to_look && (
          <div className="mt-3">
            <div className="text-xs font-semibold text-muted uppercase mb-1">Where to look</div>
            <p className="text-sm text-ink">{item.where_to_look}</p>
          </div>
        )}
      </Card>

      {item.submissions.length > 0 && (
        <div className="mb-5">
          <h2 className="text-sm font-bold uppercase tracking-wide text-muted mb-2">Submissions on this item</h2>
          <div className="space-y-2">
            {item.submissions.map((s) => (
              <Card key={s.id} className="p-4">
                <div className="flex items-start justify-between">
                  <div>
                    <div className="text-sm font-medium text-ink">{s.payload.corrected_value}</div>
                    <div className="text-xs text-muted mt-1">
                      {s.submitted_by_name} &middot; {s.provenance_instrument} ({s.provenance_date})
                    </div>
                    {s.review_note && <div className="text-xs text-ink mt-1 italic">Reviewer note: {s.review_note}</div>}
                  </div>
                  <Badge tone={s.status === 'approved' ? 'ok' : s.status === 'rejected' ? 'danger' : 'warn'}>{s.status}</Badge>
                </div>
                {s.status === 'pending' && (user?.role === 'approver' || user?.role === 'central_admin') && s.submitted_by !== user.id && (
                  <div className="flex gap-2 mt-3">
                    <Button variant="primary" onClick={() => decide(s.id, 'approve')}>Approve</Button>
                    <Button variant="secondary" onClick={() => decide(s.id, 'reject')}>Reject</Button>
                  </div>
                )}
              </Card>
            ))}
          </div>
        </div>
      )}

      <Card className="p-5">
        <h2 className="text-sm font-bold uppercase tracking-wide text-muted mb-3">Submit a correction</h2>
        <form onSubmit={submit} className="space-y-4">
          <div>
            <Label>Corrected value</Label>
            <Input id="corrected_value" value={correctedValue} onChange={(e) => setCorrectedValue(e.target.value)} required />
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <Label>Gazette / notification number</Label>
              <Input value={instrument} onChange={(e) => setInstrument(e.target.value)} placeholder="e.g. G.O. (2D) No. 14" required />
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
          <Button type="submit">Submit for approval</Button>
        </form>
      </Card>
    </div>
  );
}
