---
name: load-resources
description: Find and read curated resources for a task using the current repo, its languages, and explicit topic tags.
---

# Load resources

Run these commands from the project you are working in. Each prints YAML.

Run `load_resources list tags` to discover available tags. Choose the tags relevant to the task and pass them as a comma-separated list, for example `load_resources list resources --tags forms,accessibility`. A resource can match any supplied tag. Run `load_resources list resources` for the full applicable inventory.

Open the entries under `fetch`. Use a `references` entry when its `use_when` matches a question that remains. Read a file at its `path` or a webpage at its `url`. For a command, run its `command` in the supplied `cwd`. If `result` is `paths`, read the files listed on stdout, resolving relative paths against that directory. If it is `text`, use stdout as the resource.
