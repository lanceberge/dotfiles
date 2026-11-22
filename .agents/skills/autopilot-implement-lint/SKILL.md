---
name: autopilot-implement-lint
description: Implement one issue with bounded lint feedback or project checks, then hand its diff and report to review.
disable-model-invocation: true
---

# Implement and lint one issue

Accept one `issue_ref` and unabridged `issue_body`. Use one implementer for the issue and its feedback; the implementer owns code changes. This stage schedules checks and passes their findings without inventing repair suggestions.

## Checks

From the project root, run `~/dotfiles/bin/pr_lint --json` before implementation. Preserve its report as the initial measurement. This run has no implementer response and consumes **zero** lint iterations. If the report says `status: unavailable`, record `lint unavailable`, then find and run the project's documented checks after implementation. Continue to review with their results.

If the launcher reports a missing tool, run its exact setup command and retry the same invocation. Setup and retry consume no lint iteration. If setup fails or the error recurs, record the error and incomplete jobs; a configured adapter failure is not `lint unavailable`.

## Feedback loop

Give the implementer the full issue and initial report or check status, then request an implementation. Where an adapter applies, run affected jobs after edits with `~/dotfiles/bin/pr_lint --json --jobs <comma-separated names>`. A passing job may be skipped when an edit cannot affect it; rerun jobs affected by later edits. Pass every warning and the launcher's exact suggestion to the implementer.

One lint iteration is **one lint run followed by the implementer's response**, including a response that leaves advisory warnings unresolved. Stop intermediate runs when the implementer is done or after five such iterations. Baseline measurement, setup, and retries do not increment the count. Warnings are advisory; do not use them as a hard gate. Execution or setup failures are recorded as errors.

After the feedback loop, make **one** final `~/dotfiles/bin/pr_lint --json` run with all jobs. Do not start another fix loop for its findings. If lint is unavailable, use the documented project checks as the final check report.

## Handoff and cleanup

Pass to review: `issue_ref`, complete `issue_body`, the current diff against `main` or `master` when available, the final lint report or `lint unavailable` status, project-check results, unresolved warnings, execution errors, and the number of iterations used. Preserve measurements and suggestions verbatim.

If called alone, run `~/dotfiles/bin/pr_lint cleanup` at stage completion or failure. If called by autopilot, leave cleanup to the orchestrator. Report cleanup failures; do not remove unrelated project data.
