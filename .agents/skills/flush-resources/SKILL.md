---
name: flush-resources
description: Save reusable resources added or used in the current session to the user's public or private load_resources catalog.
disable-model-invocation: true
---

# Flush resources

1. Ask the user, “Is this repo public or private?” Wait for their answer. For public repos, edit `~/dotfiles/agents/resource_catalog.py`. For private repos, edit `~/priv-agents/agents/resource_catalog.py`.
2. Review the conversation, documents opened, commands used, and files added or updated during this session. Pick sources that would help someone doing similar work again. Use the session diff to locate new guides and the conversation to recover URLs or existing docs that the diff would miss.
3. Read the chosen catalog and follow its existing structure. Reuse resource IDs and rules where possible. Prefer `type="in_repo"` with a tracked filename for a repo document, `web` for a URL, `file` for a fixed path, or `command` for a repeatable lookup. Give each entry a title and a concrete `use_when`. Keep private paths, URLs, and project details in the private catalog.
4. Add or update the matching rules. Scope project-specific sources with `in_repo` and language-specific sources with `on_file`. Reuse relevant tags. Use `on-match` for task guides, `on-request` for deeper references, and `always` for core context. If everything useful is already covered, report that and finish.
5. From the original project directory, run `load_resources list tags` and `load_resources list resources`. Check tag-specific rules with `load_resources list resources --tags <tag>`. Confirm the intended entries appear under `fetch` or `references`, then report which catalog and resources changed.
