import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer
from psd_tools.constants import Tag

from unity_ui_import.exporter import export_psd
from unity_ui_import.resources import ResourceStore
from unity_ui_import.photoshop import finalize_job, prepare_job
from unity_ui_import.source_tree import SourceContext, _has_warp, map_render, smart_transform
from test_exporter import pixel


class SmartPixel(PixelLayer):
    @property
    def kind(self):
        return "smartobject"

    @property
    def smart_object(self):
        return self.test_smart


def embedded_fixture():
    inner = PSDImage.new("RGBA", (20, 20), color=(0, 0, 0, 0))
    inner.background_color = None
    pixel(inner, "icon", (220, 40, 20, 255), (4, 6), 2, 3, 1)
    pixel(inner, "same icon", (220, 40, 20, 255), (4, 6), 12, 3, 2)
    data = io.BytesIO()
    inner.save(data)
    return inner, data.getvalue()


def smart(parent, inner, data, layer_id, left, top, scale=1):
    image = inner.composite().resize((round(inner.width * scale), round(inner.height * scale)))
    layer = SmartPixel.frompil(image, parent, name="smart", left=left, top=top)
    layer.tagged_blocks.set_data(Tag.LAYER_ID, layer_id)
    layer.test_smart = SimpleNamespace(kind="data", detected_filetype="psb", warp=None, data=data,
                                       transform_box=(left, top, left + image.width, top,
                                                      left + image.width, top + image.height, left, top + image.height))
    return layer


class SmartObjectTests(unittest.TestCase):
    def test_embedded_ids_transforms_shared_instances_and_opt_out(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            inner, data = embedded_fixture()
            document = PSDImage.new("RGBA", (120, 80), color=(0, 0, 0, 0))
            document.background_color = None
            pixel(document, "background", (10, 20, 30, 255), document.size, 0, 0, 10)
            smart(document, inner, data, 100, 10, 20)
            smart(document, inner, data, 200, 60, 20)
            source = root / "page.psd"
            document.save(source)
            original_open = PSDImage.open
            def open_document(value, *args, **kwargs):
                return document if isinstance(value, Path) else original_open(value, *args, **kwargs)
            with patch.object(PSDImage, "open", side_effect=open_document):
                report = export_psd(source, root / "export", {"smartDepth": 1})
                layout = json.loads((root / "export/layout.json").read_text(encoding="utf-8"))
                nodes = {n["id"]: n for n in layout["nodes"]}
                self.assertEqual(nodes["l_100"]["kind"], "group")
                self.assertEqual(nodes["l_100__l_1"]["rect"], {"x": 12, "y": 23, "width": 4, "height": 6})
                self.assertEqual(nodes["l_200__l_1"]["rect"]["x"], 62)
                self.assertEqual(nodes["l_100__l_1"]["sourceLayerPath"], [100, 1])
                self.assertEqual(nodes["l_100__l_1"]["asset"], nodes["l_200__l_2"]["asset"])
                self.assertEqual(report["imageNodeCount"], 5)
                self.assertEqual(report["spriteCount"], 2)
                self.assertEqual(report["comparison"]["differentPixelFraction"], 0)
                script = prepare_job(root / "export", all_nodes=True)
                plan = json.loads(script.read_text(encoding="utf-8").splitlines()[1][len("var plan = "):-1])
                self.assertEqual(len(list((root / "export/native-render/inputs").glob("*.psb"))), 1)
                self.assertEqual(len({n["sourceDocument"] for n in plan["nodes"] if n["id"].startswith("l_100__") or n["id"].startswith("l_200__")}), 1)
                native_nodes = []
                for node in layout["nodes"]:
                    if not node["asset"]:
                        continue
                    shutil.copyfile(root / "export" / node["asset"], root / "export/native-render" / ("img_" + node["id"] + ".png"))
                    sx, sy, tx, ty = node["sourceTransform"]
                    rect = node["rect"]
                    native_nodes.append({"id": node["id"], "rect": {"x": round((rect["x"]-tx)/sx), "y": round((rect["y"]-ty)/sy), "width": round(rect["width"]/sx), "height": round(rect["height"]/sy)}})
                (root / "export/native-render/result.json").write_text(json.dumps({"documentId": layout["documentId"], "sourceSha256": layout["sourceSha256"], "jobId": plan["jobId"], "nodes": native_nodes}), encoding="utf-8")
                finalized = finalize_job(root / "export")
                self.assertEqual(finalized["comparison"]["differentPixelFraction"], 0)
                self.assertEqual(finalized["spriteCount"], 2)
                kept = export_psd(source, root / "kept")
                self.assertEqual(kept["imageNodeCount"], 3)
                self.assertEqual(kept["spriteCount"], 2)
                # Whole by default; a single object can still be opened.
                one = export_psd(source, root / "one", {"nodes": {"l_100": {"expand": True}}})
                ids = {n["id"] for n in json.loads((root / "one/layout.json").read_text(encoding="utf-8"))["nodes"] if n["asset"]}
                self.assertEqual(ids, {"l_10", "l_100__l_1", "l_100__l_2", "l_200"})

    def test_scaled_nested_mapping_and_canvas_clip(self):
        context = SourceContext(None, transform=(2, 3, -2, 10), clip=(0, 0, 100, 100))
        image = Image.new("RGBA", (4, 6), (255, 0, 0, 255))
        mapped, bounds = map_render(image, context)
        self.assertEqual(bounds, (0, 10, 6, 28))
        self.assertEqual(mapped.size, (6, 18))
        self.assertEqual(smart_transform((5, 6, 25, 6, 25, 36, 5, 36), (10, 10), (2, 3, 100, 200)), (4, 9, 110, 218))
        self.assertIsNone(smart_transform((0, 0, 10, 1, 10, 10, 0, 10), (10, 10), (1, 1, 0, 0)))

    def test_two_level_smart_objects_keep_distinct_source_paths(self):
        from unity_ui_import.source_tree import SourceTree
        inner, data = embedded_fixture()
        middle = PSDImage.new("RGBA", (60, 60), color=(0, 0, 0, 0))
        smart(middle, inner, data, 200, 5, 6, 2)
        stream = io.BytesIO()
        middle.save(stream)
        middle_data = stream.getvalue()
        outer = PSDImage.new("RGBA", (150, 150), color=(0, 0, 0, 0))
        smart(outer, middle, middle_data, 100, 10, 20)
        original_open = PSDImage.open
        def open_embedded(value, *args, **kwargs):
            return middle if isinstance(value, io.BytesIO) and value.getvalue() == middle_data else original_open(value, *args, **kwargs)
        with patch.object(PSDImage, "open", side_effect=open_embedded):
            tree = SourceTree(outer, 2, {}, lambda *args: None, lambda message: None)
        leaf = next(node for node in tree.raw if node.id == "l_100__l_200__l_1")
        self.assertEqual(leaf.source_layer_path, [100, 200, 1])
        self.assertEqual(leaf.context.map_box(leaf.layer.bbox), (19, 32, 27, 44))

    def test_identity_custom_warp_is_accepted_but_distortion_is_not(self):
        points = {b"Hrzn": SimpleNamespace(values=[0, 10, 0, 10]), b"Vrtc": SimpleNamespace(values=[0, 0, 10, 10])}
        warp = {b"warpStyle": SimpleNamespace(enum=b"warpCustom"), b"uOrder": SimpleNamespace(value=2),
                b"vOrder": SimpleNamespace(value=2), b"customEnvelopeWarp": {b"meshPoints": points}}
        self.assertFalse(_has_warp(SimpleNamespace(warp=warp)))
        points[b"Hrzn"].values[-1] = 9
        self.assertTrue(_has_warp(SimpleNamespace(warp=warp)))

    def test_exact_pixels_share_but_similar_colors_do_not(self):
        with tempfile.TemporaryDirectory() as temp:
            store = ResourceStore(Path(temp))
            first = store.add(Image.new("RGBA", (2, 2), (250, 0, 0, 255)), "first")
            second = store.add(Image.new("RGBA", (2, 2), (250, 0, 0, 255)), "different_name")
            third = store.add(Image.new("RGBA", (2, 2), (249, 0, 0, 255)), "similar")
            self.assertEqual(first["id"], second["id"])
            self.assertNotEqual(first["id"], third["id"])
            self.assertEqual(len(list((Path(temp) / "sprites").glob("*.png"))), 2)
