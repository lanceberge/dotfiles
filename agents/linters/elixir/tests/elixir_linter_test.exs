Code.require_file("../checks/elixir_style.exs", __DIR__)
ExUnit.start()

defmodule ElixirLinterTest do
  use ExUnit.Case

  @pr_lint Path.expand("../../pr_lint", __DIR__)
  @feedback Path.expand("../../lint_feedback", __DIR__)

  setup do
    root =
      Path.join(
        System.tmp_dir!(),
        "elixir-lint-" <> Base.url_encode64(:crypto.strong_rand_bytes(12))
      )

    File.mkdir!(root)
    on_exit(fn -> File.rm_rf!(root) end)

    write(root, "mix.exs", """
    defmodule Sample.MixProject do
      use Mix.Project
      def project, do: [app: :sample, version: "0.1.0"]
    end
    """)

    %{root: root}
  end

  defp write(root, path, source) do
    file = Path.join(root, path)
    File.mkdir_p!(Path.dirname(file))
    File.write!(file, source)
  end

  defp lint(root, jobs, opts \\ []) do
    args = List.wrap(opts[:command]) ++ ["--json", "--jobs", jobs]
    env = [{"HEX_OFFLINE", "1"} | Keyword.get(opts, :env, [])]
    {output, status} = System.cmd(@pr_lint, args, cd: root, env: env, stderr_to_stdout: true)
    assert status == Keyword.get(opts, :status, 0), output
    JSON.decode!(output)["jobs"]
  end

  defp style(root) do
    File.cd!(root, fn ->
      Path.wildcard("**/*.{ex,exs}")
      |> PrLint.Style.run()
      |> Enum.sort_by(&{&1.path, &1.line, &1.column, &1.rule})
    end)
  end

  defp locations(findings, field) do
    Enum.map(findings, &{&1[field], &1.rule})
  end

  test "module paths are relative to each Mix app", %{root: root} do
    write(root, "mix.exs", ~s(raise "must not load project"))

    for {path, source} <- [
          {"lib/wrong.ex", "defprotocol Sample.View do end"},
          {"lib/mix/tasks/lint.style.ex", "defmodule Mix.Tasks.Lint.Style do end"},
          {"test/mix/tasks/lint_style_test.exs", "defmodule Mix.Tasks.Lint.StyleTest do end"},
          {"test/support/sample/data_case.ex", "defmodule Sample.DataCase do end"},
          {"apps/shop/mix.exs", "defmodule Shop.MixProject do end"},
          {"apps/shop/lib/shop/error_html.ex",
           "defmodule Shop.ErrorHTML do defmodule Detail do end end"},
          {"apps/shop/test/shop/order_test.exs", "defmodule Shop.WrongTest do end"}
        ],
        do: write(root, path, source)

    assert locations(style(root), :path) ==
             [
               {"apps/shop/test/shop/order_test.exs", "module_path"},
               {"lib/wrong.ex", "module_path"}
             ]
  end

  test "checks aliases component imports and names", %{root: root} do
    write(root, "lib/sample.ex", """
    defmodule Sample do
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
      import SiteWeb.Panel
      import SiteWeb.Card
      import SiteWeb.Icon
      import SiteWeb.Controller
    end
    """)

    for {name, target} <- [
          {"Button", "SiteWeb, :html"},
          {"Logo", "Phoenix.Component"},
          {"Panel", "AppWeb, :html"},
          {"Card", "Elixir.AppWeb, :html"},
          {"Icon", "Elixir.Phoenix.Component"},
          {"Controller", "AppWeb, :controller"}
        ] do
      write(
        root,
        "lib/site_web/#{String.downcase(name)}.ex",
        "defmodule SiteWeb.#{name} do use #{target} end"
      )
    end

    rows = style(root)

    assert locations(rows, :line) == [
             {3, "custom_alias"},
             {4, "import"},
             {6, "import"},
             {7, "redundant_compute"},
             {9, "abbreviated_variable"},
             {11, "import"},
             {15, "import"}
           ]
  end

  test "requires component attrs per function", %{root: root} do
    write(root, "lib/sample.ex", """
    defmodule Sample do
      use ShopWeb, :html
      attr(:class, :any, doc: "Extra classes", default: nil)
      attr :rest, :global, include: ~w(form)
      slot :inner_block
      def good(%{enabled: true} = assigns), do: ~H"<div />"
      def good(assigns), do: ~H"<span />"

      attr :class, :string, default: nil
      attr :rest, :global
      def wrong_type(assigns), do: good(assigns)

      attr :class, :any
      slot :item do
        attr :rest, :global
      end
      defp missing_default(assigns), do: ~H"<div />"

      attr :class, :any, default: nil
      attr :rest, :map
      def wrong_rest(assigns), do: ~H"<div />"

      attr :class, :any, default: ""
      attr :rest, :global
      def wrong_default(assigns), do: ~H"<div />"

      def bare(%{enabled: true} = assigns), do: ~H"<div />"
      def bare(assigns), do: ~H"<span />"
      def helper(assigns), do: Map.keys(assigns)
    end
    """)

    rows = style(root)
    assert locations(rows, :line) == Enum.map([11, 17, 21, 25, 27], &{&1, "component_attrs"})

    assert Enum.map(rows, fn row ->
             Enum.filter(~w(class rest), &String.contains?(row.message, "attr(:#{&1},"))
           end) == [~w(class), ~w(class rest), ~w(rest), ~w(class), ~w(class rest)]
  end

  test "finds components in live views and component modules", %{root: root} do
    write(root, "lib/sample.ex", """
    defmodule Sample do
      use Phoenix.LiveView
      def render(assigns), do: ~H"<.badge />"
      defp badge(assigns), do: ~H"<span />"

      defmodule Button do
        use Phoenix.Component
        def button(assigns), do: ~H"<button />"
      end

      defmodule Other do
        def helper(assigns), do: assigns
      end
    end
    """)

    rows = style(root)
    assert locations(rows, :line) == [{4, "component_attrs"}, {8, "component_attrs"}]
  end

  test "checks embedded heex components", %{root: root} do
    write(root, "lib/sample.ex", """
    defmodule Sample do
      use Phoenix.Component
      embed_templates "templates/*.html", suffix: "_html"
      attr :class, :any, default: nil
      attr :rest, :global
      def badge_html(assigns)
      attr :rest, :global
      def card_html(assigns)
    end
    """)

    for name <- ~w(badge card logo),
        do: write(root, "lib/templates/#{name}.html.heex", "<span />")

    rows = style(root)
    assert locations(rows, :line) == [{3, "component_attrs"}, {8, "component_attrs"}]
    assert [logo, card] = rows
    assert logo.message =~ "logo_html/1"
    assert card.message =~ "card_html/1"
  end

  test "checks known structs until rebinding", %{root: root} do
    write(root, "lib/sample.ex", """
    defmodule Sample do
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

    rows = style(root)

    assert locations(rows, :line) == [
             {2, "struct_get"},
             {6, "struct_pattern"},
             {7, "struct_get"},
             {9, "struct_pattern"},
             {12, "struct_pattern"},
             {14, "struct_get"},
             {15, "struct_get"}
           ]
  end

  test "matches map keys at the receiving argument", %{root: root} do
    write(root, "lib/sample.ex", """
    defmodule Sample do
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

    rows = style(root)
    assert locations(rows, :line) == [{3, "repeated_map"}, {4, "repeated_map"}]
  end

  test "mixed projects merge line and comment findings", %{root: root} do
    write(root, "mix.exs", ~s(raise "must not load project"))
    write(root, "go.mod", "module example.com/test\n")
    write(root, "x.go", String.duplicate("\n", 500))

    source = ~S'''
    defmodule X do
      @moduledoc """
      # Title
      """
      @doc "# Notes"
      def x, do: "# string" # actual comment
    end
    '''

    write(root, "lib/x.ex", source <> String.duplicate("\n", 493))
    write(root, "lib/y.ex", String.duplicate("\n", 499))

    for dir <- ["deps", "_build"],
        do: write(root, "#{dir}/bad.ex", String.duplicate("bad(\n", 500))

    assert %{"lines" => %{"findings" => lines}} = jobs = lint(root, "lines")
    assert map_size(jobs) == 1
    assert Enum.map(lines, &{&1["path"], &1["value"]}) == [{"lib/x.ex", 500}, {"x.go", 500}]
    write(root, "x.go", "package")
    comments = lint(root, "comments", status: 1)["comments"]
    assert comments["error"] =~ "x.go"
    assert [%{"path" => "lib/x.ex", "line" => 6}] = comments["findings"]
  end

  test "parser errors are isolated", %{root: root} do
    write(root, "lib/broken.ex", "defmodule Broken do")
    jobs = lint(root, "comments,lines", status: 1)
    assert jobs["comments"]["error"] =~ "lib/broken.ex"
    assert jobs["lines"] == %{"status" => "ok", "findings" => [], "jj_diff" => true}
  end

  test "external checks preserve the project and report ranges for diff feedback", %{root: root} do
    manifest = File.read!(Path.join(root, "mix.exs"))
    external = "credo,cyclomatic,dupl"

    assert Enum.sort(Map.keys(lint(root, external, command: "setup"))) ==
             ~w(credo cyclomatic dupl)

    branch = "    if x, do: IO.inspect(x)\n"
    branches = String.duplicate(branch, 20)

    sample =
      "defmodule Sample do\n  def long(x) do\n" <>
        branches <>
        "  end\n  def limit(x) do\n" <> branches <> "  end\nend\n"

    write(root, "lib/sample.ex", sample)
    write(root, ".gitignore", "lib/ignored.ex\n")

    for {path, name} <- [{"lib/ignored.ex", "Ignored"}, {"extra/code.ex", "Extra"}] do
      write(root, path, "defmodule #{name} do\n  def f, do: IO.inspect(1)\nend\n")
    end

    for name <- ["First", "Second"] do
      write(root, "lib/#{name}.ex", """
      defmodule #{name} do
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
    end

    for args <- [
          ~w(git init --no-colocate),
          ["config", "set", "--repo", ~s|revset-aliases."trunk()"|, "base"],
          ~w(bookmark set base -r @),
          ~w(new base)
        ] do
      {output, status} = System.cmd("jj", args, cd: root, stderr_to_stdout: true)
      assert status == 0, output
    end

    write(root, "lib/sample.ex", String.replace(sample, branch, branch <> branch, global: false))
    jobs = lint(root, external)
    assert [%{"line" => 2, "end_line" => 24, "value" => 22}] = jobs["cyclomatic"]["findings"]
    write(root, "report.json", JSON.encode!(%{"status" => "ok", "jobs" => jobs}))

    {feedback, status} =
      System.cmd("sh", ["-c", ~s|exec "$1" --jj-diff < report.json|, "sh", @feedback],
        cd: root,
        stderr_to_stdout: true
      )

    assert status == 0, feedback
    assert feedback =~ "lib/sample.ex: 2-24"
    credo = jobs["credo"]["findings"]

    assert MapSet.new(
             for %{"rule" => "Credo.Check.Warning.IoInspect", "path" => path} <- credo, do: path
           ) == MapSet.new(~w(extra/code.ex lib/sample.ex))

    refute Enum.any?(credo, &(&1["rule"] == "Credo.Check.Refactor.CyclomaticComplexity"))

    duplicates =
      for row <- jobs["dupl"]["findings"], row["end_line"] > row["line"], do: row["path"]

    assert "lib/First.ex" in duplicates
    assert "lib/Second.ex" in duplicates
    assert File.read!(Path.join(root, "mix.exs")) == manifest
    refute File.exists?(Path.join(root, "mix.lock"))
  end

  test "missing dependencies keep the setup hint and independent jobs", %{root: root} do
    env = [{"MIX_INSTALL_DIR", Path.join(root, "empty")}, {"HEX_HOME", Path.join(root, "hex")}]
    jobs = lint(root, "credo,lines", env: env, status: 1)
    assert jobs["credo"]["setup"] =~ "pr_lint setup"
    assert jobs["lines"]["status"] == "ok"
  end

  test "umbrella coverage keeps both child paths", %{root: root} do
    write(root, "mix.exs", """
    defmodule Root.MixProject do
      use Mix.Project
      def project, do: [apps_path: "apps", version: "0.1.0"]
    end
    """)

    for name <- ["One", "Two"] do
      app = String.downcase(name)
      dir = Path.join(root, "apps/#{app}")

      write(dir, "mix.exs", """
      defmodule #{name}.MixProject do
        use Mix.Project
        def project, do: [app: :#{app}, version: "0.1.0"]
      end
      """)

      write(dir, "lib/example.ex", "defmodule #{name} do\n  def missed, do: 1\nend\n")
      write(dir, "test/test_helper.exs", "ExUnit.start()\n")

      write(dir, "test/example_test.exs", """
      defmodule #{name}Test do
        use ExUnit.Case
        test "example", do: assert true
      end
      """)
    end

    rows = lint(root, "coverage")["coverage"]["findings"]

    assert Enum.map(rows, &{&1["path"], &1["line"]}) ==
             [{"apps/one/lib/example.ex", 2}, {"apps/two/lib/example.ex", 2}]
  end

  test "coverage and compiler warnings respect project configuration", %{root: root} do
    write(root, "mix.exs", """
    defmodule Sample.MixProject do
      use Mix.Project
      def project do
        [app: :sample, version: "0.1.0", aliases: [compile: ["compile", fn _ -> :ok end]],
         test_coverage: [ignore_modules: [Ignored, ~r/^Generated/]]]
      end
    end
    """)

    for name <- ~w(Ignored GeneratedCode),
        do: write(root, "lib/#{name}.ex", "defmodule #{name} do\n  def missed, do: 1\nend\n")

    write(root, "lib/sample.ex", """
    defmodule Sample do
      def used(x), do: x + 1
      def missed(x), do: x * 3
      defp unused(), do: :ok
    end
    """)

    write(root, "test/test_helper.exs", "ExUnit.start()\n")

    test_source = """
    defmodule SampleTest do
      use ExUnit.Case
      test "used", do: assert Sample.used(3) == 4
    end
    """

    write(root, "test/sample_test.exs", test_source)
    jobs = lint(root, "coverage,deadcode")
    assert [%{"path" => "lib/sample.ex", "line" => 3}] = jobs["coverage"]["findings"]
    assert [%{"line" => 4}] = jobs["deadcode"]["findings"]
    assert lint(root, "deadcode")["deadcode"] == jobs["deadcode"]
    write(root, "test/sample_test.exs", String.replace(test_source, "== 4", "== 0"))
    jobs = lint(root, "coverage,lines", status: 1)
    assert jobs["coverage"]["status"] == "error"
    assert jobs["lines"]["status"] == "ok"
  end
end
