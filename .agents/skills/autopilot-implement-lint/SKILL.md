---
name: autopilot-implement-lint
description: Implement one issue with bounded lint feedback or project checks, then hand its diff and report to review.
disable-model-invocation: true
---

# Implement and lint one issue

Accept one `issue_ref` and unabridged `issue_body`. Use one implementer for the issue and its feedback; the implementer owns code changes. This stage schedules checks and passes their findings without inventing repair suggestions.

## Checks

Run this pipeline from the project root on every pass. Let `pr_lint` select the jobs and feedback scope.

```sh
~/dotfiles/bin/pr_lint --json | ~/dotfiles/bin/lint_feedback
```

Check the diff for causality before fixing anything. Leave unrelated findings alone. A failed diff is an error. Never silently widen the scope.

Keep the full JSON local if needed. Pass only the formatter's output to agents. It groups repeated diagnostics and suggestions, preserves paths and ranges, and reports execution errors even outside the diff. Send each suggestion once. Pass a clean or unavailable result in one line. Do not send raw JSON, passing measurements, or previous rounds of feedback.

If lint is unavailable, run the project's documented checks after implementation and report their results. If a job requests setup, run the exact setup command and retry the original check. Record failed jobs and keep findings from successful jobs. Findings are advisory. Run checks without `--fix` so lint never edits unrelated files.

## Feedback loop

Give the implementer the complete issue and request implementation. After edits, rerun the pipeline and pass its compact feedback to the implementer.

One lint iteration is **one lint run followed by the implementer's response**, including a response that leaves advisory findings unresolved. Stop intermediate runs when the implementer is done or after five iterations. Setup and retries consume no iterations.

After the loop, run **one** full check for the review handoff. Do not start another fix loop for its findings.

## Handoff

Pass the issue reference, complete issue body, current diff, final compact feedback, project checks, execution errors, and iteration count to review. For a Jujutsu project use `jj diff --from 'trunk()' --to @` unless the repo specifies another comparison.
