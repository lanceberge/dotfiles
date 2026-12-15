"""Check the current project's Emacs Lisp files."""

from functools import cached_property
from itertools import batched
import json
from pathlib import Path
import subprocess

from shared.report import finding


READER = Path(__file__).with_name("elisp_declarations.el")
HELPERS = {"syntax": "+agent-lisp--scan-lint-source", "autoloads": "+agent-lisp-add-autoloads",
           "flymake": "+agent-lisp-lint-flymake", "rebuild": "+agent-lisp-rebuild-lint-packages"}


# +agent-lisp-read-files drops missing cookie positions. Keep them in the
# scanner's buffer until Emacs has translated character offsets to source lines.
SCAN = """(decode-coding-string
 (json-serialize
  (vconcat
   (mapcar
    (lambda (file)
      (with-temp-buffer
        (insert-file-contents file)
        (let ((record (+agent-lisp--scan-lint-source file)))
          (setf (alist-get 'missing record)
                (vconcat
                 (mapcar (lambda (pos)
                           (goto-char (1+ pos))
                           (read (current-buffer))
                           (vector (line-number-at-pos pos)
                                   (symbol-name (read (current-buffer)))))
                         (alist-get 'missing record))))
          record)))
    [%s])))
 'utf-8)"""


def run(*args):
    try:
        result = subprocess.run(args, text=True, capture_output=True)
    except OSError as error:
        raise RuntimeError(str(error)) from error
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"{args[0]} exited with status {result.returncode}")
    return result.stdout.strip()


def emacs_eval(expression):
    return run("emacsclient", "--eval", f"(progn (require 'agent-lisp) {expression})")


def path_arg(file):
    return json.dumps(str(file.absolute()), ensure_ascii=False)


def setup(jobs):
    jobs = set(jobs)
    if "declarations" in jobs:
        run("emacs", "-Q", "--batch", "-l", READER)
    if "autoloads" in jobs:
        jobs.add("syntax")
    helpers = " ".join(fn for job, fn in HELPERS.items() if job in jobs)
    if helpers:
        emacs_eval(f"(dolist (fn '({helpers})) "
                   "(unless (fboundp fn) (error \"Missing Emacs helper %s\" fn)))")


def syntax_findings(file, record):
    if record["syntax"]:
        line, error = record["syntax"]
        yield finding(file, line, "syntax", error,
                      "Fix the unreadable or unbalanced Emacs Lisp form.")


class Lint:
    def __init__(self, targets, fix):
        self.files = targets
        self.fix = fix

    @cached_property
    def sources(self):
        sources = {}
        for batch in batched(self.files, 128):
            reply = emacs_eval(SCAN % " ".join(map(path_arg, batch)))
            # emacsclient prints the JSON document as a quoted Lisp string.
            for record in json.loads(json.loads(reply)):
                sources[Path(record["path"])] = record
        return sources

    def autoloads(self):
        if self.fix:
            for file in self.files:
                emacs_eval(f"(+agent-lisp-add-autoloads {path_arg(file)})")
        definitions = {path: dict(record["definitions"]) for path, record in self.sources.items()}
        for file in self.files:
            record = self.sources[file.absolute()]
            for line, symbol in record["missing"]:
                yield finding(file, line, "missing-autoload", "Function has no autoload cookie.",
                              "Add ;;;###autoload before the definition or run with --fix.", symbol=symbol)
            for main, symbol, library, line in record["autoloads"]:
                source = Path(main).expanduser().resolve()
                source_line = definitions.get(source, {}).get(symbol)
                if library == source.stem and source_line:
                    yield finding(file, line, "duplicate-autoload",
                                  "Manual autoload duplicates a generated autoload.",
                                  "Remove the manual autoload.", symbol=symbol,
                                  source_path=str(source.relative_to(Path.cwd())), source_line=source_line)

    def syntax(self):
        for file in self.files:
            yield from syntax_findings(file, self.sources[file.absolute()])

    def declarations(self):
        for batch in batched(self.files, 128):
            output = run("emacs", "-Q", "--batch", "-l", READER, *(p.absolute() for p in batch))
            for record in json.loads(output):
                file = Path(record["path"]).relative_to(Path.cwd())
                yield from syntax_findings(file, record)
                for line, end, symbol, library, feature, imported in record["declarations"]:
                    if imported:
                        suggestion = "Remove the declaration and the redundant local require."
                    else:
                        suggestion = "Move the require to the top-level imports and remove the declaration."
                    yield finding(file, line, "declarations",
                                  "The declared function's library is required inside a function.",
                                  suggestion, end_line=end, symbol=symbol, library=library, feature=feature)

    def rebuild(self):
        if not self.fix:
            raise RuntimeError("Rebuilding packages writes files. Run with --fix to rebuild.")
        local_files = " ".join(path_arg(file) for file in self.files if file.parts[0] == "lisp")
        if local_files:
            emacs_eval(f"(+agent-lisp-rebuild-lint-packages (list {local_files}))")
        return []

    def flymake(self):
        for file in self.files:
            reply = emacs_eval(f"(+agent-lisp-lint-flymake {path_arg(file)})")
            for diagnostic in json.loads(json.loads(reply)):
                line, end = diagnostic["line"], diagnostic["end-line"]
                column = diagnostic["end-column"]
                # Flymake's end is exclusive. A region ending at BOL skips that line.
                if end > line and column == 1:
                    end -= 1
                    column = None
                severity = diagnostic["type"].lstrip(":")
                yield finding(file, line, "flymake", diagnostic["text"],
                              severity="info" if severity == "note" else severity, column=diagnostic["column"],
                              end_line=end, end_column=column)


JOBS = {"autoloads": Lint.autoloads, "syntax": Lint.syntax, "declarations": Lint.declarations,
        "rebuild": Lint.rebuild, "flymake": Lint.flymake}
DEFAULT_JOBS = tuple(name for name in JOBS if name != "rebuild")
FIX_JOBS = tuple(JOBS)
