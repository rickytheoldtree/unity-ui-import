import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from unity_ui_import.compare import compare_images
from unity_ui_import.package_io import ExportError


def page(button=(120, 200), close=True) -> Image.Image:
    image = Image.new("RGB", (300, 400), (40, 90, 150))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((20, 40, 280, 160), 18, fill=(250, 220, 140), outline=(90, 50, 20), width=5)
    draw.ellipse((60, 60, 130, 130), fill=(200, 60, 60))
    draw.rounded_rectangle((*button, button[0] + 90, button[1] + 44), 12, fill=(60, 180, 80), outline=(20, 90, 30), width=4)
    if close:
        draw.ellipse((250, 340, 290, 380), fill=(220, 40, 40), outline=(255, 255, 255), width=5)
    return image


class CompareTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        page().save(self.root / "design.png")

    def compare(self, shot: Image.Image, **areas):
        shot.save(self.root / "shot.png")
        return compare_images(self.root / "design.png", self.root / "shot.png", self.root / "sheet.png", **areas)

    def test_same_picture_has_no_regions_even_when_scaled(self):
        result = self.compare(page())
        self.assertEqual((result["different"], result["regions"]), ("0.00%", []))
        result = self.compare(page().resize((600, 800), Image.Resampling.LANCZOS))
        self.assertEqual((result["shotScaled"], result["regions"]), (0.5, []))
        self.assertTrue((self.root / "sheet.png").is_file())

    def test_moved_and_missing_parts_are_told_apart(self):
        result = self.compare(page(button=(126, 197), close=False))
        self.assertNotIn("shifted", result)
        regions = {region["rect"][1] > 300: region for region in result["regions"]}
        self.assertEqual(regions[False]["shifted"], [6, -3])
        self.assertNotIn("shifted", regions[True])

    def test_whole_picture_shift(self):
        moved = Image.new("RGB", (300, 400), (40, 90, 150))
        moved.paste(page(), (5, 3))
        self.assertEqual(self.compare(moved)["shifted"], [5, 3])

    def test_areas_and_different_proportions(self):
        wide = Image.new("RGB", (500, 400))
        wide.paste(page(), (100, 0))
        with self.assertRaisesRegex(ExportError, "different aspect ratios"):
            self.compare(wide)
        self.assertEqual(self.compare(wide, shot_area="100,0,300,400")["regions"], [])
        with self.assertRaisesRegex(ExportError, "outside the image"):
            self.compare(wide, shot_area="300,0,300,400")


if __name__ == "__main__":
    unittest.main()
