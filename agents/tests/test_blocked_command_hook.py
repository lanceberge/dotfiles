import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest


HOOK = Path(__file__).resolve().parents[1] / "blocked-command-hook.sh"


class BlockedCommandHook(unittest.TestCase):
    def check_command(
        self,
        command,
        status,
        field="command",
        tool_name=None,
        home=None,
        cwd=None,
        workdir=None,
    ):
        with self.subTest(command=command):
            event = {"tool_input": {field: command}}
            if tool_name is not None:
                event["tool_name"] = tool_name
            if cwd:
                event["cwd"] = str(cwd)
            if workdir:
                event["tool_input"]["workdir"] = str(workdir)
            result = subprocess.run(
                [HOOK],
                input=json.dumps(event),
                text=True,
                capture_output=True,
                env={**os.environ, "HOME": str(home)} if home else None,
            )
            self.assertEqual(result.returncode, status, result.stderr)
            if status == 2:
                self.assertIn("Blocked", result.stderr)

    def test_named_events_apply_shell_rules_only_to_bash(self):
        patch = """*** Begin Patch
*** Add File: command.exs
+command = fn ->
+  "mix test"
+end
+command.()
*** End Patch"""
        self.check_command(patch, 0, tool_name="apply_patch")
        self.check_command("mix ecto.reset", 2, tool_name="Bash")

    def test_ecto_tasks_require_test_env(self):
        for task in (
            "migrate",
            "rollback",
            "reset",
            "tenant.migrate",
            "safe_rollback",
            "db.reset",
        ):
            command = f"mix ecto.{task} --quiet"
            self.check_command(command, 2)
            self.check_command(f"MIX_ENV=test {command}", 0)

    def test_each_command_needs_its_own_prefix(self):
        self.check_command("cd api && MIX_ENV=test mix ecto.migrate", 0)
        self.check_command("MIX_ENV=test mix ecto.migrate && mix ecto.rollback", 2)
        self.check_command("MIX_ENV=test MIX_ENV=prod mix ecto.reset", 2)
        self.check_command("MIX_ENV+=test mix ecto.reset", 2)
        self.check_command("export MIX_ENV=test\nmix ecto.reset", 2)
        self.check_command("mix \\\necto.migrate", 2)
        self.check_command('echo "$(mix ecto.rollback)"', 2)

    def test_unrelated_commands_and_literal_text(self):
        self.check_command("mix ecto.migrations", 0)
        self.check_command('echo "example; mix ecto.reset"', 0)
        self.check_command("cat <<'EOF'\nmix ecto.migrate\nEOF", 0)

    def test_git_guard(self):
        self.check_command("git status", 2)
        self.check_command("MIX_ENV=test mix test || git diff", 2, field="cmd")
        self.check_command("jj git push", 0)

    def test_ssh_prefix_guard(self):
        self.check_command("ssh host", 2)
        self.check_command("ssh-keygen -l", 2)
        self.check_command("true && env FOO=1 /usr/bin/ssh host", 2, field="cmd")
        self.check_command('echo "ssh host"', 0)
        self.check_command("myssh host", 0)

    def test_private_paths(self):
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            project = home / "project"
            project.mkdir()
            (project / "alias").symlink_to("../priv")
            repo = home / "priv" / "repo"
            repo.mkdir(parents=True)
            (repo / "link").symlink_to("../secret")
            for command in (
                "echo '~/privileged'",
                "ls ../private",
                "ls $HOME/priv-backup",
                "echo 'example /privacy policy'",
                "true # /priv",
                "/privpriv-agents",
                "ls /priv-agents /priv",
                "echo /priv-agents priv",
                "ls /priv-agents alias/subdir",
                "cat $HOME/priv/input",
                "ls ./priv/repository",
                "ls ~/priv/repo ~/priv/secret",
                "ls ~/priv/repo/../secret",
                "ls ~/priv/repo/link",
                'touch "${HOME}"/priv/out',
                f"cat {home}/priv",
                "echo data >../priv/output",
                "ls alias/subdir",
                "cat ../priv/../project/file",
                "cd .. && cat priv/file",
                "ls ../pr?v",
                "find ..",
                "cp -a .. /tmp/copy",
            ):
                self.check_command(command, 2, home=home, cwd=project)
            for command in (
                "/priv-agents",
                "ls ~/priv-agents/a ~/priv-agents/b",
                'ls "./priv/repo"',
                "find ./priv/repo/migrations",
                "ls ~/priv/repo",
                "cat alias/repo/file",
                "cat priv/file",
                "find .",
            ):
                self.check_command(command, 0, home=home, cwd=project)
            self.check_command("pwd", 2, home=home, cwd=home / "priv" / "nested")
            self.check_command("find .", 0, home=home, cwd=repo)
            self.check_command(
                "cat priv/file", 2, home=home, cwd=project, workdir=home, field="cmd"
            )
