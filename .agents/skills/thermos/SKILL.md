---
name: thermos
description: "Launch both thermo-nuclear review subagents in parallel, then synthesize their findings. Use for thermos, double thermo review, or combined bug/security and code-quality branch audits."
disable-model-invocation: true
---

# Thermos

Run the two thermo review passes as async background subagents in parallel, then synthesize their results.

## Workflow

1. Determine the review scope from the user request, or if none is given, then review the `jj diff --git -r master..@`. Use `main` instead of `master` if there's no master.
2. Gather the diff and any file/context excerpts needed for reviewers to evaluate the change without guessing.
3. Launch both reviewers in parallel. Use the first two distinct available models from `interrogate reviewers` in `~/.cursor/rules/pstack-models.mdc`, in role order with their configured efforts. If needed, use other available models and disclose substitutions. Use `run_in_background: true` and the named subagent types where supported. Otherwise use general-purpose subagents with the corresponding skill. Resolve paths relative to this file.
   - `subagent_type: "thermo-nuclear-review-subagent"` with `../thermo-nuclear-review/SKILL.md` for bugs, breakages, security, devex regressions, feature-flag leaks, and other branch-audit risks.
   - `subagent_type: "thermo-nuclear-code-quality-review-subagent"` with `../thermo-nuclear-code-quality-review/SKILL.md` for maintainability, structure, file-size growth, spaghetti, abstractions, and codebase-health risks.
4. Give both reviewers the same scoped diff and file context, require read-only review, and ask each to return prioritized findings with file references and evidence.
5. After both finish, synthesize the results with findings first, deduplicated across reviewers. Weight overlapping findings more heavily, resolve disagreements with your own judgment, and keep summaries brief.

If individual background summaries are already visible to the user, do not restate them wholesale. Surface the unified verdict, the highest-signal findings, and any remaining uncertainty.
