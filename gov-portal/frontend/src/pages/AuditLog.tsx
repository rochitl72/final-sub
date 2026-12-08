import React, { useEffect, useState } from 'react';
import { api } from '../lib/api';
import { PageHeader, Card, Badge } from '../components/ui';

interface LogEntry {
  id: number;
  user_id: number | null;
  username: string;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  detail_json: string;
  at: string;
}

const ACTION_TONE: Record<string, 'default' | 'warn' | 'ok' | 'danger' | 'brand'> = {
  login: 'default',
  submit: 'brand',
  approve: 'ok',
  reject: 'danger',
  create_user: 'warn',
  assign: 'default',
};

export default function AuditLog() {
  const [entries, setEntries] = useState<LogEntry[]>([]);

  useEffect(() => {
    api.get('/audit', { params: { limit: 200 } }).then((res) => setEntries(res.data.items));
  }, []);

  return (
    <div>
      <PageHeader
        title="Audit Log"
        subtitle="Every action every official has taken on this portal, in order — who did what, to what, and when."
      />
      <Card>
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-muted uppercase border-b border-surface-border">
              <th className="px-4 py-3">When</th>
              <th className="px-4 py-3">Who</th>
              <th className="px-4 py-3">Action</th>
              <th className="px-4 py-3">On</th>
              <th className="px-4 py-3">Detail</th>
            </tr>
          </thead>
          <tbody>
            {entries.map((e) => (
              <tr key={e.id} className="border-b border-surface-border last:border-0 hover:bg-surface">
                <td className="px-4 py-2.5 text-xs text-muted whitespace-nowrap">{new Date(e.at).toLocaleString()}</td>
                <td className="px-4 py-2.5 font-medium text-ink">{e.username}</td>
                <td className="px-4 py-2.5"><Badge tone={ACTION_TONE[e.action] || 'default'}>{e.action}</Badge></td>
                <td className="px-4 py-2.5 text-xs text-muted">{e.entity_type ? `${e.entity_type} #${e.entity_id}` : '—'}</td>
                <td className="px-4 py-2.5 text-xs text-muted font-mono truncate max-w-xs">{e.detail_json}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {entries.length === 0 && <div className="p-8 text-center text-muted text-sm">No activity logged yet.</div>}
      </Card>
    </div>
  );
}
