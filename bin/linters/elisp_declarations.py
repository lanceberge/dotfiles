"""Find declare-function forms for libraries required inside the same file's functions."""

from collections import Counter, defaultdict
import codecs
from dataclasses import dataclass
import re


# Keep comments, strings, character literals, and escaped symbols out of list syntax.
TOKEN = re.compile(r''';[^\n]*|"(?:\\.|[^"\\])*"|\#'|['`,()[\]]|\?(?:\\.|[^\s])|(?:\\.|[^\s;()\[\]'"`,\\])+''', re.S)
PREFIXES = {"'": "quote", "`": "backquote", ",": "unquote", "#'": "function"}


@dataclass
class Form:
    line: int
    items: list


def source_text(data):
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16")
    return data.decode("utf-8-sig", errors="surrogateescape")


def forms(source):
    tokens = ((m.group(), m.start()) for m in TOKEN.finditer(source) if not m.group().startswith(";"))
    line, previous = 1, 0

    def read(token, start):
        nonlocal line, previous
        line += source.count("\n", previous, start)
        previous = start
        if token in PREFIXES:
            return Form(line, [PREFIXES[token], read(*next(tokens))])
        if token not in ("(", "["):
            return token
        form = Form(line, [] if token == "(" else ["vector-literal"])
        end = ")" if token == "(" else "]"
        for child, offset in tokens:
            if child == end:
                return form
            if child in (")", "]"):
                break
            form.items.append(read(child, offset))
        raise ValueError("Incomplete Lisp form")

    for token, start in tokens:
        try:
            yield read(token, start)
        except (StopIteration, ValueError):
            return  # The syntax job reports unreadable input.


def literal_name(value):
    if isinstance(value, Form):
        if len(value.items) == 2 and value.items[0] == "quote" and isinstance(value.items[1], str):
            return value.items[1]
    elif value.startswith('"') and value.endswith('"'):
        return value[1:-1]
    return None


def dependencies(source):
    """Return declarations, required libraries inside functions, and top-level imports."""
    declarations = []
    local = {}
    imports = set()

    def visit(form, inside_function=False, top_level=False):
        if not isinstance(form, Form) or not form.items:
            return
        head, *args = form.items
        if head in ("quote", "backquote", "vector-literal", "ignore-errors",
                    "condition-case", "condition-case-unless-debug", "with-eval-after-load"):
            return
        if head == "declare-function" and len(args) >= 2 and isinstance(args[0], str):
            library = literal_name(args[1])
            if library and not library.startswith("ext:"):
                declarations.append((library.removesuffix(".el"), args[0], form.line))
        elif head == "require" and 1 <= len(args) <= 3 and (len(args) < 3 or args[2] == "nil"):
            feature = literal_name(args[0]) if isinstance(args[0], Form) else None
            if not feature:
                return
            library = feature
            require = f"(require '{feature})"
            if len(args) > 1 and args[1] != "nil":
                if not isinstance(args[1], str) or not args[1].startswith('"'):
                    return
                library = literal_name(args[1])
                require = f"(require '{feature} {args[1]})"
            if top_level:
                imports.add(feature)
            elif inside_function:
                local[library.removesuffix(".el")] = (feature, require)
        elif head in ("defun", "cl-defun", "defsubst", "cl-defsubst", "lambda"):
            body_start = 1 if head == "lambda" else 2
            for body in args[body_start:]:
                visit(body, inside_function=True)
        elif (head in ("when", "if") and args and isinstance(args[0], Form)
              and args[0].items[:1] in (["featurep"], ["locate-library"])):
            for child in args[2:] if head == "if" else ():
                visit(child, inside_function)
        else:
            for child in form.items:
                visit(child, inside_function)

    for form in forms(source):
        visit(form, top_level=True)
    return declarations, local, imports


def declaration_findings(source, previous_source):
    declarations, local, imports = dependencies(source)
    if not any(library in local for library, _, _ in declarations):
        return
    old, _, _ = dependencies(previous_source)
    existing = Counter((library, function) for library, function, _ in old)
    added = defaultdict(list)
    for library, function, line in declarations:
        key = library, function
        if existing[key]:
            existing[key] -= 1
        elif library in local:
            added[library].append((line, function))
    for library, entries in added.items():
        feature, require = local[library]
        names = ", ".join(name for _, name in entries)
        remove = f"Remove the declare-function forms for {names}."
        if feature in imports:
            suggestion = f"{remove} Remove the redundant local require for {feature}."
        else:
            suggestion = f"Move {require} to the top-level imports. {remove}"
        yield entries[0][0], f"{library} is required inside a function in this file", suggestion
