"""Реальний запуск `python -m app.run` — так само, як це робить systemd."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

try:
    import fastapi, pydantic, uvicorn  # noqa: F401
    HAVE_DEPS = True
except ImportError:  # pragma: no cover
    HAVE_DEPS = False


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipUnless(HAVE_DEPS, "fastapi/uvicorn/pydantic не встановлено")
class EntrypointTests(unittest.TestCase):
    def run_app(self, config_path: str):
        env = dict(os.environ, MIRRORBOX_CONFIG=config_path, PYTHONUNBUFFERED="1")
        return subprocess.Popen([sys.executable, "-m", "app.run"], cwd=ROOT, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def test_server_starts_and_serves(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = Path(tmp, "files")
            files.mkdir()
            (files / "ping.txt").write_text("pong")
            port = free_port()
            cfg = Path(tmp, "settings.json")
            cfg.write_text(json.dumps({"app": {"port": port}, "filesystem": {"root_directory": str(files)}}))
            proc = self.run_app(str(cfg))
            try:
                body = None
                for _ in range(50):
                    if proc.poll() is not None:
                        self.fail("процес завершився: " + (proc.stdout.read() if proc.stdout else ""))
                    try:
                        body = urllib.request.urlopen(f"http://127.0.0.1:{port}/download?path=ping.txt", timeout=1).read()
                        break
                    except OSError:
                        time.sleep(0.2)
                self.assertEqual(body, b"pong")
            finally:
                proc.terminate()
                proc.wait(timeout=10)

    def test_bad_config_exits_with_code_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp, "settings.json")
            cfg.write_text('{"app": {"port": "not-a-number"}}')
            proc = self.run_app(str(cfg))
            out, _ = proc.communicate(timeout=20)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("app.port", out)
            self.assertNotIn("Traceback", out)

    def test_missing_config_exits_with_code_2(self):
        proc = self.run_app("/nonexistent/settings.json")
        out, _ = proc.communicate(timeout=20)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("not found", out)


if __name__ == "__main__":
    unittest.main()
