import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { CommandCenter } from '@/components/skillbridge/command-center';

/**
 * The Command Center shows only what the API returns: an empty backend gives
 * empty states (no sample runs), and approving sends the exact payload hash.
 */

type Routes = Record<string, unknown>;

function mockApi(routes: Routes) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const path = url.slice(url.indexOf('/api/v1') + 7).split('?')[0];
    const key = `${init?.method ?? 'GET'} ${path}`;
    if (key in routes) {
      const value = routes[key];
      const body = typeof value === 'string' ? value : JSON.stringify(value);
      return new Response(body, { status: 200 });
    }
    return new Response(JSON.stringify({ detail: `no route ${key}` }), { status: 404 });
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

const STATUS = {
  modes: {
    core: { available: true, detail: '' },
    ai_enhanced: { available: false, detail: '' },
    connected: { available: false, detail: '' },
  },
  job_sources: [],
  scheduler: { enabled: false, active: false },
  submission: { automated: false, detail: '' },
};

const HASH = 'a'.repeat(64);

beforeEach(() => {
  vi.stubGlobal('EventSource', undefined);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('CommandCenter', () => {
  it('shows empty states when the backend has no data', async () => {
    mockApi({
      'GET /integrations/status': STATUS,
      'GET /agents/runs': { runs: [] },
      'GET /approvals': { approvals: [] },
      'GET /career/applications': { applications: [] },
      'GET /career/job-sources': { sources: [] },
    });
    render(<CommandCenter />);
    expect(await screen.findByText('No runs yet.')).toBeTruthy();
    expect(screen.getByText('No boards yet.')).toBeTruthy();
    expect(screen.getByText('No applications yet.')).toBeTruthy();
    expect(screen.getByText('Core: on')).toBeTruthy();
    expect(screen.getByText('AI-enhanced: off')).toBeTruthy();
    expect(screen.queryByText(/Waiting for you/)).toBeNull();
    const ai = screen.getByRole('checkbox', { name: 'Reword my bullets with AI' });
    expect((ai as HTMLInputElement).disabled).toBe(true);
    expect(screen.getByText(/AI rewording is off/)).toBeTruthy();
  });

  it('shows AI spend and asks for AI rewording only when ticked', async () => {
    const fetchMock = mockApi({
      'GET /integrations/status': {
        ...STATUS,
        modes: { ...STATUS.modes, ai_enhanced: { available: true, detail: '' } },
        ai_usage: {
          run_max_usd: 0.02, daily_max_usd: 0.25, last_24h_usd: 0.0012,
          last_30d_usd: 0.0012, calls_30d: 2, unpriced_calls_30d: 0, tokens_30d: 1700,
        },
      },
      'GET /agents/runs': { runs: [] },
      'GET /approvals': { approvals: [] },
      'GET /career/applications': { applications: [] },
      'GET /career/job-sources': { sources: [] },
      'POST /agents/runs': { id: 'r2', status: 'QUEUED' },
    }); // prettier-ignore
    render(<CommandCenter />);
    expect(await screen.findByText(/AI spend \(30 days\): \$0\.0012 · 2 calls/)).toBeTruthy();
    expect(screen.getByText(/capped at \$0\.02/)).toBeTruthy();
    fireEvent.click(screen.getByRole('checkbox', { name: 'Reword my bullets with AI' }));
    fireEvent.click(screen.getByRole('button', { name: 'Run with my watchlist' }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([u, init]) => String(u).endsWith('/agents/runs') && init?.method === 'POST'
      );
      expect(call).toBeTruthy();
      expect(JSON.parse(String((call![1] as RequestInit).body)).ai_rewrite).toBe(true);
    });
  });

  it('shows a waiting run and approves with the payload hash', async () => {
    const run = {
      id: 'r1',
      workflow_type: 'discover_and_prepare',
      user_goal: 'Backend job',
      status: 'WAITING_APPROVAL',
      current_stage: 'request_review',
      created_at: '2026-12-11T10:00:00',
      updated_at: '2026-12-11T10:00:05',
    };
    const fetchMock = mockApi({
      'GET /integrations/status': STATUS,
      'GET /agents/runs': { runs: [run] },
      'GET /agents/runs/r1': {
        ...run,
        input: {},
        checkpoint: 7,
        cancel_requested: false,
        state: { remaining_budget: { http_requests: 7 }, pending_approvals: ['ap1'], errors: [] },
        tasks: [
          { name: 'load_profile', status: 'COMPLETED', attempts: 1, result: {}, error: null },
          {
            name: 'match',
            status: 'COMPLETED',
            attempts: 1,
            error: null,
            result: {
              matches: [
                {
                  job_id: 'j1', title: 'Backend Engineer', company: 'Example Robotics',
                  verification: 'verified', ats_score: 89.7, fit_score: 69.7,
                  verdict: 'Good fit', eligibility: 'eligible', eligibility_reasons: [],
                  band: 'Apply', decision: 'Apply', legitimacy: 'high_confidence',
                  legitimacy_signals: [], confidence: 'medium',
                  confidence_gaps: ['career: Seniority only; no target roles set.'],
                  integrity: 'clean',
                },
                {
                  job_id: 'j2', title: 'Data Engineer', company: 'Example Cloud',
                  verification: 'verified', ats_score: 80, fit_score: 72.5,
                  verdict: 'Good fit', eligibility: 'eligible', eligibility_reasons: [],
                  band: 'Apply', decision: 'Research first', legitimacy: 'suspicious',
                  legitimacy_signals: ['integrity: instructions aimed at an AI tool'],
                  confidence: 'high', confidence_gaps: [], integrity: 'suspicious',
                },
              ],
            },
          },
          { name: 'request_review', status: 'WAITING_APPROVAL', attempts: 1, result: null, error: null },
        ],
      },
      'GET /agents/runs/r1/events': 'event: end\ndata: {}\n\n',
      'GET /approvals': {
        approvals: [
          {
            id: 'ap1', run_id: 'r1', action: 'approve_application_package',
            binding: {
              action: 'approve_application_package', job_id: 'j1', employer: 'Example Robotics',
              destination: 'https://jobs.example.test/1', resume_version_id: 'rv1',
              resume_content_hash: 'h', answers: {}, attachments: [],
            },
            payload_hash: HASH, status: 'PENDING', expires_at: '2026-12-14T10:00:00',
            decided_at: null, consumed_at: null, note: null,
          },
        ],
      },
      'GET /career/applications': { applications: [] },
      'GET /career/job-sources': { sources: [] },
      'POST /approvals/ap1/decision': { id: 'ap1', status: 'APPROVED' },
    }); // prettier-ignore
    render(<CommandCenter />);
    expect(await screen.findByText('Waiting for you (1)')).toBeTruthy();
    expect(await screen.findByText('Backend Engineer')).toBeTruthy();
    expect(screen.getByText('69.7')).toBeTruthy();
    expect(screen.getByText('Apply').getAttribute('title')).toBe('Score band: Apply');
    expect(screen.getByText('Looks real')).toBeTruthy();
    expect(screen.getByText('Research first')).toBeTruthy();
    expect(screen.getByText('Suspicious').getAttribute('title')).toContain('aimed at an AI');
    expect(screen.getByText('Text aimed at AI tools found')).toBeTruthy();
    expect(screen.getByText('medium').getAttribute('title')).toContain('no target roles');
    fireEvent.click(screen.getByRole('button', { name: 'Approve' }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([u]) =>
        String(u).includes('/approvals/ap1/decision')
      );
      expect(call).toBeTruthy();
      expect(JSON.parse(String((call![1] as RequestInit).body))).toEqual({
        approve: true,
        payload_hash: HASH,
        note: '',
      });
    });
  });

  it('shows what the AI reworded and what the checks rejected', async () => {
    mockApi({
      'GET /integrations/status': STATUS,
      'GET /agents/runs': { runs: [] },
      'GET /career/applications': { applications: [] },
      'GET /career/job-sources': { sources: [] },
      'GET /approvals': {
        approvals: [
          {
            id: 'ap1', run_id: 'r1', action: 'approve_application_package',
            binding: {
              action: 'approve_application_package', job_id: 'j1', employer: 'Example Robotics',
              destination: 'https://jobs.example.test/1', resume_version_id: 'rv1',
              resume_content_hash: 'h', answers: {}, attachments: [],
            },
            payload_hash: HASH, status: 'PENDING', expires_at: '2026-12-14T10:00:00',
            decided_at: null, consumed_at: null, note: null,
          },
        ],
      },
      'GET /career/resume-versions/rv1': {
        id: 'rv1', run_id: 'r1', job_id: 'j1', profile_version: 'p', status: 'valid',
        content: '- Designed APIs for 40 teams\n', content_hash: 'h',
        claims: [
          {
            id: 'c7', kind: 'rewrite', part: 'bullet', section: 'experience',
            text: '- Designed APIs for 40 teams', source_text: '- Built APIs serving 40 teams',
            evidence_ids: ['e1'],
          },
        ],
        validation: {
          valid: true, warnings: [], checks: [],
          ai_rewrite: {
            status: 'applied', reason: '', model: 'groq/openai/gpt-oss-20b', sent: 2,
            accepted: 1, prompt_tokens: 600, completion_tokens: 250, cost_usd: 0.0004,
            price_known: true,
            changes: [{ claim_id: 'c7', before: '- Built APIs serving 40 teams', after: '- Designed APIs for 40 teams' }],
            rejected: [{ claim_id: 'c8', text: 'Migrated 12 services to Kubernetes', problems: ['added_skill:Kubernetes'] }],
          },
        },
        created_at: '2026-12-11T10:00:00',
      },
    }); // prettier-ignore
    render(<CommandCenter />);
    fireEvent.click(await screen.findByRole('button', { name: 'Review resume' }));
    const note = await screen.findByLabelText('AI rewording');
    expect(note.textContent).toContain('AI reworded 1 of 2 bullets');
    expect(note.textContent).toContain('1 rejected by the checks');
    expect(note.textContent).toContain('$0.0004 (850 tokens)');
    expect(note.textContent).toContain('added_skill:Kubernetes');
    expect(screen.getByText('reworded')).toBeTruthy();
    expect(screen.getByText(/from: - Built APIs serving 40 teams/)).toBeTruthy();
  });

  it('labels tracker records and self-reported submissions', async () => {
    mockApi({
      'GET /integrations/status': STATUS,
      'GET /agents/runs': { runs: [] },
      'GET /approvals': { approvals: [] },
      'GET /career/job-sources': { sources: [] },
      'GET /career/applications': {
        applications: [
          {
            id: 'a1', job_id: 'j1', job_title: 'Data Engineer', company: 'Example Analytics',
            resume_version_id: null, origin: 'tracker', status: 'SUBMITTED',
            history: [
              { status: 'SHORTLISTED', at: '2026-12-11T10:00:00', by: 'user' },
              {
                status: 'SUBMITTED', at: '2026-12-11T11:00:00', by: 'user',
                evidence: { reference: 'self-reported in the application tracker', self_reported: true },
              },
            ],
            created_at: '2026-12-11T10:00:00', updated_at: '2026-12-11T11:00:00',
          },
          {
            id: 'a2', job_id: 'j2', job_title: 'Backend Engineer', company: 'Example Robotics',
            resume_version_id: 'rv1', origin: 'nexusflow', status: 'READY_FOR_REVIEW',
            history: [], created_at: '2026-12-11T10:00:00', updated_at: '2026-12-11T10:00:00',
          },
        ],
      },
    }); // prettier-ignore
    render(<CommandCenter />);
    expect(await screen.findByText(/submission self-reported/)).toBeTruthy();
    expect(screen.getByText('submitted')).toBeTruthy();
    expect(screen.getAllByText(/submission self-reported/)).toHaveLength(1);
    expect(screen.getByText(/added in the tracker/)).toBeTruthy();
    expect(screen.getByText('ready for review')).toBeTruthy();
    expect(screen.getAllByText(/added in the tracker/)).toHaveLength(1);
  });

  it('lists Kanban cards read-only and flags a job that is in both lists', async () => {
    mockApi({
      'GET /integrations/status': STATUS,
      'GET /agents/runs': { runs: [] },
      'GET /approvals': { approvals: [] },
      'GET /career/job-sources': { sources: [] },
      'GET /career/applications': {
        applications: [
          {
            id: 'a1', job_id: 'j1', job_title: 'Backend Engineer', company: 'Example Robotics',
            resume_version_id: 'rv1', origin: 'nexusflow', status: 'READY_FOR_REVIEW',
            history: [], created_at: '2026-12-11T10:00:00', updated_at: '2026-12-11T10:00:00',
          },
        ],
      },
      'GET /career/board-cards': {
        cards: [
          {
            application_id: 'k1', status: 'applied', company: 'example robotics',
            role: 'Backend  Engineer', applied_at: '2026-12-11T09:00:00',
            updated_at: '2026-12-11T09:00:00',
          },
          {
            application_id: 'k2', status: 'no_response', company: 'Example Bank',
            role: 'Analyst', applied_at: null, updated_at: '2026-12-10T09:00:00',
          },
        ],
      },
    }); // prettier-ignore
    render(<CommandCenter />);
    expect(await screen.findByText('On the Kanban board (2)')).toBeTruthy();
    expect(screen.getByText(/also on the Kanban board/)).toBeTruthy();
    expect(screen.getAllByText(/also in the pipeline/)).toHaveLength(1);
    expect(screen.getByText('no response')).toBeTruthy();
    // A Kanban "applied" column is the person's label, not submission evidence.
    expect(screen.getByText('applied')).toBeTruthy();
    expect(screen.queryByText(/submission self-reported/)).toBeNull();
    expect(screen.getByRole('link', { name: 'tailoring board' }).getAttribute('href')).toBe(
      '/tracker'
    );
  });
});
