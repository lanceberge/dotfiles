---
name: visual-learner
description: generate visuals
disable-model-invocation: true
---

1. Decide if this visual is best presented in a way that's interactive by the user
2. If non-interactive, use manim or just python to generate a gif/video/image using your judgement of what's best.
3. If it should be interactive, generate an html doc using only javascript, html & css, and optionally tailwind via CDN
4. Show it to the user using their system command

## Rules for HTML Docs
1. Put all configurable parameters at the top via a PARAMS variable. Allow the user to tune them with inputs, toggles, sliders

## Rules for Manim
- run `python -m manim -q m -o "$PWD/outputs/name.mp4" setup/name.py SceneName`.

## Rules
- Ensure all tuneable. Expect the user to request you to iterate
- Code/html should live in the current repo at ./.user-local/visualizations/setup/<visualization_name>.{py,html}
- Outputs should live in the current repo at ./.user-local/visualizations/outputs/<visualization_name>.{png,gif,html}
