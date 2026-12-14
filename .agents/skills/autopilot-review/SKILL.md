---
name: autopilot-review
description: Run a bounded three-reviewer maintainability loop for one implemented local issue and return resolved and unresolved findings.
disable-model-invocation: true
---

# Review one implemented issue

Accept `issue_ref`, the complete `issue_body`, the current diff, and the final compact lint feedback from implementation. Send each group of locations and its suggestion once. If given raw JSON, pipe it through `~/dotfiles/bin/lint_feedback` before the handoff. Omit raw JSON from the review packet. The same stage can be called on its own with these inputs.

For each round, freeze one review packet containing the **same** unabridged issue body, current diff, and latest available compact lint feedback. Give that packet to three distinct subagents. Tell each to explicitly read and apply `~/dotfiles/.agents/skills/thermo-nuclear-code-quality-review/SKILL.md` and report actionable findings with file, location, impact, and remedy. Reviewers are read-only: they must not change code. Do not give a reviewer another reviewer's prompt, findings, or conversation before all three have reported. If the diff changes, freeze a fresh packet for the next round; identify when its compact lint feedback describes an earlier revision.

After all three reports arrive, group findings by underlying problem and proposed remedy, not merely matching words or line numbers. Keep separate concerns separate. Record every reporting reviewer and round on each grouped finding. Send the implementer one actionable list with the issue, current diff, and grouped findings. Only the implementer edits code. One round includes all three reviews, deduplication, and the implementer's response, including a response that makes no edits.

Stop when no actionable findings remain or after **three rounds**. Verify claimed resolutions against the revised diff or a later review; do not mark a finding resolved solely because the implementer says it is fixed. Carry forward declined, unverified, and still-reported findings as unresolved. Return `issue_ref`, the current diff, the latest compact lint feedback, the number of review rounds, and both `resolved_findings` and `unresolved_findings`. Each finding retains its location, impact, remedy, and reviewer attribution. Report any reviewer failure or incomplete review instead of treating it as approval.

When an orchestrator needs to run checks between review rounds, accept its prior review state and perform **one** round before returning that state, the refreshed diff, and whether review is finished. Keep the cumulative round count and finding attribution; resuming never resets the three-round cap. Without an orchestrator, run the complete loop above.
