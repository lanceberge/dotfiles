---
name: lint-loop
description: Run compact lint feedback after code changes in poteto-mode or when asked for a lint loop. Fix findings introduced by the task and recheck once.
---

# Lint loop

Skip read-only tasks. From the project root, run the same pipeline on every pass. Let `pr_lint` select the jobs and feedback scope.

```sh
~/dotfiles/bin/pr_lint --json | ~/dotfiles/bin/lint_feedback
```

Findings are advisory. Keep automatic fixes off.

1. If clean or out of scope, stop. If lint is unavailable, use the project's documented checks.
2. Check the diff for causality. Fix only findings introduced by this task. If another agent owns the edits, send it only the relevant grouped output, once.
3. After fixes, rerun the pipeline once and stop. Report remaining relevant findings and execution failures. Never treat a failed check as a clean run.
