"""Live smoke check for the job-board adapters (manual use only).

    uv run python -m app.careernexus.smoke greenhouse:<board> lever:<site> ashby:<board>

Makes one read-only GET per board to the public API, parses the reply and prints
counts and the first titles. Stores nothing. Exits 1 if any board fails.
"""

import sys

from app.careernexus import job_sources, jobs


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    failed = 0
    with job_sources.make_client() as client:
        for spec in argv:
            provider, _, board = spec.partition(":")
            try:
                found = job_sources.fetch_board(client, provider, board, board)
            except (job_sources.SourceError, ValueError) as exc:
                print(f"FAIL {spec}: {exc}")
                failed += 1
                continue
            statuses = [jobs.verify(j)[0] for j in found]
            print(
                f"OK   {spec}: {len(found)} postings; "
                + ", ".join(f"{s}={statuses.count(s)}" for s in sorted(set(statuses)))
            )
            for j in found[:3]:
                print(f"     - {j.title} | {j.location} | {len(j.description)} chars")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
