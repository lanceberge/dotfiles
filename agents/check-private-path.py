import fnmatch
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import shlex
import sys


HOME = Path.home().resolve()
PRIVATE = HOME / "priv"


def block():
    sys.exit("Blocked: command references ~/priv")


@lru_cache(maxsize=2048)
def link_target(path):
    try:
        return path.readlink()
    except OSError:
        return None


def checked_path(base, word):
    word = re.sub(r"\$\{PWD\}|\$PWD\b", lambda _: str(base), word)
    path = base / os.path.expanduser(os.path.expandvars(word))
    current = Path("/")
    pending = list(reversed(path.parts[1:]))
    links = 0
    while pending:
        part = pending.pop()
        if current == PRIVATE and part != "repo":
            block()
        if part == "..":
            current = current.parent
            continue
        if current == HOME and part != "priv" and fnmatch.fnmatchcase("priv", part):
            block()
        current /= part
        target = link_target(current)
        if target is None:
            continue
        links += 1
        if links > 40:
            break
        current = current.parent
        if target.is_absolute():
            current = Path("/")
            pending.extend(reversed(target.parts[1:]))
        else:
            pending.extend(reversed(target.parts))
    if current == PRIVATE:
        block()
    return current


def check_words(words, cwd):
    if not words:
        return cwd
    command = os.path.basename(words[0])
    recursive_flag = any(
        w in {"--recursive", "--archive"} or re.fullmatch(r"-[^-]*[rR][^-]*", w)
        for w in words[1:]
    )
    recursive = command in {"find", "rg", "fd", "du", "rsync", "tar", "mv"} or (
        command in {"cp", "rm", "ls", "grep", "chmod", "chown"}
        and (recursive_flag or (command == "cp" and "-a" in words))
    )
    for word in words:
        path = checked_path(cwd, word)
        if "=" in word:
            checked_path(cwd, word.partition("=")[2])
        if recursive and path in PRIVATE.parents:
            block()
    if (
        recursive
        and cwd in PRIVATE.parents
        and (
            command in {"rg", "fd", "grep"}
            or (command == "find" and len(words) > 1 and words[1].startswith("-"))
            or all(w.startswith("-") for w in words[1:])
        )
    ):
        block()
    if command in {"cd", "pushd"}:
        return checked_path(cwd, words[-1] if len(words) > 1 else str(HOME))
    return cwd


def main():
    event = json.load(sys.stdin)
    if event.get("tool_name", "Bash") != "Bash":
        return
    args = event.get("tool_input") or {}
    command = args.get("command") or args.get("cmd") or ""
    if "/priv" in command and re.search(
        r"""priv(?!-agents|/repo(?=$|[/\s'";&|()<>]))""", command
    ):
        sys.exit(
            "Blocked: command contains /priv and a priv match outside priv-agents or priv/repo"
        )
    cwd = checked_path(Path.cwd(), event.get("cwd") or ".")
    cwd = checked_path(cwd, args.get("workdir") or args.get("cwd") or ".")

    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()<>\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        tokens = list(lexer)
    except ValueError:
        tokens = re.findall(r"[^\s;&|()<>'\"]+|[;&|()\n]", command)
    words = []
    for token in tokens:
        if all(c in ";&|()\n" for c in token) and token:
            cwd = check_words(words, cwd)
            words = []
        else:
            words.append(token)
    check_words(words, cwd)
    sys.stdout.write(command)


if __name__ == "__main__":
    main()
