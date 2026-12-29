import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from unity_ui_import.cli import main
from test_exporter import make_fixture


def run(*args) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main([str(arg) for arg in args])
    return code, out.getvalue(), err.getvalue()


class CliTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        make_fixture(self.root / "page.psd")

    def test_inspect_accepts_every_kind_of_source(self):
        code, text, _ = run("inspect", self.root / "page.psd")
        self.assertEqual(code, 0)
        self.assertIn("1 hidden items: l_50 Hidden", text)
        (self.root / "page.html").write_text("<title>Test page</title><button id=go>Start</button><canvas></canvas>", encoding="utf-8")
        self.assertIn("#go Start", run("inspect", self.root / "page.html")[1])
        Image.new("RGBA", (20, 10), "red").save(self.root / "a.png")
        self.assertIn("a.png  20×10", run("inspect", self.root / "a.png")[1])
        self.assertIn("a.png  20×10", run("inspect", self.root)[1])
        run("export", self.root / "page.psd", "-o", self.root / "package")
        self.assertEqual(json.loads(run("inspect", self.root / "package")[1])["canvas"], [200, 300])

    def test_export_prints_valid_json_and_names_what_is_left_out(self):
        code, text, _ = run("export", self.root / "page.psd", "-o", self.root / "package")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(text)["hidden"][0]["id"], "l_50")
        code, text, _ = run("export", self.root / "page.psd", "-o", self.root / "hidden", "--hidden")
        self.assertEqual(json.loads(text)["images"], 1)

    def test_mistakes_are_explained_without_a_traceback(self):
        for args, message in ((("inspect", self.root / "none.psd"), "File not found"),
                              (("export", self.root / "page.psd", "-o", self.root / "x", "--layers", "l_30", "--show", "l_50"), "cannot be combined with --show"),
                              (("export", self.root / "page.psd", "-o", self.root / "x", "--native"), "--layers or --hidden")):
            code, _, error = run(*args)
            self.assertEqual(code, 1)
            self.assertIn(message, error)

    def test_commands_that_need_no_psd_or_window_start_without_their_libraries(self):
        import subprocess
        import sys
        code = ("import sys, unity_ui_import.cli, unity_ui_import.unity_import, unity_ui_import.compare, unity_ui_import.sheet, unity_ui_import.h5\n"
                "print(sorted(name for name in ('psd_tools', 'scipy', 'aggdraw', 'tkinter') if name in sys.modules))")
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=Path(__file__).resolve().parents[1] / "scripts")
        self.assertEqual((result.stdout.strip(), result.stderr), ("[]", ""))


if __name__ == "__main__":
    unittest.main()
