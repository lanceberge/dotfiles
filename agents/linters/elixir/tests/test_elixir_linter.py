"""Exercise Elixir checks through pr_lint."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

PR_LINT = Path(__file__).resolve().parents[2] / "pr_lint"


class ElixirLint(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.env = dict(os.environ, HEX_OFFLINE="1")
        self.project = self.root / "mix.exs"
        self.project.write_text("""defmodule Sample.MixProject do
  use Mix.Project
  def project, do: [app: :sample, version: "0.1.0"]
end
""")
        (self.root / "lib").mkdir()
        (self.root / "test").mkdir()

    def lint(self, *args, status=0):
        result = subprocess.run(
            [PR_LINT, "--json", *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            env=self.env,
        )
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        return json.loads(result.stdout)["jobs"]

    def test_style_checks_module_paths_relative_to_each_mix_app(self):
        self.project.write_text('raise "must not load project"\n')
        sources = {
            "lib/wrong.ex": "defprotocol Sample.View do end",
            "lib/mix/tasks/lint.style.ex": "defmodule Mix.Tasks.Lint.Style do end",
            "test/mix/tasks/lint_style_test.exs": "defmodule Mix.Tasks.Lint.StyleTest do end",
            "test/support/sample/data_case.ex": "defmodule Sample.DataCase do end",
            "apps/shop/mix.exs": "defmodule Shop.MixProject do end",
            "apps/shop/lib/shop/error_html.ex": "defmodule Shop.ErrorHTML do defmodule Detail do end end",
            "apps/shop/test/shop/order_test.exs": "defmodule Shop.WrongTest do end",
        }
        for path, source in sources.items():
            file = self.root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(source)
        rows = self.lint("--jobs", "style")["style"]["findings"]
        self.assertEqual(
            [(row["path"], row["rule"]) for row in rows],
            [
                ("apps/shop/test/shop/order_test.exs", "module_path"),
                ("lib/wrong.ex", "module_path"),
            ],
        )

    def test_style_checks_aliases_component_imports_and_names(self):
        (self.root / "lib/sample.ex").write_text("""defmodule Sample do
  alias App.User
  alias App.Profile, as: Profile
  import SiteWeb.Button
  import SiteWeb.Logo, only: [logo: 1]
  import Ecto.Query
  defp compute_total(amount) when is_integer(amount), do: amount
  def recompute_total(trading_account), do: trading_account.total
  def example(ta), do: :ta
  def text, do: "alias App.User, as: U"
  import SiteWeb.Logo, only: [helper: 2]
end
""")
        (self.root / "lib/site_web").mkdir()
        (self.root / "lib/site_web/button.ex").write_text(
            "defmodule SiteWeb.Button do use SiteWeb, :html end"
        )
        (self.root / "lib/site_web/logo.ex").write_text(
            "defmodule SiteWeb.Logo do use Phoenix.Component end"
        )
        rows = self.lint("--jobs", "style")["style"]["findings"]
        self.assertEqual(
            [(row["line"], row["rule"]) for row in rows],
            [
                (3, "custom_alias"),
                (6, "import"),
                (7, "redundant_compute"),
                (9, "abbreviated_variable"),
                (11, "import"),
            ],
        )

    def test_style_checks_known_structs_until_rebinding(self):
        (self.root / "lib/sample.ex").write_text("""defmodule Sample do
  def id(%User{} = user), do: Map.get(user, :id)
  def id(user), do: Map.get(user, :id)
  def example do
    user = %User{}
    %{name: name} = user
    user |> Map.get(:id)
    case user do
      %{id: id} when is_integer(id) -> id
      %User{} -> nil
    end
    match?(%{id: _}, %User{})
    Map.get(%User{}, :id, nil)
    %User{} |> Map.get(:id)
    send_result(Map.get(user, :id))
    Enum.map(maps, fn user -> Map.get(user, :id) end)
    %{} |> Map.get(%User{}, nil)
    user = %{name: name}
    Map.get(user, :name)
  end
end
""")
        rows = self.lint("--jobs", "style")["style"]["findings"]
        self.assertEqual(
            [(row["line"], row["rule"]) for row in rows],
            [
                (2, "struct_get"),
                (6, "struct_pattern"),
                (7, "struct_get"),
                (9, "struct_pattern"),
                (12, "struct_pattern"),
                (14, "struct_get"),
                (15, "struct_get"),
            ],
        )

    def test_style_matches_map_keys_at_the_receiving_argument(self):
        (self.root / "lib/sample.ex").write_text("""defmodule Sample do
  def show do
    render(:user, %{name: "Sam", id: 1})
    :user |> render(%{id: 2, name: "Jules"})
    render(%{name: "Sam", id: 1}, :user)
    render(:user, %{title: "Home", id: 1})
    other(:user, %{name: "Sam", id: 1})
  end
  defp render(:user, %{id: id, name: name} = user), do: {id, name, user}
end
""")
        rows = self.lint("--jobs", "style")["style"]["findings"]
        self.assertEqual(
            [(row["line"], row["rule"]) for row in rows],
            [(3, "repeated_map"), (4, "repeated_map")],
        )

    def test_comments_and_mixed_project_lines(self):
        self.project.write_text('raise "must not load project"\n')
        (self.root / "go.mod").write_text("module example.com/test\n")
        (self.root / "x.go").write_text("\n" * 500)
        (self.root / "lib/x.ex").write_text(
            '''defmodule X do
  @moduledoc """
  # Title
  """
  @doc "# Notes"
  def x, do: "# string" # actual comment
end
'''
            + "\n" * 493
        )
        (self.root / "lib/y.ex").write_text("\n" * 499)
        for folder in ("deps", "_build"):
            (self.root / folder).mkdir()
            (self.root / folder / "bad.ex").write_text("bad(\n" * 500)
        jobs = self.lint("--jobs", "lines")
        self.assertEqual(list(jobs), ["lines"])
        self.assertEqual(
            [(f["path"], f["value"]) for f in jobs["lines"]["findings"]],
            [("lib/x.ex", 500), ("x.go", 500)],
        )
        (self.root / "x.go").write_text("package")
        jobs = self.lint("--jobs", "comments", status=1)
        self.assertIn("x.go", jobs["comments"]["error"])
        self.assertEqual(
            [(f["path"], f["line"]) for f in jobs["comments"]["findings"]],
            [("lib/x.ex", 6)],
        )

    def test_parser_errors_are_isolated(self):
        (self.root / "lib/broken.ex").write_text("defmodule Broken do")
        jobs = self.lint("--jobs", "comments,lines", status=1)
        self.assertIn("lib/broken.ex", jobs["comments"]["error"])
        self.assertEqual(
            jobs["lines"], {"status": "ok", "findings": [], "jj_diff": True}
        )

    def test_external_checks(self):
        manifest = self.project.read_bytes()
        jobs = self.lint("setup", "--jobs", "credo,cyclomatic,dupl")
        self.assertEqual(set(jobs), {"credo", "cyclomatic", "dupl"})
        branch = "    if x, do: IO.inspect(x)\n"
        sample = self.root / "lib/sample.ex"
        sample.write_text(
            "defmodule Sample do\n  def long(x) do\n"
            + branch * 20
            + "  end\n  def limit(x) do\n"
            + branch * 20
            + "  end\nend\n"
        )
        (self.root / ".gitignore").write_text("lib/ignored.ex\n")
        (self.root / "lib/ignored.ex").write_text(
            "defmodule Ignored do\n  def f, do: IO.inspect(1)\nend\n"
        )
        (self.root / "extra").mkdir()
        (self.root / "extra/code.ex").write_text(
            "defmodule Extra do\n  def f, do: IO.inspect(1)\nend\n"
        )
        for name in ("First", "Second"):
            (self.root / "lib" / f"{name}.ex").write_text(f"""defmodule {name} do
  def convert(entries) do
    entries
    |> Enum.map(fn entry -> String.trim(entry) end)
    |> Enum.reject(fn entry -> entry == "" end)
    |> Enum.map(fn entry -> String.upcase(entry) end)
    |> Enum.filter(fn entry -> String.length(entry) > 4 end)
    |> Enum.sort()
  end
end
""")

        def jj(*args):
            subprocess.run(
                ["jj", *args], cwd=self.root, capture_output=True, check=True
            )

        jj("git", "init", "--no-colocate")
        jj("config", "set", "--repo", 'revset-aliases."trunk()"', "base")
        jj("bookmark", "set", "base", "-r", "@")
        jj("new", "base")
        sample.write_text(sample.read_text().replace(branch, branch * 2, 1))
        jobs = self.lint("--jobs", "credo,cyclomatic,dupl")
        (row,) = jobs["cyclomatic"]["findings"]
        self.assertEqual((row["line"], row["end_line"], row["value"]), (2, 24, 22))
        feedback = subprocess.run(
            [PR_LINT.with_name("lint_feedback"), "--jj-diff"],
            input=json.dumps({"status": "ok", "jobs": jobs}),
            cwd=self.root,
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertIn("lib/sample.ex: 2-24", feedback.stdout)
        credo = jobs["credo"]["findings"]
        self.assertEqual(
            {f["path"] for f in credo if f["rule"] == "Credo.Check.Warning.IoInspect"},
            {"extra/code.ex", "lib/sample.ex"},
        )
        self.assertNotIn(
            "Credo.Check.Refactor.CyclomaticComplexity", {f["rule"] for f in credo}
        )
        self.assertTrue(
            {"lib/First.ex", "lib/Second.ex"}
            <= {
                f["path"] for f in jobs["dupl"]["findings"] if f["end_line"] > f["line"]
            }
        )
        self.assertEqual(self.project.read_bytes(), manifest)
        self.assertFalse((self.root / "mix.lock").exists())

    def test_missing_tools_keep_setup_hint_and_independent_jobs(self):
        self.env.update(
            MIX_INSTALL_DIR=str(self.root / "empty"), HEX_HOME=str(self.root / "hex")
        )
        jobs = self.lint("--jobs", "credo,lines", status=1)
        self.assertIn("pr_lint setup", jobs["credo"]["setup"])
        self.assertEqual(jobs["lines"]["status"], "ok")

    def test_umbrella_coverage_keeps_both_child_paths(self):
        self.project.write_text("""defmodule Root.MixProject do
  use Mix.Project
  def project, do: [apps_path: "apps", version: "0.1.0"]
end
""")
        for name in ("One", "Two"):
            app = self.root / "apps" / name.lower()
            (app / "lib").mkdir(parents=True)
            (app / "test").mkdir()
            (app / "mix.exs").write_text(f"""defmodule {name}.MixProject do
  use Mix.Project
  def project, do: [app: :{name.lower()}, version: "0.1.0"]
end
""")
            (app / "lib/example.ex").write_text(
                f"defmodule {name} do\n  def missed, do: 1\nend\n"
            )
            (app / "test/test_helper.exs").write_text("ExUnit.start()\n")
            (app / "test/example_test.exs").write_text(f"""defmodule {name}Test do
  use ExUnit.Case
  test "example", do: assert true
end
""")
        rows = self.lint("--jobs", "coverage")["coverage"]["findings"]
        self.assertEqual(
            [(f["path"], f["line"]) for f in rows],
            [("apps/one/lib/example.ex", 2), ("apps/two/lib/example.ex", 2)],
        )

    def test_coverage_and_compiler_warnings(self):
        self.project.write_text(
            self.project.read_text().replace(
                "app: :sample,",
                'app: :sample, aliases: [compile: ["compile", fn _ -> :ok end]], '
                "test_coverage: [ignore_modules: [Ignored, ~r/^Generated/]],",
            )
        )
        for name in ("Ignored", "GeneratedCode"):
            (self.root / "lib" / f"{name}.ex").write_text(
                f"defmodule {name} do\n  def missed, do: 1\nend\n"
            )
        (self.root / "lib/sample.ex").write_text("""defmodule Sample do
  def used(x), do: x + 1
  def missed(x), do: x * 3
  defp unused(), do: :ok
end
""")
        (self.root / "test/test_helper.exs").write_text("ExUnit.start()\n")
        test = self.root / "test/sample_test.exs"
        test.write_text("""defmodule SampleTest do
  use ExUnit.Case
  test "used", do: assert Sample.used(3) == 4
end
""")
        jobs = self.lint("--jobs", "coverage,deadcode")
        self.assertEqual(
            [(f["path"], f["line"]) for f in jobs["coverage"]["findings"]],
            [("lib/sample.ex", 3)],
        )
        self.assertEqual([f["line"] for f in jobs["deadcode"]["findings"]], [4])
        self.assertEqual(self.lint("--jobs", "deadcode")["deadcode"], jobs["deadcode"])
        test.write_text(test.read_text().replace("== 4", "== 0"))
        jobs = self.lint("--jobs", "coverage,lines", status=1)
        self.assertEqual(jobs["coverage"]["status"], "error")
        self.assertEqual(jobs["lines"]["status"], "ok")


if __name__ == "__main__":
    unittest.main()
