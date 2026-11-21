# [[ -o interactive ]] || return
# [[ -t 0 && -t 1 ]] || return

for file in "$HOME"/dotfiles/common_shell_config/*.sh "$HOME"/dotfiles/zsh_config/*.sh; do
    [ -f "$file" ] && source "$file"
done

# Settings
setopt autocd # change dir without typing cd
setopt PROMPT_SUBST

# History
SAVEHIST=100000
setopt SHARE_HISTORY
setopt HIST_IGNORE_DUPS
setopt HIST_IGNORE_ALL_DUPS
setopt HIST_FIND_NO_DUPS
setopt HIST_SAVE_NO_DUPS
export HISTFILE=~/.zsh_history

DISABLE_AUTOUPDATE=false

export KEYTIMEOUT=20

bindkey -e # emacs keys
autoload -U select-word-style && select-word-style bash # more emacs-style M-f, M-b, M-d, etc. in shells

autoload edit-command-line
zle -N edit-command-line
bindkey '^[v' edit-command-line # M-v
bindkey '^R' history-incremental-search-backward

# Prompt
if [[ "$TERM" != eat-* ]]; then
    export TERM=xterm-256color
fi

if [ -f "$HOME/.oh-my-zsh/oh-my-zsh.sh" ]; then
    export ZSH="$HOME/.oh-my-zsh"

    plugins=(
        zsh-autosuggestions
        zsh-syntax-highlighting
    )

    source "$ZSH/oh-my-zsh.sh"
else
    for file in \
        /usr/share/zsh/plugins/zsh-autosuggestions/*.zsh \
        /usr/share/zsh/plugins/zsh-syntax-highlighting/*.zsh
    do
        [ -f "$file" ] && source "$file"
    done
fi

bindkey '^[^M' autosuggest-execute
bindkey '^W' kill-region

source <(fzf --zsh)

[ -n "$EAT_SHELL_INTEGRATION_DIR" ] && source "$EAT_SHELL_INTEGRATION_DIR/zsh"

_set_kubeconfig
