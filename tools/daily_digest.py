#!/usr/bin/env python3
"""Safe Read-Only Daily Pipeline Digest & Sync Parity Auditor for Agentic Career OS.

Strict Safety Invariant:
  - 100% READ-ONLY. Never mutates `job_search_tracker.csv`, application drafts,
    or cloud-synced manifests.
  - Designed for CLI inspection (`python3 tools/daily_digest.py`) or scheduled
    morning briefings.
"""

from __future__ import annotations

import argparse
import csv
import datetime
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_json(path: Path) -> Any:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _parse_iso_date(raw: str) -> Optional[datetime.date]:
    text = (raw or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    return None


def build_digest(
    workspace: Path,
    cloud_sync_dir: Optional[Path] = None,
    tracker_path: Optional[Path] = None,
    stale_days: int = 7,
    today: Optional[datetime.date] = None,
) -> Dict[str, Any]:
    """Compute a strictly read-only summary of drafted applications, verdicts, sync parity, and follow-ups."""
    ref_today = today or datetime.date.today()
    state_dir = workspace / ".career-os"
    if not state_dir.is_dir() and (workspace / ".rolehall").is_dir():
        state_dir = workspace / ".rolehall"

    apps_raw = _load_json(state_dir / "applications.json")
    apps: List[Dict[str, Any]] = apps_raw if isinstance(apps_raw, list) else []

    verdicts: Dict[int, Dict[str, Any]] = {}
    dec_dir = state_dir / "decisions"
    if dec_dir.is_dir():
        for f in sorted(dec_dir.glob("*.json")):
            if f.name.startswith(".") or not f.stem.isdigit():
                continue
            item = _load_json(f)
            if isinstance(item, dict):
                verdicts[int(f.stem)] = item

    counts = {"PASS": 0, "REVISE": 0, "REJECT": 0, "UNREVIEWED": 0}
    ready_to_submit: List[Dict[str, Any]] = []
    needs_revision: List[Dict[str, Any]] = []

    for app in apps:
        aid = int(app.get("id", 0))
        rec = verdicts.get(aid)
        if not rec:
            counts["UNREVIEWED"] += 1
            continue
        verdict = str(rec.get("verdict", "")).upper()
        if verdict in counts:
            counts[verdict] += 1
        if verdict == "PASS" and not rec.get("submittedAt"):
            ready_to_submit.append({
                "id": aid,
                "company": app.get("company", ""),
                "role": app.get("role", ""),
            })
        elif verdict == "REVISE":
            needs_revision.append({
                "id": aid,
                "company": app.get("company", ""),
                "role": app.get("role", ""),
                "feedback": rec.get("feedback", ""),
            })

    # Optional cloud mirror parity check
    cloud_status: Dict[str, Any] = {"configured": cloud_sync_dir is not None, "available": False}
    if cloud_sync_dir is not None and cloud_sync_dir.is_dir():
        cloud_apps = _load_json(cloud_sync_dir / "applications.json")
        cloud_count = len(cloud_apps) if isinstance(cloud_apps, list) else 0
        cloud_status = {
            "configured": True,
            "available": True,
            "applicationsCount": cloud_count,
            "inSync": cloud_count == len(apps),
        }

    # Tracker stale follow-up check (read-only)
    resolved_tracker = tracker_path or (workspace / "job_search_tracker.csv")
    submitted_total = 0
    stale_followups: List[Dict[str, Any]] = []
    if resolved_tracker.is_file():
        with open(resolved_tracker, "r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                submitted_total += 1
                st = (row.get("status") or "").strip().lower()
                if st in ("applied", "submitted", "in review"):
                    dt = _parse_iso_date(row.get("date", ""))
                    if dt is not None:
                        age = (ref_today - dt).days
                        if age >= stale_days:
                            stale_followups.append({
                                "company": row.get("company", ""),
                                "role": row.get("role", ""),
                                "date": row.get("date", ""),
                                "daysSinceApplied": age,
                            })

    return {
        "generatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"),
        "readOnly": True,
        "workspace": str(workspace),
        "totalDraftedDossiers": len(apps),
        "verdictCounts": counts,
        "readyToSubmit": ready_to_submit,
        "needsRevision": needs_revision,
        "cloudSync": cloud_status,
        "tracker": {
            "exists": resolved_tracker.is_file(),
            "totalSubmitted": submitted_total,
            "staleFollowUps": stale_followups,
        },
    }


def format_markdown(digest: Dict[str, Any]) -> str:
    vc = digest["verdictCounts"]
    tr = digest["tracker"]
    cs = digest["cloudSync"]
    lines = [
        "# Agentic Career OS — Daily Read-Only Digest",
        f"- **Generated:** {digest['generatedAt']}",
        f"- **Drafted Dossiers:** {digest['totalDraftedDossiers']} "
        f"(PASS={vc['PASS']}, REVISE={vc['REVISE']}, REJECT={vc['REJECT']}, UNREVIEWED={vc['UNREVIEWED']})",
        f"- **Confirmed Submissions:** {tr['totalSubmitted']}",
    ]
    if cs.get("available"):
        lines.append(f"- **Cloud Sync Parity:** {'IN SYNC' if cs.get('inSync') else 'DRIFT DETECTED'} ({cs.get('applicationsCount', 0)} mirrored)")
    if digest["readyToSubmit"]:
        lines.append("\n## Approved & Ready for Manual Submission")
        for r in digest["readyToSubmit"]:
            lines.append(f"- #{r['id']} **{r['company']}** — {r['role']}")
    if tr["staleFollowUps"]:
        lines.append("\n## Stale Follow-Up Reminders")
        for s in tr["staleFollowUps"]:
            lines.append(f"- **{s['company']}** ({s['role']}) — applied {s['date']} ({s['daysSinceApplied']} days ago)")
    return "\n".join(lines) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only daily pipeline digest for Agentic Career OS.")
    parser.add_argument("--workspace", default=os.getenv("CAREER_OS_HOME", str(REPO_ROOT)))
    parser.add_argument("--cloud-dir", default=None, help="Optional cloud-synced manifest directory")
    parser.add_argument("--stale-days", type=int, default=7)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    result = build_digest(
        workspace=Path(args.workspace).expanduser().resolve(),
        cloud_sync_dir=Path(args.cloud_dir).expanduser().resolve() if args.cloud_dir else None,
        stale_days=args.stale_days,
    )
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(format_markdown(result), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
