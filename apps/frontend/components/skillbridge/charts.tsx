/**
 * Small dependency-free SVG charts for SkillBridge ATS (added for SkillBridge):
 * a score gauge, a skill-cluster radar and a stacked contribution bar.
 * Each chart carries a text alternative, and colour is never the only signal.
 */

import * as React from 'react';

export function scoreBand(score: number): { label: string; tone: 'good' | 'warn' | 'bad' } {
  if (score >= 70) return { label: 'Strong match', tone: 'good' };
  if (score >= 45) return { label: 'Partial match', tone: 'warn' };
  return { label: 'Weak match', tone: 'bad' };
}

export function Gauge({ score, size = 220 }: { score: number; size?: number }) {
  const r = 80;
  const c = Math.PI * r; // half circle length
  const pct = Math.max(0, Math.min(100, score)) / 100;
  const band = scoreBand(score);
  return (
    <figure style={{ margin: 0, textAlign: 'center' }}>
      <svg
        width={size}
        height={size * 0.62}
        viewBox="0 0 200 124"
        role="img"
        aria-label={`ATS score ${score} out of 100, ${band.label}`}
      >
        <defs>
          <linearGradient id="sb-gauge" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0" stopColor="var(--sb-accent)" />
            <stop offset="1" stopColor="var(--sb-accent-2)" />
          </linearGradient>
        </defs>
        <path
          d="M20 110 A80 80 0 0 1 180 110"
          fill="none"
          stroke="var(--sb-surface-2)"
          strokeWidth="16"
          strokeLinecap="round"
        />
        <path
          d="M20 110 A80 80 0 0 1 180 110"
          fill="none"
          stroke="url(#sb-gauge)"
          strokeWidth="16"
          strokeLinecap="round"
          strokeDasharray={`${c * pct} ${c}`}
        />
        <text
          x="100"
          y="98"
          textAnchor="middle"
          fontSize="40"
          fontWeight="800"
          fill="var(--sb-text)"
        >
          {Math.round(score)}
        </text>
        <text x="100" y="118" textAnchor="middle" fontSize="12" fill="var(--sb-muted)">
          out of 100
        </text>
      </svg>
      <figcaption>
        <span className={`sb-pill sb-pill-${band.tone}`}>{band.label}</span>
      </figcaption>
    </figure>
  );
}

export interface RadarPoint {
  cluster: string;
  target: number;
  you: number;
}

export function Radar({ data, size = 300 }: { data: RadarPoint[]; size?: number }) {
  if (data.length < 3) {
    return (
      <ul className="sb-list">
        {data.map((d) => (
          <li key={d.cluster}>
            {d.cluster}: you {d.you} / target {d.target} (levels 0–4)
          </li>
        ))}
      </ul>
    );
  }
  const cx = 150;
  const cy = 140;
  const R = 100;
  const angle = (i: number) => (Math.PI * 2 * i) / data.length - Math.PI / 2;
  const point = (i: number, v: number) => {
    const rr = (Math.max(0, Math.min(4, v)) / 4) * R;
    return `${cx + rr * Math.cos(angle(i))},${cy + rr * Math.sin(angle(i))}`;
  };
  const poly = (key: 'target' | 'you') => data.map((d, i) => point(i, d[key])).join(' ');
  const summary = data.map((d) => `${d.cluster}: you ${d.you}, target ${d.target}`).join('; ');
  return (
    <figure style={{ margin: 0 }}>
      <svg
        width="100%"
        style={{ maxWidth: size }}
        viewBox="0 0 300 290"
        role="img"
        aria-label={`Skill radar. ${summary}`}
      >
        {[1, 2, 3, 4].map((lvl) => (
          <polygon
            key={lvl}
            points={data.map((_, i) => point(i, lvl)).join(' ')}
            fill="none"
            stroke="var(--sb-border)"
          />
        ))}
        {data.map((d, i) => {
          const x = cx + (R + 22) * Math.cos(angle(i));
          const y = cy + (R + 22) * Math.sin(angle(i));
          return (
            <text
              key={d.cluster}
              x={x}
              y={y}
              fontSize="11"
              textAnchor="middle"
              fill="var(--sb-muted)"
            >
              {d.cluster}
            </text>
          );
        })}
        <polygon
          points={poly('target')}
          fill="none"
          stroke="var(--sb-muted)"
          strokeDasharray="4 4"
          strokeWidth="2"
        />
        <polygon
          points={poly('you')}
          fill="var(--sb-accent)"
          fillOpacity="0.25"
          stroke="var(--sb-accent)"
          strokeWidth="2"
        />
      </svg>
      <figcaption className="sb-small sb-muted">
        Solid area: you. Dashed line: what the job asks for (skill level 0–4).
      </figcaption>
    </figure>
  );
}

export interface Contribution {
  key: string;
  label: string;
  contribution: number | null;
  score: number | null;
  weight: number | null;
}

export function ContributionBar({ items }: { items: Contribution[] }) {
  const active = items.filter((c) => c.weight != null);
  return (
    <div>
      <div
        style={{
          display: 'flex',
          height: 14,
          borderRadius: 999,
          overflow: 'hidden',
          background: 'var(--sb-surface-2)',
        }}
        role="img"
        aria-label={active.map((c) => `${c.label} ${c.contribution ?? 0} points`).join(', ')}
      >
        {active.map((c, i) => (
          <div
            key={c.key}
            title={`${c.label}: ${c.contribution ?? 0} pts`}
            style={{
              width: `${c.contribution ?? 0}%`,
              background: i % 2 ? 'var(--sb-accent-2)' : 'var(--sb-accent)',
              opacity: 1 - (i % 4) * 0.15,
            }}
          />
        ))}
      </div>
      <table className="sb-table" style={{ marginTop: 12 }}>
        <thead>
          <tr>
            <th>Part of the score</th>
            <th>Score</th>
            <th>Weight</th>
            <th>Points</th>
          </tr>
        </thead>
        <tbody>
          {items.map((c) => (
            <tr key={c.key}>
              <td>{c.label}</td>
              <td>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <div className="sb-bar-track" style={{ width: 80 }}>
                    <div className="sb-bar-fill" style={{ width: `${c.score ?? 0}%` }} />
                  </div>
                  {c.score ?? 'n/a'}
                </div>
              </td>
              <td>{c.weight != null ? `${Math.round(c.weight * 100)}%` : 'off'}</td>
              <td>{c.contribution ?? 0}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
