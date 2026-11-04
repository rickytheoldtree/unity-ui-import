import os
import subprocess
import sys
import unittest
from pathlib import Path

SRC = str(Path(__file__).resolve().parents[1] / "src")
HEAVY = ("numpy", "psd_tools", "scipy", "aggdraw", "tkinter")


def run_python(code: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, "PYTHONPATH": SRC})


class SlimCliTests(unittest.TestCase):
    def test_package_commands_load_without_psd_or_gui_libraries(self):
        # 精简版 CLI 排除了这些依赖；skill 用到的命令都不能再导入它们。
        result = run_python("import sys\n"
                            "import auto_ui.cli, auto_ui.composition, auto_ui.project_plan, auto_ui.sheet\n"
                            f"print(sorted(m for m in {HEAVY!r} if m in sys.modules))")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "[]")

    def test_psd_command_reports_missing_full_build(self):
        result = run_python("import sys\nsys.modules['numpy'] = None\nsys.modules['psd_tools'] = None\n"
                            "from auto_ui.cli import main\nraise SystemExit(main(['export', 'page.psd', '-o', 'out']))")
        self.assertEqual(result.returncode, 1)
        self.assertIn("需要完整版 AutoUI.exe", result.stderr)


if __name__ == "__main__":
    unittest.main()
