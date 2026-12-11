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
});
