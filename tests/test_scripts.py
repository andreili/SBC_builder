import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ScriptTests(unittest.TestCase):
    def test_load_json_reports_missing_file(self):
        lib = load_module("sbc_lib", ROOT / "scripts" / "lib.py")
        with self.assertRaisesRegex(RuntimeError, "Configuration file not found"):
            lib.load_json(ROOT / "missing.json")

    def test_load_json_reports_invalid_json(self):
        lib = load_module("sbc_lib_invalid", ROOT / "scripts" / "lib.py")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("{invalid", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "Invalid JSON"):
                lib.load_json(path)

    def test_run_checked_reports_failed_command(self):
        lib = load_module("sbc_lib_command", ROOT / "scripts" / "lib.py")
        with self.assertRaisesRegex(RuntimeError, "exit code"):
            lib.run_checked(["sh", "-c", "exit 7"], description="Test command")


if __name__ == "__main__":
    unittest.main()
