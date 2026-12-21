import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from ruamel.yaml import YAML

CLI = Path(__file__).resolve().parents[2] / "bin/load_resources"
FORMS = "https://example.org/forms/"
SALES = "https://example.org/sales/"


class ResourceCLI(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.env = dict(os.environ, HOME=directory.name)
        self.cli = self.home / "load_resources"
        shutil.copy2(CLI, self.cli)
        (self.home / "linters").symlink_to(CLI.resolve().parent / "linters")
        (self.home / "resource_catalog.py").write_text(f"""
RESOURCES = {{
    "forms": dict(type="web", url={FORMS!r}, title="Forms", use_when="Look up forms."),
    "form-labels": dict(type="web", url={FORMS + "labels/"!r}, title="Labels", use_when="Label a form."),
    "sales": dict(type="web", url={SALES!r}, title="Sales", use_when="Research prospects."),
}}
RULES = [
    dict(refs=["forms"], fetch="on-request", tags=["frontend", "forms"]),
    dict(refs=["form-labels"], fetch="on-match", tags=["frontend", "forms"]),
    dict(refs=["sales"], fetch="on-match", tags=["sales", "prospecting"]),
]
""")

    def invoke(self, *args, cwd=None):
        return subprocess.run(
            [self.cli, "list", *args],
            cwd=cwd or self.home,
            env=self.env,
            check=False,
            capture_output=True,
            text=True,
        )

    def listing(self, *args, cwd=None):
        result = self.invoke(*args, cwd=cwd)
        self.assertEqual(result.returncode, 0, result.stderr)
        return YAML(typ="safe").load(result.stdout)

    def catalog(self, text):
        path = self.home / "priv-agents/agents/resource_catalog.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def test_public_inventory_and_any_tag(self):
        tags = self.listing("tags")
        self.assertEqual(tags, sorted(set(tags)))
        self.assertTrue({"forms", "frontend", "sales", "prospecting"}.issubset(tags))
        inventory = self.listing("resources")
        deferred = {entry["url"] for entry in inventory["references"]}
        self.assertIn(FORMS, deferred)
        self.assertIn(FORMS + "labels/", deferred)
        self.assertIn(SALES, deferred)

        filtered = self.listing("resources", "--tags", "forms, prospecting")
        self.assertEqual(
            {entry["url"] for entry in filtered["fetch"]},
            {FORMS + "labels/", SALES},
        )
        self.assertEqual([item["url"] for item in filtered["references"]], [FORMS])
        self.assertTrue(filtered["references"][0]["use_when"])

    def test_private_repo_and_language_rules_compose_from_nested_directory(self):
        project = self.home / "storefront"
        subprocess.run(
            ["jj", "git", "init", project],
            env=self.env,
            capture_output=True,
            check=True,
        )
        nested = project / "src"
        nested.mkdir()
        self.catalog("""
RESOURCES = {
    "local": dict(type="file", path="docs/ui.md", title="UI", use_when="Read project conventions."),
    "locate": dict(type="command", command="jj file list | grep thing.ex", result="paths",
                   title="Find thing.ex", use_when="Locate the current implementation."),
}
RULES = [
    dict(in_repo="~/storefront", on_file=["*.tsx"], tags=["checkout"],
         refs=["form-labels", "local", "locate"], fetch="on-match"),
]
""")
        self.assertNotIn("checkout", self.listing("tags", cwd=nested))
        (nested / "checkout.tsx").touch()
        (nested / "thing.ex").touch()
        self.assertIn("checkout", self.listing("tags", cwd=nested))
        self.assertNotIn("checkout", self.listing("tags"))
        args = ("resources", "--tags", "checkout, forms")
        result = self.listing(*args, cwd=nested)
        self.assertEqual(result, self.listing(*args, cwd=project))
        fetch = result["fetch"]
        self.assertEqual(fetch.count({"type": "web", "url": FORMS + "labels/"}), 1)
        self.assertIn({"type": "file", "path": str(project / "docs/ui.md")}, fetch)
        self.assertIn(
            {"type": "file", "path": str(nested / "thing.ex")},
            fetch,
        )
        self.assertEqual([entry["url"] for entry in result["references"]], [FORMS])

    def test_repo_document_matches_literal_filename_in_git_and_jj(self):
        filename = "Team's release [2].md"
        self.catalog(f"""
RESOURCES = {{"guide": dict(type="in_repo", filename={filename!r}, title="Release guide",
                           use_when="Prepare a release.")}}
RULES = [dict(refs=["guide"], fetch="on-request", tags=["release"])]
""")
        self.assertNotIn("release", self.listing("tags"))
        for vcs in ("git", "jj"):
            with self.subTest(vcs=vcs):
                project = self.home / vcs
                docs = project / "docs"
                docs.mkdir(parents=True)
                init = ["git", "init"] if vcs == "git" else ["jj", "git", "init"]
                subprocess.run(
                    init, cwd=project, env=self.env, capture_output=True, check=True
                )
                (docs / filename).touch()
                (docs / "Team's release 2.md").touch()
                (project / filename).touch()
                if vcs == "git":
                    subprocess.run(
                        ["git", "add", "."], cwd=project, env=self.env, check=True
                    )
                listing = self.listing("resources", "--tags", "release", cwd=docs)
                self.assertCountEqual(
                    listing["references"],
                    [
                        {
                            "type": "file",
                            "path": str(directory / filename),
                            "title": "Release guide",
                            "use_when": "Prepare a release.",
                        }
                        for directory in (project, docs)
                    ],
                )
                for directory in (project, docs):
                    (directory / filename).unlink()
                self.assertEqual(
                    self.listing("resources", "--tags", "release", cwd=docs),
                    {"fetch": [], "references": []},
                )

    def test_command_result_defaults_to_text(self):
        source = {
            "type": "command",
            "command": "exit 1",
            "title": "Example",
            "use_when": "Testing.",
        }
        for fields in ({}, {"result": "text"}):
            with self.subTest(fields=fields):
                self.catalog(
                    f"RESOURCES = {{'example': {source | fields!r}}}\n"
                    "RULES = [dict(refs=['example'], fetch='on-match', tags=['test'])]"
                )
                listing = self.listing("resources", "--tags", "test")
                self.assertEqual(
                    listing["fetch"],
                    [
                        {"type": "command", "command": "exit 1", "result": "text"},
                    ],
                )

    def test_unknown_input_and_ambiguous_catalog_fail(self):
        for args in [("tags", "missing"), ("resources", "--tags", "typo")]:
            result = self.invoke(*args)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
        self.catalog('RESOURCES = {"form-labels": {}}')
        self.assertIn("duplicate resource", self.invoke("resources").stderr)
