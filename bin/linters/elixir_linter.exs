[job, output] = System.argv()
paths = IO.read(:eof) |> JSON.decode!()

if job in ["credo", "cyclomatic", "dupl", "setup"] do
  Mix.start()
  if job != "setup" and not Code.ensure_loaded?(Hex), do: System.halt(78)

  try do
    Mix.install([{:credo, "1.7.19"}, {:ex_dna, "1.6.0"}])
  rescue
    error in [MatchError, File.Error] ->
      missing =
        case error do
          %MatchError{term: {:error, "Hex is running in offline mode" <> _}} -> true
          %File.Error{reason: :enoent, path: path} -> String.ends_with?(path, ".tar")
          _ -> false
        end

      if job != "setup" and missing, do: System.halt(78)
      reraise(error, __STACKTRACE__)
  end
end

defmodule PrLint.Coverage do
  def start(path, opts) do
    Mix.Tasks.Test.Coverage.start(path, opts)
    fn -> :ok end
  end

  def run(project, paths, root) do
    ignore = project.project()[:test_coverage][:ignore_modules] || []
    Mix.Task.run("test", ["--cover"])

    missed =
      for mod <- :cover.modules(),
          not ignored?(mod, ignore),
          file = to_string(mod.module_info(:compile)[:source]) |> Path.relative_to(root),
          MapSet.member?(paths, file),
          {:ok, counts} = :cover.analyse(mod, :calls, :line),
          {{_, line}, 0} <- counts,
          line > 0 do
        %{
          path: file,
          line: line,
          rule: "coverage",
          message: "Executable line not covered by tests.",
          suggestion: "Add a test that executes this line."
        }
      end

    Enum.uniq(missed)
  end

  defp ignored?(mod, ignore) do
    Enum.any?(ignore, fn
      %Regex{} = pattern -> Regex.match?(pattern, inspect(mod))
      module -> module == mod
    end)
  end
end

findings =
  case job do
    "setup" ->
      []

    "style" ->
      Code.require_file("elixir_style.exs", __DIR__)
      PrLint.Style.run(paths)

    "comments" ->
      for path <- paths,
          {_, comments} = Code.string_to_quoted_with_comments!(File.read!(path), file: path),
          comment <- comments,
          not (comment.line == 1 and String.starts_with?(comment.text, "#!")) do
        %{
          path: path,
          line: comment.line,
          column: comment.column,
          rule: "comment",
          message: "Comment outside documentation.",
          suggestion: "Express the intent in code or remove the comment."
        }
      end

    "cyclomatic" ->
      for path <- paths,
          not String.ends_with?(path, "_test.exs"),
          ast =
            Code.string_to_quoted!(File.read!(path),
              file: path,
              columns: true,
              token_metadata: true
            ),
          {op, meta, args} = definition <- Macro.prewalker(ast),
          op in [:def, :defp, :defmacro] and is_list(args),
          name = Credo.Code.Module.def_name(definition),
          not (op == :defmacro and name == :__using__),
          value = round(Credo.Check.Refactor.CyclomaticComplexity.complexity_for(definition)),
          value > 21 do
        last =
          meta[:end][:line] || meta[:end_of_expression][:line] ||
            elem(ExDNA.AST.Location.line_range(definition), 1)

        %{
          path: path,
          line: meta[:line],
          end_line: last,
          column: meta[:column],
          rule: "cyclomatic",
          symbol: name,
          value: value,
          limit: 21,
          message: "Maximum complexity is 21.",
          suggestion: "Split the branching into smaller functions."
        }
      end

    "credo" ->
      args = ["--strict", "--ignore", "CyclomaticComplexity", "--format", "json"]
      exec = Credo.run(args ++ ["--", "." | paths])

      if exec.halted, do: raise(Credo.Execution.get_halt_message(exec) || "Credo failed")

      for issue <- Credo.Execution.get_issues(exec) do
        %{
          path: Path.relative_to_cwd(issue.filename),
          line: issue.line_no || 1,
          column: issue.column,
          rule: inspect(issue.check),
          message: issue.message
        }
      end

    "dupl" ->
      report = ExDNA.analyze(paths: paths, cache: false, on_error: :raise)

      for clone <- report.clones,
          locations =
            Enum.map_join(clone.fragments, ", ", &"#{Path.relative_to_cwd(&1.file)}:#{&1.line}"),
          fragment <- clone.fragments do
        {first, last} = ExDNA.AST.Location.line_range(fragment.ast)

        %{
          path: Path.relative_to_cwd(fragment.file),
          line: first || fragment.line,
          end_line: last,
          rule: "dupl",
          message: "Repeated logic at #{locations}.",
          suggestion: "Extract the repeated logic into one function."
        }
      end

    "deadcode" ->
      Mix.start()

      Mix.Project.in_project(:pr_lint, ".", fn _ ->
        Mix.Task.run("loadconfig")
        {status, diagnostics} = Mix.Tasks.Compile.run(["--all-warnings", "--return-errors"])
        if status == :error, do: raise("Compilation failed")

        for d <- diagnostics,
            d.severity == :warning and is_binary(d.file),
            message = IO.iodata_to_binary(d.message),
            message =~
              ~r/\b(unused|never (used|invoked|match)|unreachable|cannot match|has no effect)\b/,
            path = Path.relative_to_cwd(d.file),
            path in paths do
          {line, column} = if is_tuple(d.position), do: d.position, else: {d.position, nil}
          %{path: path, line: line, column: column, rule: "deadcode", message: message}
        end
      end)

    "coverage" ->
      Mix.start()
      Mix.env(:test)

      config = [test_coverage: [tool: PrLint.Coverage]]
      root = File.cwd!()
      paths = MapSet.new(paths)
      test = &PrLint.Coverage.run(&1, paths, root)

      Mix.Project.in_project(:pr_lint, ".", config, fn project ->
        Mix.Task.run("loadconfig")

        if apps = Mix.Project.apps_paths() do
          Mix.Task.run("compile")
          child_config = Keyword.merge(Mix.Project.deps_config(), config)

          Enum.flat_map(apps, fn {app, path} ->
            Mix.Project.in_project(app, path, child_config, test)
          end)
        else
          test.(project)
        end
      end)
  end

File.write!(output, JSON.encode_to_iodata!(findings))
