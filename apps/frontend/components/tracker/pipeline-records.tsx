'use client';

/**
 * Pipeline records on the Kanban page (added for CareerNexus AI).
 *
 * The Kanban keeps its own table. Applications from agent runs and the
 * SkillBridge tracker live in the CareerNexus store, so this band lists them
 * read-only next to the board and links to the agents page, where they are
 * managed. Nothing here is invented: when the list can't be read, the band
 * stays hidden and the board works as before.
 */

import React, { useEffect, useId, useMemo, useState } from 'react';
import Link from 'next/link';
import { Button, buttonClass } from '@/components/ui/button';
import { useTranslations } from '@/lib/i18n';
import {
  listApplications as listPipelineApplications,
  sameJobKey,
  type CareerApplication,
} from '@/lib/api/careernexus';
import type { Application } from '@/lib/api/tracker';

const STATUS_KEYS = new Set([
  'DISCOVERED',
  'SHORTLISTED',
  'PREPARING',
  'READY_FOR_REVIEW',
  'APPROVED',
  'SUBMITTING',
  'SUBMITTED',
  'SUBMISSION_UNKNOWN',
  'INTERVIEWING',
  'OFFER',
  'HIRED',
  'REJECTED',
  'WITHDRAWN',
]);

export function PipelineRecords({ boardCards }: { boardCards: Application[] }) {
  const { t } = useTranslations();
  const listId = useId();
  const [records, setRecords] = useState<CareerApplication[] | null>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    let live = true;
    listPipelineApplications()
      .then((rows) => {
        if (live) setRecords(rows);
      })
      .catch(() => {
        // The pipeline is optional on this page: without it the board is unchanged.
        if (live) setRecords(null);
      });
    return () => {
      live = false;
    };
  }, []);

  const onBoard = useMemo(
    () => new Set(boardCards.map((c) => sameJobKey(c.company, c.role)).filter(Boolean)),
    [boardCards]
  );

  if (!records || records.length === 0) return null;

  return (
    <section
      aria-label={t('tracker.pipeline.title')}
      className="shrink-0 border-b border-ink bg-paper px-6 py-3 md:px-8"
    >
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <h2 className="font-mono text-xs font-bold uppercase tracking-wide text-ink">
          {t('tracker.pipeline.title')}
        </h2>
        <p className="text-sm text-ink-soft">
          {t('tracker.pipeline.summary', { count: records.length })}
        </p>
        <div className="ml-auto flex flex-wrap items-center gap-3">
          <Button
            type="button"
            variant="outline"
            size="sm"
            aria-expanded={open}
            aria-controls={listId}
            onClick={() => setOpen((v) => !v)}
          >
            {open ? t('tracker.pipeline.hide') : t('tracker.pipeline.show')}
          </Button>
          <Link href="/agents" className={buttonClass({ variant: 'outline', size: 'sm' })}>
            {t('tracker.pipeline.open')}
          </Link>
        </div>
      </div>
      {open && (
        <ul
          id={listId}
          className="mt-3 max-h-48 overflow-y-auto border border-ink bg-white shadow-sw-nested"
        >
          {records.map((r) => (
            <li
              key={r.id}
              className="flex items-center justify-between gap-4 border-b border-ink px-3 py-2 last:border-b-0"
            >
              <span className="text-sm text-ink">
                <strong>{r.job_title || t('tracker.pipeline.untitled')}</strong>
                {r.company && <span className="text-ink-soft"> · {r.company}</span>}
                {onBoard.has(sameJobKey(r.company, r.job_title)) && (
                  <span className="text-ink-soft"> · {t('tracker.pipeline.alsoOnBoard')}</span>
                )}
              </span>
              <span className="shrink-0 font-mono text-xs uppercase tracking-wide text-ink-soft">
                {STATUS_KEYS.has(r.status)
                  ? t(`tracker.pipeline.status.${r.status}`)
                  : r.status.replace(/_/g, ' ').toLowerCase()}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
