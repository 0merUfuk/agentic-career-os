#!/usr/bin/env python3
"""Unit tests for tools/daily_digest.py (strictly read-only pipeline digest)."""

from __future__ import annotations

import datetime
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))

import daily_digest  # noqa: E402


class TestDailyDigest(unittest.TestCase):
    def test_read_only_digest_verdicts_sync_and_stale_followups(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            ws = root / "ws"
            cloud = root / "cloud"
            (ws / ".career-os" / "decisions").mkdir(parents=True)
            cloud.mkdir(parents=True)

            apps = [
                {"id": 1, "company": "AcmeAI", "role": "Staff AI Engineer"},
                {"id": 2, "company": "ExampleCo", "role": "Distributed Systems Engineer"},
            ]
            (ws / ".career-os" / "applications.json").write_text(json.dumps(apps), encoding="utf-8")
            (cloud / "applications.json").write_text(json.dumps(apps), encoding="utf-8")
            (ws / ".career-os" / "decisions" / "1.json").write_text(
                json.dumps({"verdict": "PASS", "feedback": ""}),
                encoding="utf-8",
            )
            tracker = ws / "job_search_tracker.csv"
            tracker.write_text(
                "date,company,sector,role,role_type,channel,status,contact_person,fit_rating,notes,cv_file,cover_letter_file,source,deadline\n"
                "2026-11-01,PriorCorp,AI,Engineer,Full-time,Direct,applied,,Strong,,cv.pdf,cl.pdf,web,\n",
                encoding="utf-8",
            )
            before = tracker.read_bytes()

            digest = daily_digest.build_digest(
                workspace=ws,
                cloud_sync_dir=cloud,
                tracker_path=tracker,
                stale_days=7,
                today=datetime.date(2026, 11, 20),
            )
            self.assertTrue(digest["readOnly"])
            self.assertEqual(digest["totalDraftedDossiers"], 2)
            self.assertEqual(digest["verdictCounts"]["PASS"], 1)
            self.assertEqual(digest["verdictCounts"]["UNREVIEWED"], 1)
            self.assertTrue(digest["cloudSync"]["inSync"])
            self.assertEqual(len(digest["tracker"]["staleFollowUps"]), 1)
            self.assertEqual(digest["tracker"]["staleFollowUps"][0]["company"], "PriorCorp")
            md = daily_digest.format_markdown(digest)
            self.assertIn("AcmeAI", md)
            self.assertIn("PriorCorp", md)
            self.assertEqual(tracker.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
