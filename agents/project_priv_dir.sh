#!/usr/bin/env bash

root=$(jj root 2>/dev/null) || exit 0
if [[ "$root" == "$HOME/jj-workspaces/"* ]]; then
    relative=${root#"$HOME/jj-workspaces/"}
    project=${relative%%/*}
else
    project=$(basename "$root")
fi
echo "~/priv-agents/$project"
