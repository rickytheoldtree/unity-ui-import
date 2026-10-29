import json
import shutil
import tempfile
import unittest
from pathlib import Path

from auto_ui.exporter import export_psd
from auto_ui.project_plan import make_plan, meaningless_name, write_plan
from test_exporter import make_fixture

PROFILE = {
    "schemaVersion": 1, "name": "test", "canvas": [200, 300],
    "library": {"reuse": ["Assets/Shared", "Assets/UI/{module}"], "report": ["Assets/UI"]},
    "placement": {"atlas": "Assets/UI/{module}/Sprites/Main", "single": "Assets/UI/{module}/Sprites",
                  "singleMinArea": 200 * 300, "collectedFolders": ["Assets/Shared/Sprites"]},
    "prefab": "Assets/UI/{module}/Prefabs/{page}_Visual.prefab",
    "manifest": "Assets/Editor/AutoUI/Manifests/{page}.json",
}


def sprite_meta(guid):
    return f"fileFormatVersion: 2\nguid: {guid}\nTextureImporter:\n  spriteMode: 1\n  spriteBorder: {{x: 0, y: 0, z: 0, w: 0}}\n  textureType: 8\n"


class ProjectPlanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.package, self.project = root / "export", root / "Game"
        make_fixture(root / "page.psd")
        export_psd(root / "page.psd", self.package)
        self.layout = json.loads((self.package / "layout.json").read_text(encoding="utf-8"))
        for folder in ("Assets/Shared/Sprites", "Assets/UI/Other/Sprites", "Assets/Editor/AutoUI", "ProjectSettings"):
            (self.project / folder).mkdir(parents=True)
        self.profile = self.project / "Assets/Editor/AutoUI/autoui.profile.json"
        self.profile.write_text(json.dumps(PROFILE), encoding="utf-8")
        self.images = [node for node in self.layout["nodes"] if node["asset"]]
        self.cache = root / "index.json"

    def tearDown(self):
        self.temp.cleanup()

    def place(self, relative, node, guid):
        shutil.copyfile(self.package / node["asset"], self.project / relative)
        (self.project / (relative + ".meta")).write_text(sprite_meta(guid), encoding="utf-8")

    def plan(self):
        return make_plan(self.package, self.project, self.profile, "CheckIn", "UIPage", self.cache)

    def test_reuses_allowed_scope_reports_other_modules_and_places_new_sprites(self):
        self.place("Assets/Shared/Sprites/Background.png", self.images[0], "a" * 32)
        self.place("Assets/UI/Other/Sprites/Red.png", self.images[1], "b" * 32)
        plan = self.plan()
        assets = {entry["nodeIds"][0]: entry for entry in plan["assets"]}
        background = assets[self.images[0]["id"]]
        self.assertEqual((background["action"], background["guid"], background["path"]),
                         ("reuse", "a" * 32, "Assets/Shared/Sprites/Background.png"))
        self.assertTrue(background["atlas"])
        red = assets[self.images[1]["id"]]
        self.assertEqual(red["action"], "create")
        self.assertTrue(red["path"].startswith("Assets/UI/CheckIn/Sprites/Main/"))
        self.assertNotIn(":", red["path"].split("/")[-1])
        codes = {item["code"] for item in plan["issues"]}
        self.assertIn("CROSS_SCOPE_DUPLICATE", codes)
        self.assertIn("ATLAS_FOLDER_UNDEFINED", codes)
        self.assertEqual(plan["summary"]["errors"], 0)
        path = write_plan(plan)
        self.assertTrue(path.with_suffix(".html").is_file())

    def test_owned_files_are_kept_and_unregistered_prefab_is_an_error(self):
        first = self.plan()
        created = [entry for entry in first["assets"] if entry["action"] == "create"]
        manifest = {"schemaVersion": 1, "page": "UIPage", "documentId": self.layout["documentId"], "assets": []}
        for number, entry in enumerate(created):
            (self.project / entry["path"]).parent.mkdir(parents=True, exist_ok=True)
            node = next(node for node in self.images if node["id"] == entry["nodeIds"][0])
            self.place(entry["path"], node, f"{number:032x}")
            manifest["assets"].append({"path": entry["path"], "guid": f"{number:032x}",
                                       "contentSha256": entry["contentSha256"], "nodeIds": entry["nodeIds"]})
        manifest_path = self.project / "Assets/Editor/AutoUI/Manifests/UIPage.json"
        manifest_path.parent.mkdir(parents=True)
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        second = self.plan()
        self.assertEqual({entry["action"] for entry in second["assets"]}, {"keep"})
        prefab = self.project / "Assets/UI/CheckIn/Prefabs/UIPage_Visual.prefab"
        prefab.parent.mkdir(parents=True)
        prefab.write_text("not ours", encoding="utf-8")
        self.assertIn("PREFAB_CONFLICT", {item["code"] for item in self.plan()["issues"] if item["severity"] == "error"})

    def test_temporary_name_is_renamed_once_the_node_is_named(self):
        node = self.images[1]
        layout = json.loads((self.package / "layout.json").read_text(encoding="utf-8"))
        target = next(item for item in layout["nodes"] if item["id"] == node["id"])
        target["sourceName"] = "图层 7 拷贝"
        (self.package / "layout.json").write_text(json.dumps(layout), encoding="utf-8")
        first = self.plan()
        entry = next(entry for entry in first["assets"] if node["id"] in entry["nodeIds"])
        self.assertEqual(Path(entry["path"]).stem, "UIPage_" + node["id"])
        self.assertIn("NAME_UNCLEAR", {item["code"] for item in first["issues"]})
        (self.project / entry["path"]).parent.mkdir(parents=True)
        self.place(entry["path"], node, "c" * 32)
        manifest_path = self.project / "Assets/Editor/AutoUI/Manifests/UIPage.json"
        manifest_path.parent.mkdir(parents=True)
        manifest_path.write_text(json.dumps({"documentId": self.layout["documentId"], "assets": [
            {"path": entry["path"], "guid": "c" * 32, "contentSha256": entry["contentSha256"], "nodeIds": entry["nodeIds"]}]}), encoding="utf-8")
        target["name"] = "RedPanel"
        (self.package / "layout.json").write_text(json.dumps(layout), encoding="utf-8")
        renamed = next(entry for entry in self.plan()["assets"] if node["id"] in entry["nodeIds"])
        self.assertEqual((renamed["action"], renamed["guid"]), ("keep", "c" * 32))
        self.assertEqual(renamed["renameTo"], "Assets/UI/CheckIn/Sprites/Main/RedPanel.png")

    def test_config_can_reuse_a_near_identical_project_sprite(self):
        from PIL import Image
        node = self.images[1]
        with Image.open(self.package / node["asset"]) as image:
            image.convert("RGBA").point(lambda value: max(0, value - 1)).save(self.project / "Assets/Shared/Sprites/Red.png")
        (self.project / "Assets/Shared/Sprites/Red.png.meta").write_text(sprite_meta("d" * 32), encoding="utf-8")
        layout = json.loads((self.package / "layout.json").read_text(encoding="utf-8"))
        next(item for item in layout["nodes"] if item["id"] == node["id"])["reuse"] = "Assets/Shared/Sprites/Red.png"
        (self.package / "layout.json").write_text(json.dumps(layout), encoding="utf-8")
        plan = self.plan()
        entry = next(entry for entry in plan["assets"] if node["id"] in entry["nodeIds"])
        self.assertEqual((entry["action"], entry["guid"]), ("reuse", "d" * 32))
        self.assertIn("REUSE_BY_CONFIG", {item["code"] for item in plan["issues"]})
        next(item for item in layout["nodes"] if item["id"] == node["id"])["reuse"] = "Assets/Shared/Sprites/Missing.png"
        (self.package / "layout.json").write_text(json.dumps(layout), encoding="utf-8")
        self.assertIn("REUSE_INVALID", {item["code"] for item in self.plan()["issues"] if item["severity"] == "error"})

    def test_prune_deletes_only_unused_registered_files(self):
        first = self.plan()
        manifest = {"documentId": self.layout["documentId"], "assets": [],
                    "prefab": {"path": "Assets/UI/CheckIn/Prefabs/UIPage_Visual.prefab", "guid": "f" * 32}}
        for number, entry in enumerate(entry for entry in first["assets"] if entry["action"] == "create"):
            (self.project / entry["path"]).parent.mkdir(parents=True, exist_ok=True)
            node = next(node for node in self.images if node["id"] == entry["nodeIds"][0])
            self.place(entry["path"], node, f"{number:032x}")
            manifest["assets"].append({"path": entry["path"], "guid": f"{number:032x}", "nodeIds": entry["nodeIds"]})
        stale = "Assets/UI/CheckIn/Sprites/Main/Old.png"
        Path(self.project / stale).write_bytes((self.package / self.images[0]["asset"]).read_bytes()[:-1] + b"\x00")
        manifest["assets"].append({"path": stale, "guid": "e" * 32, "nodeIds": ["l_gone"]})
        prefab = self.project / manifest["prefab"]["path"]
        prefab.parent.mkdir(parents=True)
        prefab.write_text("ours", encoding="utf-8")
        manifest_path = self.project / "Assets/Editor/AutoUI/Manifests/UIPage.json"
        manifest_path.parent.mkdir(parents=True)
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        report = make_plan(self.package, self.project, self.profile, "CheckIn", "UIPage", self.cache)
        self.assertEqual(report["delete"], [])
        self.assertIn("ORPHAN", {item["code"] for item in report["issues"]})
        pruned = make_plan(self.package, self.project, self.profile, "CheckIn", "UIPage", self.cache, prefab=False, prune=True)
        self.assertIsNone(pruned["prefab"])
        self.assertEqual(sorted(item["path"] for item in pruned["delete"]), sorted([stale, manifest["prefab"]["path"]]))

    def test_adopting_another_package_keeps_shared_files_and_lists_old_ones(self):
        first = self.plan()
        kept = next(entry for entry in first["assets"] if entry["action"] == "create")
        (self.project / kept["path"]).parent.mkdir(parents=True, exist_ok=True)
        self.place(kept["path"], next(node for node in self.images if node["id"] == kept["nodeIds"][0]), "a" * 32)
        old = "Assets/UI/CheckIn/Sprites/Main/OldOnly.png"
        (self.project / old).parent.mkdir(parents=True, exist_ok=True)
        Path(self.project / old).write_bytes((self.package / self.images[0]["asset"]).read_bytes()[:-1] + b"\x00")
        # The old package's node IDs overlap this one's but name other layers.
        manifest = {"documentId": "0" * 32, "assets": [
            {"path": kept["path"], "guid": "a" * 32, "nodeIds": ["l_old"]},
            {"path": old, "guid": "e" * 32, "nodeIds": [self.images[1]["id"]]}],
            "prefab": {"path": "Assets/UI/CheckIn/Prefabs/UIPage_Visual.prefab", "guid": "f" * 32}}
        manifest_path = self.project / "Assets/Editor/AutoUI/Manifests/UIPage.json"
        manifest_path.parent.mkdir(parents=True)
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        errors = lambda plan: {item["code"] for item in plan["issues"] if item["severity"] == "error"}
        self.assertIn("MANIFEST_OTHER_DOCUMENT", errors(self.plan()))
        self.assertIn("ADOPT_PREFAB", errors(make_plan(self.package, self.project, self.profile, "CheckIn", "UIPage",
                                                       self.cache, adopt=True)))
        adopted = make_plan(self.package, self.project, self.profile, "CheckIn", "UIPage", self.cache,
                            prefab=False, prune=True, adopt=True)
        self.assertEqual(adopted["summary"]["errors"], 0)
        actions = {entry["path"]: entry["action"] for entry in adopted["assets"]}
        self.assertEqual(actions[kept["path"]], "keep")
        self.assertNotIn(old, actions)
        self.assertEqual(adopted["delete"], [])
        self.assertIn(old, {item["path"] for item in adopted["issues"] if item["code"] == "ORPHAN"})

    def test_collected_single_folder_is_reported_without_large_images(self):
        profile = json.loads(json.dumps(PROFILE))
        profile["placement"]["collectedFolders"].append("Assets/UI/{module}/Sprites")
        profile["placement"]["singleMinArea"] = 10 ** 9
        self.profile.write_text(json.dumps(profile), encoding="utf-8")
        plan = self.plan()
        self.assertIn("SINGLE_IN_ATLAS", {item["code"] for item in plan["issues"]})

    def test_photoshop_default_names_are_unclear(self):
        for name in ("图层 32", "图层 587 拷贝 2", "矩形 1 拷贝 7", "2", "Layer 3 copy", "组 3", "图层 589 (1)"):
            self.assertTrue(meaningless_name(name), name)
        for name in ("ClaimButton", "光泽金币堆叠", "背景"):
            self.assertFalse(meaningless_name(name), name)


if __name__ == "__main__":
    unittest.main()
