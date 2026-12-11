import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { decideApproval, parseSse, recordApplicationStatus, startRun } from '@/lib/api/careernexus';

/** CareerNexus API client contracts: right method, URL and payload. */

describe('careernexus API client', () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    fetchMock = vi.fn().mockResolvedValue(new Response('{}', { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  const lastCall = () => {
    const [url, options] = fetchMock.mock.calls.at(-1)!;
    return {
      url: String(url),
      options: options as RequestInit,
      body: JSON.parse(String((options as RequestInit).body)),
    };
  };

  it('startRun posts the discover_and_prepare workflow', async () => {
    await startRun({ user_goal: 'g', allow_unknown_eligibility: true, min_fit_score: 50 });
    const { url, options, body } = lastCall();
    expect(url).toContain('/api/v1/agents/runs');
    expect(options.method).toBe('POST');
    expect(body).toEqual({
      user_goal: 'g',
      allow_unknown_eligibility: true,
      min_fit_score: 50,
      workflow_type: 'discover_and_prepare',
    });
  });

  it('decideApproval echoes the payload hash the user saw', async () => {
    await decideApproval('a1', true, 'f'.repeat(64));
    const { url, body } = lastCall();
    expect(url).toContain('/approvals/a1/decision');
    expect(body).toEqual({ approve: true, payload_hash: 'f'.repeat(64), note: '' });
  });

  it('recordApplicationStatus sends the evidence reference', async () => {
    await recordApplicationStatus('app/1', 'SUBMITTED', { reference: 'conf-42' });
    const { url, body } = lastCall();
    expect(url).toContain('/career/applications/app%2F1/status');
    expect(body).toEqual({ status: 'SUBMITTED', evidence: { reference: 'conf-42' }, note: '' });
  });

  it('surfaces the backend detail on errors', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(
        JSON.stringify({ detail: 'The payload changed since it was shown; review it again.' }),
        {
          status: 409,
        }
      )
    );
    await expect(decideApproval('a1', true, '0'.repeat(64))).rejects.toThrow('payload changed');
  });
});

describe('parseSse', () => {
  it('reads events and skips the end marker', () => {
    const body =
      'id: 3\nevent: task_started\ndata: {"id": 3, "type": "task_started", "payload": {"task": "match"}, "at": "t"}\n\n' +
      'event: end\ndata: {}\n\n';
    expect(parseSse(body)).toEqual([
      { id: 3, type: 'task_started', payload: { task: 'match' }, at: 't' },
    ]);
  });
});
