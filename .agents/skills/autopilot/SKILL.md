---
name: autopilot
description: Take an idea, issue, issue list, or issue directory through implementation, checks, and bounded independent review.
disable-model-invocation: true
---

# Autopilot

Read and apply `~/dotfiles/.agents/skills/autopilot-intake/SKILL.md` once in the parent conversation. It returns an ordered list of absolute issue paths and unabridged issue bodies. Process that list sequentially, completing each issue's pipeline before starting the next. Existing issues skip interview and issue creation. Do not publish issues or changes externally unless separately requested.

For each issue, keep a separate run record: issue, current diff, check results, compact lint feedback, review state, and counters for pre-review lint iterations, post-review lint iterations, and review rounds. Use the same implementer throughout that issue. Preserve the full issue and latest compact feedback at every handoff.

## Implement and review

1. Read and apply `~/dotfiles/.agents/skills/autopilot-implement-lint/SKILL.md` in composed mode. It allows at most **five** pre-review lint iterations, and makes one full check for the review handoff. Carry `lint unavailable` and documented project checks forward when no adapter applies. Record errors and incomplete checks; continue to review when implementation exists.
2. Read and apply `~/dotfiles/.agents/skills/autopilot-review/SKILL.md` one round at a time using its orchestrator mode. Preserve its cumulative state and three-round cap across calls. Each round gives three independent reviewers the same issue, diff, and latest compact lint feedback; only the implementer edits. Pass the refreshed diff and compact feedback into the next round.
3. After a review-driven edit, rerun the same compact feedback pipeline when an adapter applies. A run followed by the implementer's response uses one of **two post-review lint iterations for this issue**, regardless of review round. Execute the launcher's exact setup command and retry without consuming an iteration. If lint is unavailable, rerun affected documented project checks. Identify when a report measured an earlier revision.

After review stops, make **one** end-of-run full check through the same compact feedback pipeline. This is separate from the pre-review full check. Do not start another feedback loop for new findings. Warnings remain advisory; record setup, output, and execution failures as errors. When lint is unavailable, include the final documented project checks instead.

## Finish

If a stage cannot continue, return its partial report. Then continue with the next independent issue; report dependent issues blocked by an unfinished prerequisite.

Return a report per issue with `issue_ref`, change summary and current diff, tests and project checks, final lint status and unresolved warnings, review rounds and resolved or unresolved findings, iteration counts, execution errors, and incomplete checks. Preserve rule guidance and reviewer attribution.
