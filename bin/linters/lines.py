from .report import finding


def line_count(path):
    with open(path, "rb") as source:
        return sum(1 for _ in source)


def check_length(paths, limit=499):
    for path in paths:
        if (count := line_count(path)) > limit:
            yield finding(path, 1, "lines", f"Maximum file length is {limit} lines.",
                          "Split this file into smaller, cohesive files.",
                          end_line=count, value=count, limit=limit)
