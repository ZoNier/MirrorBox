"""Тести конфігурації (потрібні pydantic)."""

import json
import os
import tempfile
import unittest
from pathlib import Path

try:
    from app.config import CONFIG_ENV_VAR, ConfigError, Settings, load_settings
    HAVE_DEPS = True
except ImportError:  # pragma: no cover
    HAVE_DEPS = False


@unittest.skipUnless(HAVE_DEPS, "pydantic не встановлено (pip install -r requirements-dev.txt)")
class ConfigTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        saved = os.environ.pop(CONFIG_ENV_VAR, None)
        self.addCleanup(lambda: os.environ.__setitem__(CONFIG_ENV_VAR, saved) if saved else os.environ.pop(CONFIG_ENV_VAR, None))

    def write(self, content) -> Path:
        path = self.dir / "settings.json"
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
        return path

    def test_defaults(self):
        s = Settings()
        self.assertEqual((s.app.host, s.app.port), ("127.0.0.1", 8765))
        self.assertFalse(s.filesystem.show_hidden)
        self.assertFalse(s.filesystem.follow_symlinks)
        self.assertEqual((s.ui.default_theme, s.ui.default_language), ("dark", "auto"))

    def test_example_file_loads(self):
        example = Path(__file__).resolve().parent.parent / "settings.example.json"
        self.assertEqual(load_settings(example).app.port, 8765)

    def test_partial_config_uses_defaults(self):
        s = load_settings(self.write({"app": {"port": 9000}}))
        self.assertEqual(s.app.port, 9000)
        self.assertEqual(s.filesystem.root_directory, "/mnt/mirrorbox")

    def test_env_variable(self):
        os.environ[CONFIG_ENV_VAR] = str(self.write({"filesystem": {"root_directory": "/srv/files"}}))
        self.assertEqual(load_settings().filesystem.root_directory, "/srv/files")

    def test_missing_explicit_file_is_error(self):
        os.environ[CONFIG_ENV_VAR] = str(self.dir / "nope.json")
        with self.assertRaisesRegex(ConfigError, "not found"):
            load_settings()

    def test_unknown_keys_ignored_and_empty_file(self):
        self.assertEqual(load_settings(self.write({"future": {"x": 1}, "app": {"nope": 1}})).app.port, 8765)
        self.assertEqual(load_settings(self.write("")).app.port, 8765)

    def test_invalid_values_have_clear_messages(self):
        cases = {
            "app.port": {"app": {"port": 70000}},
            "filesystem.root_directory": {"filesystem": {"root_directory": "relative/path"}},
            "ui.default_theme": {"ui": {"default_theme": "neon"}},
            "app.log_level": {"app": {"log_level": "loud"}},
            "app.url_prefix": {"app": {"url_prefix": "files"}},
        }
        for field, data in cases.items():
            with self.subTest(field=field), self.assertRaisesRegex(ConfigError, field.replace(".", r"\.")):
                load_settings(self.write(data))

    def test_malformed_json_and_wrong_type(self):
        with self.assertRaisesRegex(ConfigError, "not valid JSON"):
            load_settings(self.write("{ broken"))
        with self.assertRaisesRegex(ConfigError, "JSON object"):
            load_settings(self.write("[1, 2]"))

    def test_normalisation(self):
        s = load_settings(self.write({"app": {"log_level": "INFO", "url_prefix": "/files/"}, "ui": {"default_theme": "Light"}}))
        self.assertEqual((s.app.log_level, s.app.url_prefix, s.ui.default_theme), ("info", "/files", "light"))


if __name__ == "__main__":
    unittest.main()
