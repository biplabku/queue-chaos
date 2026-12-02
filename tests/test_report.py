import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPORT = Path(__file__).resolve().parents[1] / "report.py"


class ReportTests(unittest.TestCase):
    def test_csv_matches_default_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            results = root / "results"
            results.mkdir()
            run = {
                "checker_version": "0.3",
                "config": {"adapter": "adapters/my,queue/adapter", "backend": "redis",
                           "fault": "kill", "supervise": True},
                "result": {"jobs": 4, "lost": [1]},
                "faults_injected": 2,
                "worker_exits": [1],
            }
            (results / "run.json").write_text(json.dumps(run), encoding="utf-8")
            env = dict(os.environ, CHECKER_VERSION="0.3", PYTHONIOENCODING="utf-8")
            cmd = [sys.executable, str(REPORT)]
            markdown = subprocess.check_output(cmd, cwd=root, env=env)
            with_csv = subprocess.check_output(cmd + ["results", "--csv", "report.csv"], cwd=root, env=env)
            self.assertEqual(with_csv, markdown)
            self.assertIn("| 25.0% [4.6–69.9] | 0 |", markdown.decode("utf-8"))
            with (root / "report.csv").open(encoding="utf-8", newline="") as handle:
                header, row = csv.reader(handle)

        base = ["queue", "backend", "mode", "fault", "runs", "faults/run", "jobs"]
        classes = ["lost", "concurrent", "dup_complete", "dup_unexplained", "lease_overlap", "redelivered"]
        expected = base + [name + suffix for name in classes for suffix in ("", "_low", "_high")]
        self.assertEqual(header, expected + ["worker_exits"])
        self.assertEqual(row[:10], ["my,queue", "redis", "-", "kill (supervised)", "1", "2.0",
                                    "4", "25.0", "4.6", "69.9"])
        self.assertEqual(row[10:13], ["0.0", "0.0", "49.0"])
        self.assertEqual(row[-1], "1")
