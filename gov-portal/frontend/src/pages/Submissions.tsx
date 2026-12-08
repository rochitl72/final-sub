import React, { useEffect, useState } from 'react';
import { api, type Submission } from '../lib/api';
import { PageHeader, Card, Badge, Button, Select } from '../components/ui';
import { useAuth } from '../lib/auth';

export default function Submissions() {
  const { user } = useAuth();
  const [items, setItems] = useState<Submission[]>([]);
  const [status, setStatus] = useState('');
  const [mineOnly, setMineOnly] = useState(false);

  function load() {
    const params: Record<string, any> = { limit: 50 };
    if (status) params.status = status;
    if (mineOnly) params.mine = true;
    api.get('/submissions', { params }).then((res) => setItems(res.data.items));
  }
  useEffect(load, [status, mineOnly]);

  async function decide(id: number, action: 'approve' | 'reject') {
    const note = prompt(action === 'reject' ? 'Reason for rejection (required):' : 'Optional approval note:');
    if (action === 'reject' && !note) return;
    try {
      await api.post(`/submissions/${id}/${action}`, { note: note || undefined });
      load();
    } catch (e: any) {
      alert(e?.response?.data?.detail?.message || e?.response?.data?.detail || 'Action failed');
    }
  }

  return (
    <div>
      <PageHeader title="Submissions" subtitle="Every correction and new entry submitted through this portal, with its review status." />

      <Card className="p-3 mb-4 flex gap-3 items-center">
        <Select value={status} onChange={(e) => setStatus(e.target.value)} className="max-w-[180px]">
          <option value="">All statuses</option>
          <option value="pending">Pending</option>
          <option value="approved">Approved</option>
          <option value="rejected">Rejected</option>
        </Select>
        <label className="flex items-center gap-2 text-sm text-ink">
          <input type="checkbox" checked={mineOnly} onChange={(e) => setMineOnly(e.target.checked)} />
          Mine only
        </label>
      </Card>

      <div className="space-y-2">
        {items.map((s) => (
          <Card key={s.id} className="p-4">
            <div className="flex items-start justify-between gap-4">
              <div className="min-w-0">
                <div className="flex items-center gap-2 flex-wrap mb-1">
                  <Badge tone="brand">{s.submission_type.replace('_', ' ')}</Badge>
                  {s.state_code && <Badge>{s.state_code}</Badge>}
                  <Badge tone={s.status === 'approved' ? 'ok' : s.status === 'rejected' ? 'danger' : 'warn'}>{s.status}</Badge>
                  {s.statutory_ceiling_flag && <Badge tone="danger">ceiling flagged</Badge>}
                </div>
                <div className="text-sm text-ink font-mono truncate">{JSON.stringify(s.payload)}</div>
                <div className="text-xs text-muted mt-1">
                  {s.submitted_by_name} ({s.submitted_by_designation}) &middot; {s.provenance_instrument}, {s.provenance_date}
                </div>
                {s.review_note && <div className="text-xs text-ink mt-1 italic">Reviewer note: {s.review_note}</div>}
              </div>
              {s.status === 'pending' && (user?.role === 'approver' || user?.role === 'central_admin') && s.submitted_by !== user.id && (
                <div className="flex gap-2 shrink-0">
                  <Button variant="primary" onClick={() => decide(s.id, 'approve')}>Approve</Button>
                  <Button variant="secondary" onClick={() => decide(s.id, 'reject')}>Reject</Button>
                </div>
              )}
            </div>
          </Card>
        ))}
        {items.length === 0 && <Card className="p-8 text-center text-muted text-sm">No submissions match these filters.</Card>}
      </div>
    </div>
  );
}
