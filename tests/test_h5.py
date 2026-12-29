import base64
import io
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from unity_ui_import.browser import find_browser
from unity_ui_import.h5 import _clicks, _embedded, export_h5
from unity_ui_import.h5_motion import channels, loop_ms, pose
from unity_ui_import.package_io import ExportError, open_package

try:
    find_browser()
    BROWSER = True
except ExportError:
    BROWSER = False


def data_uri(color, size=(40, 20)) -> str:
    image = Image.new("RGBA", size, color)
    ImageDraw.Draw(image).rectangle((2, 2, 9, 9), fill="white")
    data = io.BytesIO()
    image.save(data, "PNG")
    return "data:image/png;base64," + base64.b64encode(data.getvalue()).decode()


PAGE = """<!doctype html><meta charset=utf-8><title>t</title><style>
body {{ margin: 0; background: #234 }}
#star {{ position: absolute; left: 100px; top: 50px; width: 40px; height: 20px; animation: turn 1s linear infinite }}
@keyframes turn {{ from {{ transform: translateX(0) rotate(0deg) }} to {{ transform: translateX(60px) rotate(90deg) }} }}
canvas {{ position: absolute; left: 0; top: 200px; width: 200px; height: 100px }}
</style>
<img id=star src="{star}"><canvas id=stage width=400 height=200></canvas><button id=go>Start</button>
<script>
const art = {{ gem: "{gem}", spare: "{spare}" }};
const gem = new Image(); gem.src = art.gem;
const ctx = stage.getContext('2d'); let start = null;
go.onclick = () => start = performance.now();
function frame(now) {{
  ctx.clearRect(0, 0, 400, 200);
  ctx.save(); ctx.translate(200, 100); ctx.rotate(Math.PI / 2); ctx.globalAlpha = .5; ctx.drawImage(gem, -40, -20, 80, 40); ctx.restore();
  if (start !== null) {{ ctx.fillStyle = 'red'; ctx.fillRect(0, 0, 400 * Math.min(1, (now - start) / 200), 200); }}
  requestAnimationFrame(frame);
}}
requestAnimationFrame(frame);
</script>"""


class MotionTests(unittest.TestCase):
    def test_pose_is_relative_to_the_exported_size(self):
        x, y, sx, sy, angle = pose((10, 20), (0, 80), (-40, 0), (40, 20))
        self.assertEqual((x, y, sx, sy, angle), (10, 20, 2, 2, 90))

    def test_steady_channels_are_single_values_and_turns_do_not_jump(self):
        track = channels([[5, number, 1, 1, angle, 1] for number, angle in enumerate((170, 179, -172, -163))])
        self.assertEqual((track["x"], track["scaleX"]), (5, 1))
        self.assertEqual(track["y"], [0, 1, 2, 3])
        self.assertEqual(track["rotation"], [170, 179, 188, 197])

    def test_hidden_frames_and_loops(self):
        self.assertEqual(channels([None, [1, 1, 1, 1, 0, 1], None])["shownMs"], [17, 17])
        wave = [0, 5, 9, 5, 0, -5, -9, -5]
        self.assertEqual(loop_ms({"x": wave * 4, "y": 0}), 133)
        self.assertIsNone(loop_ms({"x": list(range(32)), "y": 0}))

    def test_embedded_pictures_carry_their_variable_names(self):
        page = PAGE.format(star=data_uri("gold"), gem=data_uri("blue"), spare=data_uri("green"))
        self.assertEqual([entry["name"] for entry in _embedded(page).values()], ["", "gem", "spare"])

    def test_click_format(self):
        self.assertEqual(_clicks(["#b@900", "10,20@5"]), [(5, "10,20"), (900, "#b")])
        with self.assertRaises(ExportError):
            _clicks(["#b"])


@unittest.skipUnless(BROWSER, "needs Chrome or Edge")
class RecordingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        page = PAGE.format(star=data_uri("gold"), gem=data_uri("blue"), spare=data_uri("green"))
        (cls.root / "demo.html").write_text(page, encoding="utf-8")
        # The same page again inside a sandboxed frame that is placed off the corner.
        frame = page.replace("&", "&amp;").replace('"', "&quot;")
        (cls.root / "framed.html").write_text(f'<meta charset=utf-8><body style="margin:0"><iframe sandbox="allow-scripts" srcdoc="{frame}" '
                                              'style="position:absolute;left:30px;top:70px;border:0;width:400px;height:350px"></iframe>', encoding="utf-8")
        options = {"seconds": 1.5, "size": (400, 600)}
        cls.report = export_h5(cls.root / "demo.html", cls.root / "out", clicks=["Start@1000"], at=[0, 500, 1400], sequence=2, **options)
        cls.framed = export_h5(cls.root / "framed.html", cls.root / "framed", **options)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def motion(self, folder="out"):
        motion = json.loads((self.root / folder / "motion.json").read_text(encoding="utf-8"))
        return motion, {track["name"]: track for track in motion["tracks"]}

    def test_pictures_with_names_and_unused_ones(self):
        images = {image["name"]: image for image in self.report["images"]}
        self.assertEqual(set(images), {"star", "gem", "spare"})
        self.assertIn("note", images["spare"])
        self.assertNotIn("note", images["gem"])

    def test_css_motion_follows_the_stepped_clock(self):
        _, tracks = self.motion()
        star = tracks["star"]
        self.assertAlmostEqual(star["x"][30], 150, delta=0.1)
        self.assertAlmostEqual(star["rotation"][30], 45, delta=0.1)
        self.assertEqual(star["y"], 60)
        self.assertEqual(self.report["frames"], ["t00000.png", "t00500.png", "t01400.png"])

    def test_canvas_draw_keeps_pose_and_place_on_the_page(self):
        motion, tracks = self.motion()
        gem = tracks["gem"]
        self.assertEqual([gem[name] for name in ("x", "y", "scaleX", "scaleY", "rotation", "alpha")], [200, 100, 2, 2, 90, 0.5])
        self.assertEqual(motion["spaces"][gem["space"]]["onPage"], [0, 200, 200, 100])
        node = next(node for node in open_package(self.root / "out")["layout"]["nodes"] if node["name"] == "gem")
        self.assertEqual((node["rect"]["x"] + node["rect"]["width"] / 2, node["rect"]["y"] + node["rect"]["height"] / 2), (100, 250))

    def test_click_starts_code_drawing_which_is_reported(self):
        self.assertTrue(any("more than plain images" in line for line in self.report["needsWork"]))
        sequence = sorted((self.root / "out/sequence").rglob("*.png"))
        self.assertEqual(len(sequence), 4)
        with Image.open(sequence[0]) as first, Image.open(sequence[-1]) as last:
            self.assertEqual(first.convert("RGBA").getpixel((5, 5))[3], 0)
            self.assertEqual(last.convert("RGBA").getpixel((5, 5)), (255, 0, 0, 255))

    def test_frame_content_is_placed_on_the_page(self):
        motion, tracks = self.motion("framed")
        self.assertAlmostEqual(tracks["star"]["y"], 130, delta=0.1)
        self.assertEqual(motion["spaces"][tracks["gem"]["space"]]["onPage"], [30, 270, 200, 100])

    def test_missing_click_target_and_second_source_are_refused(self):
        with self.assertRaisesRegex(ExportError, "to click on the page"):
            export_h5(self.root / "demo.html", self.root / "other", seconds=0.2, clicks=["#none@0"])
        self.assertFalse((self.root / "other").exists())
        with self.assertRaisesRegex(ExportError, "another source file"):
            export_h5(self.root / "framed.html", self.root / "out")


if __name__ == "__main__":
    unittest.main()
