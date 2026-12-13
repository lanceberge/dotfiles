"""Select lint adapters and commands from the project root."""

from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
from functools import cache
import os
from pathlib import Path
import subprocess
from types import ModuleType


@dataclass(frozen=True)
class Rule:
    command: tuple = ()
    pattern: str | tuple[str, ...] | None = None
    repo: Path | None = None
    adapter: ModuleType | None = None

    def applies_here(self):
        return self.repo is None or self.repo == Path.cwd()

    def jobs(self, name):
        return self.adapter.JOBS if self.adapter else (name,)

    def targets(self):
        if not self.applies_here():
            return []
        if not self.pattern:
            return [None]
        if isinstance(self.pattern, str) and self.pattern.startswith("./") and not any(
                c in self.pattern for c in "*?["):
            path = Path(self.pattern)
            return [path] if path.is_file() and not path.is_symlink() else []
        patterns = (self.pattern,) if isinstance(self.pattern, str) else self.pattern
        return [path for path in project_files()
                if any(fnmatchcase(str(path) if "/" in pat else path.name, pat.removeprefix("./"))
                       for pat in patterns)]


@cache
def project_files():
    result = subprocess.run(
        ["rg", "--files", "--null", "--hidden", "--no-require-git",
         "--glob", "!{.git,.jj,node_modules,.venv,elpaca,var}"], capture_output=True)
    if result.returncode not in (0, 1):
        raise RuntimeError(result.stderr.decode(errors="replace").strip())
    return sorted(Path(os.fsdecode(name)) for name in result.stdout.split(b"\0")
                  if name)


def on_file(pattern, *command):
    return Rule(command=command, pattern=pattern)


def when_file(pattern, adapter):
    return Rule(pattern=pattern, adapter=adapter)


def in_repo(repo, command, *args):
    rule = command if isinstance(command, Rule) else Rule(command=(command, *args))
    return replace(rule, repo=Path(repo).expanduser().resolve())


def run_command(rule, targets, json_output):
    errors = []
    for path in targets:
        argv = rule.command if path is None else [*rule.command, path.absolute()]
        result = subprocess.run(argv, capture_output=json_output, text=True)
        if result.returncode:
            label = path or argv[0]
            detail = (result.stderr or result.stdout or "").strip()
            errors.append(f"{label} exited with status {result.returncode} {detail}".rstrip())
    return errors
