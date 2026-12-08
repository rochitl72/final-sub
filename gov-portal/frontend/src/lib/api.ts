import axios from 'axios';

export const api = axios.create({ baseURL: '/api' });

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('gov_portal_token');
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

api.interceptors.response.use(
  (res) => res,
  (err) => {
    if (err?.response?.status === 401) {
      localStorage.removeItem('gov_portal_token');
      localStorage.removeItem('gov_portal_user');
      if (!location.pathname.startsWith('/login')) {
        location.href = '/login';
      }
    }
    return Promise.reject(err);
  },
);

export interface CurrentUser {
  id: number;
  username: string;
  full_name: string;
  role: 'contributor' | 'approver' | 'central_admin';
  state_code: string | null;
  district_code: string | null;
  designation: string | null;
}

export interface ReviewItem {
  id: number;
  priority: number | null;
  impact_cells: number | null;
  status: string | null;
  node_id: string | null;
  field: string | null;
  kind: string | null;
  subject: string | null;
  jurisdiction: string | null;
  state_code: string | null;
  current_value: string | null;
  why_it_failed: string | null;
  where_to_look: string | null;
  workflow_status: string;
  assigned_to: number | null;
}

export interface Submission {
  id: number;
  review_item_id: number | null;
  submission_type: string;
  state_code: string | null;
  district_code: string | null;
  payload: Record<string, any>;
  statutory_ceiling_flag: string | null;
  provenance_instrument: string;
  provenance_date: string;
  provenance_source_url: string | null;
  provenance_quote: string | null;
  submitted_by: number;
  submitted_by_name?: string;
  submitted_by_designation?: string;
  submitted_at: string;
  status: 'pending' | 'approved' | 'rejected' | 'changes_requested';
  reviewed_by: number | null;
  reviewed_at: string | null;
  review_note: string | null;
}

export interface StateCoverage {
  state_code: string;
  state_name: string;
  penalty_rows: number;
  verified_rows: number;
  unverified_rows: number;
  contradicted_rows: number;
  verified_pct: number;
  approved_patches: number;
  pending_submissions: number;
  open_review_items: number;
  is_focus_state: boolean;
}

export interface CoverageTotals {
  total_states_tracked: number;
  total_states_in_india: number;
  total_penalty_rows: number;
  total_verified_rows: number;
  total_review_queue_items: number;
  open_review_queue_items: number;
  total_submissions: number;
  approved_submissions: number;
  pending_submissions: number;
  rejected_submissions: number;
  focus_state: string;
  focus_state_name: string;
  violations_with_verified_section: number;
  violations_total: number;
}
