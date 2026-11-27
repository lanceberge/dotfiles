---
name: iterate-workflow
description: Use conversation context to improve the user's agentic tooling
disable-model-invocation: true
---

Improve on the user's workflow. Invocation of this skill means that the agent, you, has executed a task in a way not-desired by the user. Make suggestions in order to ensure that these specific mistakes don't happen again.

# Steps
1. identify which skills or tools were used by reviewing the context of the conversation. Global skills are in `~/dotfiles/.agents/skills`, project-local skills will be in the current project at `./.agents/skills`.
2. identify which mistakes were made. these will either be pointed out to you by the user explicitly in the invocation to iterate-workflow, or should be obvious given the context. For example, if the user asked you to implement something, then followed up with additional feedback, most likely they want to avoid needing to suggest that additional feedback again
3. suggest ways to improve the skills or tooling to avoid these mistakes happening again
4. iterate on the user's feedback by amending the plan. **Avoid** Implementing your suggestions until the user explicitly says to

## Rules for Suggestions

1. Prefer deterministic solutions
2. Prefer to use solutions that minimize token-usage
3. Ensure that the agent's context window is as tightly focused as possible on important things that can't be deterministically validated
4. Ensure that validation rules tell the agent exactly what to fix and where
5. Provide your suggestions to the user focusing on how they will work at a high-level. Avoid listing every file that will be modified

## Rules for Implementing Fixes

1. Only implement your suggestions once the user explicitly says to
2. If updating skills, use `~/dotfiles/.agents/skills/writing-great-skills/SKILL.md`

## Example

An agent was writing code using inline fully-qualified paths instead of just imports and the users asked to rewrite it in a call to `iterate-workflow` after calling a skill called `implement`.

A reasonable fix is to determine if there is a post-run script in `implement`. Then you could either create or extend the script with ast-grep rules that error if there are fully-qualified paths and tell the agent exactly what to fix.

A run of this script should tell the agent:

Error: Fully-qualified paths
<file path1>:<line_number>: java.sql.Date
<file_path2>:<line_number>: java.util.com.acme.avro.User

Guidance: Add import statements instead of fully-qualified paths

Identify this then propose the plan to the user
