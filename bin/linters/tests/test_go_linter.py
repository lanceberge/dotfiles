"""Behavior tests for the Go lint entry point in disposable Jujutsu modules."""

import os
import json
import shutil
from pathlib import Path
import subprocess
import tempfile
import unittest


LINTER = Path(__file__).resolve().parents[1] / "go_linter.py"
PR_LINT = Path(__file__).resolve().parents[2] / "pr_lint"


def branching_function(name, branches):
    body = "".join(f"\tif x == {number} {{ x++ }}\n" for number in range(branches))
    return f"func {name}(x int) int {{\n{body}\treturn x\n}}\n"


def nested_function(name, depth):
    starts = "".join("\t" * number + "if x > 0 {\n" for number in range(depth))
    ends = "".join("\t" * number + "}\n" for number in reversed(range(depth)))
    return f"func {name}(x int) int {{\n{starts}{'\t' * depth}x++\n{ends}\treturn x\n}}\n"


class GoLintRepository(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="go-linter-test-")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.run_command("jj", "git", "init", "--no-colocate", str(self.root))
        (self.root / "go.mod").write_text("module example.com/test\n\ngo 1.23\n")
        (self.root / "main.go").write_text("package main\n\nfunc value() int { return 1 }\n")
        (self.root / ".gitignore").write_text(".user-local/\n")
        self.run_command("jj", "bookmark", "set", "master", "-r", "@")
        self.run_command("jj", "new", "master")

    def run_command(self, *args):
        result = subprocess.run(args, cwd=self.root, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        return result.stdout

    def lint(self, *args):
        return subprocess.run(["python3", str(LINTER), "--jobs",
                               "comments,cyclomatic,cognitive", *args], cwd=self.root,
                              text=True, capture_output=True,
                              env={**os.environ, "GOTOOLCHAIN": "local"})

    def test_added_comment_warns_with_location_and_advice(self):
        (self.root / "main.go").write_text(
            "package main\n\n// explain the value\nfunc value() int { return 1 }\n")
        result = self.lint()
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("main.go:3", result.stdout)
        self.assertIn("comment", result.stdout.lower())
        self.assertIn("suggestion:", result.stdout.lower())

    def test_comment_only_on_mainline_is_quiet(self):
        (self.root / "main.go").write_text(
            "package main\n\n// only on mainline\nfunc value() int { return 1 }\n")
        self.run_command("jj", "bookmark", "set", "master", "-r", "@")
        self.run_command("jj", "new", "master")
        (self.root / "main.go").write_text("package main\n\nfunc value() int { return 1 }\n")
        result = self.lint()
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertNotIn("comment:", result.stdout)

    def test_required_directives_and_exported_docs_are_quiet(self):
        (self.root / "main.go").write_text(
            "//go:build linux\n\npackage main\n\n"
            "// Exported returns a value.\nfunc Exported() int { return 1 }\n"
            "//go:noinline\nfunc value() int { return 2 }\n")
        result = self.lint()
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertNotIn("comment:", result.stdout)

    def test_new_function_below_limit_is_quiet(self):
        (self.root / "main.go").write_text(
            "package main\n\n" + branching_function("newFunction", 20))
        result = self.lint()
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout, "")

    def test_new_function_over_limit_warns_without_failing(self):
        (self.root / "main.go").write_text(
            "package main\n\n" + branching_function("newFunction", 21))
        result = self.lint()
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("main.go:3: cyclomatic: 22 (limit < 22; new function)", result.stdout)
        self.assertIn("suggestion:", result.stdout)

    def test_modified_function_warns_only_after_worsening_past_limit(self):
        (self.root / "main.go").write_text(
            "package main\n\n" + branching_function("existing", 20))
        self.run_command("jj", "bookmark", "set", "master", "-r", "@")
        self.run_command("jj", "new", "master")
        (self.root / "main.go").write_text(
            "package main\n\n" + branching_function("existing", 21))
        result = self.lint()
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("main.go:3: cyclomatic: 22 (limit < 22; was 21)", result.stdout)

    def test_modified_method_uses_the_same_baseline_measurement(self):
        def source(branches):
            method = branching_function("method", branches).replace(
                "func method(", "func (*Thing) method(")
            return "package main\n\ntype Thing struct{}\n\n" + method

        (self.root / "main.go").write_text(source(20))
        self.run_command("jj", "bookmark", "set", "master", "-r", "@")
        self.run_command("jj", "new", "master")
        (self.root / "main.go").write_text(source(21))
        result = self.lint()
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("main.go:5: cyclomatic: 22 (limit < 22; was 21)", result.stdout)

    def test_unchanged_old_violation_is_quiet(self):
        old = "package main\n\n" + branching_function("existing", 21)
        (self.root / "main.go").write_text(old)
        self.run_command("jj", "bookmark", "set", "master", "-r", "@")
        self.run_command("jj", "new", "master")
        (self.root / "main.go").write_text(old + "\nfunc another() int { return 1 }\n")
        result = self.lint()
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout, "")

    def test_modified_old_violation_without_worsening_is_quiet(self):
        old = "package main\n\n" + branching_function("existing", 21)
        (self.root / "main.go").write_text(old)
        self.run_command("jj", "bookmark", "set", "master", "-r", "@")
        self.run_command("jj", "new", "master")
        (self.root / "main.go").write_text(old.replace("\treturn x", "\tx += 1\n\treturn x"))
        result = self.lint()
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout, "")

    def test_new_function_over_cognitive_limit_warns(self):
        (self.root / "main.go").write_text(
            "package main\n\n" + nested_function("nested", 7))
        result = self.lint()
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("main.go:3: cognitive: 28 (limit < 22; new function)", result.stdout)

    def test_same_revisions_produce_the_same_ordered_report(self):
        (self.root / "z.go").write_text(
            "package main\n\n// z note\n" + branching_function("last", 21))
        (self.root / "a.go").write_text(
            "package main\n\n// a note\n" + branching_function("first", 21))
        first, second = self.lint(), self.lint()
        self.assertEqual(first.returncode, 0, first.stderr + first.stdout)
        self.assertEqual(first.stdout, second.stdout)
        self.assertLess(first.stdout.index("a.go:3"), first.stdout.index("z.go:3"))

    def test_added_comment_in_go_test_file_warns(self):
        (self.root / "main_test.go").write_text(
            "package main\n\n// test explanation\n")
        result = self.lint()
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("main_test.go:3: comment:", result.stdout)

    def test_file_lines_regression_has_a_named_selectable_job(self):
        (self.root / "main.go").write_text(
            "package main\n" + "\n" * 498 + "func value() int { return 1 }\n")
        result = subprocess.run(["python3", str(LINTER), "--jobs", "lines"],
                                cwd=self.root, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("main.go:500: lines: 500 (limit < 500", result.stdout)
        self.assertNotIn("comment:", result.stdout)

    def test_pr_lint_launcher_forwards_selected_jobs(self):
        result = subprocess.run([str(PR_LINT), "--jobs", "lines"], cwd=self.root,
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_launcher_routes_mixed_jobs_and_merges_findings(self):
        (self.root / "main.go").write_text("package main\n// new note\n")
        package = self.root / "editor"
        package.mkdir()
        (package / "demo.el").touch()
        client = self.root / "emacsclient"
        client.write_text("#!/bin/sh\necho differs\n")
        client.chmod(0o755)
        result = subprocess.run([str(PR_LINT), "--json", "--jobs", "comments,format"],
                                cwd=self.root, text=True, capture_output=True,
                                env={**os.environ, "PATH": f"{self.root}:{os.environ['PATH']}"})
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(set(report["jobs"]), {"comments", "format"})
        self.assertEqual([item["path"] for item in report["warnings"]],
                         ["editor/demo.el", "main.go"])
        self.assertTrue(report["baseline_revision"])

    def test_cleanup_removes_only_baseline_cache(self):
        local = self.root / ".user-local"
        local.mkdir()
        baseline = local / "go-linter-baseline.json"
        baseline.write_text("{}")
        other = local / "keep.json"
        other.write_text("{}")
        result = subprocess.run([str(PR_LINT), "cleanup"], cwd=self.root,
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(baseline.exists())
        self.assertTrue(other.exists())

    def test_baseline_cache_tracks_mainline_revision(self):
        first = self.lint()
        self.assertEqual(first.returncode, 0, first.stderr + first.stdout)
        cache = self.root / ".user-local" / "go-linter-baseline.json"
        self.assertTrue(cache.is_file())
        initial = json.loads(cache.read_text())
        self.run_command("jj", "bookmark", "set", "master", "-r", "@")
        self.run_command("jj", "new", "master")
        second = self.lint()
        self.assertEqual(second.returncode, 0, second.stderr + second.stdout)
        refreshed = json.loads(cache.read_text())
        self.assertNotEqual(initial["key"]["revision"], refreshed["key"]["revision"])

    def test_test_only_edit_reports_coverage_decline_and_cleans_workspace(self):
        (self.root / "main_test.go").write_text(
            "package main\nimport \"testing\"\n"
            "func TestValue(t *testing.T) { if value() != 1 { t.Fatal(\"bad\") } }\n")
        self.run_command("jj", "bookmark", "set", "master", "-r", "@")
        self.run_command("jj", "new", "master")
        (self.root / "main_test.go").unlink()
        tools = self.root / "tools"
        tools.mkdir()
        stub = tools / "go"
        stub.write_text(
            "#!/bin/sh\n"
            "if [ \"$1\" = test ]; then exit 0; fi\n"
            "if [ \"$1\" = tool ]; then\n"
            "  if [ -f main_test.go ]; then percent=100.0; else percent=0.0; fi\n"
            "  printf 'example.com/test/main.go:3: value %s%%\\n' \"$percent\"\n"
            "  exit 0\n"
            "fi\n"
            f"exec {shutil.which('go')} \"$@\"\n")
        stub.chmod(0o755)
        result = subprocess.run(["python3", str(LINTER), "--jobs", "coverage"],
                                cwd=self.root, text=True, capture_output=True,
                                env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"})
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("main.go:3: coverage:", result.stdout)
        self.assertEqual(len(self.run_command("jj", "workspace", "list").splitlines()), 1)

    def test_multiple_coverage_declines_are_reported_in_one_run(self):
        (self.root / "main.go").write_text(
            "package main\n\nfunc value() int { return 1 }\n"
            "func other() int { return 2 }\n")
        (self.root / "main_test.go").write_text(
            "package main\nimport \"testing\"\n"
            "func TestValues(t *testing.T) { value(); other() }\n")
        self.run_command("jj", "bookmark", "set", "master", "-r", "@")
        self.run_command("jj", "new", "master")
        (self.root / "main_test.go").unlink()
        tools = self.root / "tools"
        tools.mkdir()
        stub = tools / "go"
        stub.write_text(
            "#!/bin/sh\n"
            "if [ \"$1\" = test ]; then exit 0; fi\n"
            "if [ \"$1\" = tool ]; then\n"
            "  if [ -f main_test.go ]; then percent=100.0; else percent=0.0; fi\n"
            "  printf 'example.com/test/main.go:3: value %s%%\\n' \"$percent\"\n"
            "  printf 'example.com/test/main.go:4: other %s%%\\n' \"$percent\"\n"
            "  exit 0\n"
            "fi\n"
            f"exec {shutil.which('go')} \"$@\"\n")
        stub.chmod(0o755)
        result = subprocess.run(["python3", str(LINTER), "--jobs", "coverage"],
                                cwd=self.root, text=True, capture_output=True,
                                env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"})
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("main.go:3: coverage: 0%", result.stdout)
        self.assertIn("main.go:4: coverage: 0%", result.stdout)

    def test_new_uncovered_function_warns_against_full_coverage_target(self):
        (self.root / "main.go").write_text(
            "package main\n\nfunc value() int { return 1 }\nfunc uncovered() int { return 2 }\n")
        tools = self.root / "tools"
        tools.mkdir()
        stub = tools / "go"
        stub.write_text(
            "#!/bin/sh\n"
            "if [ \"$1\" = test ]; then exit 0; fi\n"
            "if [ \"$1\" = tool ]; then\n"
            " printf 'example.com/test/main.go:3: value 100.0%%\\n'\n"
            " if grep -q 'func uncovered' main.go; then printf 'example.com/test/main.go:4: uncovered 0.0%%\\n'; fi\n"
            " exit 0\n"
            "fi\n"
            f"exec {shutil.which('go')} \"$@\"\n")
        stub.chmod(0o755)
        result = subprocess.run(["python3", str(LINTER), "--jobs", "coverage"],
                                cwd=self.root, text=True, capture_output=True,
                                env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"})
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("main.go:4: coverage: 0%", result.stdout)

    def test_halstead_difficulty_regression_warns_for_changed_file(self):
        source = "package main\nfunc value() int { return 1 }\n"
        source += "func dense(a int) int {\n x := 0\n" + " x += a\n" * 180 + " return x\n}\n"
        (self.root / "main.go").write_text(source)
        result = subprocess.run(["python3", str(LINTER), "--jobs", "halstead"],
                                cwd=self.root, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("main.go:", result.stdout)
        self.assertIn("halstead:", result.stdout)
        self.assertIn("limit < 80", result.stdout)

    def test_missing_optional_tool_reports_exact_setup_command(self):
        result = subprocess.run(["python3", str(LINTER), "--jobs", "mutation"],
                                cwd=self.root, text=True, capture_output=True,
                                env={**os.environ, "PATH": "/usr/bin:/bin"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("gremlins", result.stderr)
        self.assertIn(f"{PR_LINT} setup", result.stderr)

    def test_setup_installs_missing_tools_locally_and_can_be_repeated(self):
        tools = self.root / "tools"
        tools.mkdir()
        stub = tools / "go"
        stub.write_text(
            "#!/bin/sh\n"
            "case \"$1\" in\n"
            "  install) echo \"$2\" >> setup.log; name=${2##*/}; name=${name%@*}; touch \"$GOBIN/$name\";;\n"
            "  *) exit 0;;\n"
            "esac\n")
        stub.chmod(0o755)
        env = {**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"}
        for _ in range(2):
            result = subprocess.run(["python3", str(LINTER), "setup"], cwd=self.root,
                                    text=True, capture_output=True, env=env)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(len((self.root / "setup.log").read_text().splitlines()), 3)
        self.assertTrue((self.root / ".user-local/bin/gremlins").is_file())

    def test_crap_job_normalizes_structured_tool_regression(self):
        tools = self.root / "tools"
        tools.mkdir()
        stub = tools / "go-crap"
        stub.write_text(
            "#!/bin/sh\n"
            "if grep -q 'return 2' main.go; then score=26; else score=20; fi\n"
            "printf '{\"entries\":[{\"file\":\"main.go\",\"line\":3,\"function\":\"value\",\"crap\":%s}]}' \"$score\"\n")
        stub.chmod(0o755)
        (self.root / "main.go").write_text("package main\n\nfunc value() int { return 2 }\n")
        result = subprocess.run(["python3", str(LINTER), "--jobs", "crap"],
                                cwd=self.root, text=True, capture_output=True,
                                env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"})
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("main.go:3: crap: 26", result.stdout)
        self.assertIn("was 20", result.stdout)

    def test_mutation_job_reports_new_survivor_from_json(self):
        tools = self.root / "tools"
        tools.mkdir()
        stub = tools / "gremlins"
        stub.write_text(
            "#!/bin/sh\n"
            "while [ $# -gt 0 ]; do if [ \"$1\" = --output ]; then target=$2; break; fi; shift; done\n"
            "if grep -q 'return 2' main.go; then\n"
            "  printf '{\"files\":[{\"file_name\":\"main.go\",\"mutations\":[{\"line\":3,\"type\":\"CONDITIONALS_NEGATION\",\"status\":\"LIVED\"}]}]}' > \"$target\"\n"
            "else printf '{\"files\":[]}' > \"$target\"; fi\n")
        stub.chmod(0o755)
        (self.root / "main.go").write_text("package main\n\nfunc value() int { return 2 }\n")
        result = subprocess.run(["python3", str(LINTER), "--jobs", "mutation"],
                                cwd=self.root, text=True, capture_output=True,
                                env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"})
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("main.go:3: mutation: LIVED CONDITIONALS_NEGATION", result.stdout)

    def test_new_unused_diagnostic_in_untouched_file_warns(self):
        (self.root / "main.go").write_text("package main\n\nfunc value() int { return helper() }\n")
        (self.root / "helper.go").write_text("package main\n\nfunc helper() int { return 1 }\n")
        self.run_command("jj", "bookmark", "set", "master", "-r", "@")
        self.run_command("jj", "new", "master")
        (self.root / "main.go").write_text("package main\n\nfunc value() int { return 1 }\n")
        tools = self.root / "tools"
        tools.mkdir()
        stub = tools / "golangci-lint"
        stub.write_text(
            "#!/bin/sh\n"
            "for arg in \"$@\"; do case \"$arg\" in --output.json.path=*) target=${arg#*=};; esac; done\n"
            "if grep -q 'return 1' main.go; then\n"
            " printf '{\"Issues\":[{\"FromLinter\":\"unused\",\"Text\":\"func helper is unused\",\"Pos\":{\"Filename\":\"helper.go\",\"Line\":3}}]}' > \"$target\"\n"
            "else printf '{\"Issues\":[]}' > \"$target\"; fi\n")
        stub.chmod(0o755)
        result = subprocess.run(["python3", str(LINTER), "--jobs", "deadcode"],
                                cwd=self.root, text=True, capture_output=True,
                                env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"})
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("helper.go:3: deadcode: unused: func helper is unused", result.stdout)

    def test_existing_diagnostic_stays_quiet_after_line_shift(self):
        (self.root / "helper.go").write_text("package main\n\nfunc helper() int { return 1 }\n")
        self.run_command("jj", "bookmark", "set", "master", "-r", "@")
        self.run_command("jj", "new", "master")
        (self.root / "helper.go").write_text("package main\n\n\nfunc helper() int { return 1 }\n")
        tools = self.root / "tools"
        tools.mkdir()
        stub = tools / "golangci-lint"
        stub.write_text(
            "#!/bin/sh\nfor arg in \"$@\"; do case \"$arg\" in --output.json.path=*) target=${arg#*=};; esac; done\n"
            "line=$(grep -n 'func helper' helper.go | cut -d: -f1)\n"
            "printf '{\"Issues\":[{\"FromLinter\":\"unused\",\"Text\":\"func helper is unused\",\"Pos\":{\"Filename\":\"helper.go\",\"Line\":%s}}]}' \"$line\" > \"$target\"\n")
        stub.chmod(0o755)
        result = subprocess.run(["python3", str(LINTER), "--jobs", "deadcode"],
                                cwd=self.root, text=True, capture_output=True,
                                env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"})
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout, "")

    def test_json_report_names_selected_jobs_and_normalizes_measurements(self):
        result = subprocess.run(["python3", str(LINTER), "--jobs", "lines,halstead",
                                 "--json"], cwd=self.root, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        report = json.loads(result.stdout)
        self.assertEqual(set(report["jobs"]), {"lines", "halstead"})
        self.assertEqual(report["jobs"]["lines"][0]["path"], "main.go")
        self.assertIn("difficulty", report["jobs"]["halstead"][0])
        self.assertEqual(report["warnings"], [])

    def test_default_run_executes_every_named_job_with_normalized_json(self):
        tools = self.root / "tools"
        tools.mkdir()
        go = tools / "go"
        go.write_text(
            "#!/bin/sh\n"
            "if [ \"$1\" = test ]; then exit 0; fi\n"
            "if [ \"$1\" = tool ]; then printf 'example.com/test/main.go:3: value 100.0%%\\n'; exit 0; fi\n"
            f"exec {shutil.which('go')} \"$@\"\n")
        crap = tools / "go-crap"
        crap.write_text("#!/bin/sh\nprintf '{\"entries\":[]}'\n")
        gremlins = tools / "gremlins"
        gremlins.write_text(
            "#!/bin/sh\nwhile [ $# -gt 0 ]; do if [ \"$1\" = --output ]; then printf '{\"files\":[]}' > \"$2\"; exit 0; fi; shift; done\nexit 1\n")
        deadcode = tools / "golangci-lint"
        deadcode.write_text(
            "#!/bin/sh\nfor arg in \"$@\"; do case \"$arg\" in --output.json.path=*) printf '{\"Issues\":[]}' > \"${arg#*=}\";; esac; done\n")
        for stub in (go, crap, gremlins, deadcode):
            stub.chmod(0o755)
        result = subprocess.run(["python3", str(LINTER), "--json"], cwd=self.root,
                                text=True, capture_output=True,
                                env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"})
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        report = json.loads(result.stdout)
        self.assertEqual(set(report["jobs"]), {
            "comments", "cyclomatic", "cognitive", "halstead", "lines",
            "coverage", "crap", "mutation", "deadcode"})
        self.assertEqual(len(self.run_command("jj", "workspace", "list").splitlines()), 1)

    def test_expensive_baseline_is_reused_then_invalidated_by_tool_change(self):
        tools = self.root / "tools"
        tools.mkdir()
        stub = tools / "go-crap"
        stub.write_text(
            "#!/bin/sh\necho \"$PWD\" >> \"$GO_LINTER_TEST_LOG\"\n"
            "printf '{\"entries\":[]}'\n")
        stub.chmod(0o755)
        log = self.root / "invocations.log"
        env = {**os.environ, "PATH": f"{tools}:{os.environ['PATH']}",
               "GO_LINTER_TEST_LOG": str(log)}
        for _ in range(2):
            result = subprocess.run(["python3", str(LINTER), "--jobs", "crap"],
                                    cwd=self.root, text=True, capture_output=True, env=env)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(sum("go-linter-baseline-" in row for row in log.read_text().splitlines()), 1)
        old_stat = stub.stat()
        os.utime(stub, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns + 1_000_000_000))
        result = subprocess.run(["python3", str(LINTER), "--jobs", "crap"],
                                cwd=self.root, text=True, capture_output=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(sum("go-linter-baseline-" in row for row in log.read_text().splitlines()), 2)

    def test_tool_execution_failure_is_fatal_and_cleans_baseline_workspace(self):
        tools = self.root / "tools"
        tools.mkdir()
        stub = tools / "go-crap"
        stub.write_text("#!/bin/sh\necho 'tool failed' >&2\nexit 7\n")
        stub.chmod(0o755)
        result = subprocess.run(["python3", str(LINTER), "--jobs", "crap"],
                                cwd=self.root, text=True, capture_output=True,
                                env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("tool failed", result.stderr)
        self.assertEqual(len(self.run_command("jj", "workspace", "list").splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
