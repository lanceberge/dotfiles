hl.env("OMARCHY_PATH", "/usr/share/omarchy")
dofile("/usr/share/omarchy/default/hypr/bootstrap.lua")
require("default.hypr.helpers")
-- require("default.hypr.autostart")
require("default.hypr.bindings.media")
-- require("default.hypr.bindings.clipboard")
require("default.hypr.bindings.utilities")
-- require("default.hypr.envs")
-- require("default.hypr.looknfeel")
-- require("default.hypr.input")
-- require("default.hypr.windows")
require("default.hypr.require_optional").module("omarchy.current.theme.hyprland")

hl.config({
    animations = { enabled = false },
    general = { gaps_in = 0, gaps_out = 0, border_size = 0, layout = "dwindle" },
    input = { follow_mouse = 0, mouse_refocus = false },
    misc = {
        force_default_wallpaper = 0,
        focus_on_activate = true,
        disable_hyprland_logo = true,
        render_unfocused_fps = 60,
    },
})

hl.window_rule({ match = { class = ".*" }, opacity = "1.00" })
hl.window_rule({ match = { class = "[Cc]hromium" }, render_unfocused = true })
hl.env("GDK_SCALE", "2")
hl.env("XCURSOR_SIZE", "24")
hl.env("XCURSOR_THEME", "Adwaita")

package.path = os.getenv("HOME") .. "/dotfiles/.config/?.lua;" .. package.path
require("hypr.bindings")
require("hypr.monitors")
require("hypr.autostart")
require("hypr.input")
require("default.hypr.toggles")
