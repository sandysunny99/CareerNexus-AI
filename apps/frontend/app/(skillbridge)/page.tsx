/**
 * SkillBridge ATS landing page (added for SkillBridge; replaces the inherited
 * Resume Matcher hero, which now lives at /classic).
 */

import Link from 'next/link';
import { Icon3D, type Icon3DName } from '@/components/skillbridge/icons3d';
import { Gauge } from '@/components/skillbridge/charts';

const FEATURES: { icon: Icon3DName; title: string; text: string }[] = [
  {
    icon: 'target',
    title: 'Explainable ATS score',
    text: 'Nine weighted parts that adapt to each job. See every weight, every point and the resume line behind each match.',
  },
  {
    icon: 'shield',
    title: 'Must-have gate and red flags',
    text: 'Minimum years and degree get a pass, fail or unknown. It flags keyword stuffing, prompt-injection text and skills that are listed but never used.',
  },
  {
    icon: 'path',
    title: 'Skill gaps and learning path',
    text: 'Gaps in priority order, a week-by-week plan with prerequisites first, and how many points each skill would add.',
  },
  {
    icon: 'team',
    title: 'Recruiter ranking',
    text: 'Rank up to 25 resumes against one job. Blind mode, duplicate detection, pool analytics and CSV export.',
  },
  {
    icon: 'database',
    title: 'Your own datasets',
    text: 'Add your own job descriptions, resumes, labels and skills. Demand stats, adjacent skills and evaluation adapt at once.',
  },
  {
    icon: 'chart',
    title: 'Measured, not guessed',
    text: 'A built-in evaluation reports NDCG@5, MRR and precision@3 on labelled data, so you can show how well the ranking works.',
  },
];

export default function LandingPage() {
  return (
    <>
      <section className="sb-hero">
        <div className="sb-container sb-hero-grid">
          <div>
            <span className="sb-pill sb-pill-accent">
              <Icon3D name="compass" size={18} /> LLM-ready ATS · works without an API key
            </span>
            <h1>
              See exactly why a resume <span className="sb-gradient-text">fits the job</span>, and
              what to fix.
            </h1>
            <p className="sb-lead">
              SkillBridge scores resumes against a job description, explains every point, maps the
              skill gaps and builds a learning plan. Recruiters get a ranked, de-duplicated
              shortlist.
            </p>
            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginTop: 24 }}>
              <Link href="/skillbridge?tab=candidate" className="sb-btn sb-btn-primary">
                Check my resume
              </Link>
              <Link href="/skillbridge?tab=recruiter" className="sb-btn sb-btn-ghost">
                Screen candidates
              </Link>
            </div>
          </div>
          <div className="sb-card sb-float" aria-label="Example score card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <strong>Machine Learning Engineer</strong>
              <span className="sb-pill sb-pill-good">Meets must-haves</span>
            </div>
            <Gauge score={86} />
            <ul className="sb-list">
              <li>
                <b>PyTorch</b> · used in experience
                <span className="sb-quote">
                  “Built PyTorch NLP models in Python, cutting latency by 40%”
                </span>
              </li>
              <li>
                <b>Next to learn:</b> Kubernetes (+9.7 points, ~40 h)
              </li>
            </ul>
          </div>
        </div>
      </section>

      <section className="sb-section">
        <div className="sb-container">
          <h2 className="sb-section-title">Everything in one workspace</h2>
          <p className="sb-muted" style={{ marginTop: 0 }}>
            The score doesn&apos;t rely on an LLM: the same resume and job always give the same
            result.
          </p>
          <div className="sb-grid sb-grid-3" style={{ marginTop: 24 }}>
            {FEATURES.map((f) => (
              <article key={f.title} className="sb-card sb-feature">
                <Icon3D name={f.icon} size={64} />
                <h3>{f.title}</h3>
                <p className="sb-muted sb-small" style={{ margin: 0 }}>
                  {f.text}
                </p>
              </article>
            ))}
          </div>
        </div>
      </section>

      <section className="sb-section">
        <div className="sb-container sb-grid sb-grid-2" style={{ alignItems: 'center' }}>
          <div>
            <h2 className="sb-section-title">How it works</h2>
            <div className="sb-steps">
              {[
                'Paste or upload a resume and a job description, or load a sample.',
                'The job is analysed: required and preferred skills, years, degree and seniority.',
                'Each skill is matched with evidence, recency and a 0–4 level, then scored with weights that adapt to the job.',
                'You get the gate, the score card, gaps, a learning path and interview prep.',
              ].map((t, i) => (
                <div key={t} className="sb-step">
                  <span className="sb-step-num">{i + 1}</span>
                  <span>{t}</span>
                </div>
              ))}
            </div>
          </div>
          <div style={{ display: 'flex', gap: 16, justifyContent: 'center', flexWrap: 'wrap' }}>
            <Icon3D name="resume" size={110} className="sb-float" />
            <Icon3D name="chart" size={110} />
            <Icon3D name="path" size={110} className="sb-float" />
          </div>
        </div>
      </section>

      <section className="sb-section">
        <div className="sb-container">
          <div className="sb-cta">
            <h2 className="sb-section-title">Try it with the sample data</h2>
            <p style={{ marginTop: 0 }}>
              6 job descriptions and 10 synthetic resumes are built in. No sign-up, no key.
            </p>
            <div style={{ display: 'flex', gap: 12, justifyContent: 'center', flexWrap: 'wrap' }}>
              <Link href="/skillbridge?tab=candidate" className="sb-btn sb-btn-ghost">
                Upload resume
              </Link>
              <Link href="/skillbridge?tab=datasets" className="sb-btn sb-btn-ghost">
                Explore datasets
              </Link>
            </div>
          </div>
        </div>
      </section>
    </>
  );
}
