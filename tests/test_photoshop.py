import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from unity_ui_import.exporter import ExportError, export_psd
from unity_ui_import.photoshop import finalize_job, prepare_job
from test_exporter import make_fixture


class NativeJobTests(unittest.TestCase):
    def test_native_results_rejoin_same_protocol_and_reject_stale_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, output = root / "page.psd", root / "export"
            make_fixture(source)
            export_psd(source, output)
            script = prepare_job(output, all_nodes=True)
            self.assertTrue(script.exists())
            self.assertNotIn("/*PLAN*/", script.read_text(encoding="utf-8"))
            layout = json.loads((output / "layout.json").read_text(encoding="utf-8"))
            nodes = []
            for node in layout["nodes"]:
                if node["asset"]:
                    shutil.copyfile(output / node["asset"], output / "native-render" / ("img_" + node["id"] + ".png"))
                    nodes.append({"id": node["id"], "rect": node["rect"]})
            job = json.loads((output / "native-render/job.json").read_text(encoding="utf-8"))
            result = {"documentId": layout["documentId"], "sourceSha256": layout["sourceSha256"], "jobId": job["jobId"], "nodes": nodes}
            (output / "native-render/result.json").write_text(json.dumps(result), encoding="utf-8")
            report = finalize_job(output)
            self.assertEqual(report["comparison"]["differentPixelFraction"], 0)
            updated = json.loads((output / "layout.json").read_text(encoding="utf-8"))
            self.assertEqual(updated["renderBackend"], "photoshop")
            self.assertEqual(updated["documentId"], layout["documentId"])
            source.write_bytes(source.read_bytes() + b"changed")
            with self.assertRaises(ExportError):
                finalize_job(output)

    def test_incomplete_native_result_does_not_replace_existing_layout(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, output = root / "page.psd", root / "export"
            make_fixture(source)
            export_psd(source, output)
            prepare_job(output, all_nodes=True)
            original = (output / "layout.json").read_bytes()
            layout = json.loads(original)
            job = json.loads((output / "native-render/job.json").read_text(encoding="utf-8"))
            (output / "native-render/result.json").write_text(json.dumps({"documentId": layout["documentId"], "sourceSha256": layout["sourceSha256"], "jobId": job["jobId"], "nodes": []}), encoding="utf-8")
            with self.assertRaises(ExportError):
                finalize_job(output)
            self.assertEqual((output / "layout.json").read_bytes(), original)

    def test_new_native_job_rejects_old_complete_result_for_same_psd(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, output = root / "page.psd", root / "export"
            make_fixture(source)
            export_psd(source, output)
            script = prepare_job(output, automatic=True, all_nodes=True)
            plan = json.loads(script.read_text(encoding="utf-8").splitlines()[1][len("var plan = "):-1])
            self.assertTrue(plan["quiet"])
            layout = json.loads((output / "layout.json").read_text(encoding="utf-8"))
            nodes = []
            for node in layout["nodes"]:
                if node["asset"]:
                    shutil.copyfile(output / node["asset"], output / "native-render" / ("img_" + node["id"] + ".png"))
                    nodes.append({"id": node["id"], "rect": node["rect"]})
            result = {"documentId": layout["documentId"], "sourceSha256": layout["sourceSha256"], "jobId": plan["jobId"], "nodes": nodes}
            (output / "native-render/result.json").write_text(json.dumps(result), encoding="utf-8")
            original = (output / "layout.json").read_bytes()
            prepare_job(output, automatic=True, all_nodes=True)
            with self.assertRaisesRegex(ExportError, "an earlier job"):
                finalize_job(output)
            self.assertEqual((output / "layout.json").read_bytes(), original)

    def test_job_renders_only_nodes_psd_tools_cannot_match(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, output = root / "page.psd", root / "export"
            make_fixture(source)
            export_psd(source, output)
            layout = json.loads((output / "layout.json").read_text(encoding="utf-8"))
            self.assertTrue(all(node["nativeReasons"] == [] for node in layout["nodes"] if node["asset"]))
            with self.assertRaisesRegex(ExportError, "No image needs Photoshop"):
                prepare_job(output)
            images = [node for node in layout["nodes"] if node["asset"]]
            images[1]["nativeReasons"] = ["effects"]
            (output / "layout.json").write_text(json.dumps(layout), encoding="utf-8")
            script = prepare_job(output, automatic=True)
            plan = json.loads(script.read_text(encoding="utf-8").splitlines()[1][len("var plan = "):-1])
            self.assertEqual([node["id"] for node in plan["nodes"]], [images[1]["id"]])
            shutil.copyfile(output / images[1]["asset"], output / "native-render" / ("img_" + images[1]["id"] + ".png"))
            result = {"documentId": layout["documentId"], "sourceSha256": layout["sourceSha256"], "jobId": plan["jobId"],
                      "nodes": [{"id": images[1]["id"], "rect": images[1]["rect"]}]}
            (output / "native-render/result.json").write_text(json.dumps(result), encoding="utf-8")
            report = finalize_job(output)
            self.assertEqual(report["nativeNodeCount"], 1)
            self.assertEqual(report["imageNodeCount"], len(images))
            self.assertEqual(report["comparison"]["differentPixelFraction"], 0)
            updated = json.loads((output / "layout.json").read_text(encoding="utf-8"))
            self.assertEqual(updated["renderBackend"], "hybrid")
            self.assertEqual([n["assetId"] for n in updated["nodes"]], [n["assetId"] for n in layout["nodes"]])

    def test_packages_without_native_reasons_render_every_node(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, output = root / "page.psd", root / "export"
            make_fixture(source)
            export_psd(source, output)
            layout = json.loads((output / "layout.json").read_text(encoding="utf-8"))
            for node in layout["nodes"]:
                node.pop("nativeReasons", None)
            (output / "layout.json").write_text(json.dumps(layout), encoding="utf-8")
            script = prepare_job(output, automatic=True)
            plan = json.loads(script.read_text(encoding="utf-8").splitlines()[1][len("var plan = "):-1])
            self.assertEqual(len(plan["nodes"]), sum(bool(node["asset"]) for node in layout["nodes"]))


class SplitGroupTests(unittest.TestCase):
    def test_merge_false_splits_group_and_sends_children_to_photoshop(self):
        from psd_tools import PSDImage
        from psd_tools.api.layers import Group
        from psd_tools.constants import Tag
        from test_exporter import pixel
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            psd = PSDImage.new("RGBA", (120, 80), color=(0, 0, 0, 0))
            group = Group.new(psd, "card")
            group.tagged_blocks.set_data(Tag.LAYER_ID, 20)
            group.opacity = 128
            pixel(group, "frame", (200, 120, 20, 255), (60, 50), 10, 10, 30)
            pixel(group, "icon", (20, 120, 200, 255), (20, 20), 30, 25, 40)
            psd.save(root / "page.psd")
            export_psd(root / "page.psd", root / "merged")
            merged = json.loads((root / "merged/layout.json").read_text(encoding="utf-8"))
            self.assertEqual([n["id"] for n in merged["nodes"] if n["asset"]], ["l_20"])
            export_psd(root / "page.psd", root / "split", {"nodes": {"l_20": {"merge": False}}})
            split = json.loads((root / "split/layout.json").read_text(encoding="utf-8"))
            images = {n["id"]: n for n in split["nodes"] if n["asset"]}
            self.assertEqual(set(images), {"l_30", "l_40"})
            self.assertTrue(all("groupEffects" in n["nativeReasons"] for n in images.values()))
            self.assertIn("MERGE_DISABLED", {issue["code"] for issue in split["issues"]})

    def test_effects_on_keeps_group_style_only_on_listed_children(self):
        from psd_tools import PSDImage
        from psd_tools.api.layers import Group
        from psd_tools.constants import Tag
        from test_exporter import pixel
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            psd = PSDImage.new("RGBA", (120, 80), color=(0, 0, 0, 0))
            group = Group.new(psd, "card")
            group.tagged_blocks.set_data(Tag.LAYER_ID, 20)
            group.opacity = 128
            pixel(group, "frame", (200, 120, 20, 255), (60, 50), 10, 10, 30)
            pixel(group, "panel", (240, 230, 210, 255), (40, 30), 20, 20, 40)
            psd.save(root / "page.psd")
            with self.assertRaises(ExportError):
                export_psd(root / "page.psd", root / "bad", {"nodes": {"l_20": {"effectsOn": ["l_30"]}}})
            export_psd(root / "page.psd", root / "split", {"nodes": {"l_20": {"merge": False, "effectsOn": ["l_30"]}}})
            images = {n["id"]: n for n in json.loads((root / "split/layout.json").read_text(encoding="utf-8"))["nodes"] if n["asset"]}
            self.assertEqual(images["l_30"]["nativeReasons"], ["groupEffects"])
            self.assertNotIn("hideEffectsOf", images["l_30"])
            self.assertEqual((images["l_40"]["nativeReasons"], images["l_40"]["hideEffectsOf"]), ([], [20]))
            script = prepare_job(root / "split", all_nodes=True)
            plan = json.loads(script.read_text(encoding="utf-8").splitlines()[1][len("var plan = "):-1])
            self.assertEqual({n["id"]: n["hideEffectsOf"] for n in plan["nodes"]}, {"l_30": [], "l_40": [20]})


@unittest.skipUnless(os.environ.get("UI_IMPORT_TEST_PHOTOSHOP"), "opens Photoshop; set UI_IMPORT_TEST_PHOTOSHOP=1")
class RealPhotoshopTests(unittest.TestCase):
    def test_switched_state_isolates_layers_of_a_group_saved_hidden(self):
        from psd_tools import PSDImage
        from psd_tools.api.layers import Group
        from psd_tools.constants import Tag
        from unity_ui_import.photoshop_automation import run_photoshop
        from test_exporter import pixel
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            psd = PSDImage.new("RGBA", (120, 80), color=(0, 0, 0, 0))
            for number, name in ((20, "saved state"), (50, "other state")):
                group = Group.new(psd, name)
                group.tagged_blocks.set_data(Tag.LAYER_ID, number)
                pixel(group, "panel", (240, 230, 210, 255), (100, 70), 5, 5, number + 1)
                pixel(group, "icon", (20, 120, 200, 255), (20, 10), 30, 25, number + 2)
                group.visible = number == 20
            psd.save(root / "page.psd")
            export_psd(root / "page.psd", root / "out", {"show": ["l_50"], "hide": ["l_20"]})

            def pictures():
                found = {}
                for node in json.loads((root / "out/layout.json").read_text(encoding="utf-8"))["nodes"]:
                    if node["asset"]:
                        with Image.open(root / "out" / node["asset"]) as image:
                            found[node["id"]] = node["rect"], image.convert("RGBA").tobytes()
                return found
            expected = pictures()
            run_photoshop(root / "out", all_nodes=True)
            self.assertEqual(set(expected), {"l_51", "l_52"})
            for node_id, picture in pictures().items():
                self.assertTrue(picture == expected[node_id], f"{node_id} holds more than its own layer")
