"""Check the current Mix project."""

from functools import cached_property, partial
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from shared.lines import check_length
from shared.report import MissingTool, finding
from shared.rules import project_files


HELPER = Path(__file__).with_name("elixir_linter.exs")
EXTERNAL = {"credo", "cyclomatic", "dupl"}


def run(job, paths=()):
    env = os.environ.copy()
    if job in EXTERNAL:
        env["HEX_OFFLINE"] = "1"
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / "findings.json"
        try:
            result = subprocess.run(
                ["elixir", HELPER, job, output],
                env=env,
                text=True,
                input=json.dumps(paths),
                capture_output=True,
            )
        except FileNotFoundError as error:
            raise MissingTool("elixir") from error
        if result.returncode == 78 and job in EXTERNAL:
            raise MissingTool("Credo and ExDNA")
        if result.returncode:
            raise RuntimeError(
                (result.stdout + result.stderr).strip()
                or f"elixir exited {result.returncode}"
            )
        with output.open() as report:
            return json.load(report)


def setup(jobs):
    if set(jobs) & EXTERNAL:
        run("setup")
    elif set(jobs) - {"lines"} and not shutil.which("elixir"):
        raise MissingTool("elixir")


class Lint:
    def __init__(self, targets, fix):
        (self.project,) = targets

    @cached_property
    def paths(self):
        return [
            str(path)
            for path in project_files("deps", "_build")
            if path.suffix in {".ex", ".exs"}
        ]

    def lines(self):
        return check_length(
            path for path in self.paths if not path.endswith("_test.exs")
        )

    def check(self, job):
        if not self.paths and job in EXTERNAL:
            return
        for item in run(job, self.paths):
            yield finding(**item)


JOBS = {
    name: partial(Lint.check, job=name)
    for name in (
        "comments",
        "style",
        "cyclomatic",
        "credo",
        "dupl",
        "deadcode",
        "coverage",
    )
}
JOBS["lines"] = Lint.lines
