"""Exercise the Go jobs through pr_lint in modules without version control."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


PR_LINT = Path(__file__).resolve().parents[2] / "pr_lint"


def branching_function(name, branches):
    body = "".join(f"    if x == {number} {{ x++ }}\n" for number in range(branches))
    return f"func {name}(x int) int {{\n{body}    return x\n}}\n"


class GoLint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cache = subprocess.check_output(["go", "env", "GOCACHE"], text=True).strip()
        if not os.access(cls.cache, os.W_OK):
            temporary = tempfile.TemporaryDirectory()
            cls.addClassCleanup(temporary.cleanup)
            cls.cache = temporary.name

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "go.mod").write_text("module example.com/test\n\ngo 1.23\n")
        self.main = self.root / "main.go"
        self.main.write_text("package main\n\nfunc value() int { return 1 }\n")
        self.tools = self.root / "tools"
        self.tools.mkdir()
        self.env = {**os.environ, "GOTOOLCHAIN": "local", "GOCACHE": self.cache,
                    "PATH": f"{self.tools}:{os.environ['PATH']}"}

    def tool(self, name, script):
        path = self.tools / name
        path.write_text("#!/bin/sh\n" + script + "\n")
        path.chmod(0o755)

    def lint(self, *args, status=0):
        result = subprocess.run([str(PR_LINT), *args], cwd=self.root, text=True,
                                capture_output=True, env=self.env)
        self.assertEqual(result.returncode, status, result.stderr + result.stdout)
        return result.stdout

    def findings(self, jobs):
        report = json.loads(self.lint("--json", "--jobs", jobs))
        self.assertEqual(report["status"], "ok")
        self.assertEqual(set(report["jobs"]), set(jobs.split(",")))
        return {name: job["findings"] for name, job in report["jobs"].items()}

    def test_comments_use_physical_ranges_and_skip_directives_and_exported_docs(self):
        self.main.write_text(
            "//go:build linux\n\npackage main\n"
            "// Exported returns a value.\nfunc Exported() int { return 1 }\n"
            "//go:noinline\nfunc value() int { return 2 }\n"
            "//line generated.go:97\n/* explain\n   this */\n")
        (self.root / "main_test.go").write_text("package main\n// test note\n")
        rows = self.findings("comments")["comments"]
        self.assertEqual([(r["path"], r["line"]) for r in rows], [("main.go", 9), ("main_test.go", 2)])
        self.assertEqual(rows[0]["end_line"], 10)
        self.assertTrue(rows[0]["suggestion"])

    def test_existing_findings_are_repeatable_and_reflect_uncommitted_edits(self):
        self.main.write_text("package main\n// current note\n")
        (self.root / "a.go").write_text("package main\n// other note\n")
        first = self.lint("--json", "--jobs", "comments")
        self.assertEqual(first, self.lint("--json", "--jobs", "comments", "--fix"))
        report = json.loads(first)
        self.assertEqual([r["path"] for r in report["jobs"]["comments"]["findings"]],
                         ["a.go", "main.go"])
        self.assertFalse((self.root / ".user-local").exists())
        self.main.write_text("package main\n")
        self.assertEqual([r["path"] for r in self.findings("comments")["comments"]], ["a.go"])

    def test_ignored_and_vendored_files_are_skipped_and_only_comments_check_tests(self):
        (self.root / ".gitignore").write_text("ignored.go\n")
        for path in ("ignored.go", "vendor/bad.go", "pkg/testdata/bad.go"):
            file = self.root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("invalid Go")
        (self.root / "main_test.go").write_text(
            "package main\n// note\n" + branching_function("helper", 510))
        jobs = self.findings("comments,cyclomatic,cognitive,lines,halstead")
        self.assertEqual([name for name, rows in jobs.items() if rows], ["comments"])

    def test_complexity_reports_all_methods_at_or_above_the_limit(self):
        self.main.write_text(
            "package main\ntype A struct{}\ntype B struct{}\n"
            + branching_function("(*A) value", 21)
            + branching_function("(B) value", 22)
            + branching_function("below", 20))
        jobs = self.findings("cyclomatic,cognitive")
        rows = jobs["cyclomatic"]
        self.assertEqual([(r["symbol"], r["line"], r["end_line"], r["value"], r["limit"]) for r in rows],
                         [("*A.value", 4, 27, 22, 21), ("B.value", 28, 52, 23, 21)])
        self.assertEqual(rows[0]["message"], rows[1]["message"])
        self.assertEqual([(r["symbol"], r["value"]) for r in jobs["cognitive"]], [("B.value", 22)])

    def test_cognitive_complexity_counts_nesting(self):
        self.main.write_text("package main\nfunc nested(x int) {\n" + "if x > 0 {\n" * 7 + "}\n" * 8)
        jobs = self.findings("cyclomatic,cognitive")
        self.assertEqual(jobs["cyclomatic"], [])
        self.assertEqual(jobs["cognitive"][0]["value"], 28)

    def test_file_jobs_span_the_entire_file_with_no_trailing_newline(self):
        self.main.write_text("package main\nfunc dense(x int) int {\n" + " x += 1\n" * 496 + " return x\n}")
        (self.root / "smaller.go").write_text("package main\n" + "\n" * 498)
        jobs = self.findings("lines,halstead")
        for job, limit in [("lines", 499), ("halstead", 80)]:
            row, = jobs[job]
            self.assertEqual((row["path"], row["line"], row["end_line"]), ("main.go", 1, 500))
            self.assertEqual(row["limit"], limit)
            self.assertGreaterEqual(row["value"], limit)

    def test_real_coverage_distinguishes_methods_and_omits_fully_covered_functions(self):
        package = self.root / "nested"
        package.mkdir()
        (package / "math.go").write_text(
            "package nested\ntype A int\ntype B int\n"
            "func (a *A) value() int {\n return int(*a)\n}\n"
            "func (b B) value() int {\n return int(b)\n}\n"
            "func covered() int { return 1 }\n")
        (package / "math_test.go").write_text(
            'package nested\nimport "testing"\nfunc TestCovered(t *testing.T) { covered() }\n')
        rows = self.findings("coverage")["coverage"]
        self.assertEqual([(r["path"], r["symbol"], r["line"], r["end_line"], r["value"]) for r in rows],
                         [("main.go", "value", 3, 3, 0), ("nested/math.go", "*A.value", 4, 6, 0),
                          ("nested/math.go", "B.value", 7, 9, 0)])

    def test_unrelated_syntax_error_keeps_other_files_and_coverage(self):
        self.main.write_text("package main\n// note\nfunc value() int {\n return 1\n}\n")
        (self.root / "broken.go").write_text("//go:build ignore\n\npackage main\nfunc (\n")
        jobs = json.loads(self.lint("--json", "--jobs", "comments,coverage", status=1))["jobs"]
        self.assertIn("broken.go", jobs["comments"]["error"])
        self.assertEqual(jobs["comments"]["findings"][0]["line"], 2)
        self.assertEqual(jobs["coverage"]["status"], "ok")
        self.assertEqual(jobs["coverage"]["findings"][0]["end_line"], 5)

    def test_default_jobs_capture_external_diagnostics_with_ranges(self):
        self.main.write_text("package main\ntype A int\nfunc (a *A) value() int {\n return int(*a)\n}\n")
        self.tool("go-crap", """printf '%s' '{"entries":[
            {"file":"main.go","line":3,"function":"value","crap":25},
            {"file":"main.go","line":3,"function":"value","crap":24}]}'""")
        self.tool("gremlins", """printf '%s' '{"files":[{"file_name":"main.go","mutations":[
            {"line":4,"column":3,"type":"CONDITIONALS_NEGATION","status":"LIVED"},
            {"line":4,"column":6,"type":"ARITHMETIC_BASE","status":"NOT COVERED"},
            {"line":4,"column":9,"type":"ARITHMETIC_BASE","status":"KILLED"}]}]}'""")
        self.tool("golangci-lint", """printf '%s' '{"Issues":[
            {"FromLinter":"unused","Text":"func value is unused","Pos":{"Filename":"main.go","Line":3,"Column":13}},
            {"FromLinter":"dupl","Text":"duplicate","Pos":{"Filename":"main.go","Line":3},"LineRange":{"From":3,"To":5}}]}'""")
        jobs = json.loads(self.lint("--json"))["jobs"]
        self.assertEqual(set(jobs), {"comments", "cyclomatic", "cognitive", "halstead", "lines",
                                     "coverage", "crap", "mutation", "deadcode"})
        row, = jobs["crap"]["findings"]
        self.assertEqual((row["symbol"], row["line"], row["end_line"], row["value"]), ("*A.value", 3, 5, 25))
        mutants = jobs["mutation"]["findings"]
        self.assertEqual({r["column"] for r in mutants}, {3, 6})
        diagnostics = jobs["deadcode"]["findings"]
        self.assertEqual(len(diagnostics), 2)
        self.assertEqual({r["rule"] for r in diagnostics}, {"unused", "dupl"})
        self.assertTrue(any(r.get("end_line") == 5 for r in diagnostics))
        self.assertTrue(any(r.get("column") == 13 for r in diagnostics))

    def test_failing_and_malformed_tools_do_not_hide_other_jobs(self):
        self.main.write_text("package main\n// note\n")
        self.tool("go-crap", "echo 'tool failed' >&2; exit 7")
        self.tool("gremlins", "echo '{}'")
        report = json.loads(self.lint("--json", "--jobs", "crap,mutation,comments", status=1))
        self.assertEqual(report["status"], "error")
        self.assertIn("tool failed", report["jobs"]["crap"]["error"])
        self.assertIn("gremlins", report["jobs"]["mutation"]["error"])
        self.assertEqual(report["jobs"]["comments"]["findings"][0]["line"], 2)

    def test_incomplete_crap_data_keeps_valid_scores(self):
        self.tool("go-crap", """printf '%s' '{"entries":[
            {"coverage_warning":"missing data"},
            {"file":"main.go","line":3,"function":"value","crap":32}]}'""")
        job = json.loads(self.lint("--json", "--jobs", "crap", status=1))["jobs"]["crap"]
        self.assertIn("missing data", job["error"])
        self.assertEqual(job["findings"][0]["value"], 32)

    def test_missing_tool_names_setup_command(self):
        for command in ("python3", "go", "rg"):
            (self.tools / command).symlink_to(shutil.which(command))
        self.env["PATH"] = str(self.tools)
        report = json.loads(self.lint("--json", "--jobs", "mutation", status=1))
        failure = report["jobs"]["mutation"]
        self.assertIn("gremlins", failure["error"])
        self.assertIn("pr_lint setup", failure["setup"])

    def test_setup_installs_only_the_requested_pinned_tool_once(self):
        for command in ("python3", "chmod", "rg"):
            (self.tools / command).symlink_to(shutil.which(command))
        self.env["PATH"] = str(self.tools)
        self.tool("go", """
            [ "$1" = install ] || exit 1
            echo "$2" >> setup.log
            : > "$GOBIN/gremlins"
            chmod +x "$GOBIN/gremlins"
        """)
        for _ in range(2):
            self.lint("setup", "--jobs", "mutation")
        self.assertTrue((self.root / ".user-local/bin/gremlins").is_file())
        package, = (self.root / "setup.log").read_text().splitlines()
        self.assertRegex(package, r"^github.com/go-gremlins/gremlins/cmd/gremlins@v\d+\.\d+\.\d+$")


if __name__ == "__main__":
    unittest.main()
