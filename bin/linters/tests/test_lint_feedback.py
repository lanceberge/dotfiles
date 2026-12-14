"""End-to-end agent output, including the optional repo policy."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest


BIN = Path(__file__).resolve().parents[2]


def warning(start, end, path="demo.go", **fields):
    return dict(path=path, line=start, end_line=end, rule="cyclomatic", severity="warning",
                message="Maximum complexity is 21.", suggestion="Split the branches.", **fields)


class Feedback(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def feedback(self, rows, *args, extra=None, code=0):
        jobs = {"cyclomatic": {"status": "ok", "findings": rows}, **(extra or {})}
        report = {"jobs": jobs, "status": "error" if code else "ok"}
        result = subprocess.run([BIN / "lint_feedback", *args], input=json.dumps(report),
                                cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout

    def test_order_grouping_and_deduplication(self):
        rows = [warning(115, 120, value=33), warning(1, 10, value=29), warning(130, 145),
                warning(1, 10), warning(7, 7, "other.go", column=2)]
        expected = ("warn: cyclomatic: Maximum complexity is 21.\n"
                    "demo.go: 1-10, 115-120, 130-145\nother.go: 7:2\n"
                    "suggestion: Split the branches.\n")
        self.assertEqual(self.feedback(rows), expected)
        self.assertEqual(self.feedback(rows[::-1]), expected)

    def test_shared_suggestion_preserves_messages_and_separates_severities(self):
        rows = [warning(1, 1), {**warning(4, 4), "message": "Other diagnostic."},
                {**warning(8, 8), "severity": "error", "suggestion": "Inspect this."}]
        text = self.feedback(rows)
        self.assertEqual(text.count("Split the branches."), 1)
        self.assertIn("Other diagnostic.\ndemo.go: 4", text)
        self.assertIn("error: cyclomatic: Maximum complexity is 21.\ndemo.go: 8", text)

    def test_errors_keep_partial_findings_and_setup_once(self):
        error = {"status": "error", "error": "Missing go", "setup": "pr_lint setup"}
        text = self.feedback([warning(3, 8)], extra={"crap": error, "coverage": error}, code=1)
        self.assertIn("error: coverage,crap: Missing go", text)
        self.assertEqual(text.count("pr_lint setup"), 1)
        self.assertIn("demo.go: 3-8", text)

    def test_no_findings_and_unavailable_are_distinct(self):
        self.assertEqual(self.feedback([]), "lint clean\n")
        result = subprocess.run([BIN / "lint_feedback"], cwd=self.root, capture_output=True,
                                input='{"status":"unavailable","jobs":{}}', text=True, check=True)
        self.assertEqual(result.stdout, "lint unavailable\n")

    def test_incomplete_output_cannot_appear_clean(self):
        for raw in ("", '{"status":"ok","jobs":{"x":{"status":"ok"}}}',
                    '{"status":"error","jobs":{}}'):
            result = subprocess.run([BIN / "lint_feedback"], cwd=self.root, input=raw,
                                    text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")

    def test_missing_diff_never_falls_back_to_every_finding(self):
        result = subprocess.run([BIN / "lint_feedback", "--jj-diff"], cwd=self.root,
                                input='{"status":"ok","jobs":{}}', capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("jj", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_jj_filters_before_grouping_and_keeps_errors(self):
        def jj(*args):
            subprocess.run(["jj", *args], cwd=self.root, check=True, capture_output=True)

        jj("git", "init", "--no-colocate")
        jj("config", "set", "--repo", 'revset-aliases."trunk()"', "base")
        path = "example file.go"
        file = self.root / path
        file.write_text("one\ntwo\nthree\nfour\nfive\nsix\nseven\neight\n")
        jj("bookmark", "set", "base", "-r", "@")
        jj("new", "base")
        file.write_text("one\ntwo\nnew\nfour\nfive\nseven\neight\n")
        rows = [warning(a, b, path) for a, b in [(1, 4), (3, 3), (4, 4), (5, 7), (6, 6)]]
        rows.append(warning(3, 3, "other.go"))
        text = self.feedback(rows, "--jj-diff", code=1,
                             extra={"x": {"status": "error", "error": "failed tool"}})
        self.assertIn("error: x: failed tool", text)
        self.assertIn("example file.go: 1-4, 3, 5-7\n", text)
        self.assertNotIn("other.go", text)


if __name__ == "__main__":
    unittest.main()
