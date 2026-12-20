"""Add private RESOURCES and RULES in ~/priv-agents/agents/resource_catalog.py.

Rules in either catalog can use resource IDs from both. For a local document
use dict(type="file", path="docs/guide.md", title="...", use_when="...").
Set in_repo to the checkout path to scope a rule. Relative document paths
and command working directories start at the jj workspace root, falling back
to the Git worktree root or the invocation directory outside a checkout.
See example_resource_catalog.py for a catalog you can copy.
"""

RESOURCES = {}
RULES = []
