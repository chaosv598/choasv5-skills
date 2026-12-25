#!/usr/bin/env python3
"""Fetch metadata and Actions logs required by the curated dashboard snapshot.

Run this after adding job ids to RUN_SPECS in build_real_dashboard.py, or when
the dashboard needs a clean rebuild. Missing GitHub job metadata is added to
scripts/real_jobs_meta.json; missing job logs are downloaded to dashboard/logs.
Requires an authenticated `gh` CLI and network access.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DASH_DIR = HERE.parent
META_JSON = HERE / "real_jobs_meta.json"
DEFAULT_LOGS_DIR = DASH_DIR / "logs"
REPO = "vllm-project/vllm-ascend"

sys.path.insert(0, str(HERE))
from build_real_dashboard import RUN_SPECS  # noqa: E402


def gh_bytes(args: list[str], retries: int = 4) -> bytes:
    last = b""
    for attempt in range(retries):
        proc = subprocess.run(
            ["gh", *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout
        last = proc.stderr or proc.stdout
        time.sleep(2 + attempt * 2)
    raise RuntimeError(
        f"gh {' '.join(args)} failed after {retries} attempts: "
        + last.decode("utf-8", errors="replace")[:500]
    )


def gh_json(args: list[str]):
    return json.loads(gh_bytes(args).decode("utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--logs-dir",
        default=str(DEFAULT_LOGS_DIR),
        help=f"directory for job_<id>.log files (default: {DEFAULT_LOGS_DIR})",
    )
    parser.add_argument(
        "--refresh-meta",
        action="store_true",
        help="re-fetch metadata even for job ids already in real_jobs_meta.json",
    )
    parser.add_argument(
        "--refresh-logs",
        action="store_true",
        help="re-download logs even when a non-empty log already exists",
    )
    parser.add_argument(
        "--job-id",
        action="append",
        default=[],
        help="only process this job id (repeatable); default: every RUN_SPECS job",
    )
    args = parser.parse_args()

    logs_dir = Path(args.logs_dir)
    logs_dir.mkdir(parents=True, exist_ok=True)
    meta = json.loads(META_JSON.read_text(encoding="utf-8")) if META_JSON.exists() else {}
    specs = {str(spec["job_id"]): spec for spec in RUN_SPECS}

    if args.job_id:
        requested = [str(job_id) for job_id in args.job_id]
        unknown = [job_id for job_id in requested if job_id not in specs]
        if unknown:
            raise SystemExit(
                "job id(s) not present in RUN_SPECS: " + ", ".join(unknown)
            )
        selected = requested
    else:
        selected = list(specs)

    added_meta = 0
    fetched_logs = 0
    skipped_logs = 0
    failures: list[str] = []
    required_meta = ("run_id", "started_at", "completed_at", "run_url")

    for job_id in selected:
        entry = meta.get(job_id)
        needs_meta = (
            entry is None
            or args.refresh_meta
            or any(key not in entry for key in required_meta)
        )
        if needs_meta:
            try:
                job = gh_json(["api", f"repos/{REPO}/actions/jobs/{job_id}"])
                run = gh_json(
                    ["api", f"repos/{REPO}/actions/runs/{job['run_id']}"]
                )
            except Exception as exc:  # pragma: no cover - network failures
                failures.append(f"metadata {job_id}: {exc}")
                print(f"metadata {job_id}: FAILED ({exc})")
                continue
            meta[job_id] = {
                "job_id": int(job_id),
                "run_id": run["id"],
                "run_attempt": job.get("run_attempt", 1),
                "name": job.get("name"),
                "status": job.get("status"),
                "conclusion": job.get("conclusion"),
                "started_at": job.get("started_at"),
                "completed_at": job.get("completed_at"),
                "html_url": job.get("html_url") or run.get("html_url"),
                "runner_name": job.get("runner_name") or "",
                "run_name": run.get("name"),
                "run_created_at": run.get("created_at"),
                "head_sha": run.get("head_sha"),
                "run_url": run.get("html_url"),
            }
            added_meta += 1
            # Persist each successful addition so an interrupted run leaves a
            # consistent metadata file for the jobs already resolved.
            META_JSON.write_text(
                json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            print(
                f"metadata {job_id}: {meta[job_id]['run_name']} "
                f"{meta[job_id]['conclusion']}"
            )

        log_path = logs_dir / f"job_{job_id}.log"
        if args.refresh_logs or not log_path.exists() or log_path.stat().st_size == 0:
            run_id = (meta.get(job_id) or {}).get("run_id")
            if not run_id:
                failures.append(f"log {job_id}: no run_id metadata")
                print(f"log {job_id}: FAILED (no run_id metadata)")
                continue
            try:
                raw = gh_bytes(
                    [
                        "run",
                        "view",
                        str(run_id),
                        "--repo",
                        REPO,
                        "--job",
                        job_id,
                        "--log",
                    ]
                )
            except Exception as exc:  # pragma: no cover - network failures
                failures.append(f"log {job_id}: {exc}")
                print(f"log {job_id}: FAILED ({exc})")
                continue
            temp = log_path.with_suffix(".log.tmp")
            temp.write_bytes(raw)
            temp.replace(log_path)
            fetched_logs += 1
            print(f"log {job_id}: {len(raw)} bytes")
        else:
            skipped_logs += 1

    print(
        f"done: metadata={len(meta)} (+{added_meta}), "
        f"logs fetched={fetched_logs}, logs present={skipped_logs}"
    )
    if failures:
        print("failures:", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
