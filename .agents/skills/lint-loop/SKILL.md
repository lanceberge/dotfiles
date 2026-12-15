---
name: lint-loop
description: Run compact lint feedback in poteto-full or when asked for a lint loop. Fix findings introduced by the task for up to five iterations.
---

# Lint loop

Skip read-only tasks. From the project root, run the same pipeline on every pass. Let `pr_lint` select the jobs and feedback scope.

```sh
~/dotfiles/bin/pr_lint --json | ~/dotfiles/bin/lint_feedback
```

Findings are advisory.

1. If clean or out of scope, stop. If lint is unavailable, use the project's documented checks.
2. Get a subagent to implement fixes
3. Repeat 1 and 2 until completion, stopping at 5 max iterations, or at whatever number of max iterations you were instructed to use
