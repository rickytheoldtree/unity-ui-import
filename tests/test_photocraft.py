import hashlib
import http.server
import io
import json
import os
import re
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import Group
from psd_tools.constants import Tag
from psd_tools.psd.descriptor import Bool, Descriptor, DescriptorBlock2, Double, UnitFloat
from psd_tools.psd.vector import ClosedKnotUnlinked, ClosedPath, InitialFillRule, Path as VectorPath, PathFillRule, VectorMaskSetting
from psd_tools.terminology import Key, Klass, Unit

from unity_ui_import import photocraft_setup
from unity_ui_import.exporter import export_layers, export_psd
from unity_ui_import.package_io import ExportError
from unity_ui_import.source_tree import effectful, open_psd
from test_exporter import pixel
from test_psd_layers import set_outline


def make_card(path, change=None):
    """A half transparent group with a frame, a panel, and a shine that only shows inside the panel."""
    psd = PSDImage.new("RGBA", (120, 80), color=(0, 0, 0, 0))
    pixel(psd, "ground", (10, 20, 30, 255), (120, 80), 0, 0, 10)
    group = Group.new(psd, "card")
    group.name = "卡片"
    group.tagged_blocks.set_data(Tag.LAYER_ID, 20)
    group.opacity = 128
    pixel(group, "frame", (200, 120, 20, 255), (60, 50), 10, 10, 30)
    pixel(group, "panel", (240, 230, 210, 255), (40, 30), 20, 20, 40)
    pixel(group, "shine", (255, 0, 0, 255), (40, 10), 40, 25, 50).clipping = True
    if change:
        change(psd)
    psd.save(path)


def make_empty_shape(psd, box, layer_id, stroke):
    """A rectangle with neither fill nor a visible stroke, so that only its layer style can be seen."""
    layer = pixel(psd, "frame", (0, 0, 0, 0), (box[2] - box[0], box[3] - box[1]), box[0], box[1], layer_id)
    corners = [(y / psd.height, x / psd.width) for x, y in ((box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3]))]
    rectangle = ClosedPath([ClosedKnotUnlinked(point, point, point) for point in corners])
    layer.tagged_blocks.set_data(Tag.VECTOR_MASK_SETTING1, version=3, flags=0, path=VectorPath([PathFillRule(), InitialFillRule(0), rectangle]))
    black = Descriptor(classID=Klass.RGBColor.value)
    black.update({key.value: Double(0) for key in (Key.Red, Key.Green, Key.Blue)})
    fill = DescriptorBlock2(version=0, data_version=16, classID=b"null")
    fill[b"Clr "] = black
    layer.tagged_blocks.set_data(Tag.SOLID_COLOR_SHEET_SETTING, fill)
    settings = DescriptorBlock2(version=0, data_version=16, classID=b"strokeStyle")
    settings.update({b"strokeEnabled": Bool(stroke), b"fillEnabled": Bool(False), b"strokeStyleLineWidth": UnitFloat(0, Unit.Pixels)})
    layer.tagged_blocks.set_data(Tag.VECTOR_STROKE_DATA, settings)
    set_outline(layer, (54, 1, 94), 4)


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "页面.psd"

    def nodes(self, folder="out"):
        layout = json.loads((self.root / folder / "layout.json").read_text(encoding="utf-8"))
        return {node["id"]: node for node in layout["nodes"] if node["asset"]}

    def picture(self, node_id, folder="out"):
        with Image.open(self.root / folder / self.nodes(folder)[node_id]["asset"]) as image:
            return image.convert("RGBA")


class WithoutPhotoCraftTests(Case):
    def test_split_group_is_approximate_only_where_its_style_is_missing(self):
        make_card(self.source)
        export_psd(self.source, self.root / "out")
        self.assertEqual(set(self.nodes()), {"l_10", "l_20"})
        report = export_psd(self.source, self.root / "out", {"nodes": {"l_20": {"merge": False}}})
        self.assertEqual(report["approximated"], ["l_30", "l_40"])
        self.assertIn("ask the user", report["approximatedBecause"])
        self.assertIn("MERGE_DISABLED", {issue["code"] for issue in report["issues"]})
        report = export_psd(self.source, self.root / "out", {"nodes": {"l_20": {"merge": False, "effectsOn": ["l_30"]}}})
        self.assertEqual((report["approximated"], self.nodes()["l_30"]["approximated"]), (["l_30"], ["groupEffects"]))
        with self.assertRaises(ExportError):
            export_psd(self.source, self.root / "bad", {"nodes": {"l_20": {"effectsOn": ["l_30"]}}})

    def test_a_program_that_fails_leaves_a_complete_export_and_the_reason(self):
        make_card(self.source)
        split = {"nodes": {"l_20": {"merge": False}}}
        # Python is no PhotoCraft: it stops at the unknown arguments.
        for program in (sys.executable, str(self.root / "missing.exe")):
            report = export_psd(self.source, self.root / "out", split, photocraft=program)
            self.assertEqual(report["approximated"], ["l_30", "l_40"])
            self.assertIn("PhotoCraft failed", report["approximatedBecause"])
            self.assertEqual(set(self.nodes()), {"l_10", "l_30", "l_40"})

    def test_a_layer_it_overlooks_is_drawn_approximately(self):
        make_card(self.source, lambda psd: set_outline(psd[0], (54, 1, 94), 3))
        with patch("unity_ui_import.exporter.PhotoCraft.draw", return_value=(None, None)):
            report = export_psd(self.source, self.root / "out", photocraft="any")
        self.assertEqual(report["approximated"], ["l_10"])
        self.assertIn("drew nothing", report["approximatedBecause"])

    def test_effects_without_a_present_mark_count(self):
        def outline(psd):
            set_outline(psd[0], (54, 1, 94), 3)
            for effect in psd[0].effects:
                del effect.descriptor[b"present"]
        make_card(self.source, outline)
        self.assertFalse(effectful(PSDImage.open(self.source)[0]))
        self.assertTrue(effectful(open_psd(self.source)[0]))


class _Files(http.server.BaseHTTPRequestHandler):
    files, sent = {}, 0

    def do_GET(self):
        data = self.files.get(self.path.rpartition("/")[2])
        if data is None:
            return self.send_error(404)
        first, last = map(int, re.fullmatch(r"bytes=(\d+)-(\d+)", self.headers["Range"]).groups())
        part = data[first:last + 1]
        type(self).sent += len(part)
        self.send_response(206)
        self.send_header("Content-Range", f"bytes {first}-{first + len(part) - 1}/{len(data)}")
        self.send_header("Content-Length", str(len(part)))
        self.end_headers()
        self.wfile.write(part)

    def log_message(self, *_):
        pass


class SetupTests(Case):
    def setUp(self):
        super().setUp()
        self.program = os.urandom(300_000)
        archive, other = io.BytesIO(), io.BytesIO()
        with zipfile.ZipFile(archive, "w") as package:
            package.writestr("folder/photocraft-app", os.urandom(20_000_000))
            package.writestr("folder/" + photocraft_setup.PROGRAM, self.program)
        with zipfile.ZipFile(other, "w") as package:
            package.writestr(photocraft_setup.PROGRAM, os.urandom(1000))
        _Files.files, _Files.sent = {"release.zip": archive.getvalue(), "other.zip": other.getvalue(), "broken.zip": b"no archive" * 10}, 0
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Files)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.target = self.root / ".photocraft" / "1" / photocraft_setup.PROGRAM
        self.address = f"http://127.0.0.1:{server.server_port}/"
        patcher = patch.object(photocraft_setup, "DOWNLOADED", self.target)
        patcher.start()
        self.addCleanup(patcher.stop)

    def download(self, *archives):
        system = photocraft_setup.platform.system(), photocraft_setup.platform.machine()
        build = [self.address + name for name in archives], hashlib.sha256(self.program).hexdigest()
        with patch.dict(photocraft_setup.BUILDS, {system: build}):
            return photocraft_setup.download_photocraft()

    def test_only_the_program_is_downloaded_and_then_found(self):
        with patch.dict(os.environ):
            os.environ.pop("UI_IMPORT_PHOTOCRAFT", None)
            self.assertIsNone(photocraft_setup.find_photocraft())
        self.assertTrue(self.download("release.zip")["downloaded"])
        self.assertEqual(self.target.read_bytes(), self.program)
        self.assertLess(_Files.sent, 10_000_000)
        with patch.dict(os.environ):
            os.environ.pop("UI_IMPORT_PHOTOCRAFT", None)
            self.assertEqual(photocraft_setup.find_photocraft(), str(self.target))
        self.assertFalse(self.download()["downloaded"])

    def test_the_copy_is_used_when_the_release_is_gone_or_changed(self):
        for first in ("gone.zip", "broken.zip", "other.zip"):
            self.assertTrue(self.download(first, "release.zip")["downloaded"])
            self.assertEqual(self.target.read_bytes(), self.program)
            self.target.unlink()

    def test_a_changed_program_is_never_put_in_place(self):
        with self.assertRaisesRegex(ExportError, "404.*checksum"):
            self.download("gone.zip", "other.zip")
        self.assertEqual(list(self.target.parent.iterdir()), [])

    def test_a_wrong_setting_is_an_error(self):
        with patch.dict(os.environ, {"UI_IMPORT_PHOTOCRAFT": str(self.root / "none")}), self.assertRaises(ExportError):
            photocraft_setup.find_photocraft()


PROGRAM = photocraft_setup.find_photocraft()


@unittest.skipUnless(PROGRAM, "needs PhotoCraft; run ui.py get-photocraft")
class PhotoCraftTests(Case):
    def export(self, config=None, **options):
        report = export_psd(self.source, self.root / "out", config, photocraft=PROGRAM, **options)
        self.assertEqual((report["approximated"], report["approximatedBecause"]), ([], ""))
        return report

    def test_split_group_lends_its_style_only_to_the_chosen_children(self):
        make_card(self.source)
        self.export({"nodes": {"l_20": {"merge": False}}})
        self.assertEqual(self.picture("l_30").getpixel((5, 5)), (200, 120, 20, 128))
        self.assertEqual(self.nodes()["l_40"]["rect"], {"x": 20, "y": 20, "width": 40, "height": 30})
        self.assertEqual(self.picture("l_40").getpixel((5, 5)), (240, 230, 210, 128))
        self.assertEqual(self.picture("l_40").getpixel((25, 10)), (255, 0, 0, 128))
        # The second child is drawn right after the first, without what the first still had.
        self.export({"nodes": {"l_20": {"merge": False, "effectsOn": ["l_30"]}}})
        self.assertEqual(self.picture("l_30").getpixel((5, 5))[3], 128)
        self.assertEqual(self.picture("l_40").getpixel((5, 5))[3], 255)

    def test_effects_are_drawn_and_the_page_adds_up(self):
        def outline(psd):
            psd[1].opacity = 255
            set_outline(psd[1][0], (54, 1, 94), 3)
        make_card(self.source, outline)
        self.export()
        self.assertEqual(self.nodes()["l_30"]["rect"], {"x": 7, "y": 7, "width": 66, "height": 56})
        self.assertEqual(self.picture("l_30").getpixel((1, 28)), (54, 1, 94, 255))

    def test_style_of_a_shape_without_fill_and_stroke_is_drawn(self):
        def frames(psd):
            make_empty_shape(psd, (5, 60, 35, 78), 70, False)
            make_empty_shape(psd, (45, 60, 75, 78), 71, True)
        make_card(self.source, frames)
        self.export()
        for node_id in ("l_70", "l_71"):
            image = self.picture(node_id)
            self.assertEqual((image.getpixel((1, 10)), image.getpixel((15, 10))[3]), ((54, 1, 94, 255), 0))

    def test_other_state_shows_only_its_own_layers(self):
        def two_states(psd):
            other = Group.new(psd, "other")
            other.tagged_blocks.set_data(Tag.LAYER_ID, 60)
            pixel(other, "panel", (0, 200, 0, 255), (100, 70), 5, 5, 61)
            set_outline(pixel(other, "icon", (0, 0, 200, 255), (20, 10), 30, 25, 62), (54, 1, 94), 2)
            other.visible = False
        make_card(self.source, two_states)
        self.export({"show": ["l_60"], "hide": ["l_20"]})
        self.assertEqual(set(self.nodes()), {"l_10", "l_61", "l_62"})
        self.assertEqual(self.nodes()["l_62"]["rect"], {"x": 28, "y": 23, "width": 24, "height": 14})

    def test_layers_taken_on_their_own_leave_the_style_of_their_group_behind(self):
        def outline(psd):
            set_outline(psd[1][0], (54, 1, 94), 3)
            set_outline(psd[1][2], (54, 1, 94), 1)
            psd[1].visible = False
        make_card(self.source, outline)
        report = export_layers(self.source, self.root / "out", ["l_30", "l_50"], photocraft=PROGRAM)
        self.assertEqual(report["approximated"], [])
        self.assertIn("PARENT_STYLE", {issue["code"] for issue in report["issues"]})
        self.assertEqual(self.picture("l_30").getpixel((10, 10)), (200, 120, 20, 255))
        # A clipped layer comes whole, not cut to its base.
        self.assertEqual(self.nodes()["l_50"]["rect"], {"x": 39, "y": 24, "width": 42, "height": 12})


if __name__ == "__main__":
    unittest.main()
