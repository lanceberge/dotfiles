# Autopilot and Go lint feedback

Status: ready-for-agent

## Problem Statement

The owner wants an orchestrator that can turn an idea or an existing issue into an implemented, linted, and rigorously reviewed change. The current Go lint runner prints whole-module output and returns a failure for any tool failure, so agents cannot reliably distinguish new quality problems from existing debt or know what to fix. Manual interpretation wastes time and can let a later edit reintroduce a problem.

## Solution

Provide an autopilot skill composed of three independently usable skills: intake, implementation with lint feedback, and three-reviewer quality review. The orchestration works for any project language; Go is the first deterministic lint adapter. A Python wrapper compares the current Jujutsu working-copy commit with the repository's `main` or `master` bookmark, caches machine-readable baseline measurements for the duration of the run, and emits deterministic, readable warnings with locations, measured changes, thresholds, and fixed repair suggestions. Findings are advisory; unavailable tools and failed executions in a configured adapter are errors. A project without a supported lint adapter still proceeds through implementation and review, with lint marked unavailable. All skill definitions and planning documents live under skills.

## User Stories

1. As the owner, I want to invoke autopilot with an idea, so that it can develop a ready implementation plan before coding.
2. As the owner, I want to invoke autopilot with an existing issue, so that it skips the interview and issue creation.
3. As the owner, I want intake to use `grill-with-docs` and `to-issues`, so that the issue reflects the decisions made in the interview.
4. As the owner, I want intake, implementation with lint, and review to be callable independently, so that I can reuse each stage.
5. As an implementer, I want lint to compare `@` against the mainline bookmark, so that old debt does not dominate the feedback.
6. As an implementer, I want a cached baseline, so that repeated lint iterations do not repeat mainline coverage and mutation checks.
7. As an implementer, I want deterministic JSON measurements and comparison, so that warnings do not depend on an agent interpreting raw tool output.
8. As an implementer, I want warnings with file and line number, so that I can locate the affected code quickly.
9. As an implementer, I want a fixed suggestion in each warning, so that the next action is clear without spending tokens on generic lint explanation.
10. As an implementer, I want newly added comments reported, so that explanatory comments do not hide avoidable code complexity.
11. As an implementer, I want required Go directives and exported declaration documentation excluded from comment warnings, so that necessary comments do not create noise.
12. As an implementer, I want complexity and related static metrics compared at function level when practical, so that untouched functions stay quiet.
13. As an implementer, I want new functions checked against stated limits, so that new code above a limit is visible.
14. As an implementer, I want existing functions warned on only when they worsen and exceed a limit, so that improvements and old unchanged violations stay quiet.
15. As an implementer, I want newly introduced diagnostics in untouched files reported, so that removing a call can also prompt removal of the now-unused helper.
16. As an implementer, I want coverage declines reported even when the affected function was not edited, so that test changes cannot silently weaken coverage.
17. As an implementer, I want to select lint jobs by name, so that passing checks can be skipped during intermediate iterations.
18. As the owner, I want a final full lint run, so that checks skipped earlier cannot hide a regression.
19. As the owner, I want lint warnings to remain advisory, so that the pipeline can finish and report unresolved concerns.
20. As the owner, I want missing lint tools to produce an exact setup command, so that the agent can repair the environment automatically.
21. As the owner, I want the setup command to install supported tools on Arch Linux and macOS, so that the same workflow runs on both systems.
22. As the owner, I want five pre-review lint iterations at most, so that an agent cannot loop indefinitely.
23. As the owner, I want three independent thermo-nuclear reviewers, so that maintainability concerns receive separate scrutiny.
24. As an implementer, I want deduplicated review findings, so that I address each underlying concern once.
25. As the owner, I want no more than three review rounds and two post-review lint iterations, so that review converges within a bounded budget.
26. As the owner, I want the final report to include unresolved lint and review findings, so that I can decide what to do next.
27. As the owner, I want the temporary baseline removed when autopilot finishes, so that a later run starts from the correct mainline state.
28. As a future maintainer, I want the wrapper to accommodate another language adapter later, so that Go-specific rules do not shape the entire interface.
29. As the owner of a non-Go project, I want autopilot to complete intake, implementation, testing, and review even without a lint adapter, so that the pipeline is useful across languages.

## Implementation Decisions

- The first deterministic lint adapter is Go; the skills and orchestrator are language-agnostic. Keep the existing Go lint checks and their printed limits: cyclomatic and cognitive complexity below 22, Halstead difficulty below 80, Go file length below 500 lines, statement coverage at 100%, CRAP below 25, and zero surviving mutants or dead/redundant code findings.
- Use a Python wrapper and machine-readable JSON, not SQLite. Preserve the existing Go runner's useful launcher behavior while rehosting its implementation within the permitted skills or lint area; add stable job names, `--jobs` selection, setup, and structured output. All jobs run by default.
- Use `jj diff --from <mainline> --to @` as the current diff. Select the repository's `main` or `master` bookmark. Use a disposable Jujutsu workspace of mainline for whole-module baseline checks.
- Cache baseline JSON in `.user-local` for one autopilot run. Create it when absent, key it to the mainline revision and tool/config versions, and remove it at autopilot completion. A changed key forces regeneration.
- The wrapper creates the readable report from baseline JSON and current-run JSON. Each warning names a file, line, rule, measured result and threshold or delta as applicable, and a fixed rule-specific suggestion. The skill carries no context-specific fix prose.
- For static function metrics, intersect diff line ranges with Go function ranges obtained through Go's parser. Treat renamed functions as new. New functions warn only if above a stated limit; existing modified functions warn only if their result worsens and violates the limit. File-level metrics use changed files.
- Comment warnings apply only to newly added Go comment lines, with line numbers. Exclude necessary directives and exported declaration documentation. No comment present only on mainline is reported.
- A diagnostic newly appearing relative to baseline can be reported outside changed lines. Dynamic coverage declines can likewise be reported for untouched functions. Existing unchanged diagnostics and metrics remain quiet.
- Warnings do not fail lint. Missing tools, setup failures, malformed outputs, and check execution errors do fail with an actionable message. Missing tools instruct the agent to run `go_linter.py setup` and retry without deliberation.
- The lint stage detects whether a supported adapter applies. If none applies, it records `lint unavailable` and continues with the project's documented tests and checks where available; this is distinct from a configured adapter whose required tool is missing.
- Intermediate lint runs can select only unfinished jobs. Reuse passing results during an iteration, then run all jobs once at the end of each lint stage. The final full run does not start a new fix loop.
- A lint iteration is one lint run followed by an implementer response; baseline measurement does not count. The pre-review stage allows at most five iterations. The post-review stage allows at most two total lint iterations across the review loop.
- Review runs three independent subagents using `thermo-nuclear-code-quality-review`, with the issue, diff, and final lint report. Reviewers report independently; the orchestrator deduplicates findings; the implementer makes changes. Allow at most three review rounds.
- Intake uses `grill-with-docs`, then `to-issues`, unless an issue was supplied. Autopilot composes intake, implementation/lint, and review. Skill and wrapper implementation changes stay within the skills area or the lint entry-point area.

## Testing Decisions

- Prefer the highest behavioral seam: invoke the Python lint entry point against small temporary Jujutsu Go repositories with controlled mainline and working-copy revisions, then assert exit status and normalized warnings. This verifies diff selection, baseline comparison, changed-function filtering, job selection, and cleanup together.
- Cover comment additions versus unchanged comments, new functions below and above limits, existing functions worsening above limits, new diagnostics in untouched files, coverage decline after a test edit, missing tools, cache invalidation, and the one-time final full run.
- Use stub tool commands and fixture JSON for expensive or platform-specific tools; add a small integration smoke test for real Go parsing and Jujutsu diff boundaries. Avoid tests that merely mirror string templates.
- Verify skill orchestration through a simulated issue and stub agents: intake skip behavior, five/two/three budgets, independent reviewer inputs, deduplication, and unresolved-finding handoff. The existing repository has no comparable tests for this lint runner, so these are new behavioral seams.
- Include a non-Go fixture showing that intake, implementation, project checks, and review complete with lint explicitly marked unavailable.

## Out of Scope

- Deterministic lint adapters beyond Go. Autopilot orchestration remains available for other languages.
- Publishing a pull request or deploying code.
- Hard-blocking a change because of quality warnings.
- A persistent database or cache retained after autopilot completes.
- Special handling for every rename or move edge case in the first version.

## Further Notes

- The local Markdown issue files live under `.user-local/autopilot/issues` and are the issue tracker for this feature. Their status is `ready-for-agent`.
- The first implementation should investigate exact output formats and use structured tool output where available. If a tool cannot provide a stable comparable result, keep its execution status explicit and avoid inventing a regression.
- The existing lint runner runs whole-module jobs concurrently and does not yet install or normalize optional tools. Preserve useful launcher behavior while making the comparison deterministic.
- The current `bin/pr_lint` path is an executable file, while the requested `bin/pr_lint/**` target implies a directory. The implementation must resolve that path collision without editing outside the permitted skills or lint area; placing the new Python entry point within skills is acceptable if preserving the old command path would require an out-of-scope edit.
