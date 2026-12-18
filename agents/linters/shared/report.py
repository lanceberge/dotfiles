"""Common diagnostic and job result format for pr_lint."""

import json
from pathlib import Path


class MissingTool(RuntimeError):
    def __init__(self, name):
        super().__init__(f"Missing required tool: {name}")
        self.setup = f"{Path(__file__).resolve().parents[1] / 'pr_lint'} setup"


def finding(path, line, rule, message, suggestion=None, *, severity="warning", **details):
    end = details.get("end_line")
    if not isinstance(line, int) or line < 1 or (end is not None and end < line):
        raise ValueError(f"Invalid {rule} location in {path}: {line}")
    for field in ("column", "end_column", "end_line"):
        position = details.get(field)
        if position is not None and (not isinstance(position, int) or position < 1):
            raise ValueError(f"Invalid {field} for {rule} in {path}:{line}")
    if severity not in ("warning", "info", "error") or not isinstance(message, str):
        raise ValueError(f"Invalid {rule} diagnostic in {path}:{line}")
    item = dict(path=str(path), line=line, rule=rule, severity=severity, message=message)
    if suggestion:
        item["suggestion"] = suggestion
    item.update((key, value) for key, value in details.items() if value is not None)
    return item


def location_key(item):
    return (item["path"], item["line"], item.get("column", 0),
            item.get("end_line", item["line"]), item.get("end_column", 0))


def job_error(error):
    result = {"status": "error", "error": str(error) or type(error).__name__}
    if isinstance(error, MissingTool):
        result["setup"] = error.setup
    return result


def finding_key(item):
    return location_key(item), item["rule"], json.dumps(item, sort_keys=True, allow_nan=False)


def merge_jobs(previous, current):
    if previous is None:
        return current
    result = {**previous, **current}
    errors = dict.fromkeys(job["error"] for job in (previous, current) if job["status"] == "error")
    if errors:
        result.update(status="error", error="\n".join(errors))
    if "findings" in result:
        result["findings"] = sorted(previous.get("findings", []) + current.get("findings", []), key=finding_key)
    return result


def run_job(check, *args):
    findings = []
    try:
        for item in check(*args):
            findings.append((finding_key(item), item))
        result = {"status": "ok"}
    except Exception as error:
        result = job_error(error)
    if findings or result["status"] == "ok":
        result["findings"] = [item for _, item in sorted(findings, key=lambda pair: pair[0])]
    return result
