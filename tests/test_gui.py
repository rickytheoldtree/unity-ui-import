import tempfile
import unittest
from pathlib import Path

from auto_ui.composition import open_package
from auto_ui.exporter import export_psd
from auto_ui.gui import ai_instruction, package_summary
from auto_ui.sheet import contact_sheet
from test_exporter import make_fixture


class WindowSummaryTests(unittest.TestCase):
    def test_summary_reports_fidelity_and_photoshop_need(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_fixture(root / "page.psd")
            export_psd(root / "page.psd", root / "export")
            info = package_summary(open_package(root / "export"))
            self.assertEqual((info["images"], info["native"], info["backend"]), (3, 0, "psd-tools"))
            self.assertEqual(info["difference"], 0)
            self.assertTrue(info["hasSource"])
            self.assertFalse(info["composed"])
            sheet = contact_sheet(root / "export", root / "sheet.png")
            self.assertEqual(sheet["count"], 3)
            self.assertTrue((root / "sheet.png").is_file())

    def test_instruction_names_skill_package_and_optional_module(self):
        text = ai_instruction(r"D:\art\page_autoui", r"D:\repo\game", "")
        self.assertTrue(text.startswith("/auto-ui-import\n"))
        self.assertIn(r"Unity 项目：D:\repo\game", text)
        self.assertIn("由 AI 根据界面判断", text)
        self.assertIn("模块：CheckIn", ai_instruction("p", "", "CheckIn"))


if __name__ == "__main__":
    unittest.main()
