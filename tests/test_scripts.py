"""Перевірка Bash-скриптів, unit-файлу systemd та entrypoint (без залежностей)."""

import ast
import configparser
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ["install.sh", "update.sh", "uninstall.sh"]


class BashTests(unittest.TestCase):
    def test_bash_syntax(self):
        for name in SCRIPTS:
            with self.subTest(script=name):
                result = subprocess.run(["bash", "-n", str(ROOT / name)], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_scripts_executable_with_strict_mode(self):
        for name in SCRIPTS:
            text = (ROOT / name).read_text()
            self.assertTrue(text.startswith("#!/usr/bin/env bash"), name)
            self.assertIn("set -Eeuo pipefail", text, name)
            self.assertTrue((ROOT / name).stat().st_mode & 0o111, f"{name} не виконуваний")

    @unittest.skipUnless(shutil.which("shellcheck"), "shellcheck не встановлено")
    def test_shellcheck(self):
        for name in SCRIPTS:
            result = subprocess.run(["shellcheck", "-S", "warning", str(ROOT / name)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout)

    def test_uninstall_never_removes_data_dir(self):
        text = (ROOT / "uninstall.sh").read_text()
        for line in text.splitlines():
            if re.search(r"\brm\b", line) and not line.strip().startswith("#"):
                self.assertNotIn("root_dir", line, line)
                self.assertNotIn("/mnt/mirrorbox", line, line)

    def test_update_never_uses_git_reset(self):
        self.assertNotIn("git reset", (ROOT / "update.sh").read_text())


class SystemdTests(unittest.TestCase):
    def setUp(self):
        self.unit = configparser.ConfigParser(strict=False, interpolation=None)
        self.unit.optionxform = str
        self.unit.read(ROOT / "scripts" / "mirrorbox.service")

    def test_exec_start_targets_existing_module(self):
        exec_start = self.unit["Service"]["ExecStart"].split()
        self.assertEqual(exec_start[0], "/opt/mirrorbox/venv/bin/python")
        self.assertEqual(exec_start[1], "-m")
        module = exec_start[2]
        self.assertEqual(module, "app.run")
        self.assertEqual(self.unit["Service"]["WorkingDirectory"], "/opt/mirrorbox")
        self.assertTrue((ROOT / (module.replace(".", "/") + ".py")).is_file())
        tree = ast.parse((ROOT / "app" / "run.py").read_text())
        self.assertIn("main", {n.name for n in tree.body if isinstance(n, ast.FunctionDef)})
        self.assertIn('__name__ == "__main__"', ast.unparse(tree).replace("'", '"'))
        self.assertIn("uvicorn.run", ast.unparse(tree))

    def test_service_hardening(self):
        s = self.unit["Service"]
        self.assertEqual(s["User"], "mirrorbox")
        self.assertEqual(s["Restart"], "on-failure")
        self.assertEqual(s["RestartPreventExitStatus"], "2")
        for key in ("NoNewPrivileges", "ProtectSystem", "PrivateTmp"):
            self.assertIn(key, s)
        self.assertEqual(s["StandardOutput"], "journal")
        self.assertEqual(self.unit["Install"]["WantedBy"], "multi-user.target")
        self.assertIn("Environment=MIRRORBOX_CONFIG=/etc/mirrorbox/settings.json", (ROOT / "scripts" / "mirrorbox.service").read_text())

    def test_exit_code_matches_unit(self):
        self.assertIn("EXIT_CONFIG_ERROR = 2", (ROOT / "app" / "run.py").read_text())


class ProjectFilesTests(unittest.TestCase):
    def test_version_consistent(self):
        init = (ROOT / "app" / "__init__.py").read_text()
        version = (ROOT / "VERSION").read_text().strip()
        self.assertIn(f'__version__ = "{version}"', init)

    def test_settings_example_valid_json(self):
        data = json.loads((ROOT / "settings.example.json").read_text())
        self.assertEqual(set(data), {"app", "filesystem", "ui"})

    def test_update_required_files_exist(self):
        text = (ROOT / "update.sh").read_text()
        block = re.search(r"REQUIRED_FILES=\((.*?)\)", text, re.S).group(1)
        for rel in block.split():
            self.assertTrue((ROOT / rel).is_file(), rel)

    def test_no_todo_or_stubs(self):
        for path in (ROOT / "app").rglob("*.py"):
            text = path.read_text()
            self.assertNotRegex(text, r"\bTODO\b|NotImplementedError", str(path))


if __name__ == "__main__":
    unittest.main()
