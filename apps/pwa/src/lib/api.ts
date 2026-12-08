/**
 * DriveLegal API client
 * ─────────────────────
 * The PWA is served by the FastAPI backend itself, so every request is same-origin
 * (in `npm run dev`, Vite proxies /api and /auth to the backend).
 *  - attaches the device JWT on every request
 *  - retries once on a network error / timeout
 *  - caches catalog responses in localStorage for offline use
 */
import axios, { AxiosRequestConfig } from 'axios';
import { storage } from './storage';

export const BASE_URL = '';

const CACHE_TTL_MS = 7 * 24 * 3600 * 1000; // catalogs cached 7 days
// Bump when the catalog SHAPE changes so stale blobs are ignored immediately.
const CACHE_VERSION = 'v2';

// ─── HTTP client ────────────────────────────────────────────────────────────

let _token: string | null = null;
export function setAuthToken(token: string | null) { _token = token; }

const api = axios.create({
  baseURL: BASE_URL,
  timeout: 15000,
  headers: { 'Content-Type': 'application/json' },
});

api.interceptors.request.use((config) => {
  if (_token) config.headers.Authorization = `Bearer ${_token}`;
  return config;
});

api.interceptors.response.use(
  (resp) => resp,
  async (err) => {
    const config = err.config as AxiosRequestConfig & { _retry?: boolean };
    if (config && !config._retry && (err.code === 'ECONNABORTED' || !err.response)) {
      config._retry = true;
      return api(config);
    }
    return Promise.reject(err);
  },
);

// ─── Cache helpers ──────────────────────────────────────────────────────────

function cacheSet(key: string, data: unknown) {
  storage.setJSON(`@drivelegal_cache_${CACHE_VERSION}_${key}`, { data, ts: Date.now() });
}
function cacheGet<T>(key: string): T | null {
  const hit = storage.getJSON<{ data: T; ts: number }>(`@drivelegal_cache_${CACHE_VERSION}_${key}`);
  if (!hit || Date.now() - hit.ts > CACHE_TTL_MS) return null;
  return hit.data;
}

// ─── Types ──────────────────────────────────────────────────────────────────

export interface User { id: string; email: string; name: string; picture: string }
export interface AuthResponse { access_token: string; token_type: string; expires_in: number; user: User }

export type SessionMode = 'static' | 'dynamic';

export interface Session {
  id: string;
  title: string;
  mode: SessionMode;
  created_at: number;
  updated_at: number;
  last_snippet: string;
}

/** Dataset-audit result for an amount (scripts/apply_v5_provenance.py). */
export type VerifyStatus = 'verified' | 'corrected' | 'unverified';
export interface Citation { url: string; title?: string | null; retrieved?: string | null }

export interface FineCard {
  state_code: string;
  city_code: string | null;
  city_name: string | null;
  road_bucket: string | null;
  vehicle_segment: string | null;
  violation_code: string;
  violation_name: string;
  section: string | null;
  fine_first: number | null;
  fine_repeat: number | null;
  fine_max: number | null;
  imprisonment_days: number | null;
  license_action: string | null;
  notes: string | null;
  mv_section?: string | null;
  verify_status?: VerifyStatus | null;
  verify_note?: string | null;
  citation?: Citation | null;
}

export interface SessionState {
  stage: string;
  geo_mode: string;
  state_code: string | null;
  city_code: string | null;
  city_name: string | null;
  road_bucket: string | null;
  vehicle_segment: string | null;
  violation_category: string | null;
  violation_code: string | null;
  last_fine_card: FineCard | null;
  narrate_started: boolean;
  mode: string;
  has_prev_location?: boolean;
}

export interface Chip { id: string; label: string }

/** Full violation catalogue entry (OffencePicker). */
export interface ViolationEntry {
  code: string;
  name: string;
  group: string | null;
  group_label: string | null;
  severity: string | null;
  aliases: string[];
  vehicle_applicability: string[];
  section_status?: string | null;
}

/** Full vehicle_class row (VehiclePicker) — more precise than the 5-segment
 * `vehicles` catalogue: picking one sets the exact fine_class the citizen
 * has, instead of one representative class per segment. */
export interface VehicleClassEntry {
  code: string;
  name: string;
  segment: string;
  subtype: string | null;
  fine_class: string | null;
  dl_class: string | null;
  aliases: string[];
  use: string | null;
  permit_required: boolean | null;
  min_age_years: number | null;
  engine_cc_max: number | null;
  gvw_kg_max: number | null;
}

/** Generic scenario-level fact (FactChips) — actor.age, actor.licence, ... */
export interface FactEntry {
  name: string;
  type: string;
  values: unknown;
  question: string | null;
  chips: { label: string; value: unknown }[] | null;
}
export interface DetailRow { label: string; value: string }
export interface Explanation {
  violation_matched?: string;
  match_method?: string;
  match_confidence?: string;
  fine_source?: string;
  reasoning?: string;
  data_sources?: string[];
}

/** Multi-person breakdown produced by the backend Scenario Engine. */
export interface ScenarioOffence {
  code: string;
  name: string;
  section?: string;
  fine_first?: number | null;
  fine_repeat?: number | null;
  imprisonment?: string | null;
  compoundable?: boolean;
  licence_action?: string | null;
  certainty?: string;
  deemed?: boolean;
  juvenile?: boolean;
  severity?: string;
  verify_status?: VerifyStatus | null;
  verify_note?: string | null;
  citation?: Citation | null;
}
export interface ScenarioPerson {
  id?: string;
  label?: string;
  age?: number | null;
  roles?: string[];
  kind?: string;
  total_first?: number | null;
  offences?: ScenarioOffence[];
}
export interface Scenario { head?: string | null; tail?: string | null; people?: ScenarioPerson[]; [k: string]: unknown }

export interface TurnResponse {
  session_id: string;
  intent: string;
  scenario?: Scenario;
  /** This answer supersedes the previous one (replace it in the chat). */
  replace_last?: boolean;
  /** The server is still refining this answer with the LLM; poll /updates. */
  refining?: boolean;
  reply?: string;
  question?: string;
  slot?: string;
  chips?: Chip[];
  multi_select?: boolean;
  selection_mode?: 'single' | 'multi';
  allow_other?: boolean;
  allow_text?: boolean;
  fine_card?: FineCard;
  detail_table?: DetailRow[];
  explanation?: Explanation;
  mode?: string;
  session_state: SessionState;
}

export interface HistoryMessage { role: 'user' | 'assistant' | 'system'; content: string; created_at: number; payload?: any }

// ─── Describe-and-review (free text → editable case file) ──────────────────

export interface DraftActor {
  id: string;
  label: string;
  relation: string | null;
  roles: string[];
  age: number | null;
  licence: string | null;
  is_victim: boolean;
  vehicle: { id: string; segment: string | null; label: string | null } | null;
}

export interface DraftEvent {
  id: string;
  actor_id: string;
  actor_label: string;
  offences: { code: string; name: string }[];
  text: string | null;
}

export interface DraftSummary {
  actors: DraftActor[];
  events: DraftEvent[];
  facts: Record<string, unknown>;
  text: string;
  has_content: boolean;
}

// ─── Auth ───────────────────────────────────────────────────────────────────

export const authApi = {
  registerDevice: async (deviceId: string) =>
    (await api.post<AuthResponse>('/auth/device', { device_id: deviceId })).data,
  getMe: async () => (await api.get<User>('/auth/me')).data,
};

// ─── Sessions ───────────────────────────────────────────────────────────────

export const sessionsApi = {
  list: async () => (await api.get<{ sessions: Session[] }>('/api/sessions')).data.sessions,
  create: async (mode: SessionMode) => (await api.post<TurnResponse>('/api/sessions/new', { mode })).data,
  history: async (id: string) =>
    (await api.get<{ messages: HistoryMessage[]; session_state: SessionState }>(`/api/sessions/${id}/history`)).data,
  delete: async (id: string) => { await api.delete(`/api/sessions/${id}`); },
};

// ─── Dialog ─────────────────────────────────────────────────────────────────

/** When true, chatbot turns skip the LLM and use the server rule engine only. */
let _preferRules = false;
export function setPreferRulesMode(on: boolean) { _preferRules = on; }

function turnBody(extra: Record<string, unknown> = {}) {
  const body: Record<string, unknown> = { ...extra };
  if (_preferRules) body.prefer_rules = true;
  return body;
}

export interface ContestGround { id: string; label: string; suggested: boolean }
export interface ContestLetterParams {
  groundIds: string[];
  otherText?: string;
  citizenName?: string;
  vehicleNumber?: string;
  challanNumber?: string;
  challanDate?: string;
  address?: string;
}
export interface ContestLetterResult {
  letter_text: string;
  violation_code: string | null;
  violation_name: string | null;
  compoundable: boolean | null;
  non_compoundable_warning: string | null;
  grounds_used: string[];
  disclaimer: string;
}

export const dialogApi = {
  /** Explicit slot set — used by the Case Builder's pickers to drive the
   * session deterministically (no keyword matching, no LLM). */
  setSlot: async (sessionId: string, slot: string, value: string) =>
    (await api.post<TurnResponse>(`/api/session/${sessionId}/slot`, { slot, value })).data,
  turn: async (sessionId: string, message?: string, chipId?: string) => {
    const body = turnBody();
    if (message) body.message = message;
    if (chipId) body.chip_id = chipId;
    return (await api.post<TurnResponse>(`/api/session/${sessionId}/turn`, body)).data;
  },
  /** Answers refined in the background by the self-hosted LLM. */
  updates: async (sessionId: string) =>
    (await api.get<{ updates: TurnResponse[]; refining: boolean }>(`/api/session/${sessionId}/updates`)).data,
  turnMulti: async (sessionId: string, chipIds: string[], otherText?: string) => {
    const body = turnBody({ chip_ids: chipIds });
    if (otherText) body.other_text = otherText;
    return (await api.post<TurnResponse>(`/api/session/${sessionId}/turn`, body)).data;
  },
  setMode: async (sessionId: string, mode: SessionMode) =>
    (await api.put<TurnResponse>(`/api/session/${sessionId}/mode`, { mode })).data,
  pinDrop: async (sessionId: string, lat: number, lng: number) =>
    (await api.post<TurnResponse>(`/api/session/${sessionId}/geo/pin`, { lat, lng })).data,
  manualLocation: async (sessionId: string, params: { state_code?: string; city_code?: string; text?: string }) =>
    (await api.post<TurnResponse>(`/api/session/${sessionId}/geo/manual`, params)).data,
  revertLocation: async (sessionId: string) =>
    (await api.post<TurnResponse>(`/api/session/${sessionId}/revert_location`)).data,
  /** Free text → draft scene, for review before committing to an answer. */
  describe: async (sessionId: string, text: string) =>
    (await api.post<DraftSummary>(`/api/session/${sessionId}/describe`, { text })).data,
  describeUpdate: async (sessionId: string, params: { addText?: string; removeEventIds?: string[] }) =>
    (await api.post<DraftSummary>(`/api/session/${sessionId}/describe/update`, {
      add_text: params.addText, remove_event_ids: params.removeEventIds,
    })).data,
  describeCommit: async (sessionId: string) =>
    (await api.post<TurnResponse>(`/api/session/${sessionId}/describe/commit`)).data,
  /** Case Builder's pick-based path: given the offence + vehicle just picked,
   * ask whether that specific offence depends on a fact the picks don't
   * already cover (did the driver flee, day or night, how many on it, ...).
   * Returns null when there's nothing extra to ask — callers should keep
   * showing their own already-computed fine card in that case. */
  pickedCase: async (sessionId: string, violationCode: string, vehicleClassCode?: string): Promise<TurnResponse | null> => {
    try {
      return (await api.post<TurnResponse>(`/api/session/${sessionId}/case/picked`, {
        violation_code: violationCode, vehicle_class_code: vehicleClassCode,
      })).data;
    } catch (e: any) {
      if (e?.response?.status === 404) return null;
      throw e;
    }
  },
  /** Contest-letter grounds catalog for this session's own fine; `suggested`
   * is decided server-side from the fine's own verify_status, never by the
   * client. */
  contestGrounds: async (sessionId: string): Promise<{ grounds: ContestGround[] }> =>
    (await api.get<{ grounds: ContestGround[] }>(`/api/session/${sessionId}/contest_letter/grounds`)).data,
  /** Generate a draft contest/representation letter for the fine already
   * computed on this session. Only identity details + chosen grounds are
   * sent — fine amounts, section, verify_status etc. are never trusted from
   * the client and are re-read server-side from the session's own fine_card. */
  contestLetter: async (sessionId: string, params: ContestLetterParams): Promise<ContestLetterResult> =>
    (await api.post<ContestLetterResult>(`/api/session/${sessionId}/contest_letter`, {
      ground_ids: params.groundIds,
      other_text: params.otherText,
      citizen_name: params.citizenName,
      vehicle_number: params.vehicleNumber,
      challan_number: params.challanNumber,
      challan_date: params.challanDate,
      address: params.address,
    })).data,
};

// ─── Catalogs (offline-cached) ──────────────────────────────────────────────

export interface Place { code: string; name: string }

async function cached<T>(key: string, fetcher: () => Promise<T>): Promise<T> {
  const hit = cacheGet<T>(key);
  if (hit) return hit;
  const data = await fetcher();
  cacheSet(key, data);
  return data;
}

export const catalogsApi = {
  states: () => cached('states', async () => (await api.get<{ states: Place[] }>('/api/catalogs/states')).data.states),
  cities: (state: string) =>
    cached(`cities_${state}`, async () => (await api.get<{ cities: Place[] }>(`/api/catalogs/cities?state=${state}`)).data.cities),
  vehicles: () => cached('vehicles', async () => (await api.get<{ vehicles: unknown[] }>('/api/catalogs/vehicles')).data.vehicles),
  violationCategories: () =>
    cached('violation_categories', async () => (await api.get<{ categories: unknown[] }>('/api/catalogs/violation_categories')).data.categories),
  /** Full 131-violation / 530-alias catalogue for the Case Builder's OffencePicker. */
  violations: () =>
    cached('violations_full', async () => (await api.get<{ violations: ViolationEntry[] }>('/api/catalogs/violations')).data.violations),
  /** All 26 vehicle_class rows for the Case Builder's VehiclePicker. */
  vehicleClasses: () =>
    cached('vehicle_classes_full', async () => (await api.get<{ vehicle_classes: VehicleClassEntry[] }>('/api/catalogs/vehicle_classes')).data.vehicle_classes),
  /** The 12 generic scenario-level facts for the Case Builder's FactChips. */
  facts: () =>
    cached('facts_full', async () => (await api.get<{ facts: FactEntry[] }>('/api/catalogs/facts')).data.facts),
  /** Pre-fetch everything the app needs offline. */
  warmup: async () => {
    try { await Promise.all([catalogsApi.states(), catalogsApi.vehicles(), catalogsApi.violationCategories()]); } catch { /* offline */ }
  },
};

// ─── Health ─────────────────────────────────────────────────────────────────

export interface HealthStatus {
  app?: string;
  status?: string;
  ready: boolean;
  llm_ok?: boolean;
  llm_provider?: string;
  translator_ok?: boolean;
  model?: string;
}

export const healthApi = {
  check: async (): Promise<HealthStatus> => {
    try {
      return (await api.get<HealthStatus>('/api/health', { timeout: 3000 })).data;
    } catch {
      return { status: 'error', ready: false, llm_ok: false, translator_ok: false };
    }
  },
};

// ─── Law-dataset updates ────────────────────────────────────────────────────

export interface UpdateStatus {
  last_run_at: number | null;
  days_since_run: number | null;
  patch_count: number;
  last_status: string | null;
  pages_checked: number;
  patches_added: number;
  is_running: boolean;
}

export const updateApi = {
  status: async (): Promise<UpdateStatus | null> => {
    try { return (await api.get<UpdateStatus>('/api/update/status', { timeout: 8000 })).data; } catch { return null; }
  },
  run: async () => (await api.post<{ ok: boolean; message: string }>('/api/update/run', {}, { timeout: 10000 })).data,
};

export default api;
