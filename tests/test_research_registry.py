import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from balanced_smc.research_registry import preflight, finish


class ResearchRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / "runs.sqlite3"
        self.manifest = self.root / "manifest.json"
        self.manifest.write_text(json.dumps({
            "strategy": "unit-test",
            "code_commit": "abc123",
            "market": "crypto_spot",
            "symbol": "BTCUSDT",
            "timeframe": "M15",
            "data_source": "fixture",
            "dataset_id": "sha256:fixture",
            "date_start": "1",
            "date_end": "2",
            "parameters": {"threshold": 80},
            "costs": {"fee_bps": 5},
            "protocol": "test-v1",
            "engine_version": "engine-v1",
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def run_preflight(self, *args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = preflight(self.manifest, self.db, *args)
        return code, json.loads(output.getvalue())

    def test_completed_fingerprint_is_reused(self):
        code, first = self.run_preflight()
        self.assertEqual(code, 0)
        self.assertEqual(first["decision"], "RUN_NEW")
        self.assertEqual(finish(self.db, first["experiment_id"], "COMPLETED",
                                "report.json", None), 0)
        code, second = self.run_preflight()
        self.assertEqual(code, 0)
        self.assertEqual(second["decision"], "REUSE")
        self.assertEqual(second["experiment_id"], first["experiment_id"])

    def test_identical_running_job_is_blocked(self):
        code, first = self.run_preflight()
        self.assertEqual(code, 0)
        code, second = self.run_preflight()
        self.assertEqual(code, 3)
        self.assertEqual(second["decision"], "BLOCK_DUPLICATE_RUNNING")
        self.assertEqual(second["experiment_id"], first["experiment_id"])

    def test_failed_job_requires_documented_fix_before_retry(self):
        code, first = self.run_preflight()
        self.assertEqual(code, 0)
        self.assertEqual(finish(self.db, first["experiment_id"], "FAILED",
                                None, "fixture failure"), 0)
        code, blocked = self.run_preflight()
        self.assertEqual(code, 4)
        self.assertEqual(blocked["decision"], "BLOCK_FAILED_RETRY")
        code, retry = self.run_preflight(True, "Corrected fixture parser")
        self.assertEqual(code, 0)
        self.assertEqual(retry["decision"], "RUN_NEW")
        self.assertNotEqual(retry["experiment_id"], first["experiment_id"])


if __name__ == "__main__":
    unittest.main()
