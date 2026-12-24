import json
import tempfile
import unittest
from pathlib import Path

from auto_ui.composition import compose_package, open_package, recipe_template
from auto_ui.exporter import ExportError, export_psd
from auto_ui.session import load_session, save_session
from test_exporter import make_fixture


class CompositionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "page.psd"
        self.package = self.root / "package"
        make_fixture(self.source)
        export_psd(self.source, self.package)

    def tearDown(self):
        self.temp.cleanup()

    def test_existing_package_can_be_prepared_without_source_psd(self):
        self.source.unlink()
        self.assertEqual(open_package(self.package / "layout.json")["layout"]["width"], 200)
        result = compose_package(self.package, self.root / "ui")
        self.assertEqual(result["nodeCount"], 4)
        self.assertTrue((self.root / "ui/preview.png").exists())

    def test_excluded_reference_can_retain_dim_and_keep_global_coordinates(self):
        recipe = recipe_template(self.package)
        recipe.update(excludeSubtrees=["l_20"], retainSubtrees=["l_40"])
        result = compose_package(self.package, self.root / "ui", recipe)
        layout = open_package(self.root / "ui")["layout"]
        self.assertEqual([node["id"] for node in layout["nodes"]], ["l_10", "l_40"])
        self.assertEqual(layout["nodes"][1]["parentId"], "")
        self.assertEqual(layout["nodes"][1]["rect"], {"x": 40, "y": 70, "width": 20, "height": 10})
        self.assertEqual(result["spriteCount"], 2)

    def test_fit_ignores_oversized_group_bounds_and_keeps_identity_on_reprepare(self):
        manifest = self.package / "layout.json"
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["nodes"][1]["rect"] = {"x": -400, "y": -500, "width": 1200, "height": 1600}
        manifest.write_text(json.dumps(data), encoding="utf-8")
        recipe = recipe_template(self.package)
        recipe["nodes"] = {"l_20": {"kind": "button", "name": "ClaimButton", "fit": True}, "l_10": {"raycastTarget": True}}
        first = compose_package(self.package, self.root / "ui", recipe)
        prepared = open_package(self.root / "ui")["layout"]
        self.assertEqual(prepared["nodes"][1]["rect"], {"x": 30, "y": 60, "width": 50, "height": 40})
        self.assertEqual(first["buttonCount"], 1)
        self.assertTrue(prepared["nodes"][0]["raycastTarget"])
        previous_id = prepared["documentId"]
        recipe["nodes"]["l_20"]["name"] = "RenamedButton"
        compose_package(self.package, self.root / "ui", recipe)
        self.assertEqual(open_package(self.root / "ui")["layout"]["documentId"], previous_id)

    def test_wrong_recipe_or_destination_cannot_overwrite_outputs(self):
        recipe = recipe_template(self.package)
        recipe["sourceDocumentId"] = "different"
        with self.assertRaises(ExportError):
            compose_package(self.package, self.root / "ui", recipe)
        with self.assertRaises(ExportError):
            compose_package(self.package, self.package)
        destination = self.root / "existing"
        destination.mkdir()
        (destination / "keep.txt").write_text("keep", encoding="utf-8")
        with self.assertRaises(ExportError):
            compose_package(self.package, destination)
        self.assertEqual((destination / "keep.txt").read_text(), "keep")

    def test_invalid_node_edit_preserves_previous_prepared_package(self):
        compose_package(self.package, self.root / "ui")
        original = (self.root / "ui/layout.json").read_bytes()
        recipe = recipe_template(self.package)
        recipe["nodes"] = {"l_missing": {"name": "Missing"}}
        with self.assertRaises(ExportError):
            compose_package(self.package, self.root / "ui", recipe)
        self.assertEqual((self.root / "ui/layout.json").read_bytes(), original)

    def test_reuse_replace_and_border_are_checked_and_written_to_the_layout(self):
        recipe = recipe_template(self.package)
        recipe["nodes"] = {"l_10": {"reuse": False}, "l_30": {"replace": "Assets/UI/Old.png", "border": [3, 4, 5, 6]}}
        compose_package(self.package, self.root / "ui", recipe)
        nodes = {node["id"]: node for node in open_package(self.root / "ui")["layout"]["nodes"]}
        self.assertIs(nodes["l_10"]["reuse"], False)
        self.assertEqual((nodes["l_30"]["replace"], nodes["l_30"]["border"]), ("Assets/UI/Old.png", [3, 4, 5, 6]))
        for settings in ({"replace": False}, {"replace": "Assets/../Old.png"}, {"border": [30, 0, 30, 0]}, {"border": [1, 2, 3]},
                         {"reuse": "Assets/A.png", "replace": "Assets/B.png"}):
            recipe["nodes"] = {"l_30": settings}
            with self.assertRaises(ExportError, msg=str(settings)):
                compose_package(self.package, self.root / "ui", recipe)

    def test_session_remembers_package_and_ignores_corrupt_file(self):
        path = self.root / "settings/session.json"
        save_session({"package": str(self.package), "recipe": "七日签到.json"}, path)
        self.assertEqual(load_session(path)["recipe"], "七日签到.json")
        path.write_text("broken", encoding="utf-8")
        self.assertEqual(load_session(path), {})
