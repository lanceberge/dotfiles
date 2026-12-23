"""Public launcher behavior for project and file lint rules."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


PR_LINT = Path(__file__).resolve().parents[1] / "pr_lint"


class PrLintLauncher(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="pr-lint-test-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_project_without_adapter_reports_unavailable_as_json(self):
        result = subprocess.run(
            [str(PR_LINT), "--json"], cwd=self.root, text=True, capture_output=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "unavailable")

    def run_rules(self, *args, repo="../elsewhere", workdir="."):
        script = """
import runpy, sys
from pathlib import Path
launcher = Path(sys.argv.pop(1))
sys.path.insert(0, str(launcher.parent))
app = runpy.run_path(str(launcher))
record = [sys.executable, "-c", "import sys; print(*sys.argv[1:], file=open('calls', 'a'))"]
on_file, in_repo = app["on_file"], app["in_repo"]
when_file, when_repo = app["when_file"], app["when_repo"]
app["REPO_RULES"].append(when_repo(sys.argv.pop(1), workdir=sys.argv.pop(1), jj_diff=False))
app["RULES"].update({
    "Go": when_file("./go.mod", app["go_linter"], jobs=("lines",)),
    "Emacs Lisp": when_file("*.el", app["elisp_linter"], jobs=["declarations"]),
    "root": on_file("./*.root", *record, "root"),
    "all": on_file("*.txt", *record, "all"),
    "once": in_repo(".", *record, "once"),
    "nested": in_repo(".", on_file("src/*.txt", *record, "nested")),
    "elsewhere": in_repo("../elsewhere", *record, "wrong"),
    "bad": on_file("*.bad", sys.executable, "-c", "import sys; print('problem'); sys.exit(1)"),
})
sys.exit(app["main"]())
"""
        return subprocess.run(
            [
                sys.executable,
                "-c",
                script,
                str(PR_LINT),
                repo,
                workdir,
                "--json",
                *args,
            ],
            cwd=self.root,
            text=True,
            capture_output=True,
        )

    def test_repo_workdir_selects_nested_project_and_reports_paths_from_root(self):
        project = self.root / "nested"
        project.mkdir()
        (project / "go.mod").write_text("module test\n")
        (project / "main.go").write_text("package test\n// nested\n")
        (self.root / "outside.go").write_text("package test\n// outside\n")
        result = self.run_rules("--jobs", "comments,once", repo=".", workdir="nested")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        jobs = json.loads(result.stdout)["jobs"]
        self.assertEqual(
            [item["path"] for item in jobs["comments"]["findings"]], ["nested/main.go"]
        )
        self.assertNotIn("jj_diff", jobs["comments"])
        self.assertEqual((project / "calls").read_text(), "once\n")

    def test_repo_and_file_rules_compose(self):
        (self.root / "src").mkdir()
        (self.root / "a.txt").touch()
        (self.root / "src/b c.txt").touch()
        (self.root / ".gitignore").write_text("ignored.txt")
        (self.root / "ignored.txt").touch()
        result = self.run_rules()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(result.stdout)["jobs"],
            {
                job: {"status": "ok", "findings": [], "jj_diff": True}
                for job in ("all", "once", "nested")
            },
        )
        self.assertEqual(
            (self.root / "calls").read_text().splitlines(),
            [
                f"all {self.root}/a.txt",
                f"all {self.root}/src/b c.txt",
                "once",
                f"nested {self.root}/src/b c.txt",
            ],
        )

    def test_root_glob_does_not_recurse(self):
        (self.root / "nested").mkdir()
        (self.root / "nested/sub.root").touch()
        (self.root / "top.root").touch()
        result = self.run_rules("--jobs", "root")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(
            (self.root / "calls").read_text(), f"root {self.root}/top.root\n"
        )

    def test_rule_jobs_and_diff_scope_in_a_mixed_project(self):
        def jj(*args):
            subprocess.run(
                ["jj", *args], cwd=self.root, capture_output=True, check=True
            )

        jj("git", "init", "--no-colocate")
        jj("config", "set", "--repo", 'revset-aliases."trunk()"', "base")
        (self.root / "go.mod").write_text("module test\n")
        long_file = "package test\n" + "\n" * 500
        (self.root / "old.go").write_text(long_file)
        (self.root / "old.el").write_text(
            '(declare-function example "lib")\n(defun run () (require \'lib))\n'
        )
        jj("bookmark", "set", "base", "-r", "@")
        jj("new", "base")
        (self.root / "new.go").write_text(long_file)

        result = self.run_rules()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        jobs = json.loads(result.stdout)["jobs"]
        self.assertEqual(set(jobs), {"lines", "declarations", "once"})
        self.assertTrue(all(job["jj_diff"] for job in jobs.values()))
        self.assertEqual(
            [item["path"] for item in jobs["lines"]["findings"]], ["new.go", "old.go"]
        )
        self.assertEqual(jobs["declarations"]["findings"][0]["path"], "old.el")
        feedback = subprocess.run(
            [PR_LINT.with_name("lint_feedback")],
            input=result.stdout,
            cwd=self.root,
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertIn("new.go", feedback.stdout)
        self.assertNotIn("old.go", feedback.stdout)
        self.assertNotIn("old.el", feedback.stdout)

        unscoped = self.run_rules(repo=".")
        feedback = subprocess.run(
            [PR_LINT.with_name("lint_feedback")],
            input=unscoped.stdout,
            cwd=self.root,
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertIn("old.go", feedback.stdout)
        self.assertIn("old.el", feedback.stdout)
        feedback = subprocess.run(
            [PR_LINT.with_name("lint_feedback"), "--whole-repo"],
            input=result.stdout,
            cwd=self.root,
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertIn("old.go", feedback.stdout)
        self.assertIn("old.el", feedback.stdout)

    def test_explicit_jobs_override_rule_defaults(self):
        (self.root / "go.mod").write_text("module test\n")
        (self.root / "main.go").write_text("package test\n// note\n")
        result = self.run_rules("--jobs", "comments")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        jobs = json.loads(result.stdout)["jobs"]
        self.assertEqual(list(jobs), ["comments"])
        self.assertEqual(jobs["comments"]["findings"][0]["line"], 2)
        self.assertTrue(jobs["comments"]["jj_diff"])

    def test_same_json_in_single_and_mixed_projects(self):
        (self.root / "go.mod").write_text("module test\n")
        (self.root / "main.go").write_text("package test\n" + "\n" * 500)

        def check(*jobs):
            result = subprocess.run(
                [PR_LINT, "--json", "--jobs", ",".join(jobs)],
                cwd=self.root,
                text=True,
                capture_output=True,
                check=True,
            )
            return result.stdout

        single = check("lines")
        (self.root / "test.el").write_text("(provide 'demo)\n")
        self.assertEqual(check("lines"), single)
        combined = check("lines", "declarations")
        self.assertEqual(combined, check("declarations", "lines"))
        self.assertEqual(
            json.loads(combined)["jobs"]["lines"], json.loads(single)["jobs"]["lines"]
        )
        self.assertEqual(
            json.loads(combined)["jobs"]["declarations"],
            {"status": "ok", "findings": [], "jj_diff": True},
        )

    def test_failed_command_keeps_json_and_respects_job_filter(self):
        (self.root / "file.bad").touch()
        result = self.run_rules("--jobs", "bad")
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "error")
        self.assertEqual(list(report["jobs"]), ["bad"])
        self.assertEqual(report["jobs"]["bad"]["status"], "error")
        self.assertIn("problem", report["jobs"]["bad"]["error"])
        self.assertFalse((self.root / "calls").exists())

    def test_unknown_job_does_not_hide_successful_checks(self):
        result = self.run_rules("--jobs", "once,typo")
        self.assertEqual(result.returncode, 1)
        jobs = json.loads(result.stdout)["jobs"]
        self.assertEqual(
            jobs["once"], {"status": "ok", "findings": [], "jj_diff": True}
        )
        self.assertEqual(jobs["typo"]["status"], "error")


if __name__ == "__main__":
    unittest.main()
