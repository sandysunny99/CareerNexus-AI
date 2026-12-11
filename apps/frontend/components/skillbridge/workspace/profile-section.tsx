'use client';

/**
 * Profile: one career profile kept as browsable context memory (sb:// tree,
 * L0/L1/L2 layers, scoped search), plus job preferences and a strength meter.
 * Added for SkillBridge ATS; ideas from OpenViking and dossier, no code copied.
 */

import React, { useCallback, useEffect, useState } from 'react';
import {
  CheckCircle,
  Circle,
  FolderSimple,
  MagnifyingGlass,
  Trash,
  FileText,
} from '@phosphor-icons/react';
import { Icon3D } from '@/components/skillbridge/icons3d';
import {
  deleteAllMemory,
  deleteMemory,
  exportMemory,
  fetchProfile,
  fileToText,
  findMemory,
  importMemory,
  importResumeToProfile,
  listMemory,
  loadDemo,
  readMemory,
  savePreferences,
  writeMemory,
  type MemoryEntry,
  type MemoryListing,
  type Preferences,
  type ProfileState,
} from '@/lib/api/skillbridge';

type Run = (fn: () => Promise<void>) => Promise<void>;

const listToText = (v: string[]) => v.join(', ');
const textToList = (v: string) =>
  v
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean);

function PreferencesForm({
  prefs,
  onSave,
}: {
  prefs: Preferences;
  onSave: (p: Partial<Preferences>) => void;
}) {
  const [form, setForm] = useState({
    target_roles: listToText(prefs.target_roles),
    locations: listToText(prefs.locations),
    languages: prefs.languages.map((l) => `${l.name}:${l.level}`).join(', '),
    work_authorization: listToText(prefs.work_authorization),
    deal_breakers: listToText(prefs.deal_breakers),
    work_style: listToText(prefs.work_style),
    open_to_remote: prefs.open_to_remote,
    open_to_relocation: prefs.open_to_relocation,
  });
  const field = (key: keyof typeof form, label: string, hint: string) => (
    <label className="sb-field">
      {label}
      <input
        className="sb-input"
        value={form[key] as string}
        placeholder={hint}
        onChange={(e) => setForm({ ...form, [key]: e.target.value })}
      />
    </label>
  );
  return (
    <div className="sb-grid">
      <div className="sb-grid sb-grid-2">
        {field('target_roles', 'Target roles', 'ML Engineer, Data Scientist')}
        {field('locations', 'Locations', 'Bengaluru, Hyderabad')}
        {field('languages', 'Languages (name:level)', 'English:C1, Hindi:native')}
        {field('work_authorization', 'Work authorisation', 'India, EU')}
        {field('deal_breakers', 'Deal-breakers', 'night shift, unpaid')}
        {field('work_style', 'Work style you want', 'mentoring, remote-first, startup')}
      </div>
      <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
        <label style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <input
            type="checkbox"
            checked={form.open_to_remote}
            onChange={(e) => setForm({ ...form, open_to_remote: e.target.checked })}
          />{' '}
          Open to remote
        </label>
        <label style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <input
            type="checkbox"
            checked={form.open_to_relocation}
            onChange={(e) => setForm({ ...form, open_to_relocation: e.target.checked })}
          />{' '}
          Open to relocation
        </label>
      </div>
      <button
        className="sb-btn sb-btn-primary"
        style={{ justifySelf: 'start' }}
        onClick={() =>
          onSave({
            target_roles: textToList(form.target_roles),
            locations: textToList(form.locations),
            languages: textToList(form.languages).map((s) => {
              const [name, level = ''] = s.split(':').map((x) => x.trim());
              return { name, level };
            }),
            work_authorization: textToList(form.work_authorization),
            deal_breakers: textToList(form.deal_breakers),
            work_style: textToList(form.work_style),
            open_to_remote: form.open_to_remote,
            open_to_relocation: form.open_to_relocation,
          })
        }
      >
        Save preferences
      </button>
    </div>
  );
}

function MemoryBrowser({ run, version }: { run: Run; version: number }) {
  const [uri, setUri] = useState('sb://');
  const [listing, setListing] = useState<MemoryListing | null>(null);
  const [entry, setEntry] = useState<MemoryEntry | null>(null);
  const [level, setLevel] = useState(1);
  const [query, setQuery] = useState('');
  const [hits, setHits] = useState<{ uri: string; title: string; snippet: string }[] | null>(null);
  const [newEntry, setNewEntry] = useState({ uri: 'sb://profile/certifications/', content: '' });

  const open = useCallback(
    (target: string) =>
      run(async () => {
        setListing(await listMemory(target));
        setUri(target);
        setEntry(null);
      }),
    [run]
  );

  useEffect(() => {
    void open(uri);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [version]);

  const crumbs = uri.replace('sb://', '').split('/').filter(Boolean);

  return (
    <div className="sb-grid">
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
        <button className="sb-btn sb-btn-ghost sb-btn-sm" onClick={() => open('sb://')}>
          sb://
        </button>
        {crumbs.map((c, i) => (
          <button
            key={c + i}
            className="sb-btn sb-btn-ghost sb-btn-sm"
            onClick={() => open('sb://' + crumbs.slice(0, i + 1).join('/'))}
          >
            {c}
          </button>
        ))}
        <form
          style={{ display: 'flex', gap: 8, marginLeft: 'auto' }}
          onSubmit={(e) => {
            e.preventDefault();
            if (query.trim()) void run(async () => setHits(await findMemory(query, uri)));
          }}
        >
          <input
            className="sb-input"
            style={{ width: 200 }}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={`Search in ${uri}`}
            aria-label="Search memory"
          />
          <button className="sb-btn sb-btn-ghost sb-btn-sm" type="submit" aria-label="Search">
            <MagnifyingGlass aria-hidden />
          </button>
        </form>
      </div>

      {hits && (
        <div className="sb-card" style={{ boxShadow: 'none' }}>
          <h3>
            {hits.length} result(s) for “{query}”{' '}
            <button className="sb-btn sb-btn-ghost sb-btn-sm" onClick={() => setHits(null)}>
              Close
            </button>
          </h3>
          <ul className="sb-list">
            {hits.map((h) => (
              <li key={h.uri}>
                <button
                  className="sb-btn sb-btn-ghost sb-btn-sm"
                  onClick={() => run(async () => setEntry(await readMemory(h.uri, 2)))}
                >
                  {h.title}
                </button>
                <span className="sb-quote">{h.snippet}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="sb-grid sb-grid-2">
        <ul className="sb-list">
          {listing?.folders.map((f) => (
            <li key={f.uri}>
              <button
                className="sb-btn sb-btn-ghost sb-btn-sm"
                onClick={() => open(f.uri)}
                style={{ marginRight: 8 }}
              >
                <FolderSimple aria-hidden /> {f.name}
              </button>
              <span className="sb-small sb-muted">{f.abstract}</span>
            </li>
          ))}
          {listing?.entries.map((e) => (
            <li key={e.uri} style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
              <button
                className="sb-btn sb-btn-ghost sb-btn-sm"
                onClick={() => run(async () => setEntry(await readMemory(e.uri, level)))}
              >
                <FileText aria-hidden /> {e.title.slice(0, 48)}
              </button>
              <span className="sb-small sb-muted" style={{ flex: 1 }}>
                {e.abstract}
              </span>
              <button
                className="sb-btn sb-btn-ghost sb-btn-sm"
                aria-label={`Delete ${e.title}`}
                onClick={() => {
                  if (window.confirm(`Delete ${e.uri}?`))
                    void run(async () => {
                      await deleteMemory(e.uri);
                      setListing(await listMemory(uri));
                    });
                }}
              >
                <Trash aria-hidden />
              </button>
            </li>
          ))}
          {listing && listing.folders.length === 0 && listing.entries.length === 0 && (
            <li className="sb-muted">Empty. Import a resume or load the demo above.</li>
          )}
        </ul>
        <div className="sb-card" style={{ boxShadow: 'none' }}>
          {entry ? (
            <>
              <h3 style={{ justifyContent: 'space-between' }}>
                <span>{entry.title}</span>
                <span className="sb-tabs" role="tablist" aria-label="Detail level">
                  {[0, 1, 2].map((l) => (
                    <button
                      key={l}
                      role="tab"
                      aria-selected={level === l}
                      className="sb-tab"
                      style={{ padding: '4px 10px' }}
                      onClick={() => {
                        setLevel(l);
                        void run(async () => setEntry(await readMemory(entry.uri, l)));
                      }}
                    >
                      L{l}
                    </button>
                  ))}
                </span>
              </h3>
              <p className="sb-small sb-muted" style={{ marginTop: 0 }}>
                {entry.uri} · from {entry.source}
              </p>
              <p>{entry.abstract}</p>
              {entry.overview && (
                <ul className="sb-small">
                  {entry.overview.points.map((p) => (
                    <li key={p}>{p}</li>
                  ))}
                </ul>
              )}
              {entry.overview && entry.overview.skills.length > 0 && (
                <p className="sb-small">
                  {entry.overview.skills.map((s) => (
                    <span key={s} className="sb-pill sb-pill-accent" style={{ marginRight: 4 }}>
                      {s}
                    </span>
                  ))}
                </p>
              )}
              {entry.content && (
                <pre className="sb-small" style={{ whiteSpace: 'pre-wrap' }}>
                  {entry.content}
                </pre>
              )}
            </>
          ) : (
            <p className="sb-small sb-muted">
              Pick an entry. L0 is a one-line abstract, L1 the key points and skills, L2 the full
              text.
            </p>
          )}
        </div>
      </div>

      <details>
        <summary className="sb-small">Add an entry by hand</summary>
        <div className="sb-grid" style={{ marginTop: 8 }}>
          <input
            className="sb-input"
            value={newEntry.uri}
            onChange={(e) => setNewEntry({ ...newEntry, uri: e.target.value })}
            aria-label="Entry URI"
          />
          <textarea
            className="sb-textarea"
            style={{ minHeight: 100 }}
            value={newEntry.content}
            onChange={(e) => setNewEntry({ ...newEntry, content: e.target.value })}
            aria-label="Entry content"
            placeholder="e.g. AWS Certified Machine Learning, 2025"
          />
          <button
            className="sb-btn sb-btn-primary"
            style={{ justifySelf: 'start' }}
            disabled={!newEntry.content.trim()}
            onClick={() =>
              run(async () => {
                await writeMemory(newEntry.uri, newEntry.content);
                setNewEntry({ ...newEntry, content: '' });
                setListing(await listMemory(uri));
              })
            }
          >
            Save entry
          </button>
        </div>
      </details>
    </div>
  );
}

export function ProfileSection({ run }: { run: Run }) {
  const [state, setState] = useState<ProfileState | null>(null);
  const [resume, setResume] = useState('');
  const [version, setVersion] = useState(0);
  const [message, setMessage] = useState('');

  const refresh = useCallback(async () => {
    setState(await fetchProfile());
    setVersion((v) => v + 1);
  }, []);

  useEffect(() => {
    void run(refresh);
  }, [run, refresh]);

  return (
    <div className="sb-grid" style={{ marginTop: 24 }}>
      <div className="sb-grid sb-grid-score">
        <section className="sb-card" style={{ textAlign: 'center' }}>
          <Icon3D name="resume" size={80} />
          <h2 style={{ justifyContent: 'center' }}>Profile strength</h2>
          <div style={{ fontSize: 40, fontWeight: 800 }}>{state?.strength.percent ?? 0}%</div>
          <div className="sb-bar-track" style={{ margin: '8px 0 16px' }}>
            <div className="sb-bar-fill" style={{ width: `${state?.strength.percent ?? 0}%` }} />
          </div>
          <ul className="sb-list" style={{ textAlign: 'left' }}>
            {state?.strength.checks.map((c) => (
              <li
                key={c.item}
                className="sb-small"
                style={{ display: 'flex', gap: 8, alignItems: 'center' }}
              >
                {c.done ? <CheckCircle aria-hidden /> : <Circle aria-hidden />}
                <span>
                  {c.item}
                  <span className="sb-visually-hidden">{c.done ? ' (done)' : ' (missing)'}</span>
                </span>
              </li>
            ))}
          </ul>
        </section>
        <section className="sb-card">
          <h2>Build your profile</h2>
          <p className="sb-small sb-muted" style={{ marginTop: 0 }}>
            Import one or more resumes: each role, project and section becomes its own memory entry,
            and every score, fit check and application uses the combined profile.
          </p>
          <textarea
            className="sb-textarea"
            value={resume}
            onChange={(e) => setResume(e.target.value)}
            placeholder="Paste a resume to import"
            aria-label="Resume to import"
          />
          <div
            style={{
              display: 'flex',
              gap: 8,
              flexWrap: 'wrap',
              marginTop: 12,
              alignItems: 'center',
            }}
          >
            <button
              className="sb-btn sb-btn-primary"
              disabled={resume.length < 20}
              onClick={() =>
                run(async () => {
                  const res = await importResumeToProfile(resume);
                  setMessage(`Imported ${res.written.length} entries into your profile.`);
                  setResume('');
                  await refresh();
                })
              }
            >
              Import into profile
            </button>
            <input
              type="file"
              accept=".pdf,.docx,.txt,.md"
              aria-label="Upload a resume to import"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void run(async () => setResume(await fileToText(f)));
              }}
            />
            <button
              className="sb-btn sb-btn-ghost"
              onClick={() => {
                if (
                  window.confirm(
                    'Load the demo profile? It replaces your tracked applications with 3 demo ones.'
                  )
                )
                  void run(async () => {
                    const r = await loadDemo();
                    setMessage(
                      `Demo loaded: ${r.profile_entries} memory entries, ${r.applications} applications.`
                    );
                    await refresh();
                  });
              }}
            >
              Load demo profile
            </button>
          </div>
          {message && (
            <p role="status" className="sb-pill sb-pill-good" style={{ marginTop: 12 }}>
              {message}
            </p>
          )}
        </section>
      </div>

      <section className="sb-card">
        <h2>Job preferences</h2>
        <p className="sb-small sb-muted" style={{ marginTop: 0 }}>
          Used by the fit check: languages, work authorisation, locations and deal-breakers run as
          gates before scoring.
        </p>
        {state && (
          <PreferencesForm
            key={version}
            prefs={state.preferences}
            onSave={(p) =>
              run(async () => {
                await savePreferences(p);
                setMessage('Preferences saved.');
                await refresh();
              })
            }
          />
        )}
      </section>

      <section className="sb-card">
        <h2>
          <Icon3D name="database" size={28} /> Profile memory
        </h2>
        <MemoryBrowser run={run} version={version} />
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 16 }}>
          <button
            className="sb-btn sb-btn-ghost sb-btn-sm"
            onClick={() =>
              run(async () => {
                const data = await exportMemory();
                const url = URL.createObjectURL(
                  new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
                );
                const a = document.createElement('a');
                a.href = url;
                a.download = 'skillbridge-memory.json';
                a.click();
                URL.revokeObjectURL(url);
              })
            }
          >
            Export everything
          </button>
          <label className="sb-btn sb-btn-ghost sb-btn-sm">
            Import export file
            <input
              type="file"
              accept=".json"
              className="sb-visually-hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f)
                  void run(async () => {
                    const r = await importMemory(JSON.parse(await f.text()), false);
                    setMessage(`Imported ${r.imported} entries.`);
                    await refresh();
                  });
              }}
            />
          </label>
          <button
            className="sb-btn sb-btn-ghost sb-btn-sm"
            onClick={() => {
              if (window.confirm('Delete your whole profile memory? This cannot be undone.'))
                void run(async () => {
                  await deleteAllMemory();
                  setMessage('Profile memory deleted.');
                  await refresh();
                });
            }}
          >
            Delete my profile
          </button>
        </div>
      </section>
    </div>
  );
}
