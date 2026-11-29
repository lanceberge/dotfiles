---
name: resolving-merge-conflicts
description: "Use when you need to resolve an in-progress jj rebase conflict."
---

1. Run jj log. Remember the current commit's change id
2. Find the first conflicted commit using jj log
3. run `jj new` on that commit
4. **Find the primary sources** for each conflict. Understand deeply why each change was made, and what the original intent was. Read the commit messages, check the PRs, check original issues/tickets.
5. **Resolve each hunk.** Preserve both intents where possible. Where incompatible, pick the one matching the merge's stated goal and note the trade-off. Do **not** invent new behaviour. Always resolve; never `--abort`.
6. run `jj squash`
7. Discover the project's **automated checks** and run them — typically typecheck, then tests, then format. Fix anything the merge broke.
8. Repeat steps 2-7 until there are no more conflicted commits
9. Return to the original commit from step 1
