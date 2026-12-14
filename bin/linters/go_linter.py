"""Check the current Go module."""

from functools import cached_property
import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile

from .report import MissingTool, finding
from .rules import project_files


TOOLS = {
    "crap": ("go-crap", "github.com/padiazg/go-crap@v0.5.1"),
    "mutation": ("gremlins", "github.com/go-gremlins/gremlins/cmd/gremlins@v0.9.0"),
    "deadcode": ("golangci-lint", "github.com/golangci/golangci-lint/v2/cmd/golangci-lint@v2.15.0"),
}
DEADCODE = {
    "unused": "Remove the unused declaration or restore its caller.",
    "ineffassign": "Remove the overwritten assignment.",
    "unparam": "Remove the unused parameter or use its value.",
    "govet": "Correct the Go vet diagnostic at this location.",
    "dupl": "Extract the repeated logic into one function.",
}


def run(*args, input_text=None, env=None):
    try:
        result = subprocess.run(args, input=input_text, text=True, capture_output=True, env=env)
    except FileNotFoundError as error:
        raise MissingTool(args[0]) from error
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip() or f"exit status {result.returncode}"
        raise RuntimeError(f"{Path(args[0]).name}: {detail}")
    return result.stdout


def installed(name):
    return shutil.which(name) or shutil.which(str(Path.cwd() / ".user-local" / "bin" / name))


def setup(jobs):
    jobs = set(jobs)
    if not jobs - {"lines"}:
        return
    if not shutil.which("go"):
        if platform.system() == "Darwin":
            run("brew", "install", "go")
        elif Path("/etc/arch-release").is_file():
            run("sudo", "pacman", "-S", "--needed", "go")
        else:
            raise RuntimeError("Install Go to run the selected jobs.")
    for job, (name, package) in TOOLS.items():
        if job in jobs and not installed(name):
            target = Path.cwd() / ".user-local" / "bin"
            target.mkdir(parents=True, exist_ok=True)
            run("go", "install", package, env={**os.environ, "GOBIN": str(target)})
            if not installed(name):
                raise RuntimeError(f"go install {package} did not create {target / name}")


def tool_report(job, key, *args):
    name, _ = TOOLS[job]
    executable = installed(name)
    if not executable:
        raise MissingTool(name)
    output = run(executable, *args)
    try:
        rows = json.loads(output)[key]
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError(f"Malformed {name} JSON: {error}") from error
    if rows is None and job == "deadcode":
        return []
    if not isinstance(rows, list):
        raise RuntimeError(f"Malformed {name} JSON: expected {key} array")
    return rows


def relative_path(filename):
    path = Path(filename)
    return str(path.relative_to(Path.cwd()) if path.is_absolute() else path)


def line_count(path):
    with open(path, "rb") as source:
        return sum(1 for _ in source)


class Lint:
    def __init__(self, targets, fix):
        self.module, = targets

    @cached_property
    def paths(self):
        return [str(path) for path in project_files()
                if path.suffix == ".go" and not {"vendor", "testdata"}.intersection(path.parts)]

    @cached_property
    def files(self):
        helper = Path(__file__).with_name("go_ast.go")
        return json.loads(run("go", "run", helper, input_text=json.dumps(self.paths)))

    def parsed(self, include_tests=False):
        errors = []
        for path, record in self.files.items():
            if not include_tests and path.endswith("_test.go"):
                continue
            if "error" in record:
                errors.append(record["error"])
            else:
                yield path, record
        if errors:
            raise RuntimeError("\n".join(errors))

    def comments(self):
        for path, record in self.parsed(include_tests=True):
            for comment in record["comments"]:
                yield finding(path, comment["line"], "comment", "Comment outside exported documentation.",
                              "Express the intent in code or remove the comment.",
                              column=comment["column"], end_line=comment["end_line"])

    def complexity(self, rule, suggestion):
        for path, record in self.parsed():
            for fn in record["functions"]:
                if fn[rule] > 21:
                    yield finding(path, fn["line"], rule, "Maximum complexity is 21.", suggestion,
                                  symbol=fn["symbol"], end_line=fn["end_line"], value=fn[rule], limit=21)

    def cyclomatic(self):
        return self.complexity("cyclomatic", "Split the branching into smaller functions.")

    def cognitive(self):
        return self.complexity("cognitive", "Reduce nesting and split complex decisions into smaller functions.")

    def halstead(self):
        for path, record in self.parsed():
            if record["difficulty"] >= 80:
                yield finding(path, 1, "halstead", "Halstead difficulty must be below 80.",
                              "Simplify repeated operators and expressions in this file.",
                              end_line=line_count(path), value=record["difficulty"], limit=80)

    def lines(self):
        for path in self.paths:
            if not path.endswith("_test.go") and (count := line_count(path)) > 499:
                yield finding(path, 1, "lines", "Maximum file length is 499 lines.",
                              "Split this file into smaller, cohesive files.",
                              end_line=count, value=count, limit=499)

    @cached_property
    def functions(self):
        return {(path, fn["line"]): fn for path, record in self.files.items() if "error" not in record
                for fn in record["functions"]}

    def coverage(self):
        with tempfile.TemporaryDirectory() as scratch:
            profile = Path(scratch) / "coverage.out"
            run("go", "test", "-coverpkg=./...", f"-coverprofile={profile}", "./...")
            output = run("go", "tool", "cover", f"-func={profile}")
        module = re.search(r"^\s*module\s+(\S+)", self.module.read_text(), re.MULTILINE)
        prefix = module[1].strip('"') + "/" if module else ""
        for row in output.splitlines():
            if row.startswith("total:"):
                continue
            match = re.fullmatch(r"(.+):(\d+):\s+(\S+)\s+([\d.]+)%\s*", row)
            if not match:
                raise RuntimeError(f"Malformed Go coverage output: {row}")
            if (percent := float(match[4])) < 100:
                path = relative_path(match[1].removeprefix(prefix))
                line = int(match[2])
                fn = self.functions.get((path, line))
                yield finding(path, line, "coverage", "Statement coverage is below 100%.",
                              "Add tests that execute the missed statements.",
                              symbol=fn["symbol"] if fn else match[3],
                              end_line=fn["end_line"] if fn else line, value=percent, limit=100)

    def crap(self):
        rows = tool_report("crap", "entries", "scan", "--threshold", "25",
                           "--format", "json", "--no-progress")
        warnings = set()
        for row in rows:
            if row.get("coverage_warning"):
                warnings.add(row["coverage_warning"])
                continue
            score = float(row["crap"])
            if not math.isfinite(score):
                raise RuntimeError("Malformed go-crap score")
            if score >= 25:
                path, line = relative_path(row["file"]), int(row["line"])
                fn = self.functions.get((path, line))
                yield finding(path, line, "crap", "CRAP score must be below 25.",
                              "Reduce branching or add focused tests for this function.",
                              symbol=fn["symbol"] if fn else row["function"],
                              end_line=fn["end_line"] if fn else line, value=score, limit=25)
        if warnings:
            raise RuntimeError("go-crap coverage unavailable: " + ", ".join(sorted(warnings)))

    def mutation(self):
        rows = tool_report("mutation", "files", "unleash", "--workers", "1", "--output", "-")
        for row in rows:
            for mutant in row["mutations"]:
                status = mutant["status"].upper()
                if status in {"LIVED", "NOT COVERED"}:
                    yield finding(relative_path(row["file_name"]), int(mutant["line"]), "mutation",
                                  f"{status} {mutant['type']}", "Add an assertion that detects this mutation.",
                                  column=mutant.get("column") or None, symbol=mutant.get("function"),
                                  end_line=mutant.get("end_line") or None,
                                  end_column=mutant.get("end_column") or None)

    def deadcode(self):
        rows = tool_report("deadcode", "Issues", "run", "--enable-only=" + ",".join(DEADCODE),
                           "--tests=false", "--fix=false", "--issues-exit-code=0", "--max-issues-per-linter=0",
                           "--max-same-issues=0", "--uniq-by-line=false", "--show-stats=false",
                           "--output.json.path=stdout", "--output.text.path=/dev/null", "./...")
        for row in rows:
            pos = row["Pos"]
            lines = row.get("LineRange") or {}
            linter = row["FromLinter"]
            yield finding(relative_path(pos["Filename"]), lines.get("From") or pos["Line"],
                          linter, row["Text"], DEADCODE.get(linter),
                          end_line=lines.get("To") or None, column=pos.get("Column") or None)


JOBS = {"comments": Lint.comments, "cyclomatic": Lint.cyclomatic, "cognitive": Lint.cognitive,
        "halstead": Lint.halstead, "lines": Lint.lines, "coverage": Lint.coverage,
        "crap": Lint.crap, "mutation": Lint.mutation, "deadcode": Lint.deadcode}
