#!/usr/bin/env python3
"""Compare Go lint measurements in the current Jujutsu commit with mainline."""

import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import uuid


HERE = Path(__file__).resolve().parent
CACHE = Path(".user-local/go-linter-baseline.json")
LIMIT = 22  # The existing runner requires complexity to be below 22.
JOBS = ("comments", "cyclomatic", "cognitive", "halstead", "lines",
        "coverage", "crap", "mutation", "deadcode")
EXTERNAL_TOOLS = {"crap": "go-crap", "mutation": "gremlins",
                  "deadcode": "golangci-lint"}
INSTALL_TARGETS = {
    "go-crap": "github.com/padiazg/go-crap@latest",
    "gremlins": "github.com/go-gremlins/gremlins/cmd/gremlins@latest",
    "golangci-lint": "github.com/golangci/golangci-lint/v2/cmd/golangci-lint@v2.15.0",
}
GUIDANCE = {
    "comment": "Express this intent in clear code or remove the new comment.",
    "cyclomatic": "Split the branching into smaller functions.",
    "cognitive": "Reduce nesting and split complex decisions into smaller functions.",
    "lines": "Split this file into smaller, cohesive files.",
    "coverage": "Add tests that execute the missed statements.",
    "halstead": "Simplify repeated operators and expressions in this file.",
    "crap": "Reduce branching or add focused tests for this function.",
    "mutation": "Add an assertion that detects this mutation.",
    "unused": "Remove this unused declaration or restore its caller.",
    "ineffassign": "Remove the overwritten assignment.",
    "unparam": "Remove the unused parameter or use its value.",
    "govet": "Correct the Go vet diagnostic at this location.",
    "dupl": "Extract the repeated logic into one function.",
}


class LintError(Exception):
    pass


def run(*args, input_text=None, cwd=None):
    try:
        result = subprocess.run(args, input=input_text, text=True, capture_output=True, cwd=cwd)
    except OSError as error:
        raise LintError(f"{args[0]}: {error}") from error
    if result.returncode:
        raise LintError(f"{' '.join(map(str, args))}: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout


def tool_path(name):
    local = Path.cwd() / ".user-local" / "bin" / name
    executable = shutil.which(name) or (str(local) if local.is_file() else None)
    if executable is None:
        raise LintError(f"Missing required tool: {name}. Run: {HERE.parent / 'pr_lint'} setup")
    return executable


def setup():
    if platform.system() == "Darwin":
        missing = [name for name in ("go", "jj") if not shutil.which(name)]
        if missing:
            run("brew", "install", *missing)
    elif platform.system() == "Linux" and Path("/etc/os-release").is_file() and \
            "ID=arch" in Path("/etc/os-release").read_text():
        missing = [name for name in ("go", "jj") if not shutil.which(name)]
        if missing:
            packages = ["jujutsu" if name == "jj" else name for name in missing]
            run("sudo", "pacman", "-S", "--needed", *packages)
    else:
        raise LintError("Setup supports Arch Linux and macOS")
    target = Path.cwd() / ".user-local" / "bin"
    target.mkdir(parents=True, exist_ok=True)
    environment = {**os.environ, "GOBIN": str(target)}
    for name, package in INSTALL_TARGETS.items():
        if not shutil.which(name) and not (target / name).is_file():
            result = subprocess.run(["go", "install", package], text=True,
                                    capture_output=True, env=environment)
            if result.returncode:
                raise LintError(f"go install {package}: {result.stderr.strip() or result.stdout.strip()}")
            if not (target / name).is_file():
                raise LintError(f"go install {package} did not create {target / name}")
    return 0


@contextmanager
def baseline_workspace(revision):
    with tempfile.TemporaryDirectory(prefix="go-linter-baseline-") as directory:
        name = "go-linter-" + uuid.uuid4().hex
        path = Path(directory) / "workspace"
        added = False
        try:
            run("jj", "workspace", "add", "--name", name,
                "-r", revision, str(path))
            added = True
            yield path
        finally:
            result = subprocess.run(["jj", "workspace", "forget", name],
                                    text=True, capture_output=True)
            if added and result.returncode:
                raise LintError(f"Could not forget baseline workspace {name}: "
                                f"{result.stderr.strip() or result.stdout.strip()}")


def coverage_measurements(directory):
    with tempfile.TemporaryDirectory(prefix="go-linter-coverage-") as scratch:
        profile = Path(scratch) / "coverage.out"
        run("go", "test", "-coverpkg=./...", f"-coverprofile={profile}", "./...", cwd=directory)
        output = run("go", "tool", "cover", f"-func={profile}", cwd=directory)
    module = re.search(r"^module\s+(\S+)", (directory / "go.mod").read_text(), re.M)
    prefix = module.group(1) + "/" if module else ""
    results = []
    for line in output.splitlines():
        match = re.match(r"^(.*?):(\d+):\s+(\S+)\s+([\d.]+)%$", line)
        if not match:
            if line.startswith("total:"):
                continue
            raise LintError(f"Malformed Go coverage output: {line}")
        path = match.group(1)
        if path.startswith(prefix):
            path = path[len(prefix):]
        results.append({"path": path, "line": int(match.group(2)),
                        "function": match.group(3), "percent": float(match.group(4))})
    return sorted(results, key=lambda row: (row["path"], row["line"], row["function"]))


def load_json(text_output, label):
    try:
        return json.loads(text_output)
    except (ValueError, TypeError) as error:
        raise LintError(f"Malformed {label} JSON: {error}") from error


def relative_path(path, directory):
    path = Path(path)
    if path.is_absolute():
        try:
            return str(path.relative_to(directory))
        except ValueError:
            return str(path)
    return str(path)


def crap_measurements(directory):
    output = run(tool_path("go-crap"), "scan", "--threshold", "25",
                 "--format", "json", "--no-progress", cwd=directory)
    data = load_json(output, "go-crap")
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        raise LintError("Malformed go-crap JSON: expected entries array")
    results = []
    for row in data["entries"]:
        try:
            if row.get("coverage_warning"):
                raise LintError(f"go-crap coverage unavailable: {row['coverage_warning']}")
            results.append({"path": relative_path(row["file"], directory),
                            "line": int(row["line"]), "function": str(row["function"]),
                            "score": float(row["crap"])})
        except (KeyError, TypeError, ValueError) as error:
            raise LintError(f"Malformed go-crap entry: {error}") from error
    return sorted(results, key=lambda row: (row["path"], row["line"], row["function"]))


def crap_warnings(old, new):
    before = {(row["path"], row["function"]): row["score"] for row in old}
    report = []
    for row in new:
        previous = before.get((row["path"], row["function"]), 0)
        if row["score"] >= 25 and row["score"] > previous:
            report.append((row["path"], row["line"], "crap",
                           f"{row['score']:g} (limit < 25; was {previous:g})", GUIDANCE["crap"]))
    return sorted(report)


def mutation_measurements(directory):
    with tempfile.TemporaryDirectory(prefix="go-linter-mutants-") as scratch:
        output_file = Path(scratch) / "gremlins.json"
        run(tool_path("gremlins"), "unleash", "--workers", "1", "--output",
            str(output_file), cwd=directory)
        try:
            data = load_json(output_file.read_text(), "gremlins")
        except OSError as error:
            raise LintError(f"gremlins did not write JSON report: {error}") from error
    if not isinstance(data, dict) or not isinstance(data.get("files"), list):
        raise LintError("Malformed gremlins JSON: expected files array")
    results = []
    for file_record in data["files"]:
        try:
            path = relative_path(file_record["file_name"], directory)
            for mutation in file_record["mutations"]:
                status = str(mutation["status"]).upper()
                if status in {"LIVED", "NOT COVERED"}:
                    results.append({"path": path, "line": int(mutation["line"]),
                                    "status": status, "type": str(mutation["type"])})
        except (KeyError, TypeError, ValueError) as error:
            raise LintError(f"Malformed gremlins mutation: {error}") from error
    return sorted(results, key=lambda row: (row["path"], row["line"], row["status"], row["type"]))


def mutation_warnings(old, new):
    previous = Counter((row["path"], row["status"], row["type"]) for row in old)
    report = []
    for row in new:
        identity = (row["path"], row["status"], row["type"])
        if previous[identity]:
            previous[identity] -= 1
            continue
        report.append((row["path"], row["line"], "mutation",
                       f"{row['status']} {row['type']} (limit 0 survivors)", GUIDANCE["mutation"]))
    return sorted(report)


def deadcode_measurements(directory):
    with tempfile.TemporaryDirectory(prefix="go-linter-deadcode-") as scratch:
        output_file = Path(scratch) / "golangci.json"
        run(tool_path("golangci-lint"), "run", "--default=none",
            "--enable=unused,ineffassign,unparam,govet,dupl", "--tests=false",
            "--issues-exit-code=0", f"--output.json.path={output_file}",
            "--output.text.path=/dev/null", "./...", cwd=directory)
        try:
            data = load_json(output_file.read_text(), "golangci-lint")
        except OSError as error:
            raise LintError(f"golangci-lint did not write JSON report: {error}") from error
    if not isinstance(data, dict) or not isinstance(data.get("Issues"), (list, type(None))):
        raise LintError("Malformed golangci-lint JSON: expected Issues array")
    results = []
    for row in data["Issues"] or []:
        try:
            results.append({"path": relative_path(row["Pos"]["Filename"], directory),
                            "line": int(row["Pos"]["Line"]),
                            "linter": str(row["FromLinter"]), "text": str(row["Text"])})
        except (KeyError, TypeError, ValueError) as error:
            raise LintError(f"Malformed golangci-lint issue: {error}") from error
    return sorted(results, key=lambda row: (row["path"], row["line"], row["linter"], row["text"]))


def deadcode_warnings(old, new):
    previous = Counter((row["path"], row["linter"], row["text"]) for row in old)
    report = []
    for row in new:
        identity = (row["path"], row["linter"], row["text"])
        if previous[identity]:
            previous[identity] -= 1
            continue
        report.append((row["path"], row["line"], "deadcode",
                       f"{row['linter']}: {row['text']} (limit 0 findings)",
                       GUIDANCE.get(row["linter"], "Resolve this new diagnostic.")))
    return sorted(report)


def static_job_measurements(job, measured, sources):
    rows = []
    for path in sorted(measured):
        file_record = measured[path]
        if job == "comments":
            rows.extend({"path": path, **comment} for comment in file_record["comments"])
        elif job in {"cyclomatic", "cognitive"} and not path.endswith("_test.go"):
            rows.extend({"path": path, "line": fn["line"], "function": fn["name"],
                         "value": fn[job]} for fn in file_record["functions"])
        elif job == "halstead" and not path.endswith("_test.go"):
            rows.append({"path": path, "difficulty": file_record["difficulty"]})
        elif job == "lines" and not path.endswith("_test.go"):
            rows.append({"path": path, "lines": len(sources[path].splitlines())})
    return rows


def mainline():
    for name in ("main", "master"):
        try:
            result = subprocess.run(["jj", "log", "-r", name, "--no-graph", "-T", "commit_id"],
                                    text=True, capture_output=True)
        except OSError as error:
            raise LintError(f"jj: {error}") from error
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    raise LintError("No main or master Jujutsu bookmark found")


def revision_files(revision):
    paths = run("jj", "file", "list", "-r", revision).splitlines()
    return {path: run("jj", "file", "show", "-r", revision, path)
            for path in paths if path.endswith(".go")
            and not any(part in {"vendor", "testdata"} for part in Path(path).parts)}


def changed_lines(diff):
    """Read current-side line numbers from Jujutsu's Git-format diff."""
    changed = {}
    path = None
    line = None
    for row in diff.splitlines():
        if row.startswith("diff --git "):
            match = re.match(r"diff --git a/(.+) b/(.+)$", row)
            path = match.group(2) if match else None
            line = None
        elif row.startswith("@@ "):
            match = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", row)
            line = int(match.group(1)) if match else None
        elif path and line is not None:
            if row.startswith("+") and not row.startswith("+++ "):
                changed.setdefault(path, set()).add(line)
                line += 1
            elif row.startswith(" "):
                line += 1
    return changed


def measurements(executable, sources):
    data = run(str(executable), input_text=json.dumps({"files": sources}))
    try:
        return {record["path"]: record for record in json.loads(data)["files"]}
    except (KeyError, TypeError, ValueError) as error:
        raise LintError(f"Malformed Go measurement JSON: {error}") from error


def cache_key(revision):
    digest = hashlib.sha256()
    for path in (HERE / "go_linter.py", HERE / "go_ast.go", Path("go.mod"),
                 *[Path(name) for name in (".golangci.yml", ".golangci.yaml",
                                           ".golangci.toml", ".golangci.json")]):
        if path.is_file():
            digest.update(str(path).encode())
            digest.update(path.read_bytes())
    tools = {}
    for name in ("go", "go-crap", "gremlins", "golangci-lint"):
        local = Path.cwd() / ".user-local" / "bin" / name
        executable = shutil.which(name) or (str(local) if local.is_file() else None)
        if executable:
            stat = Path(executable).stat()
            tools[name] = [str(Path(executable).resolve()), stat.st_size, stat.st_mtime_ns]
        else:
            tools[name] = None
    return {"revision": revision, "config": digest.hexdigest(), "tools": tools}


def read_cache(key):
    try:
        data = json.loads(CACHE.read_text())
        if data["key"] == key and isinstance(data["jobs"], dict):
            return data
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {"key": key, "jobs": {}}


def write_cache(cache):
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    temporary = CACHE.with_suffix(".tmp")
    temporary.write_text(json.dumps(cache, sort_keys=True, indent=2) + "\n")
    temporary.replace(CACHE)


def warnings(baseline, current, changed, jobs=JOBS, current_sources=None, baseline_sources=None):
    results = []
    for path in sorted(current):
        if path not in changed:
            continue
        new = current[path]
        old_functions = {fn["name"]: fn for fn in baseline.get(path, {}).get("functions", [])}
        for comment in new["comments"] if "comments" in jobs else []:
            if comment["line"] in changed[path] and not comment["exempt"]:
                results.append((path, comment["line"], "comment",
                                "new Go comment", GUIDANCE["comment"]))
        for fn in new["functions"]:
            if path.endswith("_test.go"):
                continue
            if not any(fn["line"] <= line <= fn["end"] for line in changed[path]):
                continue
            old = old_functions.get(fn["name"])
            for rule in ("cyclomatic", "cognitive"):
                if rule not in jobs:
                    continue
                value = fn[rule]
                if value >= LIMIT and (old is None or value > old[rule]):
                    previous = "new function" if old is None else f"was {old[rule]}"
                    results.append((path, fn["line"], rule,
                                    f"{value} (limit < {LIMIT}; {previous})", GUIDANCE[rule]))
        if "lines" in jobs and not path.endswith("_test.go"):
            source = current_sources[path]
            count = len(source.splitlines())
            old_count = len(baseline_sources.get(path, "").splitlines())
            if count >= 500 and count > old_count:
                results.append((path, count, "lines", f"{count} (limit < 500; was {old_count})",
                                GUIDANCE["lines"]))
        if "halstead" in jobs and not path.endswith("_test.go"):
            value = new["difficulty"]
            old_value = baseline.get(path, {}).get("difficulty", 0)
            if value >= 80 and value > old_value:
                results.append((path, 1, "halstead",
                                f"difficulty {value:.2f} (limit < 80; was {old_value:.2f})",
                                GUIDANCE["halstead"]))
    return sorted(results)


def coverage_warnings(old, new):
    previous = {(row["path"], row["function"]): row for row in old}
    results = []
    for row in new:
        before = previous.get((row["path"], row["function"]))
        if (before and row["percent"] < before["percent"]) or \
                (before is None and row["percent"] < 100):
            prior_result = f"was {before['percent']:g}%" if before else "new function"
            results.append((row["path"], row["line"], "coverage",
                            f"{row['percent']:g}% ({prior_result}; target 100%)",
                            GUIDANCE["coverage"]))
    return sorted(results)


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog="Commands: setup, cleanup")
    parser.add_argument("command", nargs="?", choices=["setup", "cleanup"])
    parser.add_argument("--jobs", help="Comma-separated job names: " + ", ".join(JOBS) + "; omitted runs all")
    parser.add_argument("--json", action="store_true", help="Emit normalized JSON measurements and warnings")
    args = parser.parse_args()
    jobs = set(args.jobs.split(",")) if args.jobs else set(JOBS)
    unknown = jobs - set(JOBS)
    if unknown:
        parser.error("unknown jobs: " + ", ".join(sorted(unknown)))
    if args.command == "cleanup":
        if Path("go.mod").is_file():
            CACHE.unlink(missing_ok=True)
        return 0
    if args.command == "setup":
        try:
            return setup()
        except (LintError, OSError) as error:
            print(f"go_linter.py: {error}", file=sys.stderr)
            return 1
    if not Path("go.mod").is_file():
        print("go_linter.py: run from a Go module root", file=sys.stderr)
        return 2
    try:
        tool_path("go")
        tool_path("jj")
        for job in sorted(jobs & EXTERNAL_TOOLS.keys()):
            tool_path(EXTERNAL_TOOLS[job])
        bookmark = mainline()
        cache = read_cache(cache_key(bookmark))
        baseline_sources = revision_files(bookmark)
        current_sources = revision_files("@")
        diff = run("jj", "diff", "--from", bookmark, "--to", "@", "--git")
        with tempfile.TemporaryDirectory(prefix="go-linter-") as directory:
            executable = Path(directory) / "go_ast"
            run("go", "build", "-o", str(executable), str(HERE / "go_ast.go"))
            if "ast" not in cache["jobs"]:
                cache["jobs"]["ast"] = measurements(executable, baseline_sources)
                write_cache(cache)
            baseline = cache["jobs"]["ast"]
            current = measurements(executable, current_sources)
        current_jobs = {job: static_job_measurements(job, current, current_sources)
                        for job in sorted(jobs & {"comments", "cyclomatic", "cognitive",
                                                  "halstead", "lines"})}
        report = warnings(baseline, current, changed_lines(diff), jobs,
                          current_sources, baseline_sources)
        if "coverage" in jobs:
            if "coverage" not in cache["jobs"]:
                with baseline_workspace(bookmark) as workspace:
                    cache["jobs"]["coverage"] = coverage_measurements(workspace)
                write_cache(cache)
            current_jobs["coverage"] = coverage_measurements(Path.cwd())
            report.extend(coverage_warnings(cache["jobs"]["coverage"],
                                            current_jobs["coverage"]))
        if "crap" in jobs:
            if "crap" not in cache["jobs"]:
                with baseline_workspace(bookmark) as workspace:
                    cache["jobs"]["crap"] = crap_measurements(workspace)
                write_cache(cache)
            current_jobs["crap"] = crap_measurements(Path.cwd())
            report.extend(crap_warnings(cache["jobs"]["crap"], current_jobs["crap"]))
        if "mutation" in jobs:
            if "mutation" not in cache["jobs"]:
                with baseline_workspace(bookmark) as workspace:
                    cache["jobs"]["mutation"] = mutation_measurements(workspace)
                write_cache(cache)
            current_jobs["mutation"] = mutation_measurements(Path.cwd())
            report.extend(mutation_warnings(cache["jobs"]["mutation"],
                                            current_jobs["mutation"]))
        if "deadcode" in jobs:
            if "deadcode" not in cache["jobs"]:
                with baseline_workspace(bookmark) as workspace:
                    cache["jobs"]["deadcode"] = deadcode_measurements(workspace)
                write_cache(cache)
            current_jobs["deadcode"] = deadcode_measurements(Path.cwd())
            report.extend(deadcode_warnings(cache["jobs"]["deadcode"],
                                            current_jobs["deadcode"]))
        if args.json:
            print(json.dumps({"baseline_revision": bookmark, "jobs": current_jobs,
                              "warnings": [{"path": path, "line": line, "rule": rule,
                                            "result": result, "suggestion": guidance}
                                           for path, line, rule, result, guidance in sorted(report)]},
                             sort_keys=True))
        else:
            for path, line, rule, result, guidance in sorted(report):
                print(f"{path}:{line}: {rule}: {result}; suggestion: {guidance}")
        return 0
    except LintError as error:
        print(f"go_linter.py: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
