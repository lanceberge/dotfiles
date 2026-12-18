defmodule PrLint.Style do
  def run(paths) do
    files =
      for path <- paths, path =~ ~r{^(?:apps/[^/]+/)?(?:lib|test)/} do
        tree = Code.string_to_quoted!(File.read!(path), file: path, columns: true)
        {path, Macro.prewalk(tree, &expand_pipe/1)}
      end

    components =
      for {_, tree} <- files,
          {:defmodule, _, [name, [do: body]]} <- expressions(tree),
          Enum.any?(expressions(body), &component_use?/1),
          into: MapSet.new(),
          do: module_name(name)

    Enum.flat_map(files, fn {path, tree} ->
      modules = expressions(tree)
      locations = module_paths(path, modules)
      checks = Enum.flat_map(Macro.prewalker(tree), &check(&1, components))
      shapes = Enum.flat_map(modules, &map_shapes/1)
      attrs = Enum.flat_map(modules, &component_attrs(&1, Path.dirname(path)))

      for {meta, rule, message} <- locations ++ checks ++ shapes ++ attrs do
        %{path: path, line: meta[:line], column: meta[:column], rule: rule, message: message}
      end
    end)
  end

  defp expand_pipe({:|>, _, [input, {target, meta, args}]}) when is_list(args),
    do: {target, meta, [input | args]}

  defp expand_pipe(node), do: node

  defp expressions({:__block__, _, expressions}), do: expressions
  defp expressions(expression), do: [expression]

  defp component_use?({:use, _, [{:__aliases__, _, parts} | _]})
       when parts in [[:Phoenix, :Component], [Elixir, :Phoenix, :Component]],
       do: true

  defp component_use?({:use, _, [{:__aliases__, _, parts}, :html]})
       when parts in [[:AppWeb], [Elixir, :AppWeb]],
       do: true

  defp component_use?(_), do: false

  defp component_attrs({:defmodule, _, [_, [do: body]]}, dir) do
    statements = expressions(body)
    nested = Enum.flat_map(statements, &component_attrs(&1, dir))
    roles = Enum.map(statements, &component_role/1)

    if Enum.any?(roles) do
      live? = Enum.any?(roles, &(&1 in [:live_view, :live_component]))
      function_attrs(statements, live?, dir) ++ nested
    else
      nested
    end
  end

  defp component_attrs(_, _), do: []

  defp component_role({:use, _, [_, role]}) when role in [:html, :live_view, :live_component],
    do: role

  defp component_role({op, _, [module | _]}) when op in [:use, :import] do
    case module_name(module) do
      "Phoenix.Component" -> :html
      "Phoenix.LiveView" -> :live_view
      "Phoenix.LiveComponent" -> :live_component
      _ -> nil
    end
  end

  defp component_role(_), do: nil

  defp function_attrs(statements, live?, dir) do
    {clauses, _pending} = Enum.flat_map_reduce(statements, [], &component_clause/2)
    templates = Enum.flat_map(statements, &embedded_components(&1, dir))
    functions = Enum.group_by(clauses ++ templates, &elem(&1, 0))

    for {name, [{_, meta, declarations, _} | _] = group} <- functions,
        not (name == "render" and live?),
        declarations != [] or Enum.any?(group, &elem(&1, 3)),
        missing = missing_attrs(declarations),
        missing != [] do
      {meta, "component_attrs", "Declare #{Enum.join(missing, " and ")} for #{name}/1."}
    end
  end

  defp component_clause({kind, _, _} = declaration, pending) when kind in [:attr, :slot],
    do: {[], [declaration | pending]}

  defp component_clause({kind, meta, [head | body]}, pending) when kind in [:def, :defp] do
    case Macro.decompose_call(unguarded(head)) do
      {name, [_]} ->
        renders =
          case body do
            [opts] when is_list(opts) -> renders_template?(Keyword.get(opts, :do))
            _ -> false
          end

        {[{Atom.to_string(name), meta, pending, renders}], []}

      _ ->
        {[], []}
    end
  end

  defp component_clause(_, pending), do: {[], pending}

  defp embedded_components({:embed_templates, meta, [pattern | options]}, dir)
       when is_binary(pattern) do
    for opts <- [List.first(options, [])],
        is_list(opts) and Keyword.keyword?(opts),
        root = Keyword.get(opts, :root) || ".",
        is_binary(root) or match?({:__DIR__, _, _}, root),
        suffix = Keyword.get(opts, :suffix) || "",
        is_binary(suffix),
        directory = if(is_binary(root), do: Path.expand(root, dir), else: dir),
        path <- Path.wildcard(Path.join(directory, pattern <> ".heex")) do
      name = path |> Path.basename() |> Path.rootname() |> Path.rootname()
      {name <> suffix, meta, [], true}
    end
  end

  defp embedded_components(_, _), do: []

  defp renders_template?({:sigil_H, _, _}), do: true
  defp renders_template?({:__block__, _, body}), do: renders_template?(List.last(body))

  defp renders_template?({op, _, args})
       when op in [:if, :unless, :case, :cond, :with] and is_list(args) do
    Enum.any?(List.wrap(List.last(args)), fn
      {key, value} when key in [:do, :else] -> renders_template?(value)
      _ -> false
    end)
  end

  defp renders_template?(clauses) when is_list(clauses) do
    Enum.any?(clauses, fn
      {:->, _, [_, body]} -> renders_template?(body)
      _ -> false
    end)
  end

  defp renders_template?(_), do: false

  defp missing_attrs(declarations) do
    valid =
      Enum.map(declarations, fn
        {:attr, _, [:class, :any, opts]} when is_list(opts) ->
          if Keyword.fetch(opts, :default) == {:ok, nil}, do: :class

        {:attr, _, [:rest, :global | _]} ->
          :rest

        _ ->
          nil
      end)

    for {key, declaration} <- [
          class: "attr(:class, :any, default: nil)",
          rest: "attr(:rest, :global)"
        ],
        key not in valid,
        do: declaration
  end

  defp module_name(name), do: String.replace_prefix(Macro.to_string(name), "Elixir.", "")

  defp module_paths(path, modules) do
    relative = String.replace(path, ~r{^apps/[^/]+/}, "")

    for {kind, meta, [{:__aliases__, _, parts} = name | _]} <- modules,
        kind in [:defmodule, :defprotocol],
        Enum.all?(parts, &is_atom/1),
        module = module_name(name),
        expected = module_file(relative, Macro.underscore(module)),
        relative != expected do
      {meta, "module_path", "Move #{module} to #{expected} or rename it to match the file."}
    end
  end

  defp module_file("lib/" <> _, "mix/tasks/" <> task),
    do: "lib/mix/tasks/" <> String.replace(task, "/", ".") <> ".ex"

  defp module_file("test/" <> _, "mix/tasks/" <> task),
    do: "test/mix/tasks/" <> String.replace(task, "/", "_") <> ".exs"

  defp module_file("lib/" <> _, name), do: "lib/" <> name <> ".ex"
  defp module_file("test/support/" <> _, name), do: "test/support/" <> name <> ".ex"
  defp module_file("test/" <> _ = path, name), do: "test/" <> name <> Path.extname(path)

  defp check({:alias, meta, [_, options]}, _) when is_list(options) do
    for {:as, _} <- options do
      {meta, "custom_alias", "Remove as: and use the full module name."}
    end
  end

  defp check({:import, meta, [name | options]}, components) do
    module = module_name(name)

    if module in components and component_import?(options) do
      []
    else
      [{meta, "import", "Call #{module} explicitly. Only import function components."}]
    end
  end

  defp check({:ta, meta, nil}, _) do
    [
      {meta, "abbreviated_variable",
       "Use a full variable name such as trading_account instead of ta."}
    ]
  end

  defp check({kind, meta, [head | body]}, _) when kind in [:def, :defp] do
    case Macro.decompose_call(unguarded(head)) do
      {name, args} ->
        names =
          if "compute" in String.split(Atom.to_string(name), "_") do
            [{meta, "redundant_compute", "Rename #{name} to omit the redundant word compute."}]
          else
            []
          end

        names ++ struct_bindings(args, body)

      _ ->
        []
    end
  end

  defp check(node, _), do: struct_access(node, :literal)

  defp component_import?([options]) when is_list(options) do
    case Keyword.get(options, :only) do
      :macros -> false
      functions when is_list(functions) -> Enum.all?(functions, &match?({_, 1}, &1))
      _ -> true
    end
  end

  defp component_import?(_), do: true

  defp unguarded({:when, _, [head | _]}), do: head
  defp unguarded(head), do: head

  defp struct_bindings(args, [[do: body]]) do
    parameters =
      for {:=, _, pair} <- args,
          Enum.any?(pair, &match?({:%, _, _}, &1)),
          {name, _, nil} <- pair,
          do: name

    {issues, _} =
      Enum.flat_map_reduce(expressions(body), parameters, fn statement, names ->
        {bound_access(statement, names), rebind(statement, names)}
      end)

    issues
  end

  defp struct_bindings(_, _), do: []

  defp rebind({:=, _, [{name, _, nil}, {:%, _, _}]}, names), do: [name | List.delete(names, name)]

  defp rebind({:=, _, [pattern, _]}, names) do
    rebound = for {name, _, nil} <- Macro.prewalker(pattern), do: name
    names -- rebound
  end

  defp rebind(_, names), do: names

  defp bound_access(_, []), do: []

  defp bound_access(statement, names) do
    {_, issues} =
      Macro.prewalk(statement, [], fn
        {op, _, _}, acc when op in [:fn, :->, :for, :with, :quote, :__block__] ->
          {nil, acc}

        node, acc ->
          {node, struct_access(node, names) ++ acc}
      end)

    issues
  end

  defp struct_access({{:., _, [{:__aliases__, _, parts}, :get]}, meta, [value, _]}, names)
       when parts in [[:Map], [Elixir, :Map]] do
    if struct_value?(value, names) do
      [{meta, "struct_get", "Access the struct field directly instead of using Map.get/2."}]
    else
      []
    end
  end

  defp struct_access({op, _, [pattern, value]}, names) when op in [:=, :match?] do
    if struct_value?(value, names), do: struct_pattern(pattern), else: []
  end

  defp struct_access({:case, _, [value, [do: clauses]]}, names) when is_list(clauses) do
    for {:->, _, [[pattern], _]} <- clauses,
        struct_value?(value, names),
        issue <- struct_pattern(pattern),
        do: issue
  end

  defp struct_access(_, _), do: []

  defp struct_pattern(pattern) do
    case unguarded(pattern) do
      {:%{}, meta, _} ->
        [{meta, "struct_pattern", "Match the struct by name instead of a map pattern."}]

      _ ->
        []
    end
  end

  defp struct_value?({:%, _, _}, :literal), do: true
  defp struct_value?(_, :literal), do: false
  defp struct_value?({name, _, nil}, names), do: name in names
  defp struct_value?(_, _), do: false

  defp map_shapes({:defmodule, _, [_, [do: body]]}) do
    functions =
      for {kind, _, [head, [do: implementation]]} <- expressions(body),
          kind in [:def, :defp],
          {name, args} <- [Macro.decompose_call(unguarded(head))],
          do: {name, args, implementation}

    patterns =
      for {name, args, _} <- functions,
          {pattern, index} <- Enum.with_index(args),
          {:%{}, _, fields} <- patterns(pattern),
          keys = map_keys(fields),
          into: MapSet.new(),
          do: {name, length(args), index, keys}

    for {caller, params, implementation} <- functions,
        {name, _, args} <- Macro.prewalker(implementation),
        is_atom(name) and is_list(args),
        caller != name or length(params) != length(args),
        {{:%{}, meta, fields}, index} <- Enum.with_index(args),
        keys = map_keys(fields),
        {name, length(args), index, keys} in patterns do
      {meta, "repeated_map",
       "Use a struct for the map passed to and matched by #{name}/#{length(args)}."}
    end
  end

  defp map_shapes(_), do: []

  defp patterns({:=, _, pair}), do: pair
  defp patterns(pattern), do: [pattern]

  defp map_keys(fields) do
    if length(fields) > 1 and Keyword.keyword?(fields), do: Enum.sort(Keyword.keys(fields))
  end
end
