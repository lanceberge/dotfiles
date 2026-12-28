#!/usr/bin/env bash
set -euo pipefail

uninstall_packages=(
    1password-beta
    1password-cli
    aether
    cliamp
    kdenlive
    lazydocker
    lazygit
    libreoffice-fresh
    localsend
    obsidian
    pinta
    signal-desktop
    typora
    xournalpp
)

desktop_entries=(
    "$HOME/.local/share/applications/Basecamp.desktop"
    "$HOME/.local/share/applications/ChatGPT.desktop"
    "$HOME/.local/share/applications/Cliamp.desktop"
    "$HOME/.local/share/applications/Discord.desktop"
    "$HOME/.local/share/applications/Docker.desktop"
    "$HOME/.local/share/applications/Figma.desktop"
    "$HOME/.local/share/applications/GitHub.desktop"
    "$HOME/.local/share/applications/Google Contacts.desktop"
    "$HOME/.local/share/applications/Google Maps.desktop"
    "$HOME/.local/share/applications/Google Messages.desktop"
    "$HOME/.local/share/applications/Google Photos.desktop"
    "$HOME/.local/share/applications/HEY.desktop"
    "$HOME/.local/share/applications/WhatsApp.desktop"
    "$HOME/.local/share/applications/X.desktop"
)

sudo pacman -Rns "${uninstall_packages[@]}"
rm -f "${desktop_entries[@]}"

mkdir -p ~/.local/bin
gh release download nightly --pattern 'expert_linux_amd64' --repo expert-lsp/expert --dir ~/.local/bin
chmod +x ~/.local/bin/expert_linux_amd64

install_packages=(
    aws-cli-v2
    bun
    difftastic
    elixir
    erlang-public_key
    erlang-ssl
    extra/bash-language-server
    hunspell
    hunspell-en_us
    inotify-tools
    isync
    jujutsu
    mstmp
    notmuch
    pastel
    postgresql
    python-ruamel-yaml
    shfmt
    terraform
    typst
)
pacman -S "${install_packages[@]}"
mkdir -p "$HOME/.config/hypr"
hypr_config="$HOME/dotfiles/.config/hypr/hyprland.lua"
if [[ $(readlink "$HOME/.config/hypr/hyprland.lua") != "$hypr_config" ]]; then
    ln -sT --backup=numbered "$hypr_config" "$HOME/.config/hypr/hyprland.lua"
fi

aur_install_packages=(
    watchman-bin
    kanata-bin
)

yay -S "${aur_install_packages[@]}"

omarchy-theme-install https://github.com/bjarneo/omarchy-ochre-light-theme

# setup postgres
sudo -iu postgres initdb -D /var/lib/postgres/data
sudo systemctl enable --now postgresql
sudo -iu postgres createuser --superuser lance

# nix
sudo systemctl enable --now nix-daemon.socket
nix-channel --add https://channels.nixos.org/nixos-25.11 nixpkgs
nix-channel --update

XDG_CONFIG_HOME="$HOME/.config" gsettings set org.gnome.desktop.interface gtk-key-theme 'Emacs'

mkdir -p "$HOME/.config/omarchy/hooks"
ln -sfn "$HOME/dotfiles/.config/omarchy/hooks/theme-set" "$HOME/.config/omarchy/hooks/theme-set"

mkdir -p "$HOME/.config/omarchy/themed"
ln -sfn "$HOME/dotfiles/.config/omarchy/themed/prompt-colors.sh.tpl" "$HOME/.config/omarchy/themed/prompt-colors.sh.tpl"

mkdir -p "$HOME/.config/omarchy/themes"
ln -sfn "$HOME/dotfiles/.config/omarchy/themes/matte-black" "$HOME/.config/omarchy/themes/matte-black"

mkdir -p "$HOME/.config/kanata"
ln -sfn "$HOME/dotfiles/.config/kanata/kanata.kbd" "$HOME/.config/kanata/kanata.kbd"
sudo mkdir -p /etc/kanata /etc/systemd/system
sudo install -m 0644 "$HOME/dotfiles/.config/kanata/kanata.kbd" /etc/kanata/kanata.kbd.new
sudo mv -fT /etc/kanata/kanata.kbd.new /etc/kanata/kanata.kbd
sudo install -m 0644 "$HOME/dotfiles/systemd/system/kanata.service" /etc/systemd/system/kanata.service.new
sudo mv -fT /etc/systemd/system/kanata.service.new /etc/systemd/system/kanata.service
sudo systemctl daemon-reload
sudo systemctl enable --now kanata.service

mkdir -p "$HOME/.config/eca"
ln -sfn "$HOME/dotfiles/.config/eca" "$HOME/.config/eca"

mkdir -p "$HOME/.config"
ln -sfnT "$HOME/dotfiles/.config/herdr" "$HOME/.config/herdr"

make -C "$HOME/dotfiles" agent-symlinks
ln -sfnT "$HOME/dotfiles/.agents/skills" "$HOME/.claude/skills"

mkdir -p "$HOME/.agents"
ln -sfnT "$HOME/dotfiles/.agents/skills" "$HOME/.agents/skills"

mkdir -p "$HOME/.cursor/rules"
ln -sfnT "$HOME/dotfiles/.cursor/rules/pstack-models.mdc" "$HOME/.cursor/rules/pstack-models.mdc"

mkdir -p "$HOME/.local/share/applications"
ln -sfn "$HOME/dotfiles/bin/omarchy/applications/emacs-31.desktop" "$HOME/.local/share/applications/emacs-31.desktop"

mkdir -p "$HOME/.local/state/omarchy/toggles"
touch "$HOME/.local/state/omarchy/toggles/screensaver-off"
omarchy-toggle-bar on
omarchy-dock visibility off
rm -f "$HOME/.local/state/omarchy/toggles/hypr/single-window-aspect-ratio.conf"
# systemctl --user disable --now emacs.service #maybe?

# cargo install --git https://github.com/Myriad-Dreamin/tinymist --locked tinymist-cli
