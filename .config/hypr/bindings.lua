local dsp = hl.dsp

o.rebind("SUPER + Return", "Terminal", "alacritty")
o.rebind("SUPER + Y", "Switch terminal/Emacs", "~/dotfiles/bin/hypr/hypr_switch_term_emacs")
o.rebind("SUPER + CTRL + Space", "Next background", "omarchy-theme-bg-next")
o.rebind("SUPER + SHIFT + CTRL + Space", "Next theme", [[
    current=$(omarchy-theme-current)
    next=$(omarchy-theme-list | awk -v current="$current" 'NR == 1 { first = $0 } found { print; exit } $0 == current { found = 1 } END { if (!found || $0 == current) print first }')
    omarchy-theme-set "$next"
]])
o.rebind("SUPER + F", "Toggle maximized", dsp.window.fullscreen({ mode = "maximized" }))
o.rebind("SUPER + SHIFT + R", "Move displays", "~/dotfiles/bin/move_displays")
o.rebind("SUPER + W", "Close window", dsp.window.close())

o.rebind("SUPER + Escape", "Lock", "hyprlock")
o.rebind("SUPER + SHIFT + Escape", "Suspend", "systemctl suspend")
o.rebind("SUPER + ALT + Escape", "End session", "loginctl terminate-user \"$USER\"")
o.rebind("SUPER + CTRL + Escape", "Reboot", "reboot")
o.rebind("SUPER + SHIFT + CTRL + Escape", "Power off", "systemctl poweroff")
o.rebind("SUPER + R", "Restart Waybar", "pkill waybar && waybar &")

o.rebind("SUPER + J", "Toggle split", dsp.layout("togglesplit"))
o.rebind("SUPER + P", "Pseudo window", dsp.window.pseudo())
o.rebind("SUPER + H", "Focus left", dsp.focus({ direction = "l" }))
o.rebind("SUPER + L", "Focus right", dsp.focus({ direction = "r" }))
o.rebind("SUPER + K", "Focus up", dsp.focus({ direction = "u" }))
o.bind("SUPER + J", "Focus down", dsp.focus({ direction = "d" }))

for workspace = 1, 10 do
    local key = tostring(workspace % 10)
    o.rebind("SUPER + " .. key, "Workspace " .. workspace, dsp.focus({ workspace = workspace }))
    o.rebind("SUPER + SHIFT + " .. key, "Move to workspace " .. workspace, dsp.window.move({ workspace = workspace, follow = true }))
end

for _, direction in ipairs({ "left", "right", "up", "down" }) do
    o.rebind("SUPER + SHIFT + " .. direction, "Swap " .. direction, dsp.window.swap({ direction = direction }))
end

o.rebind("SUPER + minus", "Shrink width", dsp.window.resize({ x = -100, y = 0, relative = true }))
o.rebind("SUPER + equal", "Grow width", dsp.window.resize({ x = 100, y = 0, relative = true }))
o.rebind("SUPER + SHIFT + minus", "Shrink height", dsp.window.resize({ x = 0, y = -100, relative = true }))
o.rebind("SUPER + SHIFT + equal", "Grow height", dsp.window.resize({ x = 0, y = 100, relative = true }))
o.rebind("SUPER + mouse_down", "Next workspace", dsp.focus({ workspace = "e+1" }))
o.rebind("SUPER + mouse_up", "Previous workspace", dsp.focus({ workspace = "e-1" }))
o.rebind("SUPER + mouse:272", "Move window", dsp.window.drag(), { mouse = true })
o.rebind("SUPER + mouse:273", "Resize window", dsp.window.resize(), { mouse = true })

o.rebind("XF86AudioRaiseVolume", "Volume up", "~/dotfiles/bin/omarchy/omarchy-volume-up", { locked = true, repeating = true })
o.rebind("XF86AudioLowerVolume", "Volume down", "~/dotfiles/bin/omarchy/omarchy-volume-down", { locked = true, repeating = true })
o.rebind("XF86AudioMicMute", "Mute microphone", "pactl set-source-mute @DEFAULT_SOURCE@ toggle")
o.rebind("XF86AudioNext", "Next track", "playerctl next", { locked = true })
o.rebind("XF86AudioPause", "Pause track", "playerctl play-pause", { locked = true })
o.rebind("XF86AudioPlay", "Play track", "playerctl play-pause", { locked = true })
o.rebind("XF86AudioPrev", "Previous track", "playerctl previous", { locked = true })

if o.cmd_missing("omasnap") then
    o.rebind("Print", "Save and copy region", [[hyprshot -m region -o "${OMARCHY_SCREENSHOT_DIR:-${XDG_PICTURES_DIR:-$HOME/Pictures}}"]])
end
o.rebind("SUPER + ALT + Print", "Copy active output", "hyprshot -m output -m active --clipboard-only")
o.rebind("CTRL + Print", "Save output screenshot", "hyprshot -m output -o ~/Downloads/screenshots")
o.rebind("SUPER + Print", "Copy region", "hyprshot -m region --clipboard-only")
o.rebind("CTRL + W", "Ctrl W", "~/dotfiles/bin/hypr/hypr_ctrl_w")

o.rebind("SUPER + T", "Theme prefix", dsp.submap("theme"))
hl.define_submap("theme", "reset", function()
    o.bind("F", "Theme menu", "omarchy-menu toggle theme")
    o.bind("J", "Toggle light/dark theme", "~/dotfiles/bin/omarchy/omarchy-theme-toggle-light-dark")
    o.bind("L", "Toggle nightlight", "omarchy-toggle-nightlight")
    o.bind("T", "Toggle menu", "omarchy-menu toggle toggle")
    hl.bind("Escape", dsp.submap("reset"))
    hl.bind("CTRL + G", dsp.submap("reset"))
end)

o.rebind("SUPER + C", "Screenshot prefix", dsp.submap("screenshot"))
hl.define_submap("screenshot", "reset", function()
    o.bind("S", "Screenshot", "omarchy-capture-screenshot")
    o.bind("X", "Color picker", "pkill hyprpicker || hyprpicker -a")
    o.bind("H", "Color picker (HSL)", "pkill hyprpicker || hyprpicker -a -f hsl")
    o.bind("O", "Color picker (OKLCH)", "hyprpicker -f hex | pastel format oklch | wl-copy")
    o.bind("T", "Extract text (OCR) from screenshot", "omarchy-capture-text")
    hl.bind("Escape", dsp.submap("reset"))
    hl.bind("CTRL + G", dsp.submap("reset"))
end)

hl.unbind("SUPER + A")
hl.unbind("SUPER + V")
