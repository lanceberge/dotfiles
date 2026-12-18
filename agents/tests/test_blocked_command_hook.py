import json
from pathlib import Path
import subprocess
import unittest


HOOK = Path(__file__).resolve().parents[1] / "blocked-command-hook.sh"


class BlockedCommandHook(unittest.TestCase):
    def check_command(self, command, status, field="command", tool_name=None):
        with self.subTest(command=command):
            event = {"tool_input": {field: command}}
            if tool_name is not None:
                event["tool_name"] = tool_name
            result = subprocess.run(
                [HOOK],
                input=json.dumps(event),
                text=True,
                capture_output=True,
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
        for task in ("migrate", "rollback", "reset", "tenant.migrate", "safe_rollback", "db.reset"):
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
