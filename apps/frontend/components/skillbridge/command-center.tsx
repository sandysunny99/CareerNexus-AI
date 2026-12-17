'use client';

/**
 * CareerNexus Agent Command Center (added for CareerNexus AI).
 *
 * Shows NexusFlow runs, their tasks and persisted events, the approval inbox
 * with the exact resume being approved and its evidence map, the job-board
 * watchlist and pipeline applications. Every figure comes from the API; when
 * there is no data the page says so instead of showing samples.
 */

import * as React from 'react';
import Link from 'next/link';
import {
  type AiRewriteReport,
  type Approval,
  type BoardCard,
  type CareerApplication,
  type IntegrationStatus,
  type JobSource,
  type MatchRow,
  type Provider,
  type RunDetail,
  type RunEvent,
  type RunSummary,
  addSource,
  cancelRun,
  decideApproval,
  deleteSource,
  fetchRunEvents,
  getIntegrationStatus,
  getResumeVersion,
  getRun,
  listApplications,
  listBoardCards,
  sameJobKey,
  listApprovals,
  listRuns,
  listSources,
  recordApplicationStatus,
  resumeRun,
  runEventsUrl,
  startRun,
} from '@/lib/api/careernexus';

const ACTIVE = new Set(['QUEUED', 'RUNNING']);
const TASK_LABELS: Record<string, string> = {
  load_profile: 'Load profile',
  discover_jobs: 'Discover jobs',
  verify_dedupe: 'Verify and de-duplicate',
  match: 'Match',
  select_opportunity: 'Select a job',
  prepare_resume: 'Prepare resume',
  validate_resume: 'Validate resume',
  request_review: 'Your approval',
};

function pillClass(status: string): string {
  if (['COMPLETED', 'APPROVED', 'CONSUMED', 'eligible', 'verified', 'valid'].includes(status))
    return 'sb-pill sb-pill-good';
  if (['FAILED', 'REJECTED', 'ineligible', 'invalid', 'rejected'].includes(status))
    return 'sb-pill sb-pill-bad';
  if (
    [
      'WAITING_APPROVAL',
      'BLOCKED',
      'RETRYING',
      'PENDING',
      'unknown',
      'flagged',
      'EXPIRED',
    ].includes(status)
  )
    return 'sb-pill sb-pill-warn';
  return 'sb-pill sb-pill-accent';
}

const LEGITIMACY_LABEL: Record<string, string> = {
  high_confidence: 'Looks real',
  proceed_with_caution: 'Check first',
  suspicious: 'Suspicious',
};

function decisionClass(decision: string | undefined): string {
  if (decision === 'Apply') return 'sb-pill sb-pill-good';
  if (decision === 'Skip' || decision === 'Research first') return 'sb-pill sb-pill-bad';
  return 'sb-pill sb-pill-warn';
}

function legitimacyClass(tier: string): string {
  if (tier === 'high_confidence') return 'sb-pill sb-pill-good';
  if (tier === 'suspicious') return 'sb-pill sb-pill-bad';
  return 'sb-pill sb-pill-warn';
}

function usd(value: number | null | undefined): string {
  if (value === null || value === undefined) return 'price unknown';
  return `$${value < 0.01 ? value.toFixed(4) : value.toFixed(2)}`;
}

function when(value: string | null | undefined): string {
  if (!value) return '—';
  const date = new Date(value.endsWith('Z') || value.includes('+') ? value : `${value}Z`);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function describeEvent(e: RunEvent): string {
  const p = e.payload;
  const task = typeof p.task === 'string' ? (TASK_LABELS[p.task] ?? p.task) : '';
  switch (e.type) {
    case 'task_started':
      return `${task} started (attempt ${String(p.attempt)})${p.recovered ? ', recovered after a restart' : ''}`;
    case 'task_completed':
      return `${task} done · checkpoint ${String(p.checkpoint)}`;
    case 'task_retrying':
      return `${task} failed, retrying: ${String(p.error)}`;
    case 'run_failed':
      return `Run failed${task ? ` at ${task}` : ''}: ${String(p.error ?? p.reason ?? '')}`;
    case 'run_blocked':
      return `Blocked at ${task}: ${String(p.error)}`;
    case 'run_waiting_approval':
      return 'Waiting for your approval';
    default:
      return e.type.replace(/_/g, ' ');
  }
}

function useAsync<T>(load: () => Promise<T>, deps: React.DependencyList) {
  const [data, setData] = React.useState<T | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const reload = React.useCallback(async () => {
    try {
      setData(await load());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Request failed');
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  React.useEffect(() => {
    void reload();
  }, [reload]);
  return { data, error, reload };
}

function ErrorNote({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <p className="sb-alert" role="alert">
      {message}
    </p>
  );
}

// ------------------------------------------------------------------ modes

function ModesStrip({ status }: { status: IntegrationStatus | null }) {
  if (!status) return null;
  const modes: [string, { available: boolean; detail: string }][] = [
    ['Core', status.modes.core],
    ['AI-enhanced', status.modes.ai_enhanced],
    ['Connected', status.modes.connected],
  ];
  return (
    <div className="sb-card cn-strip" aria-label="Modes">
      {modes.map(([label, mode]) => (
        <span
          key={label}
          className={mode.available ? 'sb-pill sb-pill-good' : 'sb-pill'}
          title={mode.detail}
        >
          {label}: {mode.available ? 'on' : 'off'}
        </span>
      ))}
      <span className={status.scheduler.active ? 'sb-pill sb-pill-good' : 'sb-pill'}>
        Schedules: {status.scheduler.active ? 'running' : status.scheduler.enabled ? 'idle' : 'off'}
      </span>
      {status.ai_usage && (
        <span
          className="sb-pill"
          title={`Caps: ${usd(status.ai_usage.run_max_usd)} per run, ${usd(status.ai_usage.daily_max_usd)} per 24 hours`}
        >
          AI spend (30 days): {usd(status.ai_usage.last_30d_usd)} · {status.ai_usage.calls_30d}{' '}
          {status.ai_usage.calls_30d === 1 ? 'call' : 'calls'}
          {status.ai_usage.unpriced_calls_30d > 0 &&
            ` (${status.ai_usage.unpriced_calls_30d} unpriced)`}
        </span>
      )}
      <span className="sb-pill sb-pill-accent" title={status.submission.detail}>
        Submission: by you
      </span>
    </div>
  );
}

// ------------------------------------------------------------------ watchlist

function Watchlist({ onChange }: { onChange: () => void }) {
  const { data, error, reload } = useAsync(listSources, []);
  const [provider, setProvider] = React.useState<Provider>('greenhouse');
  const [board, setBoard] = React.useState('');
  const [company, setCompany] = React.useState('');
  const [formError, setFormError] = React.useState<string | null>(null);

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await addSource({ provider, board: board.trim(), company: company.trim() || undefined });
      setBoard('');
      setCompany('');
      setFormError(null);
      await reload();
      onChange();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Could not add the board');
    }
  };
  const remove = async (source: JobSource) => {
    await deleteSource(source.id);
    await reload();
    onChange();
  };

  return (
    <section className="sb-card cn-panel" aria-labelledby="cn-watchlist">
      <h2 id="cn-watchlist" className="cn-h2">
        Watchlist
      </h2>
      <p className="sb-muted sb-small">
        Public job boards of companies you follow. Each run reads each board once through its
        official API.
      </p>
      <ErrorNote message={error ?? formError} />
      {data && data.length === 0 && <p className="sb-muted">No boards yet.</p>}
      {data && data.length > 0 && (
        <ul className="cn-list">
          {data.map((s) => (
            <li key={s.id} className="cn-row">
              <span>
                <strong>{s.company}</strong>{' '}
                <span className="sb-muted sb-small">
                  {s.provider}/{s.board} · last read {when(s.last_fetched_at)}
                </span>
              </span>
              <button
                type="button"
                className="sb-btn sb-btn-ghost sb-btn-sm"
                onClick={() => void remove(s)}
                aria-label={`Remove ${s.company}`}
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}
      <form className="cn-form" onSubmit={(e) => void add(e)}>
        <label className="sb-field">
          <span>Board type</span>
          <select
            className="sb-select"
            value={provider}
            onChange={(e) => setProvider(e.target.value as Provider)}
          >
            <option value="greenhouse">Greenhouse</option>
            <option value="lever">Lever</option>
            <option value="ashby">Ashby</option>
          </select>
        </label>
        <label className="sb-field">
          <span>Board name</span>
          <input
            className="sb-input"
            value={board}
            onChange={(e) => setBoard(e.target.value)}
            placeholder="from the careers page URL"
            required
          />
        </label>
        <label className="sb-field">
          <span>Company</span>
          <input
            className="sb-input"
            value={company}
            onChange={(e) => setCompany(e.target.value)}
          />
        </label>
        <button type="submit" className="sb-btn sb-btn-ghost sb-btn-sm">
          Add board
        </button>
      </form>
    </section>
  );
}

// ------------------------------------------------------------------ run list and start

function StartRun({
  status,
  onStarted,
}: {
  status: IntegrationStatus | null;
  onStarted: (run: RunDetail) => void;
}) {
  const [goal, setGoal] = React.useState('Find a fitting job and prepare my resume');
  const [allowUnknown, setAllowUnknown] = React.useState(false);
  const [aiRewrite, setAiRewrite] = React.useState(false);
  const aiAvailable = Boolean(status?.modes.ai_enhanced.available);
  const [minFit, setMinFit] = React.useState(45);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      onStarted(
        await startRun({
          user_goal: goal,
          allow_unknown_eligibility: allowUnknown,
          min_fit_score: minFit,
          ai_rewrite: aiAvailable && aiRewrite,
        })
      );
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not start the run');
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      className="sb-card cn-panel cn-form"
      onSubmit={(e) => void submit(e)}
      aria-label="Start a run"
    >
      <h2 className="cn-h2">Start a run</h2>
      <label className="sb-field">
        <span>Goal</span>
        <input
          className="sb-input"
          value={goal}
          onChange={(e) => setGoal(e.target.value)}
          maxLength={500}
        />
      </label>
      <label className="sb-field">
        <span>Minimum fit score</span>
        <input
          className="sb-input"
          type="number"
          min={0}
          max={100}
          value={minFit}
          onChange={(e) => setMinFit(Number(e.target.value))}
        />
      </label>
      <label className="cn-check">
        <input
          type="checkbox"
          checked={allowUnknown}
          onChange={(e) => setAllowUnknown(e.target.checked)}
        />
        Also consider jobs whose eligibility is unknown
      </label>
      <label className="cn-check">
        <input
          type="checkbox"
          checked={aiAvailable && aiRewrite}
          disabled={!aiAvailable}
          onChange={(e) => setAiRewrite(e.target.checked)}
        />
        Reword my bullets with AI
      </label>
      <p className="sb-muted sb-small">
        {aiAvailable
          ? `Sends your experience and project bullets (not your name or contact lines) to your configured model, once per run${status?.ai_usage ? `, capped at ${usd(status.ai_usage.run_max_usd)}` : ''}. A reworded bullet is kept only if it has the same numbers, names and skills.`
          : 'AI rewording is off: no AI model is configured.'}
      </p>
      <ErrorNote message={error} />
      <button type="submit" className="sb-btn sb-btn-primary" disabled={busy}>
        {busy ? 'Starting…' : 'Run with my watchlist'}
      </button>
    </form>
  );
}

function RunList({
  runs,
  selected,
  onSelect,
}: {
  runs: RunSummary[] | null;
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  return (
    <section className="sb-card cn-panel" aria-labelledby="cn-runs">
      <h2 id="cn-runs" className="cn-h2">
        Runs
      </h2>
      {runs && runs.length === 0 && <p className="sb-muted">No runs yet.</p>}
      <ul className="cn-list">
        {(runs ?? []).map((r) => (
          <li key={r.id}>
            <button
              type="button"
              className="sb-side-link"
              aria-pressed={selected === r.id}
              onClick={() => onSelect(r.id)}
            >
              <span className={pillClass(r.status)}>
                {r.status.replace(/_/g, ' ').toLowerCase()}
              </span>
              <span className="cn-ellipsis">{r.user_goal || r.workflow_type}</span>
            </button>
            <span className="sb-muted sb-small cn-indent">{when(r.created_at)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

// ------------------------------------------------------------------ run detail

function useRunEvents(run: RunDetail | null, onEvent: () => void): RunEvent[] {
  const [events, setEvents] = React.useState<RunEvent[]>([]);
  const runId = run?.id ?? null;
  const active = run ? ACTIVE.has(run.status) : false;

  React.useEffect(() => {
    setEvents([]);
    if (!runId) return;
    let cancelled = false;
    void fetchRunEvents(runId).then((list) => {
      if (!cancelled) setEvents(list);
    });
    return () => {
      cancelled = true;
    };
  }, [runId]);

  React.useEffect(() => {
    if (!runId || !active) return;
    const last = () => events.at(-1)?.id ?? 0;
    if (typeof EventSource === 'undefined') {
      const timer = window.setInterval(() => {
        void fetchRunEvents(runId, last()).then((more) => {
          if (more.length) {
            setEvents((prev) => [...prev, ...more]);
            onEvent();
          }
        });
      }, 2000);
      return () => window.clearInterval(timer);
    }
    const source = new EventSource(runEventsUrl(runId, last()));
    const handle = (msg: MessageEvent<string>) => {
      try {
        const event = JSON.parse(msg.data) as RunEvent;
        setEvents((prev) => (prev.some((p) => p.id === event.id) ? prev : [...prev, event]));
        onEvent();
      } catch {
        /* end marker */
      }
    };
    const types = [
      'run_started', 'task_started', 'task_completed', 'task_retrying', 'run_failed',
      'run_blocked', 'run_waiting_approval', 'run_completed', 'run_cancelled',
    ]; // prettier-ignore
    types.forEach((t) => source.addEventListener(t, handle as EventListener));
    source.addEventListener('end', () => source.close());
    return () => source.close();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId, active]);

  return events;
}

function RunDetailView({
  runId,
  tick,
  onChanged,
}: {
  runId: string;
  tick: number;
  onChanged: () => void;
}) {
  const [run, setRun] = React.useState<RunDetail | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const refresh = React.useCallback(async () => {
    try {
      setRun(await getRun(runId));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load the run');
    }
  }, [runId]);
  React.useEffect(() => {
    void refresh();
  }, [refresh, tick]);
  // When the run's status changes (for example it finished after an approval),
  // let the page re-read the inbox and the applications.
  const lastStatus = React.useRef<string | null>(null);
  React.useEffect(() => {
    if (!run) return;
    if (lastStatus.current && lastStatus.current !== run.status) onChanged();
    lastStatus.current = run.status;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [run?.status]);
  const events = useRunEvents(run, () => {
    void refresh();
    onChanged();
  });

  if (error) return <ErrorNote message={error} />;
  if (!run) return <p className="sb-muted">Loading…</p>;

  const matches = (run.tasks.find((t) => t.name === 'match')?.result?.matches ?? []) as MatchRow[];
  const discovery = run.tasks.find((t) => t.name === 'discover_jobs')?.result as
    | {
        sources?: {
          provider: string;
          board: string;
          status: string;
          count?: number;
          error?: string;
        }[];
      }
    | undefined;

  const act = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      await refresh();
      onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Action failed');
    }
  };

  return (
    <div className="cn-stack">
      <section className="sb-card cn-panel" aria-labelledby="cn-run-title">
        <div className="cn-row">
          <h2 id="cn-run-title" className="cn-h2">
            {run.user_goal || run.workflow_type}
          </h2>
          <span className={pillClass(run.status)}>
            {run.status.replace(/_/g, ' ').toLowerCase()}
          </span>
        </div>
        <p className="sb-muted sb-small">
          Started {when(run.created_at)} · checkpoint {run.checkpoint} · requests left{' '}
          {run.state.remaining_budget?.http_requests ?? 0}
        </p>
        <div className="cn-actions">
          {!['COMPLETED', 'CANCELLED', 'FAILED'].includes(run.status) && (
            <button
              type="button"
              className="sb-btn sb-btn-ghost sb-btn-sm"
              onClick={() => void act(() => cancelRun(run.id))}
            >
              Cancel run
            </button>
          )}
          {['BLOCKED', 'FAILED'].includes(run.status) && (
            <button
              type="button"
              className="sb-btn sb-btn-ghost sb-btn-sm"
              onClick={() => void act(() => resumeRun(run.id))}
            >
              Resume
            </button>
          )}
        </div>
        <ol className="cn-steps" aria-label="Tasks">
          {run.tasks.map((t) => (
            <li key={t.name} className="cn-step">
              <span className={pillClass(t.status)}>
                {t.status.replace(/_/g, ' ').toLowerCase()}
              </span>
              <span>
                <strong>{TASK_LABELS[t.name] ?? t.name}</strong>
                {t.attempts > 1 && (
                  <span className="sb-muted sb-small"> · {t.attempts} attempts</span>
                )}
                {t.error && <span className="cn-error sb-small"> · {t.error}</span>}
              </span>
            </li>
          ))}
        </ol>
      </section>

      {discovery?.sources && discovery.sources.length > 0 && (
        <section className="sb-card cn-panel" aria-label="Sources read">
          <h3 className="cn-h3">Boards read in this run</h3>
          <ul className="cn-list">
            {discovery.sources.map((s) => (
              <li key={`${s.provider}/${s.board}`} className="cn-row">
                <span>
                  {s.provider}/{s.board}
                </span>
                <span
                  className={s.status === 'ok' ? 'sb-pill sb-pill-good' : 'sb-pill sb-pill-bad'}
                >
                  {s.status === 'ok' ? `${s.count ?? 0} postings` : s.error}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {matches.length > 0 && (
        <section className="sb-card cn-panel" aria-label="Matches">
          <h3 className="cn-h3">Matches</h3>
          <div className="sb-table-wrap">
            <table className="sb-table">
              <thead>
                <tr>
                  <th scope="col">Job</th>
                  <th scope="col">Fit</th>
                  <th scope="col">Internal match score</th>
                  <th scope="col">Eligibility</th>
                  <th scope="col">Decision</th>
                  <th scope="col">Posting</th>
                  <th scope="col">Evidence</th>
                </tr>
              </thead>
              <tbody>
                {matches.map((m) => (
                  <tr key={m.job_id}>
                    <td>
                      {m.title}
                      <div className="sb-muted sb-small">{m.company}</div>
                    </td>
                    <td>{m.fit_score.toFixed(1)}</td>
                    <td>{m.ats_score.toFixed(1)}</td>
                    <td>
                      <span
                        className={pillClass(m.eligibility)}
                        title={m.eligibility_reasons.join('\n')}
                      >
                        {m.eligibility}
                      </span>
                    </td>
                    <td>
                      {m.decision ? (
                        <span
                          className={decisionClass(m.decision)}
                          title={m.band ? `Score band: ${m.band}` : undefined}
                        >
                          {m.decision}
                        </span>
                      ) : (
                        <span className="sb-muted">-</span>
                      )}
                    </td>
                    <td>
                      {m.legitimacy ? (
                        <span
                          className={legitimacyClass(m.legitimacy)}
                          title={(m.legitimacy_signals ?? []).join('\n') || 'No concerns'}
                        >
                          {LEGITIMACY_LABEL[m.legitimacy] ?? m.legitimacy}
                        </span>
                      ) : (
                        <span className="sb-muted">-</span>
                      )}
                      {m.integrity === 'suspicious' && (
                        <div className="sb-small">Text aimed at AI tools found</div>
                      )}
                    </td>
                    <td>
                      {m.confidence ? (
                        <span title={(m.confidence_gaps ?? []).join('\n') || 'Nothing missing'}>
                          {m.confidence}
                        </span>
                      ) : (
                        <span className="sb-muted">-</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="sb-card cn-panel" aria-label="Events">
        <h3 className="cn-h3">Events</h3>
        {events.length === 0 && <p className="sb-muted">No events yet.</p>}
        <ol className="cn-events">
          {events.map((e) => (
            <li key={e.id}>
              <time className="sb-muted sb-small">{when(e.at)}</time> {describeEvent(e)}
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}

// ------------------------------------------------------------------ approvals

function ResumeReview({ versionId }: { versionId: string }) {
  const { data, error } = useAsync(() => getResumeVersion(versionId), [versionId]);
  if (error) return <ErrorNote message={error} />;
  if (!data) return <p className="sb-muted">Loading resume…</p>;
  const warnings = data.validation.warnings ?? [];
  const ai = data.validation.ai_rewrite;
  return (
    <div className="cn-stack">
      {ai && <AiRewriteNote report={ai} />}
      <p className="sb-small">
        <span className={pillClass(data.status)}>{data.status}</span>{' '}
        <span className="sb-muted">
          {data.claims.length} claims, each linked to a line of your profile · checks:{' '}
          {(data.validation.checks ?? []).join(', ')}
        </span>
      </p>
      {warnings.map((w) => (
        <p key={w} className="sb-alert sb-small">
          {w}
        </p>
      ))}
      <pre className="cn-resume" aria-label="Resume text">
        {data.content}
      </pre>
      <details>
        <summary className="sb-small">Claim-to-evidence map</summary>
        <div className="sb-table-wrap">
          <table className="sb-table">
            <thead>
              <tr>
                <th scope="col">Claim</th>
                <th scope="col">Kind</th>
                <th scope="col">Evidence ids</th>
              </tr>
            </thead>
            <tbody>
              {data.claims.map((c) => (
                <tr key={c.id}>
                  <td>
                    {c.text}
                    {c.source_text && (
                      <span className="sb-muted sb-small"> (from: {c.source_text})</span>
                    )}
                  </td>
                  <td>{c.kind === 'rewrite' ? 'reworded' : c.kind}</td>
                  <td className="cn-mono">{c.evidence_ids.join(', ')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}

const AI_STATUS_TEXT: Record<AiRewriteReport['status'], string> = {
  applied: 'AI reworded',
  unchanged: 'AI kept the wording',
  skipped: 'AI rewording skipped',
  failed: 'AI rewording failed',
};

function AiRewriteNote({ report }: { report: AiRewriteReport }) {
  const rejected = report.rejected ?? [];
  const changes = report.changes ?? [];
  const called = report.status !== 'skipped';
  const tokens =
    report.prompt_tokens != null
      ? ` (${report.prompt_tokens + (report.completion_tokens ?? 0)} tokens)`
      : '';
  return (
    <div className="sb-small" aria-label="AI rewording">
      <p>
        <strong>{AI_STATUS_TEXT[report.status]}</strong>
        {report.status === 'applied' && ` ${report.accepted ?? 0} of ${report.sent ?? 0} bullets`}
        {rejected.length > 0 && ` · ${rejected.length} rejected by the checks`}
        {called && report.model && ` · ${report.model}`}
        {called && ` · ${usd(report.cost_usd)}${tokens}`}
        {report.reason && <span className="sb-muted"> · {report.reason}</span>}
      </p>
      {(changes.length > 0 || rejected.length > 0) && (
        <details>
          <summary>What changed</summary>
          <ul className="cn-list">
            {changes.map((c) => (
              <li key={c.claim_id}>
                <span className="sb-muted">{c.before}</span>
                <br />
                {c.after}
              </li>
            ))}
            {rejected.map((r) => (
              <li key={r.claim_id}>
                <span className="cn-error">Rejected: {r.text}</span>
                <br />
                <span className="sb-muted">{r.problems.join(', ')}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

function ApprovalCard({ approval, onDecided }: { approval: Approval; onDecided: () => void }) {
  const [open, setOpen] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const decide = async (approve: boolean) => {
    setBusy(true);
    try {
      await decideApproval(approval.id, approve, approval.payload_hash);
      setError(null);
      onDecided();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not record the decision');
    } finally {
      setBusy(false);
    }
  };
  const b = approval.binding;
  return (
    <article className="sb-card cn-panel" aria-label={`Approval for ${b.employer}`}>
      <div className="cn-row">
        <h3 className="cn-h3">Approve application package · {b.employer}</h3>
        <span className={pillClass(approval.status)}>{approval.status.toLowerCase()}</span>
      </div>
      <dl className="cn-dl sb-small">
        <dt>Apply at</dt>
        <dd className="cn-ellipsis">{b.destination ?? '—'}</dd>
        <dt>Resume version</dt>
        <dd className="cn-mono">{b.resume_version_id}</dd>
        <dt>Payload hash</dt>
        <dd className="cn-mono">{approval.payload_hash.slice(0, 12)}</dd>
        <dt>Expires</dt>
        <dd>{when(approval.expires_at)}</dd>
      </dl>
      <p className="sb-muted sb-small">
        Approving does not submit anything. It marks this exact package (job, link and resume
        version) as ready for you to submit yourself.
      </p>
      <ErrorNote message={error} />
      <div className="cn-actions">
        <button
          type="button"
          className="sb-btn sb-btn-ghost sb-btn-sm"
          onClick={() => setOpen((v) => !v)}
        >
          {open ? 'Hide resume' : 'Review resume'}
        </button>
        {approval.status === 'PENDING' && (
          <>
            <button
              type="button"
              className="sb-btn sb-btn-primary sb-btn-sm"
              disabled={busy}
              onClick={() => void decide(true)}
            >
              Approve
            </button>
            <button
              type="button"
              className="sb-btn sb-btn-ghost sb-btn-sm"
              disabled={busy}
              onClick={() => void decide(false)}
            >
              Reject
            </button>
          </>
        )}
      </div>
      {open && <ResumeReview versionId={b.resume_version_id} />}
    </article>
  );
}

// ------------------------------------------------------------------ applications

function Applications({
  items,
  boardCards,
  onChanged,
}: {
  items: CareerApplication[] | null;
  boardCards: BoardCard[] | null;
  onChanged: () => void;
}) {
  const onBoard = React.useMemo(
    () => new Set((boardCards ?? []).map((c) => sameJobKey(c.company, c.role)).filter(Boolean)),
    [boardCards]
  );
  const inPipeline = React.useMemo(
    () => new Set((items ?? []).map((a) => sameJobKey(a.company, a.job_title)).filter(Boolean)),
    [items]
  );
  const [reference, setReference] = React.useState<Record<string, string>>({});
  const [error, setError] = React.useState<string | null>(null);
  const record = async (app: CareerApplication) => {
    try {
      await recordApplicationStatus(app.id, 'SUBMITTED', { reference: reference[app.id] ?? '' });
      setError(null);
      onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not record the submission');
    }
  };
  return (
    <section className="sb-card cn-panel" aria-labelledby="cn-apps">
      <h2 id="cn-apps" className="cn-h2">
        Applications
      </h2>
      <ErrorNote message={error} />
      {items && items.length === 0 && <p className="sb-muted">No applications yet.</p>}
      <ul className="cn-list">
        {(items ?? []).map((a) => (
          <li key={a.id} className="cn-stack">
            <div className="cn-row">
              <span>
                <strong>{a.job_title ?? a.job_id.slice(0, 8)}</strong>
                {a.company && <span className="sb-muted sb-small"> · {a.company}</span>}
                {a.origin && a.origin !== 'nexusflow' && (
                  <span className="sb-muted sb-small"> · {ORIGIN_TEXT[a.origin] ?? a.origin}</span>
                )}
                {a.history.some((h) => h.status === 'SUBMITTED' && h.evidence?.self_reported) && (
                  <span className="sb-muted sb-small"> · submission self-reported</span>
                )}
                {onBoard.has(sameJobKey(a.company, a.job_title)) && (
                  <span className="sb-muted sb-small"> · also on the Kanban board</span>
                )}
              </span>
              <span className={pillClass(a.status)}>
                {a.status.replace(/_/g, ' ').toLowerCase()}
              </span>
            </div>
            {a.status === 'APPROVED' && (
              <form
                className="cn-inline"
                onSubmit={(e) => {
                  e.preventDefault();
                  void record(a);
                }}
              >
                <label className="sb-field">
                  <span>Confirmation reference (email id, portal reference)</span>
                  <input
                    className="sb-input"
                    value={reference[a.id] ?? ''}
                    onChange={(e) => setReference((r) => ({ ...r, [a.id]: e.target.value }))}
                    required
                  />
                </label>
                <button type="submit" className="sb-btn sb-btn-ghost sb-btn-sm">
                  I submitted it
                </button>
              </form>
            )}
          </li>
        ))}
      </ul>
      {boardCards && boardCards.length > 0 && (
        <>
          <h3 id="cn-board" className="cn-h3">
            On the Kanban board ({boardCards.length})
          </h3>
          <p className="sb-muted sb-small">
            Cards from the <Link href="/tracker">tailoring board</Link>, shown here read-only. Their
            columns are your own labels, and a tailoring adds a card to Applied by itself, so they
            don&apos;t count as submissions here.
          </p>
          <ul className="cn-list" aria-labelledby="cn-board">
            {boardCards.map((c) => (
              <li key={c.application_id} className="cn-row">
                <span>
                  <strong>{c.role || 'Untitled role'}</strong>
                  {c.company && <span className="sb-muted sb-small"> · {c.company}</span>}
                  {inPipeline.has(sameJobKey(c.company, c.role)) && (
                    <span className="sb-muted sb-small"> · also in the pipeline</span>
                  )}
                </span>
                <span className="sb-pill">{c.status.replace(/_/g, ' ')}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

const ORIGIN_TEXT: Record<string, string> = {
  tracker: 'added in the tracker',
  import: 'imported from the old tracker',
  demo: 'demo',
};

// ------------------------------------------------------------------ page

export function CommandCenter() {
  const status = useAsync(getIntegrationStatus, []);
  const runs = useAsync(listRuns, []);
  const approvals = useAsync(() => listApprovals('pending'), []);
  const applications = useAsync(listApplications, []);
  const boardCards = useAsync(listBoardCards, []);
  const [selected, setSelected] = React.useState<string | null>(null);
  // Bumped after any action so the open run re-reads its state.
  const [tick, setTick] = React.useState(0);

  React.useEffect(() => {
    if (!selected && runs.data && runs.data.length > 0) setSelected(runs.data[0].id);
  }, [runs.data, selected]);

  const refreshAll = React.useCallback(() => {
    setTick((t) => t + 1);
    void runs.reload();
    void approvals.reload();
    void applications.reload();
  }, [runs, approvals, applications]);

  return (
    <div className="sb-container cn-page">
      <header className="cn-header">
        <div>
          <h1 className="sb-section-title">Agent Command Center</h1>
          <p className="sb-muted">
            NexusFlow runs your job search step by step, saves every step, and stops for your
            approval. It never applies on your behalf.
          </p>
        </div>
        <ModesStrip status={status.data} />
      </header>
      <ErrorNote message={status.error ?? runs.error} />

      {approvals.data && approvals.data.length > 0 && (
        <section aria-labelledby="cn-inbox" className="cn-stack">
          <h2 id="cn-inbox" className="cn-h2">
            Waiting for you ({approvals.data.length})
          </h2>
          {approvals.data.map((a) => (
            <ApprovalCard key={a.id} approval={a} onDecided={refreshAll} />
          ))}
        </section>
      )}

      <div className="cn-grid">
        <div className="cn-stack">
          <StartRun
            status={status.data}
            onStarted={(run) => {
              setSelected(run.id);
              refreshAll();
            }}
          />
          <RunList runs={runs.data} selected={selected} onSelect={setSelected} />
          <Watchlist onChange={() => void status.reload()} />
        </div>
        <div className="cn-stack">
          {selected ? (
            <RunDetailView key={selected} runId={selected} tick={tick} onChanged={refreshAll} />
          ) : (
            <section className="sb-card cn-panel">
              <p className="sb-muted">
                Add a board to the watchlist and start a run. The tasks and events of the run show
                up here.
              </p>
            </section>
          )}
          <Applications
            items={applications.data}
            boardCards={boardCards.data}
            onChanged={refreshAll}
          />
        </div>
      </div>
    </div>
  );
}
