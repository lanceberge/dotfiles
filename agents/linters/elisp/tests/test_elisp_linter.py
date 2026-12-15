"""Emacs Lisp lint behavior through the public launcher."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


PR_LINT = Path(__file__).resolve().parents[2] / "pr_lint"
AGENT_LISP = Path.home() / ".emacs.d/lisp/agent-lisp.el"


class ElispLintLauncher(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="pr-lint-test-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.env = dict(os.environ, PATH=f"{self.root}:{os.environ['PATH']}")

    def lint(self, *args, code=0):
        result = subprocess.run(
            [str(PR_LINT), "--json", *args],
            cwd=self.root,
            env=self.env,
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return json.loads(result.stdout)

    def test_declarations_reports_each_current_form_and_its_span(self):
        package = self.root / "editor"
        package.mkdir()
        file = package / 'my "café".el'
        file.write_text(
            "(defvar c ?\\C-()\n"
            '(declare-function first\n  "lib.el")\n'
            "(declare-function second 'lib)\n"
            "(defun +load () (when t (require 'lib)))\n"
        )
        (self.root / ".jj").mkdir()
        jobs = self.lint("--jobs", "declarations")["jobs"]
        self.assertEqual(list(jobs), ["declarations"])
        first, second = jobs["declarations"]["findings"]
        self.assertEqual(first["path"], str(file.relative_to(self.root)))
        self.assertEqual(
            (first["symbol"], first["line"], first["end_line"]), ("first", 2, 3)
        )
        self.assertEqual((second["symbol"], second["line"]), ("second", 4))
        self.assertEqual(first["library"], "lib")
        self.assertEqual(first["message"], second["message"])
        self.assertEqual(first["suggestion"], second["suggestion"])
        self.assertIn("top-level", first["suggestion"])
        self.assertEqual(self.lint("--jobs", "declarations")["jobs"], jobs)

    def test_declarations_reports_unreadable_input_without_losing_other_files(self):
        (self.root / "bad.el").write_text("(unfinished")
        (self.root / "ok.el").write_text(
            '(require \'other)\n(declare-function run "alias")\n'
            '(defun +run () (require \'other "alias"))\n'
        )
        syntax, issue = self.lint("--jobs", "declarations")["jobs"]["declarations"][
            "findings"
        ]
        self.assertEqual(
            (syntax["path"], syntax["line"], syntax["rule"]), ("bad.el", 1, "syntax")
        )
        self.assertEqual((issue["feature"], issue["library"]), ("other", "alias"))
        self.assertIn("redundant", issue["suggestion"])

    def test_declarations_ignores_optional_dependencies_and_literal_data(self):
        file = self.root / "config.el"
        file.write_text(
            '(declare-function opt-run "opt")\n'
            ';; (declare-function dead "lib")\n'
            '\'(declare-function quoted "lib")\n'
            "(defun +run ()\n"
            '  "(declare-function example \\"lib\\")"\n'
            "  (require 'opt nil t)\n"
            "  '(require 'opt)\n"
            "  (when (featurep 'opt) (require 'opt))\n"
            "  (require 'lib))\n"
        )
        self.assertEqual(
            self.lint("--jobs", "declarations")["jobs"]["declarations"]["findings"], []
        )

    def test_daemon_failure_preserves_independent_jobs(self):
        client = self.root / "emacsclient"
        client.write_text("#!/bin/sh\necho 'daemon offline' >&2\nexit 1\n")
        client.chmod(0o755)
        (self.root / "demo.el").write_text("(provide 'demo)\n")
        self.assertEqual(self.lint("setup", "--jobs", "declarations")["status"], "ok")
        report = self.lint("--jobs", "declarations,syntax", code=1)
        self.assertEqual(
            report["jobs"]["declarations"],
            {"status": "ok", "findings": [], "jj_diff": True},
        )
        self.assertIn("daemon offline", report["jobs"]["syntax"]["error"])

    def test_ignored_elisp_does_not_select_adapter(self):
        (self.root / ".gitignore").write_text("generated/\n")
        generated = self.root / "generated"
        generated.mkdir()
        (generated / "feature.el").touch()
        self.assertEqual(self.lint()["status"], "unavailable")

    def use_editor_helpers(self):
        if not AGENT_LISP.is_file():
            self.skipTest("agent-lisp.el is unavailable")
        # Exercise the real helpers in a clean editor with a predictable Flymake backend.
        client = self.root / "emacsclient"
        client.write_text(r"""#!/bin/sh
exec emacs -Q --batch --eval '
(progn
  (provide (quote helpful))
  (provide (quote emacs-lisp-extras))
  (provide (quote elpaca))
  (defun +elisp--user-emacs-file-p () nil)
  (defun +elisp--user-lisp-file-p (file) (write-region file nil "rebuilt") nil)
  (defun fixture-backend (report &rest _)
    (funcall report (list (flymake-make-diagnostic
                           (current-buffer) 1 (point-max) :note "fixture finding"))))
  (add-hook (quote emacs-lisp-mode-hook)
            (lambda () (setq-local flymake-diagnostic-functions (list (function fixture-backend))))))' \
  -l "$HOME/.emacs.d/lisp/agent-lisp.el" --eval "(prin1 $2)"
""")
        client.chmod(0o755)

    def test_static_jobs_read_nested_elisp(self):
        self.use_editor_helpers()
        package = self.root / "src" / "nested"
        package.mkdir(parents=True)
        (package / "demo.el").write_text(";;;###autoload\n(defun +demo () t)\n")
        (self.root / "init.el").write_text(
            '(use-package demo\n  :ensure (:type file :main "src/nested/demo.el")\n'
            '  :init\n  (autoload \'+demo "demo")\n'
            '  (autoload \'+other "other")\n  :config (autoload \'+demo "demo"))\n'
        )
        (self.root / "broken.el").write_text("(defun unfinished ()")
        jobs = self.lint("--jobs", "syntax,autoloads")["jobs"]
        (syntax,) = jobs["syntax"]["findings"]
        (duplicate,) = jobs["autoloads"]["findings"]
        self.assertEqual((syntax["path"], syntax["line"]), ("broken.el", 1))
        self.assertEqual((duplicate["path"], duplicate["line"]), ("init.el", 4))
        self.assertEqual(
            (duplicate["source_path"], duplicate["source_line"]),
            ("src/nested/demo.el", 1),
        )

    def test_autoloads_only_fixes_on_request_and_rescans(self):
        self.use_editor_helpers()
        file = self.root / 'quoted "café".el'
        prefix = (
            ";;;###autoload\n(defun +existing () t)\n"
            ";; (defun +comment () nil)\n"
            '(defconst +text "(defun +string () nil)")\n'
            "(defconst +literal '(defun +data () nil))\n"
        )
        original = prefix + "(progn\n  (cl-defun +nested () t))\n(defun +new () t)\n"
        file.write_text(original)
        issues = self.lint("--jobs", "autoloads")["jobs"]["autoloads"]["findings"]
        self.assertEqual(
            [(i["symbol"], i["line"]) for i in issues], [("+nested", 7), ("+new", 8)]
        )
        self.assertEqual(file.read_text(), original)
        expected = (
            prefix
            + "(progn\n;;;###autoload\n  (cl-defun +nested () t))\n;;;###autoload\n(defun +new () t)\n"
        )
        for _ in range(2):
            jobs = self.lint("--jobs", "autoloads", "--fix")["jobs"]
            self.assertEqual(jobs["autoloads"]["findings"], [])
            self.assertEqual(file.read_text(), expected)

    def test_autoloads_reads_definitions_that_reference_an_enclosing_form(self):
        self.use_editor_helpers()
        (self.root / "recursive.el").write_text("#1=(progn (defun +f () #1#))\n")
        (issue,) = self.lint("--jobs", "autoloads")["jobs"]["autoloads"]["findings"]
        self.assertEqual((issue["symbol"], issue["line"]), ("+f", 1))

    def test_default_is_read_only_and_flymake_end_line_is_inclusive(self):
        self.use_editor_helpers()
        (self.root / "lisp").mkdir()
        file = self.root / "lisp/demo.el"
        original = "(defun +run () t)\n(provide 'demo)\n"
        file.write_text(original)
        self.assertEqual(self.lint("setup")["status"], "ok")
        jobs = self.lint()["jobs"]
        self.assertEqual(set(jobs), {"syntax", "autoloads", "declarations", "flymake"})
        (diagnostic,) = jobs["flymake"]["findings"]
        self.assertEqual(
            (diagnostic["path"], diagnostic["line"], diagnostic["column"]),
            ("lisp/demo.el", 1, 1),
        )
        self.assertEqual(diagnostic["end_line"], 2)
        self.assertEqual(diagnostic["severity"], "info")
        self.assertEqual(diagnostic["message"], "fixture finding")
        self.assertEqual(file.read_text(), original)
        error = self.lint("--jobs", "rebuild", code=1)["jobs"]["rebuild"]["error"]
        self.assertIn("--fix", error)
        self.assertFalse((self.root / "rebuilt").exists())
        self.lint("--fix", "--jobs", "rebuild")
        self.assertEqual((self.root / "rebuilt").read_text(), str(file))


if __name__ == "__main__":
    unittest.main()
