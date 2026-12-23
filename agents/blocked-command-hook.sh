#!/usr/bin/env bash
set -o pipefail

command=$(python3 "$(dirname -- "${BASH_SOURCE[0]}")/check-private-path.py") || exit 2
[[ $command == *git* || $command == *mix* || $command == *ssh* ]] || exit 0

commands=$(shfmt --to-json <<<"$command" | jq -r '
    def word: [.Parts[]? | if .Type == "DblQuoted" then word else .Value // "?" end] | join("");
    def assignment: .Name.Value + "=" + (if .Append then "?" else .Value | word end);
    .. | objects | select(.Type == "CallExpr")
    | [(.Assigns[]? | assignment), (.Args[]? | word)]
    | @tsv
') || exit 2

while IFS=$'\t' read -ra words; do
    set -- "${words[@]}"
    test_env=false
    if [[ $1 == MIX_ENV=test ]]; then
        test_env=true
        shift
    fi
    while [[ $1 == env || $1 == command || $1 =~ ^[a-zA-Z_][a-zA-Z0-9_]*= ]]; do
        [[ $1 == MIX_ENV=* ]] && test_env=false
        shift
    done

    if [[ ${1##*/} == git ]]; then
        echo "Blocked: use jj (jujutsu) for version control instead" >&2
        exit 2
    fi

    if [[ ${1##*/} == ssh* ]]; then
        echo "Blocked: command name starts with ssh" >&2
        exit 2
    fi

    if [[ ${1##*/} == mix && $2 =~ ^ecto\..*(migrate|rollback|reset)$ && $test_env == false ]]; then
        echo "Blocked: prefix this Ecto command with MIX_ENV=test" >&2
        exit 2
    fi
done <<<"$commands"
