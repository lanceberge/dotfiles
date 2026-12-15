---
name: lint-loop
description: Run compact lint feedback in poteto-full or when asked for a lint loop. Fix findings in the selected scope for up to five iterations.
---

# Lint loop

Skip read-only tasks. From the project root, run the same pipeline on every pass. Feedback defaults to changed lines from `trunk()` to `@`. For a per-repo whole-repo default, add `when_repo("~/path/to/repo", jj_diff=False)` to `REPO_RULES` in `~/dotfiles/agents/linters/pr_lint`.

```sh
~/dotfiles/agents/linters/pr_lint --json | ~/dotfiles/agents/linters/lint_feedback
```

If the user requests whole-repo linting, pass `--whole-repo` to `lint_feedback` on every pass and include findings anywhere in the repo. Findings are advisory.

1. If clean or out of scope, stop. If lint is unavailable, use the project's documented checks.
2. Get a subagent to implement fixes
3. Repeat 1 and 2 until completion, stopping at 5 max iterations, or at whatever number of max iterations you were instructed to use
