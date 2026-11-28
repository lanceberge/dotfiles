#!/usr/bin/env python3
"""Check Emacs Lisp source files in the current project."""

import argparse
from functools import cached_property
import json
import os
from pathlib import Path
import subprocess
import sys

if __package__:
    from .elisp_declarations import declaration_findings, source_text
else:
    from elisp_declarations import declaration_findings, source_text


JJ_BASE = "coalesce(latest((present(main) | present(master)) & ::@-), @-)"


def run(*args, binary=False):
    result = subprocess.run(args, capture_output=True)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace").strip()
                           or f"{args[0]} exited with status {result.returncode}")
    return result.stdout if binary else result.stdout.decode()


def project_files():
    result = subprocess.run(
        ["rg", "--files", "--null", "--hidden", "--no-require-git",
         "--glob", "!{.git,.jj,node_modules,.venv,elpaca,var}"], capture_output=True)
    if result.returncode not in (0, 1):
        raise RuntimeError(result.stderr.decode(errors="replace").strip())
    return sorted(Path(os.fsdecode(name)) for name in result.stdout.split(b"\0")
                  if name.endswith(b".el"))


def project_vcs():
    root = Path.cwd()
    for directory in (root, *root.parents):
        if (directory / ".jj").is_dir():
            return "jj"
        if (directory / ".git").exists():
            return "git"
    return None


def changed_files(files):
    vcs = project_vcs()
    if vcs == "jj":
        paths = run("jj", "diff", "--from", JJ_BASE, "-T", r'path.display() ++ "\0"', ".")
    elif vcs == "git":
        paths = run("git", "diff", "--cached", "--relative", "--name-only", "-z", "--", ".")
        paths += run("git", "ls-files", "--modified", "--others", "--exclude-standard",
                     "-z", "--", ".")
    else:
        return files
    changed = set(paths.split("\0"))
    return [file for file in files if str(file) in changed]


def previous_source(file, vcs):
    if vcs == "jj":
        current_path = f"file:{json.dumps(str(file), ensure_ascii=False)}"
        previous = run("jj", "diff", "--from", JJ_BASE, "-T",
                       'if(status != "added", source.path().display())', "--", current_path)
        if previous:
            path = f"file:{json.dumps(previous, ensure_ascii=False)}"
            return source_text(run("jj", "file", "show", "-r", JJ_BASE, "--", path, binary=True))
    elif vcs == "git":
        ref = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"HEAD:./{file}"],
                             text=True, capture_output=True)
        if ref.returncode == 0:
            return source_text(run("git", "cat-file", "blob", ref.stdout.strip(), binary=True))
        if ref.returncode != 1:
            raise RuntimeError(ref.stderr.strip())
    return ""


def warning(path, line, rule, result, suggestion):
    return dict(path=str(path), line=line, rule=rule, result=result, suggestion=suggestion)


def emacs_eval(expression):
    return run("emacsclient", "--eval", f"(progn (require 'agent-lisp) {expression})").strip()


class ElispLint:
    def __init__(self, files, apply_format):
        self.files = files
        self.apply_format = apply_format
        self.formatted = 0

    @cached_property
    def changed(self):
        return changed_files(self.files)

    def add_autoloads(self):
        for file in self.changed:
            path = json.dumps(str(file.absolute()), ensure_ascii=False)
            emacs_eval(f"(+agent-lisp-add-autoloads {path})")

    def rebuild(self):
        local_files = [file for file in self.changed if file.parts[0] == "lisp"]
        if local_files:
            paths = " ".join(json.dumps(str(file.absolute()), ensure_ascii=False)
                             for file in local_files)
            emacs_eval(f"(+agent-lisp-rebuild-lint-packages (list {paths}))")
        return []

    def flymake(self):
        for file in self.changed:
            path = json.dumps(str(file.absolute()), ensure_ascii=False)
            reply = emacs_eval(f"(+agent-lisp-lint-flymake {path})")
            for diagnostic in json.loads(json.loads(reply)):
                severity = diagnostic["type"].lstrip(":")
                item = warning(file, diagnostic["line"], "flymake",
                               f"{severity}: {diagnostic['text']}", "")
                item.update(column=diagnostic["column"], severity=severity,
                            end_line=diagnostic["end-line"], end_column=diagnostic["end-column"])
                yield item

    @cached_property
    def sources(self):
        sources = {}
        for start in range(0, len(self.files), 128):
            batch = self.files[start:start + 128]
            paths = " ".join(json.dumps(str(p.absolute()), ensure_ascii=False) for p in batch)
            reply = emacs_eval(f"(+agent-lisp-read-files [{paths}])")
            # emacsclient prints the returned JSON document as a quoted Lisp string.
            document = json.loads(reply)
            for record in json.loads(document):
                sources[Path(record["path"])] = record
        return sources

    def syntax(self):
        for file in self.files:
            problem = self.sources[file.absolute()]["syntax"]
            if problem:
                line, error = problem
                yield warning(file, line, "syntax", error,
                              "Fix the unreadable or unbalanced Emacs Lisp form.")

    def autoloads(self):
        self.add_autoloads()
        definitions = {path: dict(record["definitions"]) for path, record in self.sources.items()}
        for file in self.files:
            for main, symbol, library, line in self.sources[file.absolute()]["autoloads"]:
                source = Path(main).expanduser().resolve()
                source_line = definitions.get(source, {}).get(symbol)
                if library == source.stem and source_line:
                    location = f"{source.relative_to(Path.cwd())}:{source_line}"
                    yield warning(file, line, "autoloads",
                                  f"Manual autoload for {symbol} duplicates generated autoload",
                                  f"Remove this form; {location} has ;;;###autoload.")

    def declarations(self):
        vcs = project_vcs()
        for file in self.changed:
            source = source_text(file.read_bytes())
            if "declare-function" not in source:
                continue
            for line, result, suggestion in declaration_findings(source, previous_source(file, vcs)):
                yield warning(file, line, "declarations", result, suggestion)

    def format(self):
        messages = {
            "differs": ("File differs from Apheleia formatting",
                        "Run pr_lint --format to apply formatting."),
            "unsaved": ("Visiting buffer has unsaved changes",
                        "Save the buffer before running pr_lint --format."),
            "stale": ("File changed during formatting", "Retry pr_lint --format."),
        }
        for file in self.files:
            name = json.dumps(str(file.absolute()), ensure_ascii=False)
            apply = "t" if self.apply_format else "nil"
            try:
                status = emacs_eval(f"(+agent-lisp-apheleia-file {name} {apply})")
            except (OSError, RuntimeError) as error:
                raise RuntimeError(f"{file}: {error}") from error
            if status == "formatted":
                self.formatted += 1
            elif status in messages:
                yield warning(file, 1, "format", *messages[status])
            elif status != "clean":
                raise RuntimeError(f"{file}: unexpected Apheleia result {status!r}")


JOBS = {"format": ElispLint.format, "autoloads": ElispLint.autoloads, "syntax": ElispLint.syntax,
        "declarations": ElispLint.declarations, "rebuild": ElispLint.rebuild, "flymake": ElispLint.flymake}


def main():
    parser = argparse.ArgumentParser(prog="pr_lint", description=__doc__)
    parser.add_argument("command", nargs="?", choices=["setup", "cleanup"])
    parser.add_argument("--jobs", help="Comma-separated jobs: " + ", ".join(JOBS))
    parser.add_argument("--format", action="store_true", help="Apply Apheleia formatting")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.command == "cleanup":
        return 0

    files = project_files()
    if not files:
        if args.json:
            print(json.dumps({"status": "unavailable", "jobs": {}, "warnings": []}))
        else:
            print("lint unavailable: no configured adapter for this project")
        return 0
    selected = set(args.jobs.split(",")) if args.jobs else set(JOBS)
    if args.format:
        selected.add("format")
    if unknown := selected.difference(JOBS):
        parser.error("unknown Emacs Lisp jobs: " + ", ".join(sorted(unknown)))
    if args.command == "setup":
        if selected - {"format", "declarations"}:
            emacs_eval("(+agent-lisp-read-files [])")
        if "format" in selected:
            emacs_eval("(progn (require 'apheleia) "
                       "(unless (fboundp '+agent-lisp-apheleia-file) "
                       "(error \"Rebuild the agent-lisp package\")) t)")
        print("Emacs Lisp lint ready")
        return 0

    lint = ElispLint(files, args.format)
    warnings = []
    counts = {}
    errors = []
    for name, check in JOBS.items():
        if name in selected:
            counts[name] = 0
            try:
                for finding in check(lint):
                    warnings.append(finding)
                    counts[name] += 1
            except (OSError, RuntimeError, ValueError) as error:
                errors.append(f"{name}: {error}")
    warnings.sort(key=lambda item: (item["path"], item["line"], item["rule"]))
    if args.json:
        report = dict(status="error" if errors else "ok", jobs=counts, warnings=warnings)
        if errors:
            report["errors"] = errors
        if args.format:
            report["formatted"] = lint.formatted
        print(json.dumps(report))
    else:
        for item in warnings:
            print("{path}:{line}: {rule}: {result} {suggestion}".format(**item))
        if args.format:
            print(f"Formatted {lint.formatted} Emacs Lisp file(s)")
        print(f"Emacs Lisp lint: {len(warnings)} warning(s)")
    for error in errors:
        print(f"pr_lint: {error}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit(f"pr_lint: {error}")
