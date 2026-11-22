---
name: autopilot-intake
description: Turn an idea, issue, issue list, or issue directory into ordered local Markdown issue handoffs.
disable-model-invocation: true
---

# Autopilot intake

Run this stage once in the parent conversation. Return an ordered `issues` list for implementation.

## Existing issues

Accept one issue path, a list of issue paths, or a directory containing issue Markdown files. Resolve each path to an absolute path, read every file in full, and deduplicate paths. For a directory, include its direct Markdown issue files. Order issues by their stated dependencies; retain list order or filename order among independent issues. Report an ambiguous reference, unreadable file, or dependency cycle instead of treating it as a new idea.

Existing issues skip interviews and issue creation. Leave their files unchanged. Return one handoff for each issue, including its full requirements.

## Idea

For an idea, read and apply `~/dotfiles/.agents/skills/grill-with-docs/SKILL.md` in the parent conversation, then `~/dotfiles/.agents/skills/to-issues/SKILL.md` on the resulting plan. Tell the issue-creation stage to create issues only in the local Markdown tracker at `.user-local/autopilot/issues/`. Read every resulting file and order it by dependencies. Do not publish to an external tracker.

## Handoff

For each issue, return `issue_ref` as its stable absolute Markdown path and `issue_body` as its complete, unabridged contents. Pass both fields to the implementation stage.
