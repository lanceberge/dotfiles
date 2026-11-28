"""Public launcher behavior for projects without a lint adapter."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest


PR_LINT = Path(__file__).resolve().parents[2] / "pr_lint"


class PrLintLauncher(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="pr-lint-test-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_project_without_adapter_reports_unavailable_as_json(self):
        result = subprocess.run([str(PR_LINT), "--json"], cwd=self.root,
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "unavailable")

    def test_cleanup_without_adapter_preserves_project_data(self):
        local = self.root / ".user-local"
        local.mkdir()
        existing = local / "go-linter-baseline.json"
        existing.write_text("{}")
        result = subprocess.run([str(PR_LINT), "cleanup"], cwd=self.root,
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(existing.exists())


if __name__ == "__main__":
    unittest.main()
