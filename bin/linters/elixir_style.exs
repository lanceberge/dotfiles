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

      for {meta, rule, message} <- locations ++ checks ++ shapes do
        %{path: path, line: meta[:line], column: meta[:column], rule: rule, message: message}
      end
    end)
  end

  defp expand_pipe({:|>, _, [input, {target, meta, args}]}) when is_list(args),
    do: {target, meta, [input | args]}

  defp expand_pipe(node), do: node

  defp expressions({:__block__, _, expressions}), do: expressions
  defp expressions(expression), do: [expression]

  defp component_use?({:use, _, [{:__aliases__, _, [:Phoenix, :Component]} | _]}), do: true

  defp component_use?({:use, _, [{:__aliases__, _, parts}, :html]}) do
    String.ends_with?(Macro.to_string(List.last(parts)), "Web")
  end

  defp component_use?(_), do: false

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
