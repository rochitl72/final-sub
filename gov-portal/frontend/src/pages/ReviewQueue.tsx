import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, type ReviewItem } from '../lib/api';
import { PageHeader, Card, Badge, Input, Select } from '../components/ui';
import { useAuth } from '../lib/auth';

const STATUS_TONE: Record<string, 'default' | 'warn' | 'ok' | 'danger'> = {
  contradicted: 'danger',
  unverified: 'warn',
  verified: 'ok',
};

export default function ReviewQueue() {
  const { user } = useAuth();
  const [items, setItems] = useState<ReviewItem[]>([]);
  const [total, setTotal] = useState(0);
  const [q, setQ] = useState('');
  const [workflowStatus, setWorkflowStatus] = useState('');
  const [stateCode, setStateCode] = useState(user?.state_code || '');

  useEffect(() => {
    const params: Record<string, string> = { limit: '40' };
    if (q) params.q = q;
    if (workflowStatus) params.workflow_status = workflowStatus;
    if (stateCode) params.state_code = stateCode;
    api.get('/review-items', { params }).then((res) => {
      setItems(res.data.items);
      setTotal(res.data.total);
    });
  }, [q, workflowStatus, stateCode]);

  return (
    <div>
      <PageHeader
        title="Review Queue"
        subtitle="Findings from the Task A dataset audit that need a government official's verification or correction. Seeded from the audit's own review_queue.csv."
      />

      <Card className="p-3 mb-4 flex flex-wrap gap-3 items-center">
        <Input placeholder="Search subject or value…" value={q} onChange={(e) => setQ(e.target.value)} className="max-w-xs" />
        <Select value={workflowStatus} onChange={(e) => setWorkflowStatus(e.target.value)} className="max-w-[180px]">
          <option value="">All workflow states</option>
          <option value="open">Open</option>
          <option value="submitted">Submitted</option>
          <option value="approved">Approved</option>
          <option value="rejected">Rejected</option>
        </Select>
        {user?.role === 'central_admin' && (
          <Input placeholder="State code (e.g. TN)" value={stateCode} onChange={(e) => setStateCode(e.target.value.toUpperCase())} className="max-w-[160px]" />
        )}
        <span className="text-xs text-muted ml-auto">{total} matching items</span>
      </Card>

      <div className="space-y-2">
        {items.map((item) => (
          <Link key={item.id} to={`/review-queue/${item.id}`}>
            <Card className="p-4 hover:border-brand transition-colors">
              <div className="flex items-start justify-between gap-4">
                <div className="min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-semibold text-sm text-ink">{item.subject || item.node_id}</span>
                    {item.status && <Badge tone={STATUS_TONE[item.status] || 'default'}>{item.status}</Badge>}
                    <Badge tone={item.workflow_status === 'open' ? 'default' : item.workflow_status === 'approved' ? 'ok' : 'brand'}>
                      {item.workflow_status}
                    </Badge>
                    {item.state_code && <Badge tone="brand">{item.state_code}</Badge>}
                  </div>
                  <div className="text-xs text-muted mt-1 truncate">{item.field} &middot; {item.kind} &middot; {item.node_id}</div>
                  {item.why_it_failed && <div className="text-sm text-ink mt-2 line-clamp-2">{item.why_it_failed}</div>}
                </div>
                {item.impact_cells && (
                  <div className="text-right shrink-0">
                    <div className="text-lg font-bold text-brand">{item.impact_cells}</div>
                    <div className="text-[10px] text-muted uppercase">downstream cells</div>
                  </div>
                )}
              </div>
            </Card>
          </Link>
        ))}
        {items.length === 0 && (
          <Card className="p-8 text-center text-muted text-sm">No review items match these filters.</Card>
        )}
      </div>
    </div>
  );
}
