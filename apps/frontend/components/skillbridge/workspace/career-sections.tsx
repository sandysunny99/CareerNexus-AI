'use client';

/**
 * Fit check, Applications board and Upskill heatmap for the SkillBridge
 * workspace. Added for SkillBridge ATS; ideas from ai-job-search (MIT) and
 * dossier (AGPL-3.0, ideas only, no code copied).
 */

import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle, Question, Trash, Warning, XCircle } from '@phosphor-icons/react';
import { Icon3D } from '@/components/skillbridge/icons3d';
import { scoreBand } from '@/components/skillbridge/charts';
import {
  createApplication,
  deleteApplication,
  fetchApplications,
  fetchApplicationsDashboard,
  fetchFit,
  fetchUpskill,
  updateApplication,
  type Application,
  type ApplicationsDashboard,
  type DatasetItem,
  type FitResult,
  type UpskillReport,
} from '@/lib/api/skillbridge';

type Run = (fn: () => Promise<void>) => Promise<void>;

const STATUSES = ['saved', 'applied', 'interview', 'offer', 'hired', 'rejected', 'withdrawn'];
const DIMENSION_LABELS: Record<string, string> = {
  technical: 'Technical skills',
  experience: 'Experience',
  work_style: 'Work style',
  career: 'Career alignment',
};
const GATE_ICON: Record<string, { Icon: typeof CheckCircle; tone: string; text: string }> = {
  pass: { Icon: CheckCircle, tone: 'good', text: 'Pass' },
  flag: { Icon: Warning, tone: 'warn', text: 'Check' },
  fail: { Icon: XCircle, tone: 'bad', text: 'Fail' },
  unknown: { Icon: Question, tone: 'warn', text: 'Unknown' },
};

function Gate({ gate, status, detail }: { gate: string; status: string; detail: string }) {
  const g = GATE_ICON[status] ?? GATE_ICON.unknown;
  return (
    <li>
      <span className={`sb-pill sb-pill-${g.tone}`}>
        <g.Icon aria-hidden /> {g.text}
      </span>{' '}
      <b style={{ textTransform: 'capitalize' }}>{gate}</b>
      <span className="sb-quote">{detail}</span>
    </li>
  );
}

// ---------------------------------------------------------------- fit check

export function FitSection({ run, jds }: { run: Run; jds: DatasetItem[] }) {
  const [jd, setJd] = useState('');
  const [fit, setFit] = useState<FitResult | null>(null);
  const [track, setTrack] = useState({ company: '', role: '' });
  const [message, setMessage] = useState('');

  return (
    <div className="sb-grid" style={{ marginTop: 24 }}>
      <section className="sb-card">
        <h2>
          <Icon3D name="compass" size={28} /> Should I apply?
        </h2>
        <p className="sb-small sb-muted" style={{ marginTop: 0 }}>
          Checks a job against your whole profile and preferences. Eligibility, language, location
          and deal-breakers run first; then four weighted dimensions give a verdict.
        </p>
        <select
          className="sb-select"
          aria-label="Load a job description"
          value=""
          onChange={(e) => {
            const item = jds.find((i) => i.id === e.target.value);
            if (item) setJd(item.text);
          }}
        >
          <option value="">Load a job description…</option>
          {jds.map((i) => (
            <option key={i.id} value={i.id}>
              {i.title} ({i.id})
            </option>
          ))}
        </select>
        <textarea
          className="sb-textarea"
          style={{ marginTop: 8 }}
          value={jd}
          onChange={(e) => setJd(e.target.value)}
          placeholder="Paste the job description"
          aria-label="Job description for the fit check"
        />
        <button
          className="sb-btn sb-btn-primary"
          style={{ marginTop: 12 }}
          disabled={jd.length < 20}
          onClick={() =>
            run(async () => {
              const r = await fetchFit(jd);
              setFit(r);
              setTrack({ company: '', role: r.title });
              setMessage('');
            })
          }
        >
          Check fit
        </button>
      </section>

      {fit && (
        <>
          <div className="sb-grid sb-grid-score">
            <section className="sb-card" style={{ textAlign: 'center' }}>
              <h2 style={{ justifyContent: 'center' }}>{fit.title || 'This job'}</h2>
              <div style={{ fontSize: 48, fontWeight: 800 }}>{fit.overall}</div>
              <span
                className={`sb-pill sb-pill-${fit.verdict === 'Not eligible' ? 'bad' : scoreBand(fit.overall).tone}`}
              >
                {fit.verdict}
              </span>
              <p className="sb-small">{fit.recommendation}</p>
              <p className="sb-small sb-muted">
                ATS score {fit.ats_score} · {fit.seniority}
              </p>
            </section>
            <section className="sb-card">
              <h2>Gates</h2>
              <ul className="sb-list">
                {fit.gates.map((g) => (
                  <Gate key={g.gate} {...g} />
                ))}
              </ul>
            </section>
          </div>
          <div className="sb-grid sb-grid-2">
            <section className="sb-card">
              <h2>Dimensions</h2>
              <ul className="sb-list">
                {Object.entries(fit.dimensions).map(([k, v]) => (
                  <li key={k}>
                    <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                      <span>
                        {DIMENSION_LABELS[k] ?? k}{' '}
                        <span className="sb-small sb-muted">
                          ({Math.round((fit.weights[k] ?? 0) * 100)}%)
                        </span>
                      </span>
                      <b>{v ?? 'n/a'}</b>
                    </div>
                    <div className="sb-bar-track" style={{ marginTop: 6 }}>
                      <div className="sb-bar-fill" style={{ width: `${v ?? 0}%` }} />
                    </div>
                    {v == null && (
                      <span className="sb-small sb-muted">
                        Add {k === 'career' ? 'target roles' : 'work style words'} in your profile
                        to score this.
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            </section>
            <section className="sb-card">
              <h2>Strengths and gaps</h2>
              <p className="sb-small">
                <b>Strengths:</b> {fit.strengths.join(', ') || '—'}
              </p>
              <p className="sb-small">
                <b>Gaps:</b> {fit.gaps.join(', ') || 'none'}
              </p>
              {fit.red_flags.map((f) => (
                <p key={f} className="sb-small">
                  <Warning aria-hidden /> {f}
                </p>
              ))}
              <h3 style={{ marginTop: 16 }}>Track this application</h3>
              <div className="sb-grid sb-grid-2">
                <input
                  className="sb-input"
                  placeholder="Company"
                  aria-label="Company"
                  value={track.company}
                  onChange={(e) => setTrack({ ...track, company: e.target.value })}
                />
                <input
                  className="sb-input"
                  placeholder="Role"
                  aria-label="Role"
                  value={track.role}
                  onChange={(e) => setTrack({ ...track, role: e.target.value })}
                />
              </div>
              <button
                className="sb-btn sb-btn-primary"
                style={{ marginTop: 12 }}
                disabled={!track.company || !track.role}
                onClick={() =>
                  run(async () => {
                    await createApplication({
                      company: track.company,
                      role: track.role,
                      jd_text: jd,
                    });
                    setMessage(`Saved ${track.company} / ${track.role} to Applications.`);
                  })
                }
              >
                Save to applications
              </button>
              {message && (
                <p role="status" className="sb-pill sb-pill-good" style={{ marginTop: 8 }}>
                  {message}
                </p>
              )}
            </section>
          </div>
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- applications

export function ApplicationsSection({ run }: { run: Run }) {
  const [apps, setApps] = useState<Application[]>([]);
  const [dash, setDash] = useState<ApplicationsDashboard | null>(null);

  const refresh = useCallback(async () => {
    setApps(await fetchApplications());
    setDash(await fetchApplicationsDashboard());
  }, []);

  useEffect(() => {
    void run(refresh);
  }, [run, refresh]);

  const maxFunnel = Math.max(1, ...(dash?.funnel.map((f) => f.count) ?? [1]));
  const columns = ['saved', 'applied', 'interview', 'offer', 'closed'];
  const columnOf = (s: string) => (['hired', 'rejected', 'withdrawn'].includes(s) ? 'closed' : s);

  return (
    <div className="sb-grid" style={{ marginTop: 24 }}>
      {dash && (
        <div className="sb-grid sb-grid-3">
          <section className="sb-card">
            <h2>Funnel</h2>
            <ul className="sb-list">
              {dash.funnel.map((f) => (
                <li key={f.stage}>
                  <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                    <span>{f.stage}</span>
                    <b>{f.count}</b>
                  </div>
                  <div className="sb-bar-track" style={{ marginTop: 6 }}>
                    <div
                      className="sb-bar-fill"
                      style={{ width: `${(f.count / maxFunnel) * 100}%` }}
                    />
                  </div>
                </li>
              ))}
            </ul>
            <p className="sb-small sb-muted">
              Response rate: {dash.response_rate != null ? `${dash.response_rate}%` : 'n/a'} ·{' '}
              {dash.total} tracked
            </p>
          </section>
          <section className="sb-card">
            <h2>Needs attention</h2>
            {dash.follow_ups.length === 0 && dash.deadlines.length === 0 ? (
              <p className="sb-small sb-muted">Nothing is overdue.</p>
            ) : (
              <ul className="sb-list">
                {dash.follow_ups.map((f) => (
                  <li key={f.id} className="sb-small">
                    Follow up with <b>{f.company}</b> ({f.role}): quiet for {f.days_quiet} days.
                  </li>
                ))}
                {dash.deadlines.map((d) => (
                  <li key={d.id} className="sb-small">
                    Deadline {d.deadline}: <b>{d.company}</b> ({d.role})
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section className="sb-card">
            <h2>What your outcomes say</h2>
            <p className="sb-small">
              {dash.calibration ??
                'Once a few applications reach an interview or a rejection, this compares their fit scores so you can see what works.'}
            </p>
            <p className="sb-small sb-muted">
              Each outcome is also saved in your profile memory under sb://memories/outcomes.
            </p>
          </section>
        </div>
      )}

      {apps.length === 0 ? (
        <section className="sb-card" style={{ textAlign: 'center' }}>
          <Icon3D name="team" size={72} />
          <p>
            No applications yet. Use Fit check → “Save to applications”, or load the demo profile.
          </p>
        </section>
      ) : (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))',
            gap: 12,
          }}
        >
          {columns.map((col) => (
            <section key={col} className="sb-card" style={{ padding: 12 }}>
              <h3 style={{ textTransform: 'capitalize' }}>
                {col}{' '}
                <span className="sb-pill">
                  {apps.filter((a) => columnOf(a.status) === col).length}
                </span>
              </h3>
              <ul className="sb-list">
                {apps
                  .filter((a) => columnOf(a.status) === col)
                  .map((a) => (
                    <li key={a.id}>
                      <b>{a.company}</b>
                      <div className="sb-small">{a.role}</div>
                      {a.origin === 'nexusflow' && (
                        <div className="sb-small sb-muted">
                          From an agent run
                          {a.pipeline_status && a.pipeline_status !== 'SHORTLISTED'
                            ? ` · ${a.pipeline_status.replace(/_/g, ' ').toLowerCase()}`
                            : ''}
                        </div>
                      )}
                      {a.fit && (
                        <div className="sb-small sb-muted">
                          Fit {a.fit.overall} · {a.fit.verdict}
                        </div>
                      )}
                      <div style={{ display: 'flex', gap: 6, marginTop: 6 }}>
                        <select
                          className="sb-select"
                          style={{ padding: '4px 8px' }}
                          aria-label={`Status of ${a.company}`}
                          value={a.status}
                          onChange={(e) =>
                            run(async () => {
                              await updateApplication(a.id, { status: e.target.value });
                              await refresh();
                            })
                          }
                        >
                          {STATUSES.map((s) => (
                            <option key={s} value={s}>
                              {s}
                            </option>
                          ))}
                        </select>
                        <button
                          className="sb-btn sb-btn-ghost sb-btn-sm"
                          aria-label={`Delete ${a.company} application`}
                          onClick={() => {
                            if (window.confirm(`Delete the ${a.company} application?`))
                              void run(async () => {
                                await deleteApplication(a.id);
                                await refresh();
                              });
                          }}
                        >
                          <Trash aria-hidden />
                        </button>
                      </div>
                    </li>
                  ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- upskill

export function UpskillSection({ run }: { run: Run }) {
  const [report, setReport] = useState<UpskillReport | null>(null);
  const [includeDatasets, setIncludeDatasets] = useState(false);
  const [hours, setHours] = useState(8);

  const load = () => run(async () => setReport(await fetchUpskill(includeDatasets, hours)));

  return (
    <div className="sb-grid" style={{ marginTop: 24 }}>
      <section className="sb-card">
        <h2>
          <Icon3D name="path" size={28} /> Upskill across your applications
        </h2>
        <p className="sb-small sb-muted" style={{ marginTop: 0 }}>
          Every skill your active applications ask for and your profile lacks, ranked by how many
          jobs want it and how much it matters, then turned into a weekly plan.
        </p>
        <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', alignItems: 'center' }}>
          <label style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <input
              type="checkbox"
              checked={includeDatasets}
              onChange={(e) => setIncludeDatasets(e.target.checked)}
            />{' '}
            Include dataset job descriptions
          </label>
          <label className="sb-small" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            Hours per week
            <input
              className="sb-input"
              type="number"
              min={1}
              max={60}
              value={hours}
              style={{ width: 80 }}
              onChange={(e) => setHours(Math.max(1, Math.min(60, Number(e.target.value) || 1)))}
            />
          </label>
          <button className="sb-btn sb-btn-primary" onClick={load}>
            Build heatmap
          </button>
        </div>
      </section>
      {report && (
        <div className="sb-grid sb-grid-2">
          <section className="sb-card">
            <h2>Skill-gap heatmap · {report.jobs_considered} jobs</h2>
            <div className="sb-table-wrap">
              <table className="sb-table">
                <thead>
                  <tr>
                    <th>Skill</th>
                    <th>Jobs asking</th>
                    <th>Required in</th>
                    <th>~Hours</th>
                  </tr>
                </thead>
                <tbody>
                  {report.heatmap.slice(0, 20).map((h) => (
                    <tr key={h.skill}>
                      <td>
                        <b>{h.skill}</b>
                        <div className="sb-small sb-muted">
                          {h.cluster} · you: level {h.current_level}
                        </div>
                      </td>
                      <td>
                        <div
                          className="sb-bar-track"
                          style={{ width: 90 }}
                          title={h.jobs.join(', ')}
                        >
                          <div className="sb-bar-fill" style={{ width: `${h.share * 100}%` }} />
                        </div>
                        <span className="sb-small">{Math.round(h.share * 100)}%</span>
                      </td>
                      <td>{h.required_in}</td>
                      <td>{h.hours}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <section className="sb-card">
            <h2>Plan · {report.plan.total_hours} h</h2>
            <ol className="sb-small">
              {report.plan.weeks.slice(0, 16).map((w) => (
                <li key={w.week}>{w.items.map((i) => `${i.skill} (${i.hours} h)`).join(', ')}</li>
              ))}
            </ol>
          </section>
        </div>
      )}
    </div>
  );
}
