/**
 * CareerNexus API client (added for CareerNexus AI).
 * Mirrors apps/backend/app/routers/careernexus.py. Every value shown in the
 * Command Center comes from these calls; nothing is invented client-side.
 */

import { API_BASE, apiFetch } from './client';

export type RunStatus =
  | 'QUEUED'
  | 'RUNNING'
  | 'WAITING_APPROVAL'
  | 'COMPLETED'
  | 'FAILED'
  | 'CANCELLED'
  | 'BLOCKED';

export type TaskStatus =
  | 'QUEUED'
  | 'RUNNING'
  | 'VALIDATING'
  | 'COMPLETED'
  | 'WAITING_APPROVAL'
  | 'RETRYING'
  | 'FAILED'
  | 'CANCELLED'
  | 'BLOCKED';

export type Provider = 'greenhouse' | 'lever' | 'ashby';

export interface RunSummary {
  id: string;
  workflow_type: string;
  user_goal: string;
  status: RunStatus;
  current_stage: string | null;
  created_at: string;
  updated_at: string;
}

export interface RunTask {
  name: string;
  status: TaskStatus;
  attempts: number;
  max_retries: number;
  timeout_s: number;
  idempotency_key: string;
  result: Record<string, unknown> | null;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface RunDetail extends RunSummary {
  input: Record<string, unknown>;
  state: {
    profile_version: string | null;
    remaining_budget: Record<string, number>;
    pending_approvals: string[];
    artifact_references: string[];
    errors: { task: string; error: string }[];
    checkpoint_reference: number;
    execution_deadline: string;
  } & Record<string, unknown>;
  checkpoint: number;
  cancel_requested: boolean;
  tasks: RunTask[];
}

export interface RunEvent {
  id: number;
  type: string;
  payload: Record<string, unknown>;
  at: string;
}

export interface MatchRow {
  job_id: string;
  title: string;
  company: string;
  verification: string;
  ats_score: number;
  fit_score: number;
  verdict: string;
  eligibility: 'eligible' | 'ineligible' | 'unknown';
  eligibility_reasons: string[];
  // Offer evaluation (runs from before it was added lack these fields).
  band?: string;
  decision?: 'Apply' | 'Consider' | 'Skip' | 'Research first';
  legitimacy?: 'high_confidence' | 'proceed_with_caution' | 'suspicious';
  legitimacy_signals?: string[];
  confidence?: 'high' | 'medium' | 'low';
  confidence_gaps?: string[];
  integrity?: 'clean' | 'suspicious';
}

export interface Approval {
  id: string;
  run_id: string | null;
  action: string;
  binding: {
    action: string;
    job_id: string;
    employer: string;
    destination: string | null;
    resume_version_id: string;
    resume_content_hash: string;
    answers: Record<string, unknown>;
    attachments: string[];
  };
  payload_hash: string;
  status: 'PENDING' | 'APPROVED' | 'REJECTED' | 'EXPIRED' | 'CONSUMED';
  expires_at: string;
  decided_at: string | null;
  consumed_at: string | null;
  note: string | null;
}

export interface Claim {
  id: string;
  /** "rewrite": an AI rewording of a profile line, checked against that line. */
  kind: 'line' | 'skill' | 'rewrite';
  part?: 'line' | 'bullet';
  section: string;
  text: string;
  source_text?: string;
  evidence_ids: string[];
}

/** Outcome of the optional AI rewording step of one resume version. */
export interface AiRewriteReport {
  status: 'applied' | 'unchanged' | 'skipped' | 'failed';
  reason: string;
  model?: string;
  sent?: number;
  accepted?: number;
  rejected?: { claim_id: string; text: string; problems: string[] }[];
  changes?: { claim_id: string; before: string; after: string }[];
  prompt_tokens?: number | null;
  completion_tokens?: number | null;
  cost_usd?: number | null;
  price_known?: boolean;
}

/** AI spend recorded by the backend; caps come from its environment. */
export interface AiUsage {
  run_max_usd: number;
  daily_max_usd: number;
  last_24h_usd: number;
  last_30d_usd: number;
  calls_30d: number;
  unpriced_calls_30d: number;
  tokens_30d: number;
}

export interface ResumeVersion {
  id: string;
  run_id: string | null;
  job_id: string;
  profile_version: string;
  status: 'draft' | 'valid' | 'invalid';
  content: string;
  content_hash: string;
  claims: Claim[];
  validation: {
    valid?: boolean;
    errors?: string[];
    warnings?: string[];
    checks?: string[];
    matched_skills?: string[];
    unsupported_job_skills?: string[];
    ai_rewrite?: AiRewriteReport;
  };
  created_at: string;
}

export interface JobSource {
  id: number;
  provider: Provider;
  board: string;
  company: string;
  region: 'global' | 'eu';
  enabled: boolean;
  last_fetched_at: string | null;
}

export interface CareerApplication {
  id: string;
  job_id: string;
  job_title?: string;
  company?: string;
  resume_version_id: string | null;
  /** nexusflow (a run), tracker (added in the SkillBridge tracker), import or demo. */
  origin?: string;
  status: string;
  history: {
    status: string;
    at: string;
    by: string;
    note?: string;
    evidence?: { reference?: string; self_reported?: boolean };
  }[];
  created_at: string;
  updated_at: string;
}

/** A card on the Resume Matcher Kanban board (/tracker), read-only here. */
export interface BoardCard {
  application_id: string;
  /** The Kanban column: saved, applied, no_response, response, interview, accepted, rejected. */
  status: string;
  company: string | null;
  role: string | null;
  applied_at: string | null;
  updated_at: string | null;
}

/** Company and role, case- and space-folded, to spot one job in both lists. */
export function sameJobKey(company?: string | null, role?: string | null): string | null {
  const fold = (v?: string | null) => (v ?? '').toLowerCase().replace(/\s+/g, ' ').trim();
  const c = fold(company);
  const r = fold(role);
  return c && r ? `${c}|${r}` : null;
}

export interface IntegrationStatus {
  modes: Record<'core' | 'ai_enhanced' | 'connected', { available: boolean; detail: string }>;
  job_sources: {
    provider: Provider;
    board: string;
    enabled: boolean;
    last_fetched_at: string | null;
  }[];
  ai_usage?: AiUsage;
  scheduler: { enabled: boolean; active: boolean };
  submission: { automated: boolean; detail: string };
}

export interface StartRunInput {
  user_goal?: string;
  sources?: { provider: Provider; board: string; company?: string; region?: 'global' | 'eu' }[];
  job_ids?: string[];
  allow_unknown_eligibility?: boolean;
  min_fit_score?: number;
  /** Reword experience bullets with the configured AI model (one call, capped). */
  ai_rewrite?: boolean;
}

async function readError(res: Response): Promise<Error> {
  try {
    const body = (await res.json()) as { detail?: unknown };
    if (typeof body.detail === 'string') return new Error(body.detail);
  } catch {
    /* not JSON */
  }
  return new Error(`Request failed (${res.status})`);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await apiFetch(path, init);
  if (!res.ok) throw await readError(res);
  return (await res.json()) as T;
}

function send<T>(path: string, method: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

const id = (value: string) => encodeURIComponent(value);

export const listRuns = () => request<{ runs: RunSummary[] }>('/agents/runs').then((r) => r.runs);
export const getRun = (runId: string) => request<RunDetail>(`/agents/runs/${id(runId)}`);
export const startRun = (input: StartRunInput) =>
  send<RunDetail>('/agents/runs', 'POST', { ...input, workflow_type: 'discover_and_prepare' });
export const cancelRun = (runId: string) =>
  send<{ id: string; status: RunStatus }>(`/agents/runs/${id(runId)}/cancel`, 'POST');
export const resumeRun = (runId: string) =>
  send<RunDetail>(`/agents/runs/${id(runId)}/resume`, 'POST');

/** Persisted events after a cursor (no streaming): used when EventSource is unavailable. */
export async function fetchRunEvents(runId: string, after = 0): Promise<RunEvent[]> {
  const res = await apiFetch(`/agents/runs/${id(runId)}/events?follow=false&after=${after}`);
  if (!res.ok) throw await readError(res);
  return parseSse(await res.text());
}

export function runEventsUrl(runId: string, after = 0): string {
  return `${API_BASE}/agents/runs/${id(runId)}/events?after=${after}`;
}

/** Parse a server-sent-events body into the events it carries. */
export function parseSse(body: string): RunEvent[] {
  const events: RunEvent[] = [];
  for (const block of body.split('\n\n')) {
    const data = block
      .split('\n')
      .filter((line) => line.startsWith('data: '))
      .map((line) => line.slice(6))
      .join('\n');
    if (!data) continue;
    try {
      const parsed = JSON.parse(data) as Partial<RunEvent>;
      if (typeof parsed.id === 'number' && typeof parsed.type === 'string') {
        events.push(parsed as RunEvent);
      }
    } catch {
      /* the end marker or a malformed block */
    }
  }
  return events;
}

export const listApprovals = (status?: string) =>
  request<{ approvals: Approval[] }>(
    status ? `/approvals?status=${id(status)}` : '/approvals'
  ).then((r) => r.approvals);
export const decideApproval = (
  approvalId: string,
  approve: boolean,
  payloadHash: string,
  note = ''
) =>
  send<Approval>(`/approvals/${id(approvalId)}/decision`, 'POST', {
    approve,
    payload_hash: payloadHash,
    note,
  });

export const getResumeVersion = (versionId: string) =>
  request<ResumeVersion>(`/career/resume-versions/${id(versionId)}`);

export const listSources = () =>
  request<{ sources: JobSource[] }>('/career/job-sources').then((r) => r.sources);
export const addSource = (source: {
  provider: Provider;
  board: string;
  company?: string;
  region?: 'global' | 'eu';
}) => send<JobSource>('/career/job-sources', 'POST', source);
export const deleteSource = (sourceId: number) =>
  send<{ deleted: number }>(`/career/job-sources/${sourceId}`, 'DELETE');

export const listApplications = () =>
  request<{ applications: CareerApplication[] }>('/career/applications').then(
    (r) => r.applications
  );
export const listBoardCards = () =>
  request<{ cards: BoardCard[] }>('/career/board-cards').then((r) => r.cards);
export const recordApplicationStatus = (
  appId: string,
  status: string,
  evidence?: { reference: string },
  note = ''
) =>
  send<CareerApplication>(`/career/applications/${id(appId)}/status`, 'POST', {
    status,
    evidence,
    note,
  });

export const getIntegrationStatus = () => request<IntegrationStatus>('/integrations/status');
