"""Add private RESOURCES and RULES in ~/priv-agents/agents/resource_catalog.py.

Rules in either catalog can use resource IDs from both. For a local document
use dict(type="file", path="docs/guide.md", title="...", use_when="...").
Use type="in_repo" with filename="guide.md" to locate a tracked document
by its basename anywhere in the current checkout.
Set in_repo to the checkout path to scope a rule. Relative document paths
and command working directories start at the jj workspace root, falling back
to the Git worktree root or the invocation directory outside a checkout.
See example_resource_catalog.py for a catalog you can copy.
"""

RESOURCES = {
    "release-guide": {
        "type": "in_repo",
        "filename": "deployments.md",
        "title": "Release guide",
        "use_when": "Check deployment order or investigate a failed release.",
    },
    "form-labels": {
        "type": "web",
        "url": "https://www.w3.org/WAI/tutorials/forms/labels/",
        "title": "Labeling form controls",
        "use_when": "Associate a visible label with a form control.",
    },
}

RULES = [
    {
        "refs": ["release-guide"],
        "in_repo": "~/code/storefront",
        "tags": ["deployment"],
        "fetch": "on-match",
    },
    {
        "refs": ["form-labels"],
        "on_file": ["*.html", "*.tsx"],
        "tags": ["forms", "accessibility"],
        "fetch": "on-request",
    },
]
