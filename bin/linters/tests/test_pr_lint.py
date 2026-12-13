"""Public launcher behavior for project and file lint rules."""

import json
from pathlib import Path
import subprocess
import sys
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


    def run_rules(self, *args):
        script = """
import runpy, sys
from pathlib import Path
launcher = Path(sys.argv.pop(1))
sys.path.insert(0, str(launcher.parent))
app = runpy.run_path(str(launcher))
record = [sys.executable, "-c", "import sys; print(*sys.argv[1:], file=open('calls', 'a'))"]
on_file, in_repo = app["on_file"], app["in_repo"]
app["RULES"].update({
    "all": on_file("*.txt", *record, "all"),
    "once": in_repo(".", *record, "once"),
    "nested": in_repo(".", on_file("src/*.txt", *record, "nested")),
    "elsewhere": in_repo("../elsewhere", *record, "wrong"),
    "bad": on_file("*.bad", sys.executable, "-c", "import sys; print('problem'); sys.exit(1)"),
})
sys.exit(app["main"]())
"""
        return subprocess.run([sys.executable, "-c", script, str(PR_LINT), "--json", *args],
                              cwd=self.root, text=True, capture_output=True)

    def test_repo_and_file_rules_compose(self):
        (self.root / "src").mkdir()
        (self.root / "a.txt").touch()
        (self.root / "src/b c.txt").touch()
        (self.root / ".gitignore").write_text("ignored.txt")
        (self.root / "ignored.txt").touch()
        result = self.run_rules()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["jobs"], {"all": 0, "once": 0, "nested": 0})
        self.assertEqual((self.root / "calls").read_text().splitlines(), [
            f"all {self.root}/a.txt", f"all {self.root}/src/b c.txt",
            "once", f"nested {self.root}/src/b c.txt"])

    def test_failed_command_keeps_json_and_respects_job_filter(self):
        (self.root / "file.bad").touch()
        result = self.run_rules("--jobs", "bad")
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertEqual(report["jobs"], {"bad": 1})
        self.assertIn("problem", report["errors"][0])
        self.assertFalse((self.root / "calls").exists())


if __name__ == "__main__":
    unittest.main()
