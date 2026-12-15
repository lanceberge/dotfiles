---
name: poteto-full
description: Implement, lint, review
disable-model-invocation: true
---

# Poteto full

The parent runs these stages in order. Resolve sibling skill paths relative to this file. Give workers only their assigned stage.

1. Apply `../poteto-mode/SKILL.md` and the matching playbook to implement and verify the request. Defer playbook commits, review, publishing, and final handoff until the stages below finish.
2. Run `../lint-loop/SKILL.md` on the implementation. Reuse a completed run if it already checked the same edits. Keep the latest grouped feedback and any check failures.
3. Run `../thermos/SKILL.md` once with the original goal, constraints, updated task diff including lint fixes, and compact lint feedback. Get a subagent to implement the feedback
4. Repeat lint loop but with one max iteration

If the user requests whole-repo linting, apply that scope to both lint-loop runs.

Report remaining lint loop failures if there are any.

For an existing change that only needs review, go straight to Thermos. Skip lint and review for other read-only tasks.

Verify the final changes and report the outcome once. Distinguish completed checks from remaining findings or incomplete review. Only publish when authorized.
