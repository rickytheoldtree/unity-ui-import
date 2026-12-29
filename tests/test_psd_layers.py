import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import Group
from psd_tools.constants import BlendMode, Tag
from psd_tools.psd.descriptor import Bool, Descriptor, DescriptorBlock2, Double, Enumerated, UnitFloat
from psd_tools.terminology import Key, Klass, Unit

from unity_ui_import.exporter import export_layers, export_psd
from unity_ui_import.package_io import ExportError
from unity_ui_import.psd_info import describe_psd, diff_psd
from unity_ui_import.psd_style import layer_style, style_changes
from test_exporter import make_fixture, pixel


def set_outline(layer, rgb, size, switch=True):
    color = Descriptor(classID=Klass.RGBColor.value)
    color.update({key.value: Double(value) for key, value in zip((Key.Red, Key.Green, Key.Blue), rgb)})
    outline = Descriptor(classID=b"FrFX")
    outline.update({b"enab": Bool(True), b"present": Bool(True), b"Sz  ": UnitFloat(size, Unit.Pixels), b"Clr ": color,
                    b"PntT": Enumerated(typeID=b"FrFl", enum=b"SClr"), b"Styl": Enumerated(typeID=b"FStl", enum=b"OutF")})
    effects = DescriptorBlock2(version=0, data_version=16, classID=b"null")
    effects.update({b"masterFXSwitch": Bool(switch), b"FrFX": outline})
    layer.tagged_blocks.set_data(Tag.OBJECT_BASED_EFFECTS_LAYER_INFO, effects)


def text_layer(*runs, scale=1.0):
    """A text layer as psd-tools presents it; each run is its text, size and ARGB colour."""
    styles = [SimpleNamespace(text=text, style=SimpleNamespace(font_name="Font", font_size=size, fill_color=color)) for text, size, color in runs]

    class Paragraph(list):
        style = SimpleNamespace(justification=SimpleNamespace(name="CENTER"))
    return SimpleNamespace(kind="type", text="".join(run[0] for run in runs), transform=(scale, 0, 0, scale, 0, 0),
                           typesetting=[Paragraph(styles)], tagged_blocks=SimpleNamespace(get_data=lambda tag: None), effects=None)


class LayerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source, self.output = self.root / "page.psd", self.root / "out"
        make_fixture(self.source)

    def edit(self, change, target=None):
        psd = PSDImage.open(self.source)
        change(psd)
        psd.save(target or self.source)

    def nodes(self) -> dict[str, dict]:
        return {node["id"]: node for node in json.loads((self.output / "layout.json").read_text(encoding="utf-8"))["nodes"]}

    def sprite(self, node_id) -> Image.Image:
        with Image.open(self.output / self.nodes()[node_id]["asset"]) as image:
            return image.convert("RGBA")

    def test_page_export_names_hidden_content_and_hidden_layers_can_be_taken(self):
        self.assertEqual([(entry["id"], entry["rect"]["width"]) for entry in export_psd(self.source, self.output)["hidden"]], [("l_50", 10)])
        report = export_layers(self.source, self.output, hidden=True)
        self.assertEqual(report["nodeCount"], 1)
        self.assertEqual(self.sprite("l_50").getpixel((5, 5)), (0, 0, 255, 255))
        self.assertFalse(self.nodes()["l_50"]["sourceVisible"])

    def test_layer_inside_a_hidden_group_and_combined_layers(self):
        self.edit(lambda psd: setattr(psd[1], "visible", False))
        export_layers(self.source, self.output, ["l_40", "l_30+l_40"])
        self.assertEqual(self.sprite("l_40").size, (20, 10))
        both = self.sprite("l_30-l_40")
        self.assertEqual(both.size, (50, 40))
        # The upper layer covers the lower one, whatever order was asked for.
        self.assertEqual(both.getpixel((15, 15)), (30, 220, 30, 255))
        self.assertEqual(self.nodes()["l_30-l_40"]["combined"], ["l_30", "l_40"])

    def test_unknown_layer_and_nothing_hidden(self):
        with self.assertRaisesRegex(ExportError, "l_99"):
            export_layers(self.source, self.output, ["l_99"])
        self.edit(lambda psd: psd[2].delete_layer())
        with self.assertRaisesRegex(ExportError, "no hidden content"):
            export_layers(self.source, self.output, hidden=True)

    def test_show_and_hide_export_another_state(self):
        report = export_psd(self.source, self.output, {"show": ["l_50"], "hide": ["l_20"]})
        self.assertEqual(set(self.nodes()), {"l_10", "l_50"})
        self.assertIsNone(report["comparison"])
        self.assertIn("STATE_CHANGED", [issue["code"] for issue in report["issues"]])
        with Image.open(self.output / "reconstructed.png") as image:
            self.assertEqual(image.getpixel((5, 5)), (0, 0, 255, 255))
            self.assertEqual(image.getpixel((45, 75)), (20, 30, 40, 255))
        # The PSD itself stays as it was.
        self.assertFalse(PSDImage.open(self.source)[2].visible)

    def test_shown_layer_beneath_the_state_it_replaces_is_reported(self):
        def add(psd):
            locked = pixel(psd, "Locked", (90, 90, 90, 255), (30, 30), 100, 200, 60)
            locked.visible = False
            pixel(psd, "Unlocked", (250, 200, 0, 255), (32, 32), 99, 199, 70)
        self.edit(add)
        report = export_psd(self.source, self.output, {"show": ["l_60"]})
        issue = next(issue for issue in report["issues"] if issue["code"] == "SHOWN_BUT_COVERED")
        self.assertIn("l_70 Unlocked", issue["message"])
        report = export_psd(self.source, self.output, {"show": ["l_60"], "hide": ["l_70"]})
        self.assertNotIn("SHOWN_BUT_COVERED", [issue["code"] for issue in report["issues"]])

    def test_switched_state_is_not_taken_from_photoshops_stored_picture(self):
        def blend(psd):
            psd[1].blend_mode = BlendMode.MULTIPLY
        self.edit(blend)
        export_psd(self.source, self.output, {"hide": ["l_40"]})
        with Image.open(self.output / "reconstructed.png") as image:
            self.assertNotEqual(image.getpixel((45, 75)), (30, 220, 30, 255))

    def test_blend_mode_merges_only_what_lies_below_it(self):
        def add(psd):
            glow = pixel(psd, "Glow", (200, 200, 120, 255), (200, 300), 0, 0, 60)
            glow.blend_mode = BlendMode.MULTIPLY
            pixel(psd, "Button", (250, 250, 0, 255), (30, 20), 100, 200, 70)
        self.edit(add)
        report = export_psd(self.source, self.output)
        nodes = self.nodes()
        self.assertEqual(set(nodes), {"document_base", "l_70"})
        self.assertEqual(nodes["document_base"]["hideLayerIds"], [70])
        self.assertEqual(nodes["l_70"]["rect"], {"x": 100, "y": 200, "width": 30, "height": 20})
        self.assertIn("BACKDROP_MERGED", [issue["code"] for issue in report["issues"]])
        with Image.open(self.output / nodes["document_base"]["asset"]) as image:
            self.assertNotEqual(image.convert("RGBA").getpixel((110, 210)), (250, 250, 0, 255))

    def test_description_lists_layers_front_first(self):
        lines = describe_psd(self.source).splitlines()
        self.assertTrue(lines[2].startswith("l_50  Hidden"))
        self.assertIn("[hidden]", lines[2])
        self.assertTrue(any(line.startswith("  l_40") for line in lines))

    def test_diff_reports_real_changes_only(self):
        new = self.root / "new.psd"

        def change(psd):
            group = psd[1]
            group[1].left += 7
            psd[0].name = "Base"
            psd[2].delete_layer()
            added = Group.new(psd, "group")
            added.name = "New group"
            added.tagged_blocks.set_data(Tag.LAYER_ID, 80)
            pixel(added, "Badge", (250, 120, 0, 255), (12, 12), 180, 5, 81)
        self.edit(change, new)
        result = diff_psd(self.source, new, self.root / "diff.png")
        self.assertEqual([entry["new"] for entry in result["added"]], ["l_80", "l_81"])
        self.assertEqual([entry["old"] for entry in result["removed"]], ["l_50"])
        self.assertEqual({entry["new"]: entry["changes"] for entry in result["changed"]}, {"l_10": ["name"], "l_40": ["rect"]})
        self.assertTrue((self.root / "diff.png").is_file())
        same = diff_psd(self.source, self.source)
        self.assertEqual((same["added"], same["removed"], same["changed"]), ([], [], []))

    def test_diff_names_old_and_new_effect_settings(self):
        new = self.root / "new.psd"
        self.edit(lambda psd: set_outline(psd[1][1], (54, 1, 94), 3))
        self.edit(lambda psd: set_outline(psd[1][1], (69, 15, 124), 4), new)
        entry, = diff_psd(self.source, new)["changed"]
        self.assertEqual((entry["new"], entry["style"]), ("l_40", {"stroke color": ["#36015E", "#450F7C"], "stroke size": [3.0, 4.0]}))
        self.assertIn("style", entry["changes"])
        # An effect that went away is one entry; a switched-off list has no effects.
        self.edit(lambda psd: set_outline(psd[1][1], (54, 1, 94), 3, switch=False), new)
        entry, = diff_psd(self.source, new)["changed"]
        self.assertEqual(entry["style"]["stroke"][0]["color"], "#36015E")
        self.assertIsNone(entry["style"]["stroke"][1])

    def test_layer_renamed_and_redrawn_in_place_stays_one_layer(self):
        new = self.root / "new.psd"

        def change(psd):
            left, top, size = psd[2].left, psd[2].top, psd[2].size
            psd[2].delete_layer()
            pixel(psd, "Hidden copy", (255, 255, 0, 255), size, left, top, 50)
        self.edit(change, new)
        result = diff_psd(self.source, new)
        self.assertEqual((result["added"], result["removed"]), ([], []))
        entry, = result["changed"]
        self.assertEqual((entry["oldName"], entry["name"]), ("Hidden", "Hidden copy"))
        self.assertIn("pixels", entry["changes"])

    def test_text_settings(self):
        dark, light = (1, 54 / 255, 1 / 255, 94 / 255), (1, 1, 1, 1)
        old, new = layer_style(text_layer(("Music", 64, dark))), layer_style(text_layer(("Mu", 64, light), ("sic", 64, dark), scale=0.5))
        self.assertEqual(old, {"text": {"color": "#36015E", "font": "Font", "size": "64.0", "alignment": "center"}})
        # Scaling a text by free transform changes its size too.
        self.assertEqual(style_changes(old, new), {"text color": ["#36015E", "#FFFFFF / #36015E"], "text size": ["64.0", "32.0"]})


if __name__ == "__main__":
    unittest.main()
