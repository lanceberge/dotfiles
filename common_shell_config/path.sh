#!/usr/bin/env bash

path_dirs=(
    "opt/homebrew/bin"
    "${XDG_CONFIG_HOME:-$HOME/.config}/composer/vendor/bin"
    "$HOME/.local/bin"
    "$HOME/go/bin"
    "$HOME/dotfiles/bin"
    "$HOME/dotfiles/agents/linters"
    "$HOME/.cargo/bin"
    "${BUN_INSTALL:+$BUN_INSTALL/bin}"
    "${ASDF_DATA_DIR:-$HOME/.asdf}/shims"
    "${HOME}/.local/share/mise/installs/node/25.9.0/bin"

)

for dir in "${path_dirs[@]}"; do
    [ -d "$dir" ] && export PATH="$dir:$PATH"
done
unset dir path_dirs
