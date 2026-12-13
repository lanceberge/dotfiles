#!/usr/bin/env bash
# Claude Code and Codex Stop hooks. All matching rules run in order from the repo root.
set -uo pipefail

hooks() {
    # on_file matches a quoted glob and appends each matching absolute path to the command.
    # Use {file:json} in the final argument to embed the quoted path instead.
    on_file '*.@(py|pyi)' ruff format >/dev/null
    on_file '*.@(ex|exs)' mix format >/dev/null
    on_file '*.@(js|jsx|mjs|cjs|ts|tsx|mts|cts|json)' prettier --write >/dev/null
    on_file '*.go' gofmt -w

    # in_repo limits any command or file rule to one repository.
    in_repo "$HOME/.emacs.d" on_file '*.el' emacsclient -e "(progn (require 'agent-lisp) (+agent-lisp-eval-buffer {file:json}))" >/dev/null

    # Run once per stop when the repo has changes, without passing filenames:
    # in_repo "$HOME/projects/example" make check
    # Match paths relative to the repo root:
    # in_repo "$HOME/projects/example" on_file 'src/*.js' eslint
}

# Implementation
in_repo() {
    local repo=$1
    shift
    if [[ $root == "$repo" ]]; then
        "$@"
    fi
}

on_file() {
    local pattern=$1 file quoted marker='{file:json}'
    shift
    local -a command=("$@")
    local last=${command[-1]}
    for file in "${files[@]}"; do
        if [[ $pattern == */* ]]; then
            [[ $file == $pattern ]] || continue
        else
            [[ ${file##*/} == $pattern ]] || continue
        fi
        if [[ $last == *"$marker"* ]]; then
            quoted=$(jq -n --arg file "$root/$file" '$file') || continue
            command[-1]=${last//$marker/"$quoted"}
            "${command[@]}"
        else
            "$@" "$root/$file"
        fi || echo "Stop hook failed for $file" >&2
    done
}

cwd=$(jq -r '.cwd // empty') || exit 1
cd -- "${cwd:-$PWD}" || exit 1
root=$(jj workspace root 2>/dev/null) || exit 0
cd -- "$root" || exit 1

files=()
changed=false
while IFS= read -r -d '' relative; do
    changed=true
    [[ -f $relative && ! -L $relative ]] || continue
    case "$root/$relative" in
    "$HOME"/.config/* | "$HOME"/.local/share/*) continue ;;
    esac
    files+=("$relative")
done < <(jj diff -T 'if(!self.target().conflict(), path.display() ++ "\0")')

if [[ $changed == true ]]; then
    hooks </dev/null
fi
