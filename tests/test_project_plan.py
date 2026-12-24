import json
import shutil
import tempfile
import unittest
from pathlib import Path

from PIL import Image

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

    def configure(self, node, **settings):
        path = self.package / "layout.json"
        layout = json.loads(path.read_text(encoding="utf-8"))
        next(item for item in layout["nodes"] if item["id"] == node["id"]).update(settings)
        path.write_text(json.dumps(layout), encoding="utf-8")

    def draw(self, relative, image, guid, border=(0, 0, 0, 0)):
        path = self.project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path)
        left, top, right, bottom = border
        Path(str(path) + ".meta").write_text(sprite_meta(guid).replace(
            "x: 0, y: 0, z: 0, w: 0", f"x: {left}, y: {bottom}, z: {right}, w: {top}"), encoding="utf-8")

    def codes(self, plan, severity):
        return {item["code"] for item in plan["issues"] if item["severity"] == severity}

    def entry(self, plan, node):
        return next(entry for entry in plan["assets"] if node["id"] in entry["nodeIds"])

    def art(self, node, size=None, color=None):
        """Replace a node's sprite with a panel that has a dark mark, so different pictures can be told apart."""
        size = size or (int(node["rect"]["width"]), int(node["rect"]["height"]))
        image = Image.new("RGBA", size, color or (220, 60, 40, 255))
        image.paste((20, 20, 60, 255), (0, 0, size[0] // 2, size[1] // 2))
        return image

    def test_same_picture_in_another_size_needs_a_decision_and_is_placed_over_the_design(self):
        node = self.images[1]
        art = self.art(node)
        art.save(self.package / node["asset"])
        # Twice the size with a transparent margin of 10 on the left and 6 on top.
        other = Image.new("RGBA", (art.width * 2 + 10, art.height * 2 + 6))
        other.paste(art.resize((art.width * 2, art.height * 2), Image.Resampling.NEAREST), (10, 6))
        self.draw("Assets/Shared/Sprites/Panel.png", other, "d" * 32)
        plan = self.plan()
        self.assertIn("REUSE_DECISION", self.codes(plan, "error"))
        match = self.entry(plan, node)["matches"][0]
        self.assertEqual((match["path"], match["identical"], match["scale"]), ("Assets/Shared/Sprites/Panel.png", True, 0.5))
        self.assertTrue(write_plan(plan).with_suffix(".compare.png").is_file())

        self.configure(node, reuse=False)
        plan = self.plan()
        self.assertEqual((plan["summary"]["errors"], self.entry(plan, node)["action"]), (0, "create"))

        self.configure(node, reuse="Assets/Shared/Sprites/Panel.png")
        plan = self.plan()
        entry = self.entry(plan, node)
        self.assertEqual((plan["summary"]["errors"], plan["schemaVersion"], entry["action"], entry["sliced"]), (0, 2, "reuse", False))
        rect = node["rect"]
        self.assertEqual(entry["rects"][node["id"]], {"x": rect["x"] - 5, "y": rect["y"] - 3, "width": rect["width"] + 5,
                                                      "height": rect["height"] + 3})

    def test_nine_sliced_sprite_of_other_proportions_is_reused_with_its_border(self):
        node = self.images[1]
        art = self.art(node)
        self.draw("Assets/Shared/Sprites/Frame.png", self.art(node, (art.width * 3, art.height)), "d" * 32, (4, 4, 4, 4))
        self.configure(node, reuse="Assets/Shared/Sprites/Frame.png")
        plan = self.plan()
        entry = self.entry(plan, node)
        self.assertEqual((entry["sliced"], entry["borders"][node["id"]]), (True, [4, 4, 4, 4]))
        self.assertEqual(entry["rects"][node["id"]], node["rect"])
        self.draw("Assets/Shared/Sprites/Frame.png", self.art(node, (art.width * 3, art.height)), "d" * 32)
        self.assertIn("REUSE_STRETCHED", self.codes(self.plan(), "warning"))

    def test_different_picture_of_the_same_shape_is_not_a_match(self):
        node = self.images[1]
        art = self.art(node)
        art.save(self.package / node["asset"])
        changed = art.copy()
        changed.paste((20, 20, 60, 255), (art.width // 2, art.height // 2, art.width, art.height))
        self.draw("Assets/Shared/Sprites/Panel.png", changed, "d" * 32)
        self.assertNotIn("REUSE_DECISION", self.codes(self.plan(), "error"))

    def test_replacing_a_project_file_keeps_guid_border_and_lists_uses(self):
        node, target = self.images[1], "Assets/UI/CheckIn/Sprites/OldPanel.png"
        self.draw(target, self.art(node, (30, 30), (0, 90, 200, 255)), "e" * 32, (5, 5, 5, 5))
        for name in ("A", "B"):
            (self.project / f"Assets/UI/Other/{name}.prefab").write_text("m_Sprite: {guid: " + "e" * 32 + "}", encoding="utf-8")
        self.configure(node, replace=target)
        plan = self.plan()
        entry = self.entry(plan, node)
        self.assertEqual((entry["action"], entry["path"], entry["guid"], entry["importBorder"], plan["schemaVersion"]),
                         ("replace", target, "e" * 32, None, 2))
        self.assertEqual(entry["usedBy"], ["Assets/UI/Other/A.prefab", "Assets/UI/Other/B.prefab"])
        self.assertLessEqual({"REPLACE_SHARED", "REPLACE_SIZE"}, self.codes(plan, "warning"))
        self.assertEqual((plan["summary"]["errors"], plan["summary"]["replace"]), (0, 1))

        # Applied and registered: kept while unchanged, replaced again when the art changes, never pruned.
        self.place(target, node, "e" * 32)
        manifest = self.project / "Assets/Editor/AutoUI/Manifests/UIPage.json"
        manifest.parent.mkdir(parents=True)
        registered = {"path": target, "guid": "e" * 32, "nodeIds": [node["id"]], "replaced": True}
        manifest.write_text(json.dumps({"documentId": self.layout["documentId"], "assets": [registered]}), encoding="utf-8")
        self.assertEqual((self.entry(self.plan(), node)["action"], self.entry(self.plan(), node)["replaced"]), ("keep", True))
        self.configure(node, replace=None)
        self.assertEqual(self.entry(self.plan(), node)["action"], "keep")
        self.draw(target, self.art(node, color=(0, 90, 200, 255)), "e" * 32)
        self.assertEqual((self.entry(self.plan(), node)["action"], self.entry(self.plan(), node)["path"]), ("replace", target))
        registered["nodeIds"] = ["l_gone"]
        manifest.write_text(json.dumps({"documentId": self.layout["documentId"], "assets": [registered]}), encoding="utf-8")
        pruned = make_plan(self.package, self.project, self.profile, "CheckIn", "UIPage", self.cache, prefab=False, prune=True)
        self.assertEqual(pruned["delete"], [])
        self.assertIn(target, {item["path"] for item in pruned["issues"] if item["code"] == "ORPHAN"})

    def test_a_file_being_replaced_is_not_reused_and_takes_one_image(self):
        first, second = self.images[:2]
        target = "Assets/Shared/Sprites/Old.png"
        self.place(target, first, "e" * 32)
        self.assertEqual(self.entry(self.plan(), first)["action"], "reuse")
        self.configure(second, replace=target)
        self.assertEqual(self.entry(self.plan(), first)["action"], "create")
        self.configure(first, replace=target)
        self.assertIn("REPLACE_INVALID", self.codes(self.plan(), "error"))

    def test_new_border_updates_the_pages_own_file(self):
        node = self.images[1]
        entry = self.entry(self.plan(), node)
        (self.project / entry["path"]).parent.mkdir(parents=True)
        self.place(entry["path"], node, "c" * 32)
        manifest = self.project / "Assets/Editor/AutoUI/Manifests/UIPage.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"documentId": self.layout["documentId"], "assets": [
            {"path": entry["path"], "guid": "c" * 32, "nodeIds": entry["nodeIds"]}]}), encoding="utf-8")
        self.configure(node, border=[2, 2, 2, 2])
        updated = self.entry(self.plan(), node)
        self.assertEqual((updated["action"], updated["path"], updated["importBorder"]), ("update", entry["path"], [2, 2, 2, 2]))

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
