"""Emacs Lisp lint behavior through the public launcher."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


PR_LINT = Path(__file__).resolve().parents[2] / "pr_lint"


class ElispLintLauncher(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="pr-lint-test-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def lint(self, *args, formatter_script="exit 99"):
        client = self.root / "emacsclient"
        client.write_text("#!/bin/sh\n"
                          'case "$2" in *+agent-lisp-apheleia-file*) '
                          + formatter_script + "; exit;; esac\n"
                          'PATH="$PR_LINT_TEST_PATH" exec emacsclient "$@"\n')
        client.chmod(0o755)
        env = {**os.environ, "PR_LINT_TEST_PATH": os.environ["PATH"],
               "PATH": str(self.root) + os.pathsep + os.environ["PATH"]}
        return subprocess.run([str(PR_LINT), "--json", *args], cwd=self.root,
                              text=True, capture_output=True, env=env)

    def test_static_jobs_read_nested_elisp_in_running_editor(self):
        package = self.root / "src" / "nested"
        package.mkdir(parents=True)
        (package / "demo.el").write_text(";;;###autoload\n(defun +demo () t)\n")
        (self.root / "init.el").write_text(
            "(use-package demo\n  :ensure (:type file :main \"src/nested/demo.el\")\n"
            "  :init\n  (autoload '+demo \"demo\")\n"
            "  (autoload '+other \"other\")\n  :config (autoload '+demo \"demo\"))\n")
        (self.root / "broken.el").write_text("(defun unfinished ()")
        result = self.lint("--jobs", "syntax,autoloads")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["jobs"], {"syntax": 1, "autoloads": 1})
        syntax, duplicate = report["warnings"]
        self.assertEqual((syntax["path"], syntax["line"]), ("broken.el", 1))
        self.assertEqual((duplicate["path"], duplicate["line"]), ("init.el", 4))
        self.assertIn("src/nested/demo.el:1", duplicate["suggestion"])

    def test_autoloads_fixes_changed_definitions_once(self):
        subprocess.run(["jj", "git", "init", "--no-colocate"], cwd=self.root,
                       check=True, capture_output=True)
        unchanged = self.root / "unchanged.el"
        unchanged.write_text("(defun +untouched () nil)\n")
        subprocess.run(["jj", "new"], cwd=self.root, check=True, capture_output=True)
        file = self.root / "changed.el"
        prefix = (";;;###autoload\n(defun +existing () t)\n"
                  ";; (defun +comment () nil)\n"
                  "(defconst +text \"(defun +string () nil)\")\n"
                  "(defconst +literal '(defun +data () nil))\n")
        file.write_text(prefix + "(progn\n  (cl-defun +nested () t))\n(defun +new () t)\n")
        expected = prefix + "(progn\n;;;###autoload\n  (cl-defun +nested () t))\n;;;###autoload\n(defun +new () t)\n"
        for _ in range(2):
            result = self.lint("--jobs", "autoloads")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(file.read_text(), expected)
            self.assertEqual(unchanged.read_text(), "(defun +untouched () nil)\n")

    def test_declarations_groups_new_functions_and_identifies_the_import(self):
        subprocess.run(["jj", "git", "init", "--no-colocate"], cwd=self.root,
                       check=True, capture_output=True)
        file = self.root / 'my "package".el'
        original = ("(declare-function old \"lib\")\n"
                    "(defun +load () (when t (require 'lib)))\n")
        file.write_text(original)
        subprocess.run(["jj", "new"], cwd=self.root, check=True, capture_output=True)
        file.write_text("(declare-function first\n  \"lib.el\")\n"
                        "(declare-function second \"lib\")\n" + original)
        result = self.lint("--jobs", "declarations")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["jobs"], {"declarations": 1})
        finding, = report["warnings"]
        self.assertEqual((finding["path"], finding["line"]), (file.name, 1))
        self.assertIn("Move (require 'lib) to the top-level imports", finding["suggestion"])
        self.assertIn("first, second", finding["suggestion"])
        self.assertNotIn("old", finding["suggestion"])

        file.write_text(";; unrelated edit\n" + original)
        result = self.lint("--jobs", "declarations")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["warnings"], [])

    def test_declarations_ignores_optional_dependencies_and_literal_data(self):
        file = self.root / "config.el"
        file.write_text("(declare-function opt-run \"opt\")\n"
                        ";; (declare-function dead \"lib\")\n"
                        "'(declare-function quoted \"lib\")\n"
                        "(defun +run ()\n"
                        "  \"(declare-function example \\\"lib\\\")\"\n"
                        "  (require 'opt nil t)\n"
                        "  '(require 'opt)\n"
                        "  (when (featurep 'opt) (require 'opt))\n"
                        "  (require 'lib))\n")
        result = self.lint("--jobs", "declarations")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["warnings"], [])

    def test_flymake_returns_diagnostic_location_and_message(self):
        file = self.root / "demo.el"
        file.write_text(";;; demo.el --- Test  -*- lexical-binding: t; -*-\n(provide 'demo)\n")
        # Supply a predictable Flymake backend in the fixture's visiting buffer.
        path = json.dumps(str(file))
        def evaluate(expression):
            subprocess.run(["emacsclient", "--eval", expression], check=True, capture_output=True)
        evaluate(f"(with-current-buffer (find-file-noselect {path}) "
                 "(setq-local flymake-diagnostic-functions "
                 "(list (lambda (report &rest _) (funcall report "
                 "(list (flymake-make-diagnostic (current-buffer) 1 3 :warning \"fixture finding\")))))))")
        self.addCleanup(evaluate, f"(kill-buffer (find-buffer-visiting {path}))")
        result = self.lint("--jobs", "flymake")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["jobs"], {"flymake": 1})
        finding, = report["warnings"]
        self.assertEqual((finding["path"], finding["line"], finding["column"]), ("demo.el", 1, 1))
        self.assertEqual(finding["severity"], "warning")
        self.assertIn("fixture finding", finding["result"])

    def test_format_flag_adds_formatter_to_selected_jobs(self):
        file = self.root / 'quoted "café".el'
        file.touch()
        result = self.lint("--format", "--jobs", "syntax",
                           formatter_script='printf \'%s\\n\' "$2" > call; echo formatted')
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["jobs"], {"format": 0, "syntax": 0})
        self.assertEqual(report["formatted"], 1)
        self.assertIn(f"(+agent-lisp-apheleia-file {json.dumps(str(file), ensure_ascii=False)} t)",
                      (self.root / "call").read_text())

    def test_unavailable_formatter_is_an_execution_error(self):
        (self.root / "feature.el").touch()
        result = self.lint("--jobs", "format", formatter_script="echo 'no server' >&2; exit 1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("feature.el: no server", result.stderr)

    def test_default_mixed_run_keeps_elisp_findings_when_go_fails(self):
        subprocess.run(["jj", "git", "init", "--no-colocate"], cwd=self.root,
                       check=True, capture_output=True)
        (self.root / "go.mod").write_text("module example.com/test\n")
        (self.root / "demo.el").write_text("(provide 'demo)\n")
        result = self.lint(formatter_script="echo differs")
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "error")
        self.assertTrue(any(error.startswith("Go:") for error in report["errors"]))
        self.assertEqual(report["jobs"]["format"], 1)
        self.assertEqual(report["jobs"]["syntax"], 0)
        self.assertIn(("demo.el", "format"), [(w["path"], w["rule"]) for w in report["warnings"]])

    def test_ignored_elisp_does_not_select_adapter(self):
        (self.root / ".gitignore").write_text("generated/\n")
        generated = self.root / "generated"
        generated.mkdir()
        (generated / "feature.el").touch()
        result = self.lint()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
