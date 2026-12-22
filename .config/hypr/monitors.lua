hl.monitor({ output = "eDP-1", mode = "2880x1920@60", position = "0x0", scale = 2 })
hl.monitor({ output = "HDMI-A-2", mode = "3440x1440@49.99", position = "1440x0", scale = 1, bitdepth = 10 })
hl.monitor({ output = "DP-2", mode = "3440x1440@49.99", position = "1440x0", scale = 1, bitdepth = 10 })

hl.config({ xwayland = { force_zero_scaling = true } })
