import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { PipelineRecords } from '@/components/tracker/pipeline-records';
import { listApplications, sameJobKey, type CareerApplication } from '@/lib/api/careernexus';
import type { Application } from '@/lib/api/tracker';

vi.mock('@/lib/i18n', () => ({
  useTranslations: () => ({
    t: (key: string, params?: Record<string, unknown>) =>
      params ? `${key} ${JSON.stringify(params)}` : key,
  }),
}));

vi.mock('@/lib/api/careernexus', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/api/careernexus')>();
  return { ...actual, listApplications: vi.fn() };
});

function record(over: Partial<CareerApplication>): CareerApplication {
  return {
    id: 'app-1',
    job_id: 'job-1',
    job_title: 'Platform Engineer',
    company: 'Example Shop',
    resume_version_id: null,
    origin: 'nexusflow',
    status: 'READY_FOR_REVIEW',
    history: [],
    created_at: '2026-12-11T10:00:00',
    updated_at: '2026-12-11T10:00:00',
    ...over,
  };
}

function card(over: Partial<Application>): Application {
  return {
    application_id: 'card-1',
    job_id: 'j1',
    resume_id: 'r1',
    master_resume_id: null,
    status: 'saved',
    company: 'Example Shop',
    role: 'Platform Engineer',
    applied_at: null,
    notes: null,
    position: 0,
    created_at: '2026-12-11T10:00:00',
    updated_at: '2026-12-11T10:00:00',
    ...over,
  } as Application;
}

describe('PipelineRecords on the Kanban page', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('stays hidden when the pipeline is empty or cannot be read', async () => {
    vi.mocked(listApplications).mockResolvedValueOnce([]);
    const { container, unmount } = render(<PipelineRecords boardCards={[]} />);
    await waitFor(() => expect(listApplications).toHaveBeenCalledTimes(1));
    expect(container).toBeEmptyDOMElement();
    unmount();

    vi.mocked(listApplications).mockRejectedValueOnce(new Error('offline'));
    const second = render(<PipelineRecords boardCards={[]} />);
    await waitFor(() => expect(listApplications).toHaveBeenCalledTimes(2));
    expect(second.container).toBeEmptyDOMElement();
  });

  it('lists pipeline records read-only, flags ones also on the board, links to Agents', async () => {
    vi.mocked(listApplications).mockResolvedValue([
      record({ id: 'a', status: 'READY_FOR_REVIEW' }),
      record({ id: 'b', job_title: 'SRE', company: 'Example Cloud', status: 'INTERVIEWING' }),
    ]);
    render(<PipelineRecords boardCards={[card({ company: ' example shop ' })]} />);

    expect(await screen.findByText('tracker.pipeline.summary {"count":2}')).toBeInTheDocument();
    const toggle = screen.getByRole('button', { name: 'tracker.pipeline.show' });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('list')).toBeNull();

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    const items = screen.getAllByRole('listitem');
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent('Platform Engineer');
    expect(items[0]).toHaveTextContent('tracker.pipeline.alsoOnBoard');
    expect(items[0]).toHaveTextContent('tracker.pipeline.status.READY_FOR_REVIEW');
    expect(items[1]).not.toHaveTextContent('tracker.pipeline.alsoOnBoard');
    expect(items[1]).toHaveTextContent('tracker.pipeline.status.INTERVIEWING');
    // Read-only: no controls that would change a record.
    expect(screen.getAllByRole('button')).toHaveLength(1);
    expect(screen.getByRole('link', { name: 'tracker.pipeline.open' })).toHaveAttribute(
      'href',
      '/agents'
    );
  });
});

describe('sameJobKey', () => {
  it('folds case and spaces and needs both company and role', () => {
    expect(sameJobKey(' Example  Shop', 'Platform Engineer ')).toBe(
      'example shop|platform engineer'
    );
    expect(sameJobKey('Example Shop', '')).toBeNull();
    expect(sameJobKey(null, 'SRE')).toBeNull();
  });
});
