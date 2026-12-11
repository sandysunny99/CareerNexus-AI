/**
 * SkillBridge ATS API client (added for SkillBridge ATS).
 * Mirrors apps/backend/app/routers/skillbridge.py.
 */

import { apiFetch } from './client';

export interface SkillBridgeCandidate {
  label: string;
  text: string;
}

export interface DatasetItem {
  id: string;
  title: string;
  source: 'sample' | 'custom';
  text: string;
}

export interface DatasetSummary {
  jds: { sample: number; custom: number };
  resumes: { sample: number; custom: number };
  labels: number;
  taxonomy_skills: number;
  custom_taxonomy_skills: number;
}

async function readError(res: Response, fallback: string): Promise<Error> {
  try {
    const body = (await res.json()) as { detail?: unknown };
    if (typeof body.detail === 'string') return new Error(body.detail);
  } catch {
    /* not JSON */
  }
  return new Error(`${fallback} (${res.status})`);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await apiFetch(path, init);
  if (!res.ok) throw await readError(res, 'Request failed');
  return (await res.json()) as T;
}

function postJson<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

export function fetchCandidateReport<T>(
  resumeText: string,
  jdText: string,
  hoursPerWeek = 8,
  useAi = false
): Promise<T> {
  return postJson<T>('/skillbridge/report', {
    resume_text: resumeText,
    jd_text: jdText,
    hours_per_week: hoursPerWeek,
    use_ai: useAi,
  });
}

export function fetchJobFit<T>(resumeText: string): Promise<T> {
  return postJson<T>('/skillbridge/job-fit', { resume_text: resumeText });
}

export function fetchRanking<T>(
  jdText: string,
  candidates: SkillBridgeCandidate[],
  blind: boolean,
  useAi = false
): Promise<T> {
  return postJson<T>('/skillbridge/rank', { jd_text: jdText, candidates, blind, use_ai: useAi });
}

export async function fetchRankingCsv(
  jdText: string,
  candidates: SkillBridgeCandidate[],
  blind: boolean
): Promise<string> {
  const res = await apiFetch('/skillbridge/rank?format=csv', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ jd_text: jdText, candidates, blind }),
  });
  if (!res.ok) throw await readError(res, 'Export failed');
  return res.text();
}

/** Plain text files are read in the browser; PDF/DOCX go through the backend parser. */
export async function fileToText(file: File): Promise<string> {
  const name = file.name.toLowerCase();
  if (name.endsWith('.txt') || name.endsWith('.md')) return file.text();
  const form = new FormData();
  form.append('file', file);
  const res = await apiFetch('/skillbridge/extract-text', { method: 'POST', body: form });
  if (!res.ok) throw await readError(res, `Could not read ${file.name}`);
  return ((await res.json()) as { text: string }).text;
}

// ---------------------------------------------------------------- datasets

export function fetchDatasetSummary(): Promise<DatasetSummary> {
  return request<DatasetSummary>('/skillbridge/datasets');
}

export function fetchDatasetItems(): Promise<{ jds: DatasetItem[]; resumes: DatasetItem[] }> {
  return request('/skillbridge/datasets/items');
}

export function fetchEvaluation<T>(): Promise<T> {
  return request<T>('/skillbridge/datasets/evaluate');
}

export function addCustomText(
  kind: 'jds' | 'resumes',
  name: string,
  text: string
): Promise<unknown> {
  return postJson('/skillbridge/datasets/custom/text', { kind, name, text });
}

export function uploadCustomFiles(
  kind: 'jds' | 'resumes',
  files: File[]
): Promise<{ added: string[] }> {
  const form = new FormData();
  form.append('kind', kind);
  files.forEach((f) => form.append('files', f));
  return request('/skillbridge/datasets/custom/upload', { method: 'POST', body: form });
}

export function addCustomLabel(jd: string, resume: string, label: number): Promise<unknown> {
  return postJson('/skillbridge/datasets/custom/label', { jd, resume, label });
}

export function addCustomTaxonomy(
  skills: Record<string, unknown>
): Promise<{ custom_taxonomy_skills: number }> {
  return postJson('/skillbridge/datasets/custom/taxonomy', { skills });
}

export function clearCustomDatasets(): Promise<DatasetSummary> {
  return postJson('/skillbridge/datasets/custom/clear', { confirm: 'DELETE_CUSTOM_DATA' });
}

// ---------------------------------------------------------------- profile memory, fit, applications

export interface Preferences {
  target_roles: string[];
  locations: string[];
  open_to_remote: boolean;
  open_to_relocation: boolean;
  languages: { name: string; level: string }[];
  work_authorization: string[];
  deal_breakers: string[];
  work_style: string[];
  salary_min: number | null;
  hours_per_week: number;
}

export interface ProfileState {
  text: string;
  preferences: Preferences;
  strength: { percent: number; checks: { item: string; done: boolean }[]; missing: string[] };
  entries: number;
}

export interface MemoryListing {
  uri: string;
  folders: {
    uri: string;
    name: string;
    abstract: string;
    overview: { count: number; top_skills: string[]; latest: string[] };
  }[];
  entries: { uri: string; title: string; abstract: string; updated: string }[];
}

export interface MemoryEntry {
  uri: string;
  title: string;
  abstract: string;
  overview?: { points: string[]; skills: string[]; lines: number };
  content?: string;
  source: string;
  updated: string;
}

export interface FitResult {
  title: string;
  seniority: string;
  overall: number;
  verdict: string;
  recommendation: string;
  gates: { gate: string; status: string; detail: string }[];
  dimensions: Record<string, number | null>;
  weights: Record<string, number>;
  ats_score: number;
  strengths: string[];
  gaps: string[];
  red_flags: string[];
}

export interface Application {
  id: string;
  key: string;
  company: string;
  role: string;
  url: string;
  deadline: string | null;
  status: string;
  notes: string;
  fit: {
    overall: number;
    verdict: string;
    ats_score: number;
    gaps: string[];
    strengths: string[];
  } | null;
  events: { status: string; at: string; note: string }[];
  updated: string;
  /** The shared pipeline status (CareerNexus), e.g. READY_FOR_REVIEW while "saved". */
  pipeline_status?: string;
  /** nexusflow (a run), tracker (added here), import (old file) or demo. */
  origin?: string;
}

export interface ApplicationsDashboard {
  total: number;
  by_status: Record<string, number>;
  funnel: { stage: string; count: number }[];
  response_rate: number | null;
  follow_ups: { id: string; company: string; role: string; days_quiet: number }[];
  deadlines: { id: string; company: string; role: string; deadline: string }[];
  calibration: string | null;
}

export interface UpskillReport {
  jobs_considered: number;
  heatmap: {
    skill: string;
    cluster: string;
    jobs: string[];
    share: number;
    priority: number;
    required_in: number;
    current_level: number;
    hours: number;
  }[];
  plan: {
    total_hours: number;
    weeks: { week: number; items: { skill: string; hours: number }[] }[];
  };
}

const enc = encodeURIComponent;

export const fetchProfile = () => request<ProfileState>('/skillbridge/profile');
export const importResumeToProfile = (resumeText: string) =>
  postJson<{ written: string[] }>('/skillbridge/profile/import-resume', {
    resume_text: resumeText,
  });
export const savePreferences = (update: Partial<Preferences>) =>
  postJson<Preferences>('/skillbridge/profile/preferences', update);
export const listMemory = (uri: string) =>
  request<MemoryListing>(`/skillbridge/memory/ls?uri=${enc(uri)}`);
export const readMemory = (uri: string, level = 2) =>
  request<MemoryEntry>(`/skillbridge/memory/read?uri=${enc(uri)}&level=${level}`);
export const findMemory = (q: string, scope = 'sb://') =>
  request<{ uri: string; title: string; score: number; snippet: string }[]>(
    `/skillbridge/memory/find?q=${enc(q)}&scope=${enc(scope)}`
  );
export const writeMemory = (uri: string, content: string, title = '') =>
  postJson<MemoryEntry>('/skillbridge/memory/write', { uri, content, title });
export const deleteMemory = (uri: string) =>
  postJson<{ deleted: number }>('/skillbridge/memory/delete', { uri });
export const deleteAllMemory = () =>
  postJson('/skillbridge/memory/delete', { uri: 'sb://', confirm: 'DELETE_ALL_MEMORY' });
export const exportMemory = () => request<Record<string, unknown>>('/skillbridge/memory/export');
export const importMemory = (payload: unknown, replace: boolean) =>
  postJson<{ imported: number }>('/skillbridge/memory/import', { payload, replace });

export const fetchFit = (jdText: string, resumeText = '') =>
  postJson<FitResult>('/skillbridge/fit', { jd_text: jdText, resume_text: resumeText });

export const fetchApplications = () => request<Application[]>('/skillbridge/applications');
export const fetchApplicationsDashboard = () =>
  request<ApplicationsDashboard>('/skillbridge/applications/dashboard');
export const createApplication = (body: {
  company: string;
  role: string;
  jd_text: string;
  url?: string;
  deadline?: string | null;
}) => postJson<Application>('/skillbridge/applications', body);
export const updateApplication = (
  id: string,
  body: { status?: string; note?: string; notes?: string }
) =>
  request<Application>(`/skillbridge/applications/${enc(id)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
export const deleteApplication = (id: string) =>
  request<{ deleted: string }>(`/skillbridge/applications/${enc(id)}`, { method: 'DELETE' });
export const fetchUpskill = (includeDatasets: boolean, hoursPerWeek: number) =>
  request<UpskillReport>(
    `/skillbridge/applications/upskill?include_datasets=${includeDatasets}&hours_per_week=${hoursPerWeek}`
  );
export const loadDemo = () =>
  postJson<{ profile_entries: number; applications: number }>('/skillbridge/demo/load', {});

// ---------------------------------------------------------------- AI layer

export interface AiStatus {
  semantic: boolean;
  rubric: boolean;
  chat_model: string | null;
  rubric_model: string | null;
  embedding_model: string | null;
}

export interface AiSmoke {
  status: AiStatus;
  chat?: { ok: boolean; seconds?: number; tokens?: number; reply?: string; error?: string };
  embedding?: { ok: boolean; seconds?: number; dim?: number; error?: string };
}

export const fetchAiStatus = () => request<AiStatus>('/skillbridge/ai/status');
export const runAiSmoke = () => postJson<AiSmoke>('/skillbridge/ai/smoke', {});
