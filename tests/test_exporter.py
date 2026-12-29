import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import Group, PixelLayer
from psd_tools.constants import Tag

from unity_ui_import.exporter import export_layers, export_psd
from unity_ui_import.package_io import ExportError, safe_file


def pixel(parent, name, color, size, left, top, layer_id):
    layer = PixelLayer.frompil(Image.new("RGBA", size, color), parent, name="layer", left=left, top=top)
    layer.name = name
    layer.tagged_blocks.set_data(Tag.LAYER_ID, layer_id)
    return layer


def make_fixture(path):
    psd = PSDImage.new("RGBA", (200, 300), color=(0, 0, 0, 0))
    pixel(psd, "Background", (20, 30, 40, 255), (200, 300), 0, 0, 10)
    group = Group.new(psd, "group")
    group.name = "Same name twice"
    group.tagged_blocks.set_data(Tag.LAYER_ID, 20)
    pixel(group, "../中文:CON.png", (220, 30, 30, 128), (50, 40), 30, 60, 30)
    pixel(group, "../中文:CON.png", (30, 220, 30, 255), (20, 10), 40, 70, 40)
    hidden = pixel(psd, "Hidden", (0, 0, 255, 255), (10, 10), 0, 0, 50)
    hidden.visible = False
    psd.save(path)


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "页面.psd"
        self.output = self.root / "export"
        make_fixture(self.source)

    def tearDown(self):
        self.temp.cleanup()

    def layout(self):
        return json.loads((self.output / "layout.json").read_text(encoding="utf-8"))

    def test_pixel_geometry_draw_order_names_and_reference(self):
        result = export_psd(self.source, self.output)
        layout = self.layout()
        self.assertEqual([n["id"] for n in layout["nodes"]], ["l_10", "l_20", "l_30", "l_40"])
        red = layout["nodes"][2]
        self.assertEqual(red["parentId"], "l_20")
        self.assertEqual(red["rect"], {"x": 30, "y": 60, "width": 50, "height": 40})
        self.assertTrue(red["asset"].startswith("sprites/img_r_"))
        self.assertEqual(red["assetId"], layout["assets"][1]["id"])
        self.assertEqual(red["sourceName"], "../中文:CON.png")
        self.assertEqual(result["comparison"]["differentPixelFraction"], 0)
        with Image.open(self.output / "reconstructed.png") as image:
            self.assertEqual(image.getpixel((45, 75)), (30, 220, 30, 255))

    def test_rename_reorder_preserves_identity_and_adjacent_meta(self):
        export_psd(self.source, self.output)
        old_id = self.layout()["documentId"]
        old_asset = self.layout()["nodes"][2]["asset"]
        meta = self.output / (old_asset + ".meta")
        meta.write_text("unity-guid", encoding="utf-8")
        psd = PSDImage.open(self.source)
        psd[1][0].name = "New name"
        psd[1][0].move_up()
        psd.save(self.source)
        export_psd(self.source, self.output)
        nodes = {n["id"]: n for n in self.layout()["nodes"]}
        self.assertEqual(nodes["l_30"]["asset"], old_asset)
        self.assertEqual(nodes["l_30"]["sourceName"], "New name")
        self.assertEqual(self.layout()["documentId"], old_id)
        self.assertEqual(meta.read_text(), "unity-guid")

    def test_group_opacity_is_baked_once(self):
        psd = PSDImage.open(self.source)
        psd[1].opacity = 128
        psd.save(self.source)
        result = export_psd(self.source, self.output)
        node = self.layout()["nodes"][1]
        self.assertTrue(node["merged"])
        self.assertEqual(node["opacity"], 1)
        self.assertEqual(result["spriteCount"], 2)
        self.assertLess(result["comparison"]["differentPixelFraction"], 0.002)

    def test_alpha_trim_keeps_canvas_offset(self):
        psd = PSDImage.new("RGBA", (200, 300), color=(0, 0, 0, 0))
        image = Image.new("RGBA", (40, 50))
        image.paste((240, 220, 20, 255), (5, 7, 25, 37))
        layer = PixelLayer.frompil(image, psd, name="shadow", left=30, top=60)
        layer.tagged_blocks.set_data(Tag.LAYER_ID, 100)
        psd.save(self.source)
        export_psd(self.source, self.output)
        node = self.layout()["nodes"][0]
        self.assertEqual(node["rect"], {"x": 35, "y": 67, "width": 20, "height": 30})
        self.assertEqual(node["trimOffset"], {"x": 5, "y": 7})

    def test_config_name_and_nine_slice(self):
        export_psd(self.source, self.output, {"nodes": {"l_20": {"name": "Panel"}, "l_30": {"border": [3, 4, 5, 6]}}})
        self.assertEqual(self.layout()["nodes"][1]["name"], "Panel")
        self.assertEqual(self.layout()["nodes"][2]["border"], [3, 4, 5, 6])

    def test_failed_export_leaves_prior_package_intact(self):
        export_psd(self.source, self.output)
        before = (self.output / "layout.json").read_bytes()
        sprite_path = self.output / self.layout()["nodes"][2]["asset"]
        sprite = sprite_path.read_bytes()
        with self.assertRaises(ExportError):
            export_psd(self.source, self.output, {"nodes": {"l_30": {"border": [1000, 0, 1000, 0]}}})
        self.assertEqual((self.output / "layout.json").read_bytes(), before)
        self.assertEqual(sprite_path.read_bytes(), sprite)

    def test_refuses_other_source_and_unowned_directory(self):
        self.output.mkdir()
        (self.output / "important.txt").write_text("keep")
        with self.assertRaises(ExportError):
            export_psd(self.source, self.output)
        self.assertEqual((self.output / "important.txt").read_text(), "keep")
        output = self.root / "new"
        export_psd(self.source, output)
        other = self.root / "different.psd"
        make_fixture(other)
        with self.assertRaises(ExportError):
            export_psd(other, output)

    def test_unknown_id_or_setting_is_rejected(self):
        for config in ({"nodes": {"l_unknown": {}}}, {"nodes": {"l_30": {"merg": True}}}):
            with self.assertRaises(ExportError):
                export_psd(self.source, self.output, config)

    def test_merged_child_override_is_not_silently_discarded(self):
        psd = PSDImage.open(self.source)
        psd[1].opacity = 128
        psd.save(self.source)
        with self.assertRaisesRegex(ExportError, "is merged"):
            export_psd(self.source, self.output, {"nodes": {"l_30": {"name": "Button"}}})

    def test_paths_cannot_escape_package(self):
        for relative in ("../secret", "C:/secret", "/root", "sprites/../../secret", "sprites\\secret"):
            with self.assertRaises(ExportError):
                safe_file(self.root, relative)


if __name__ == "__main__":
    unittest.main()
