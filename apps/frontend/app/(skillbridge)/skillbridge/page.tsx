'use client';

/**
 * SkillBridge ATS workspace: Candidate, Job fit, Recruiter and Datasets tabs.
 * Added for SkillBridge ATS. All calls go through lib/api/skillbridge.ts.
 */

import React, { Suspense, useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import {
  Briefcase,
  ChartBar,
  CheckCircle,
  Compass,
  Database,
  GraduationCap,
  Question,
  Target,
  UserCircle,
  UsersThree,
  Warning,
  XCircle,
} from '@phosphor-icons/react';
import { ProfileSection } from '@/components/skillbridge/workspace/profile-section';
import {
  ApplicationsSection,
  FitSection,
  UpskillSection,
} from '@/components/skillbridge/workspace/career-sections';
import { Icon3D } from '@/components/skillbridge/icons3d';
import {
  ContributionBar,
  Gauge,
  Radar,
  type Contribution,
  type RadarPoint,
} from '@/components/skillbridge/charts';
import {
  addCustomLabel,
  addCustomTaxonomy,
  addCustomText,
  clearCustomDatasets,
  fetchCandidateReport,
  fetchDatasetItems,
  fetchDatasetSummary,
  fetchEvaluation,
  fetchJobFit,
  fetchProfile,
  fetchRanking,
  fetchRankingCsv,
  fetchAiStatus,
  runAiSmoke,
  type AiStatus,
  type AiSmoke,
  fileToText,
  uploadCustomFiles,
  type DatasetItem,
  type DatasetSummary,
  type SkillBridgeCandidate,
} from '@/lib/api/skillbridge';

type Tab =
  | 'profile'
  | 'fit'
  | 'applications'
  | 'upskill'
  | 'candidate'
  | 'jobfit'
  | 'recruiter'
  | 'datasets';

const TAB_IDS: Tab[] = [
  'profile',
  'fit',
  'applications',
  'upskill',
  'candidate',
  'jobfit',
  'recruiter',
  'datasets',
];

interface GateItem {
  constraint: string;
  status: string;
  severity: string;
  detail: string;
}
interface Report {
  jd: { title: string; seniority: string; quality_issues: string[] };
  score: {
    final: number;
    gate_status: string;
    gate: GateItem[];
    components: Contribution[];
    matched_skills: {
      skill: string;
      match: string;
      evidence: string;
      required: boolean;
      proficiency: number;
    }[];
    missing_required: string[];
    missing_preferred: string[];
    red_flags: string[];
    notes: string[];
  };
  gaps: {
    skill: string;
    required: boolean;
    current_level: number;
    target_level: number;
    priority: number;
  }[];
  radar: RadarPoint[];
  learning_path: {
    total_hours: number;
    weeks: { week: number; items: { skill: string; hours: number }[] }[];
    steps: { skill: string; hours: number; reason: string; resource: string }[];
  };
  uplift: { skill: string; score_gain: number; learning_hours: number }[];
  interview_questions: string[];
  adjacent_skills: { skill: string; because_of: string; confidence: number; lift: number }[];
  bullet_suggestions: { original: string; suggestion: string; why: string }[];
  ai?: {
    semantic: {
      score: number;
      mean_cosine: number;
      pairs: { requirement: string; best_match: string; similarity: number }[];
    } | null;
    rubric: {
      score: number;
      spread: number;
      samples: number;
      model: string;
      seconds: number;
      criteria: {
        criterion: string;
        level: number;
        quote: string;
        verified: boolean;
        flag: string | null;
      }[];
    } | null;
  };
}
interface JobFitRow {
  id: string;
  title: string;
  seniority: string;
  score: number;
  gate_status: string;
  missing_required: string[];
  source: string;
}
interface RankRow {
  rank: number;
  candidate: string;
  score: number;
  gate_status: string;
  missing_required: string[];
  matched_required: string[];
  red_flags: string[];
  possible_duplicates: string[];
  experience_years: number;
  deterministic_score?: number;
  ai?: { semantic: number | null; rubric: number | null; rubric_spread: number | null };
}
interface Ranking {
  jd_title: string;
  candidates: RankRow[];
  analytics: {
    mean_score: number;
    most_common_missing: [string, number][];
    score_histogram: Record<string, number>;
  };
}
interface Evaluation {
  jds_evaluated: number;
  resumes: number;
  labels: number;
  mean: Record<string, number>;
  adversarial_flagged: string;
  per_jd: {
    jd: string;
    title: string;
    top3: string[];
    'ndcg@5': number;
    mrr: number;
    'p@3': number;
  }[];
}

const GATE: Record<string, { text: string; tone: string; Icon: typeof CheckCircle }> = {
  pass: { text: 'Meets must-haves', tone: 'good', Icon: CheckCircle },
  unknown: { text: 'Must-haves not confirmed', tone: 'warn', Icon: Question },
  fail: { text: 'Does not meet a must-have', tone: 'bad', Icon: XCircle },
};

function GatePill({ status }: { status: string }) {
  const g = GATE[status] ?? GATE.unknown;
  return (
    <span className={`sb-pill sb-pill-${g.tone}`}>
      <g.Icon aria-hidden /> {g.text}
    </span>
  );
}

function SampleSelect({
  items,
  label,
  onPick,
}: {
  items: DatasetItem[];
  label: string;
  onPick: (item: DatasetItem) => void;
}) {
  return (
    <select
      className="sb-select"
      aria-label={label}
      value=""
      onChange={(e) => {
        const item = items.find((i) => i.id === e.target.value);
        if (item) onPick(item);
      }}
    >
      <option value="">{label}…</option>
      {items.map((i) => (
        <option key={i.id} value={i.id}>
          {i.source === 'custom' ? '★ ' : ''}
          {i.title} ({i.id})
        </option>
      ))}
    </select>
  );
}

// ---------------------------------------------------------------- candidate

function CandidateResults({ report }: { report: Report }) {
  const s = report.score;
  return (
    <div className="sb-grid" style={{ marginTop: 24 }}>
      <div className="sb-grid sb-grid-score">
        <section className="sb-card">
          <h2>
            <Target aria-hidden /> {report.jd.title || 'Job'} · {report.jd.seniority}
          </h2>
          <Gauge score={s.final} />
          <div style={{ marginTop: 12 }}>
            <GatePill status={s.gate_status} />
          </div>
          <ul className="sb-list" style={{ marginTop: 12 }}>
            {s.gate.map((g) => (
              <li key={g.constraint}>
                <b>{g.constraint}</b>
                <span className="sb-quote">{g.detail}</span>
              </li>
            ))}
          </ul>
        </section>
        <section className="sb-card">
          <h2>
            <ChartBar aria-hidden /> Where the points come from
          </h2>
          <ContributionBar items={s.components} />
          {s.notes.map((n) => (
            <p key={n} className="sb-small sb-muted">
              {n}
            </p>
          ))}
        </section>
      </div>

      {report.ai && (report.ai.rubric || report.ai.semantic) && (
        <section className="sb-card">
          <h2>
            <Icon3D name="shield" size={28} /> AI check (evidence must be quoted from the resume)
          </h2>
          <p className="sb-small sb-muted" style={{ marginTop: 0 }}>
            {report.ai.rubric &&
              `Rubric ${report.ai.rubric.score} ± ${report.ai.rubric.spread} (${report.ai.rubric.samples} samples, ${report.ai.rubric.model}, ${report.ai.rubric.seconds}s). `}
            {report.ai.semantic &&
              `Semantic match ${report.ai.semantic.score} (mean cosine ${report.ai.semantic.mean_cosine}). `}
            The AI only moves the final score by 25% of the rubric; quotes not found in the resume
            count as 0.
          </p>
          {report.ai.rubric && (
            <div className="sb-table-wrap">
              <table className="sb-table">
                <thead>
                  <tr>
                    <th>Criterion</th>
                    <th>Level (0–4)</th>
                    <th>Evidence quoted from the resume</th>
                  </tr>
                </thead>
                <tbody>
                  {report.ai.rubric.criteria.map((c) => (
                    <tr key={c.criterion}>
                      <td>{c.criterion}</td>
                      <td>
                        <b>{c.level}</b>
                      </td>
                      <td className="sb-small">
                        {c.verified ? (
                          <>
                            <CheckCircle aria-hidden /> “{c.quote}”
                          </>
                        ) : (
                          <span className="sb-muted">
                            <XCircle aria-hidden /> {c.flag}
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {report.ai.semantic && (
            <details style={{ marginTop: 12 }}>
              <summary className="sb-small">Closest resume line for each job requirement</summary>
              <ul className="sb-list" style={{ marginTop: 8 }}>
                {report.ai.semantic.pairs.map((p) => (
                  <li key={p.requirement} className="sb-small">
                    <b>{p.requirement}</b> · {p.similarity}
                    <span className="sb-quote">{p.best_match}</span>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>
      )}

      {s.red_flags.length > 0 && (
        <section className="sb-card">
          <h2>
            <Warning aria-hidden /> Red flags
          </h2>
          <ul className="sb-list">
            {s.red_flags.map((f) => (
              <li key={f}>{f}</li>
            ))}
          </ul>
        </section>
      )}

      <div className="sb-grid sb-grid-2">
        <section className="sb-card">
          <h2>Skill radar</h2>
          <Radar data={report.radar} />
        </section>
        <section className="sb-card">
          <h2>Matched skills and evidence</h2>
          <ul className="sb-list">
            {s.matched_skills.map((m) => (
              <li key={m.skill}>
                <b>{m.skill}</b>{' '}
                <span className="sb-pill">{m.required ? 'required' : 'preferred'}</span>{' '}
                <span className="sb-pill sb-pill-accent">level {m.proficiency}</span>{' '}
                <span className="sb-small">{m.match}</span>
                {m.evidence && <span className="sb-quote">“{m.evidence}”</span>}
              </li>
            ))}
          </ul>
          {s.missing_required.length > 0 && (
            <p className="sb-small">
              <span className="sb-pill sb-pill-bad">
                <XCircle aria-hidden /> Missing required
              </span>{' '}
              {s.missing_required.join(', ')}
            </p>
          )}
        </section>
      </div>

      <div className="sb-grid sb-grid-2">
        <section className="sb-card">
          <h2>Skill gaps (priority order)</h2>
          {report.gaps.length === 0 ? (
            <p className="sb-muted">No gaps against this job.</p>
          ) : (
            <ul className="sb-list">
              {report.gaps.map((g) => (
                <li key={g.skill}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                    <b>{g.skill}</b>
                    <span className="sb-small sb-muted">
                      level {g.current_level} → {g.target_level} {g.required ? '' : '(preferred)'}
                    </span>
                  </div>
                  <div className="sb-bar-track" style={{ marginTop: 6 }}>
                    <div
                      className="sb-bar-fill"
                      style={{
                        width: `${Math.min(100, (g.priority / report.gaps[0].priority) * 100)}%`,
                      }}
                    />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
        <section className="sb-card">
          <h2>Score-uplift simulator</h2>
          <p className="sb-small sb-muted" style={{ marginTop: 0 }}>
            Points gained if the skill were shown in real project work. Only add a skill when
            it&apos;s true.
          </p>
          <ul className="sb-list">
            {report.uplift.map((u) => (
              <li key={u.skill} style={{ display: 'flex', justifyContent: 'space-between' }}>
                <span>{u.skill}</span>
                <span>
                  <b>+{u.score_gain}</b>{' '}
                  <span className="sb-muted sb-small">· ~{u.learning_hours} h</span>
                </span>
              </li>
            ))}
          </ul>
        </section>
      </div>

      {report.learning_path.weeks.length > 0 && (
        <section className="sb-card">
          <h2>
            <Icon3D name="path" size={28} /> Learning path · {report.learning_path.total_hours} h
          </h2>
          <div className="sb-grid sb-grid-3">
            {report.learning_path.weeks.slice(0, 12).map((w) => (
              <div key={w.week} className="sb-card" style={{ boxShadow: 'none', padding: 12 }}>
                <b>Week {w.week}</b>
                <ul style={{ margin: '6px 0 0', paddingLeft: 16 }} className="sb-small">
                  {w.items.map((i, idx) => (
                    <li key={`${i.skill}-${idx}`}>
                      {i.skill} · {i.hours} h
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
          {report.learning_path.weeks.length > 12 && (
            <p className="sb-small sb-muted">
              …and {report.learning_path.weeks.length - 12} more weeks.
            </p>
          )}
          <details style={{ marginTop: 12 }}>
            <summary className="sb-small">Resources (official docs)</summary>
            <ul className="sb-small">
              {report.learning_path.steps
                .filter((st) => st.resource)
                .map((st) => (
                  <li key={st.skill}>
                    {st.skill} ({st.reason}):{' '}
                    <a href={st.resource} target="_blank" rel="noreferrer">
                      {st.resource}
                    </a>
                  </li>
                ))}
            </ul>
          </details>
        </section>
      )}

      <div className="sb-grid sb-grid-2">
        <section className="sb-card">
          <h2>Also worth learning</h2>
          {report.adjacent_skills.length === 0 ? (
            <p className="sb-small sb-muted">
              Add more job descriptions in Datasets to get suggestions from skill pairings.
            </p>
          ) : (
            <ul className="sb-list">
              {report.adjacent_skills.map((a) => (
                <li key={a.skill}>
                  <b>{a.skill}</b>: jobs asking for {a.because_of} also ask for it{' '}
                  {Math.round(a.confidence * 100)}% of the time (lift {a.lift})
                </li>
              ))}
            </ul>
          )}
        </section>
        <section className="sb-card">
          <h2>Stronger bullet points</h2>
          {report.bullet_suggestions.length === 0 ? (
            <p className="sb-small sb-muted">Your bullets already lead with action and numbers.</p>
          ) : (
            <ul className="sb-list">
              {report.bullet_suggestions.map((b) => (
                <li key={b.original}>
                  <span className="sb-small sb-muted">{b.original}</span>
                  <span className="sb-quote">{b.suggestion}</span>
                </li>
              ))}
            </ul>
          )}
          <p className="sb-small sb-muted">Fill the [brackets] only with real numbers.</p>
        </section>
      </div>

      <div className="sb-grid sb-grid-2">
        <section className="sb-card">
          <h2>Interview prep for your gaps</h2>
          <ul className="sb-list">
            {report.interview_questions.map((q) => (
              <li key={q}>{q}</li>
            ))}
          </ul>
        </section>
        {report.jd.quality_issues.length > 0 && (
          <section className="sb-card">
            <h2>Job description check</h2>
            <ul className="sb-list">
              {report.jd.quality_issues.map((q) => (
                <li key={q}>{q}</li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- recruiter

function RankingView({ ranking }: { ranking: Ranking }) {
  const hist = Object.entries(ranking.analytics.score_histogram);
  const maxBin = Math.max(1, ...hist.map(([, n]) => n));
  return (
    <div className="sb-grid" style={{ marginTop: 24 }}>
      <section className="sb-card">
        <h2>
          <UsersThree aria-hidden /> Ranked candidates · {ranking.jd_title}
        </h2>
        <div className="sb-table-wrap">
          <table className="sb-table">
            <thead>
              <tr>
                <th>#</th>
                <th>Candidate</th>
                <th>Score</th>
                <th>Must-haves</th>
                <th>Matched required</th>
                <th>Missing required</th>
                <th>Flags</th>
              </tr>
            </thead>
            <tbody>
              {ranking.candidates.map((r) => (
                <tr key={r.rank}>
                  <td>{r.rank}</td>
                  <td>
                    <b>{r.candidate}</b>
                    <div className="sb-small sb-muted">{r.experience_years} yrs</div>
                    {r.possible_duplicates.length > 0 && (
                      <span className="sb-pill sb-pill-warn">
                        <Warning aria-hidden /> duplicate of {r.possible_duplicates.join(', ')}
                      </span>
                    )}
                  </td>
                  <td>
                    <b>{r.score}</b>
                    {r.ai && (
                      <div className="sb-small sb-muted">
                        rules {r.deterministic_score} · sem {r.ai.semantic ?? '–'} · AI{' '}
                        {r.ai.rubric ?? '–'}
                      </div>
                    )}
                  </td>
                  <td>
                    <GatePill status={r.gate_status} />
                  </td>
                  <td className="sb-small">{r.matched_required.join(', ') || '—'}</td>
                  <td className="sb-small">{r.missing_required.join(', ') || '—'}</td>
                  <td className="sb-small">{r.red_flags.length ? r.red_flags.join(' ') : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <div className="sb-grid sb-grid-2">
        <section className="sb-card">
          <h2>Score distribution · mean {ranking.analytics.mean_score}</h2>
          <div
            style={{ display: 'flex', alignItems: 'flex-end', gap: 6, height: 120 }}
            role="img"
            aria-label={hist.map(([b, n]) => `${b}: ${n}`).join(', ')}
          >
            {hist.map(([bin, n]) => (
              <div key={bin} style={{ flex: 1, textAlign: 'center' }}>
                <div
                  className="sb-bar-fill"
                  style={{
                    height: `${(n / maxBin) * 90}px`,
                    borderRadius: 6,
                    minHeight: n ? 4 : 0,
                  }}
                />
                <div className="sb-small sb-muted" style={{ fontSize: 10 }}>
                  {bin.split('-')[0]}
                </div>
              </div>
            ))}
          </div>
        </section>
        <section className="sb-card">
          <h2>Most common missing skills</h2>
          {ranking.analytics.most_common_missing.length === 0 ? (
            <p className="sb-muted">Every candidate covers the required skills.</p>
          ) : (
            <ul className="sb-list">
              {ranking.analytics.most_common_missing.map(([skill, n]) => (
                <li key={skill} style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span>{skill}</span>
                  <b>{n}</b>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- datasets

const TAXONOMY_EXAMPLE = `{
  "Salesforce Apex": { "aliases": ["apex"], "cluster": "CRM", "prereqs": ["SQL"], "hours": 30,
    "resource": "https://developer.salesforce.com/docs" }
}`;

function AiCard() {
  const [smoke, setSmoke] = useState<AiSmoke | null>(null);
  const [testing, setTesting] = useState(false);
  return (
    <section className="sb-card">
      <h2>
        <Icon3D name="compass" size={28} /> AI providers
      </h2>
      <p className="sb-small sb-muted" style={{ marginTop: 0 }}>
        Keys live only in apps/backend/.env (git-ignored) and are never shown here. The smoke test
        makes one tiny completion and one embedding call.
      </p>
      <button
        className="sb-btn sb-btn-ghost sb-btn-sm"
        disabled={testing}
        onClick={async () => {
          setTesting(true);
          try {
            setSmoke(await runAiSmoke());
          } finally {
            setTesting(false);
          }
        }}
      >
        {testing ? 'Testing…' : 'Run smoke test'}
      </button>
      {smoke && (
        <ul className="sb-list" style={{ marginTop: 12 }}>
          <li className="sb-small">
            Chat ({smoke.status.chat_model ?? 'off'}):{' '}
            {smoke.chat
              ? smoke.chat.ok
                ? `ok in ${smoke.chat.seconds}s, ${smoke.chat.tokens} tokens`
                : smoke.chat.error
              : 'not configured'}
          </li>
          <li className="sb-small">
            Embeddings ({smoke.status.embedding_model ?? 'off'}):{' '}
            {smoke.embedding
              ? smoke.embedding.ok
                ? `ok in ${smoke.embedding.seconds}s, ${smoke.embedding.dim} dimensions`
                : smoke.embedding.error
              : 'not configured'}
          </li>
        </ul>
      )}
    </section>
  );
}

function DatasetsView({
  items,
  onChanged,
  run,
}: {
  items: { jds: DatasetItem[]; resumes: DatasetItem[] };
  onChanged: () => Promise<void>;
  run: (fn: () => Promise<void>) => Promise<void>;
}) {
  const [summary, setSummary] = useState<DatasetSummary | null>(null);
  const [evaluation, setEvaluation] = useState<Evaluation | null>(null);
  const [kind, setKind] = useState<'jds' | 'resumes'>('jds');
  const [name, setName] = useState('');
  const [text, setText] = useState('');
  const [taxonomy, setTaxonomy] = useState(TAXONOMY_EXAMPLE);
  const [label, setLabel] = useState({ jd: '', resume: '', value: 2 });
  const [message, setMessage] = useState('');

  const refresh = useCallback(async () => {
    setSummary(await fetchDatasetSummary());
    setEvaluation(await fetchEvaluation<Evaluation>());
    await onChanged();
  }, [onChanged]);

  useEffect(() => {
    void run(refresh);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const customJds = items.jds.filter((i) => i.source === 'custom');
  const customResumes = items.resumes.filter((i) => i.source === 'custom');

  return (
    <div className="sb-grid" style={{ marginTop: 24 }}>
      {summary && (
        <div className="sb-grid sb-grid-3">
          {[
            {
              icon: 'resume' as const,
              title: 'Job descriptions',
              value: `${summary.jds.sample} sample · ${summary.jds.custom} custom`,
            },
            {
              icon: 'team' as const,
              title: 'Resumes',
              value: `${summary.resumes.sample} sample · ${summary.resumes.custom} custom`,
            },
            {
              icon: 'database' as const,
              title: 'Skills & labels',
              value: `${summary.taxonomy_skills} skills (${summary.custom_taxonomy_skills} custom) · ${summary.labels} labels`,
            },
          ].map((c) => (
            <section
              key={c.title}
              className="sb-card"
              style={{ display: 'flex', gap: 12, alignItems: 'center' }}
            >
              <Icon3D name={c.icon} size={56} />
              <div>
                <b>{c.title}</b>
                <div className="sb-small sb-muted">{c.value}</div>
              </div>
            </section>
          ))}
        </div>
      )}

      <AiCard />

      {evaluation && (
        <section className="sb-card">
          <h2>
            <ChartBar aria-hidden /> Ranking evaluation on the labelled data
          </h2>
          <p className="sb-small sb-muted" style={{ marginTop: 0 }}>
            Mean NDCG@5 <b>{evaluation.mean['ndcg@5']}</b> · MRR <b>{evaluation.mean.mrr}</b> ·
            Precision@3 <b>{evaluation.mean['p@3']}</b> · adversarial resumes flagged{' '}
            <b>{evaluation.adversarial_flagged}</b> · {evaluation.jds_evaluated} jobs ×{' '}
            {evaluation.resumes} resumes, {evaluation.labels} labels. Updates when you add data.
          </p>
          <div className="sb-table-wrap">
            <table className="sb-table">
              <thead>
                <tr>
                  <th>Job</th>
                  <th>Top 3 ranked</th>
                  <th>NDCG@5</th>
                  <th>MRR</th>
                  <th>P@3</th>
                </tr>
              </thead>
              <tbody>
                {evaluation.per_jd.map((r) => (
                  <tr key={r.jd}>
                    <td>{r.title}</td>
                    <td className="sb-small">{r.top3.join(', ')}</td>
                    <td>{r['ndcg@5']}</td>
                    <td>{r.mrr}</td>
                    <td>{r['p@3']}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <div className="sb-grid sb-grid-2">
        <section className="sb-card">
          <h2>
            <Database aria-hidden /> Add your own job description or resume
          </h2>
          <div className="sb-grid">
            <div className="sb-tabs" role="tablist" aria-label="Dataset kind">
              {(['jds', 'resumes'] as const).map((k) => (
                <button
                  key={k}
                  role="tab"
                  aria-selected={kind === k}
                  className="sb-tab"
                  onClick={() => setKind(k)}
                >
                  {k === 'jds' ? 'Job description' : 'Resume'}
                </button>
              ))}
            </div>
            <label className="sb-field">
              Name (letters, digits, - or _)
              <input
                className="sb-input"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. data_engineer_acme"
              />
            </label>
            <label className="sb-field">
              Text
              <textarea
                className="sb-textarea"
                value={text}
                onChange={(e) => setText(e.target.value)}
              />
            </label>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button
                className="sb-btn sb-btn-primary"
                disabled={!name || text.length < 20}
                onClick={() =>
                  run(async () => {
                    await addCustomText(kind, name, text);
                    setName('');
                    setText('');
                    setMessage('Saved. Scores, demand and evaluation now include it.');
                    await refresh();
                  })
                }
              >
                Save to dataset
              </button>
              <label className="sb-btn sb-btn-ghost">
                Upload files
                <input
                  type="file"
                  multiple
                  accept=".pdf,.docx,.txt,.md"
                  className="sb-visually-hidden"
                  onChange={(e) => {
                    const files = Array.from(e.target.files ?? []);
                    if (files.length)
                      void run(async () => {
                        const res = await uploadCustomFiles(kind, files);
                        setMessage(`Added ${res.added.length} file(s).`);
                        await refresh();
                      });
                  }}
                />
              </label>
            </div>
          </div>
        </section>

        <section className="sb-card">
          <h2>Custom skills (taxonomy)</h2>
          <p className="sb-small sb-muted" style={{ marginTop: 0 }}>
            JSON object of skills. A new name adds a skill; an existing name (for example
            &quot;Python&quot;) updates only the fields you give. Fields: aliases, cluster, related,
            prereqs, hours, resource.
          </p>
          <textarea
            className="sb-textarea"
            value={taxonomy}
            onChange={(e) => setTaxonomy(e.target.value)}
            aria-label="Custom skills JSON"
          />
          <button
            className="sb-btn sb-btn-primary"
            style={{ marginTop: 12 }}
            onClick={() =>
              run(async () => {
                let parsed: Record<string, unknown>;
                try {
                  parsed = JSON.parse(taxonomy) as Record<string, unknown>;
                } catch {
                  throw new Error('That is not valid JSON.');
                }
                const res = await addCustomTaxonomy(parsed);
                setMessage(
                  `Custom taxonomy now has ${res.custom_taxonomy_skills} skill(s). Matching uses it right away.`
                );
                await refresh();
              })
            }
          >
            Save skills
          </button>
        </section>
      </div>

      <div className="sb-grid sb-grid-2">
        <section className="sb-card">
          <h2>Label a custom pair</h2>
          <p className="sb-small sb-muted" style={{ marginTop: 0 }}>
            Labels feed the evaluation above: 2 = strong, 1 = maybe, 0 = no.
          </p>
          {customJds.length === 0 || customResumes.length === 0 ? (
            <p className="sb-small">
              Add at least one custom job description and one custom resume first.
            </p>
          ) : (
            <div className="sb-grid">
              <select
                className="sb-select"
                aria-label="Job description"
                value={label.jd}
                onChange={(e) => setLabel({ ...label, jd: e.target.value })}
              >
                <option value="">Job description…</option>
                {customJds.map((i) => (
                  <option key={i.id} value={i.id}>
                    {i.title}
                  </option>
                ))}
              </select>
              <select
                className="sb-select"
                aria-label="Resume"
                value={label.resume}
                onChange={(e) => setLabel({ ...label, resume: e.target.value })}
              >
                <option value="">Resume…</option>
                {customResumes.map((i) => (
                  <option key={i.id} value={i.id}>
                    {i.title}
                  </option>
                ))}
              </select>
              <select
                className="sb-select"
                aria-label="Label"
                value={label.value}
                onChange={(e) => setLabel({ ...label, value: Number(e.target.value) })}
              >
                <option value={2}>2 · strong</option>
                <option value={1}>1 · maybe</option>
                <option value={0}>0 · no</option>
              </select>
              <button
                className="sb-btn sb-btn-primary"
                disabled={!label.jd || !label.resume}
                onClick={() =>
                  run(async () => {
                    await addCustomLabel(label.jd, label.resume, label.value);
                    setMessage('Label saved.');
                    await refresh();
                  })
                }
              >
                Save label
              </button>
            </div>
          )}
        </section>
        <section className="sb-card">
          <h2>Remove custom data</h2>
          <p className="sb-small sb-muted" style={{ marginTop: 0 }}>
            Deletes every custom job description, resume, label and skill from this computer. The
            built-in samples stay.
          </p>
          <button
            className="sb-btn sb-btn-ghost"
            onClick={() => {
              if (window.confirm('Delete all custom datasets? This cannot be undone.'))
                void run(async () => {
                  await clearCustomDatasets();
                  setMessage('Custom data deleted.');
                  await refresh();
                });
            }}
          >
            Delete custom data
          </button>
        </section>
      </div>
      {message && (
        <p role="status" className="sb-pill sb-pill-good" style={{ justifySelf: 'start' }}>
          {message}
        </p>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- page

function Workspace() {
  const params = useSearchParams();
  const initialTab = (params.get('tab') as Tab) || 'profile';
  const [tab, setTab] = useState<Tab>(TAB_IDS.includes(initialTab) ? initialTab : 'profile');
  const [jd, setJd] = useState('');
  const [resume, setResume] = useState('');
  const [hours, setHours] = useState(8);
  const [pool, setPool] = useState<SkillBridgeCandidate[]>([]);
  const [blind, setBlind] = useState(true);
  const [report, setReport] = useState<Report | null>(null);
  const [jobFit, setJobFit] = useState<JobFitRow[] | null>(null);
  const [ranking, setRanking] = useState<Ranking | null>(null);
  const [items, setItems] = useState<{ jds: DatasetItem[]; resumes: DatasetItem[] }>({
    jds: [],
    resumes: [],
  });
  const [busy, setBusy] = useState(false);
  const [useAi, setUseAi] = useState(false);
  const [aiStatus, setAiStatus] = useState<AiStatus | null>(null);
  const [error, setError] = useState('');

  const run = useCallback(async (fn: () => Promise<void>) => {
    setBusy(true);
    setError('');
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Something went wrong');
    } finally {
      setBusy(false);
    }
  }, []);

  const loadItems = useCallback(async () => {
    setItems(await fetchDatasetItems());
  }, []);

  useEffect(() => {
    void run(loadItems);
    fetchAiStatus()
      .then((st) => {
        setAiStatus(st);
        setUseAi(st.rubric || st.semantic);
      })
      .catch(() => setAiStatus(null));
  }, [run, loadItems]);

  const aiAvailable = Boolean(aiStatus && (aiStatus.rubric || aiStatus.semantic));
  const aiToggle = (
    <label className="sb-small" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
      <input
        type="checkbox"
        checked={useAi && aiAvailable}
        disabled={!aiAvailable}
        onChange={(e) => setUseAi(e.target.checked)}
      />
      {aiAvailable
        ? 'Use AI (semantic match + evidence-checked rubric)'
        : 'AI off: add keys to apps/backend/.env'}
    </label>
  );

  const groups: { title: string; tabs: { id: Tab; label: string; Icon: typeof Target }[] }[] = [
    {
      title: 'My job search',
      tabs: [
        { id: 'profile', label: 'Profile', Icon: UserCircle },
        { id: 'fit', label: 'Fit check', Icon: Compass },
        { id: 'applications', label: 'Applications', Icon: Briefcase },
        { id: 'upskill', label: 'Upskill', Icon: GraduationCap },
      ],
    },
    {
      title: 'ATS scoring',
      tabs: [
        { id: 'candidate', label: 'Score a resume', Icon: Target },
        { id: 'jobfit', label: 'Job fit', Icon: ChartBar },
      ],
    },
    { title: 'Hiring', tabs: [{ id: 'recruiter', label: 'Recruiter', Icon: UsersThree }] },
    { title: 'Data', tabs: [{ id: 'datasets', label: 'Datasets', Icon: Database }] },
  ];
  const current = groups.flatMap((g) => g.tabs).find((t) => t.id === tab);

  const fillResumeFromProfile = () =>
    run(async () => {
      const p = await fetchProfile();
      if (p.text.length < 20) throw new Error('Your profile is empty. Build it in Profile first.');
      setResume(p.text);
    });

  const jdInput = (
    <div className="sb-field">
      <span>Job description</span>
      <SampleSelect
        items={items.jds}
        label="Load a job description"
        onPick={(i) => setJd(i.text)}
      />
      <textarea
        className="sb-textarea"
        value={jd}
        onChange={(e) => setJd(e.target.value)}
        placeholder="Paste the job description here"
        aria-label="Job description text"
      />
    </div>
  );
  const resumeInput = (
    <div className="sb-field">
      <span>Resume</span>
      <SampleSelect
        items={items.resumes}
        label="Load a sample resume"
        onPick={(i) => setResume(i.text)}
      />
      <textarea
        className="sb-textarea"
        value={resume}
        onChange={(e) => setResume(e.target.value)}
        placeholder="Paste a resume, or upload a file below"
        aria-label="Resume text"
      />
      <input
        type="file"
        accept=".pdf,.docx,.txt,.md"
        aria-label="Upload resume file"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) void run(async () => setResume(await fileToText(f)));
        }}
      />
      <button
        type="button"
        className="sb-btn sb-btn-ghost sb-btn-sm"
        style={{ justifySelf: 'start' }}
        onClick={fillResumeFromProfile}
      >
        Use my profile
      </button>
    </div>
  );

  return (
    <div className="sb-container sb-workspace">
      <aside className="sb-sidebar" aria-label="Workspace sections">
        {groups.map((g) => (
          <div key={g.title} className="sb-side-group">
            <div className="sb-side-title">{g.title}</div>
            <div role="tablist" aria-orientation="vertical" aria-label={g.title}>
              {g.tabs.map((t) => (
                <button
                  key={t.id}
                  role="tab"
                  aria-selected={tab === t.id}
                  className="sb-side-link"
                  onClick={() => setTab(t.id)}
                >
                  <t.Icon aria-hidden /> {t.label}
                </button>
              ))}
            </div>
          </div>
        ))}
      </aside>
      <div className="sb-main">
        <div>
          <h1 style={{ margin: 0, fontSize: 28, letterSpacing: '-0.02em' }}>{current?.label}</h1>
          <p className="sb-muted sb-small" style={{ margin: 0 }}>
            {aiAvailable
              ? `Explainable scoring · AI on (${aiStatus?.chat_model ?? 'no chat'}, ${aiStatus?.embedding_model ?? 'no embeddings'})`
              : 'Explainable, deterministic scoring. No API key needed.'}
          </p>
        </div>

        {error && (
          <p role="alert" className="sb-alert" style={{ marginTop: 16 }}>
            {error}
          </p>
        )}

        {tab === 'candidate' && (
          <>
            <div className="sb-grid sb-grid-2" style={{ marginTop: 24 }}>
              {jdInput}
              {resumeInput}
            </div>
            <div
              style={{
                display: 'flex',
                gap: 12,
                alignItems: 'center',
                flexWrap: 'wrap',
                marginTop: 16,
              }}
            >
              <button
                className="sb-btn sb-btn-primary"
                disabled={busy || jd.length < 20 || resume.length < 20}
                onClick={() =>
                  run(async () =>
                    setReport(
                      await fetchCandidateReport<Report>(resume, jd, hours, useAi && aiAvailable)
                    )
                  )
                }
              >
                {busy
                  ? useAi && aiAvailable
                    ? 'Scoring with AI…'
                    : 'Scoring…'
                  : 'Score my resume'}
              </button>
              {aiToggle}
              <label
                className="sb-small sb-muted"
                style={{ display: 'flex', gap: 8, alignItems: 'center' }}
              >
                Study hours per week
                <input
                  className="sb-input"
                  type="number"
                  min={1}
                  max={60}
                  value={hours}
                  onChange={(e) => setHours(Math.max(1, Math.min(60, Number(e.target.value) || 1)))}
                  style={{ width: 80 }}
                />
              </label>
            </div>
            {report && <CandidateResults report={report} />}
          </>
        )}

        {tab === 'jobfit' && (
          <>
            <div style={{ marginTop: 24, maxWidth: 720 }}>{resumeInput}</div>
            <button
              className="sb-btn sb-btn-primary"
              style={{ marginTop: 16 }}
              disabled={busy || resume.length < 20}
              onClick={() => run(async () => setJobFit(await fetchJobFit<JobFitRow[]>(resume)))}
            >
              {busy ? 'Matching…' : 'Find my best-fit jobs'}
            </button>
            {jobFit && (
              <section className="sb-card" style={{ marginTop: 24 }}>
                <h2>Best-fit jobs from the datasets</h2>
                <div className="sb-table-wrap">
                  <table className="sb-table">
                    <thead>
                      <tr>
                        <th>Job</th>
                        <th>Score</th>
                        <th>Must-haves</th>
                        <th>Missing required</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {jobFit.map((r) => (
                        <tr key={r.id}>
                          <td>
                            <b>{r.title}</b>
                            <div className="sb-small sb-muted">
                              {r.seniority} · {r.source}
                            </div>
                          </td>
                          <td>
                            <div className="sb-bar-track" style={{ width: 120 }}>
                              <div className="sb-bar-fill" style={{ width: `${r.score}%` }} />
                            </div>
                            {r.score}
                          </td>
                          <td>
                            <GatePill status={r.gate_status} />
                          </td>
                          <td className="sb-small">{r.missing_required.join(', ') || '—'}</td>
                          <td>
                            <button
                              className="sb-btn sb-btn-ghost sb-btn-sm"
                              onClick={() => {
                                const item = items.jds.find((i) => i.id === r.id);
                                if (item) setJd(item.text);
                                setReport(null);
                                setTab('candidate');
                              }}
                            >
                              Full report
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            )}
          </>
        )}

        {tab === 'recruiter' && (
          <>
            <div className="sb-grid sb-grid-2" style={{ marginTop: 24 }}>
              {jdInput}
              <div className="sb-field">
                <span>Candidate pool ({pool.length} loaded, up to 25)</span>
                <input
                  type="file"
                  multiple
                  accept=".pdf,.docx,.txt,.md"
                  aria-label="Upload candidate resumes"
                  onChange={(e) => {
                    const files = Array.from(e.target.files ?? []);
                    if (files.length)
                      void run(async () => {
                        const loaded = await Promise.all(
                          files.map(async (f) => ({ label: f.name, text: await fileToText(f) }))
                        );
                        setPool((p) => [...p, ...loaded].slice(0, 25));
                      });
                  }}
                />
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <button
                    className="sb-btn sb-btn-ghost sb-btn-sm"
                    onClick={() =>
                      setPool(
                        items.resumes.map((i) => ({ label: i.id, text: i.text })).slice(0, 25)
                      )
                    }
                  >
                    Use dataset resumes
                  </button>
                  <button className="sb-btn sb-btn-ghost sb-btn-sm" onClick={() => setPool([])}>
                    Clear pool
                  </button>
                </div>
                <ul className="sb-list">
                  {pool.map((p) => (
                    <li key={p.label} className="sb-small">
                      {p.label}
                    </li>
                  ))}
                </ul>
                <label style={{ display: 'flex', gap: 8, alignItems: 'center', fontWeight: 400 }}>
                  <input
                    type="checkbox"
                    checked={blind}
                    onChange={(e) => setBlind(e.target.checked)}
                  />{' '}
                  Blind mode (hide names and contact details)
                </label>
              </div>
            </div>
            <div style={{ display: 'flex', gap: 12, marginTop: 16, flexWrap: 'wrap' }}>
              <button
                className="sb-btn sb-btn-primary"
                disabled={busy || jd.length < 20 || pool.length === 0}
                onClick={() =>
                  run(async () =>
                    setRanking(await fetchRanking<Ranking>(jd, pool, blind, useAi && aiAvailable))
                  )
                }
              >
                {busy ? 'Ranking…' : 'Rank candidates'}
              </button>
              {aiToggle}
              <button
                className="sb-btn sb-btn-ghost"
                disabled={busy || jd.length < 20 || pool.length === 0}
                onClick={() =>
                  run(async () => {
                    const csv = await fetchRankingCsv(jd, pool, blind);
                    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
                    const a = document.createElement('a');
                    a.href = url;
                    a.download = 'ranking.csv';
                    a.click();
                    URL.revokeObjectURL(url);
                  })
                }
              >
                Export CSV
              </button>
            </div>
            {ranking && <RankingView ranking={ranking} />}
          </>
        )}

        {tab === 'datasets' && <DatasetsView items={items} onChanged={loadItems} run={run} />}
        {tab === 'profile' && <ProfileSection run={run} />}
        {tab === 'fit' && <FitSection run={run} jds={items.jds} />}
        {tab === 'applications' && <ApplicationsSection run={run} />}
        {tab === 'upskill' && <UpskillSection run={run} />}
      </div>
    </div>
  );
}

export default function SkillBridgeWorkspacePage() {
  return (
    <Suspense
      fallback={
        <div className="sb-container" style={{ padding: 32 }}>
          Loading…
        </div>
      }
    >
      <Workspace />
    </Suspense>
  );
}
