"""Select lint adapters and commands from the project root."""

from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
from functools import cache
import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import ModuleType

from .report import MissingTool, finding


@dataclass(frozen=True)
class RepoRule:
    root: Path
    jj_diff: bool
    workdir: Path


@dataclass(frozen=True)
class Rule:
    command: tuple = ()
    pattern: str | tuple[str, ...] | None = None
    repo: Path | None = None
    adapter: ModuleType | None = None
    jobs: tuple[str, ...] | None = None

    def available_jobs(self, name):
        return self.adapter.JOBS if self.adapter else self.jobs or (name,)

    def selected_jobs(self, name, requested, fix):
        available = self.available_jobs(name)
        if requested:
            return [job for job in available if job in requested]
        defaults = getattr(
            self.adapter, "FIX_JOBS" if fix else "DEFAULT_JOBS", available
        )
        if self.jobs is None:
            return defaults
        return [job for job in defaults if job in self.jobs]

    def targets(self, repo_root=None):
        if self.repo is not None and self.repo != (repo_root or Path.cwd()):
            return []
        if not self.pattern:
            return [None]
        if (
            isinstance(self.pattern, str)
            and self.pattern.startswith("./")
            and not any(c in self.pattern for c in "*?[")
        ):
            path = Path(self.pattern)
            return [path] if path.is_file() and not path.is_symlink() else []
        patterns = (self.pattern,) if isinstance(self.pattern, str) else self.pattern
        return [
            path
            for path in project_files()
            if any(
                path.full_match(pat.removeprefix("./"))
                if "/" in pat
                else fnmatchcase(path.name, pat)
                for pat in patterns
            )
        ]


@cache
def project_files(*excluded):
    result = subprocess.run(
        [
            "rg",
            "--no-config",
            "--files",
            "--null",
            "--hidden",
            "--no-require-git",
            "--glob",
            "!{.git,.jj,.user-local,node_modules,.venv,elpaca,var}",
            *(flag for path in excluded for flag in ("--glob", f"!{path}")),
        ],
        capture_output=True,
    )
    if result.returncode not in (0, 1):
        raise RuntimeError(result.stderr.decode(errors="replace").strip())
    return sorted(
        Path(os.fsdecode(name)) for name in result.stdout.split(b"\0") if name
    )


def on_file(pattern, *command):
    return Rule(command=command, pattern=pattern)


def command_jobs(pattern, *command, jobs):
    return Rule(command=command, pattern=pattern, jobs=jobs)


def run_command_job(rule, job, *args):
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / "report.json"
        try:
            result = subprocess.run(
                [*rule.command, job, output, *args],
                capture_output=True,
                text=True,
            )
        except FileNotFoundError as error:
            raise MissingTool(rule.command[0]) from error
        if result.returncode == 78 and output.is_file():
            raise MissingTool(json.loads(output.read_text()))
        if result.returncode:
            raise RuntimeError(
                (result.stdout + result.stderr).strip()
                or f"{rule.command[0]} exited {result.returncode}"
            )
        return [finding(**item) for item in json.loads(output.read_text())]


def when_file(pattern, adapter, *, jobs=None):
    if jobs is not None:
        jobs = (jobs,) if isinstance(jobs, str) else tuple(jobs)
        if unknown := set(jobs) - adapter.JOBS.keys():
            raise ValueError(
                f"Unknown jobs for {adapter.__name__}: {', '.join(sorted(unknown))}"
            )
    return Rule(pattern=pattern, adapter=adapter, jobs=jobs)


def when_repo(repo, *, jj_diff=False, workdir="."):
    workdir = Path(workdir)
    if workdir.is_absolute() or ".." in workdir.parts:
        raise ValueError(
            f"Expected a directory relative to the repository root: {workdir}"
        )
    return RepoRule(Path(repo).expanduser().resolve(), jj_diff, workdir)


def in_repo(repo, command, *args):
    rule = command if isinstance(command, Rule) else Rule(command=(command, *args))
    return replace(rule, repo=Path(repo).expanduser().resolve())


def run_command(rule, targets):
    errors = []
    for path in targets:
        argv = rule.command if path is None else [*rule.command, path.absolute()]
        result = subprocess.run(argv, capture_output=True, text=True)
        if result.returncode:
            label = path or argv[0]
            detail = (result.stderr or result.stdout or "").strip()
            errors.append(
                f"{label} exited with status {result.returncode} {detail}".rstrip()
            )
    if errors:
        raise RuntimeError("\n".join(errors))
