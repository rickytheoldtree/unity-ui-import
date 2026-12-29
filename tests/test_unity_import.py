import json
import os
import tempfile
import unittest
import uuid
import zipfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

from unity_ui_import.exporter import export_psd
from unity_ui_import.package_io import ExportError
from unity_ui_import.unity_import import run_import
from test_exporter import make_fixture

META = """fileFormatVersion: 2
guid: {guid}
TextureImporter:
  internalIDToNameTable: []
  serializedVersion: 13
  mipmaps:
    mipMapMode: 0
    enableMipMap: 0
  maxTextureSize: {limit}
  spriteMode: 1
  spritePixelsToUnits: 100
  spriteBorder: {{x: {left}, y: {bottom}, z: {right}, w: {top}}}
  textureType: 8
  spriteSheet:
    serializedVersion: 2
    outline: []
    physicsShape: []
    bones: []
    spriteID: {sprite}
    internalID: 0
"""


def picture(seed: int, size=(60, 40)) -> Image.Image:
    """A distinct picture per seed, with detail that survives scaling."""
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    width, height = size
    draw.rounded_rectangle((2, 2, width - 3, height - 3), height // 5, fill=(40 + seed * 37 % 200, 200 - seed * 53 % 180, 60 + seed * 91 % 190, 255))
    draw.ellipse((width * (seed % 4) / 6, height / 4, width * (seed % 4) / 6 + width / 3, height * 3 / 4), fill=(255, 250, 240, 255))
    return image


class Project:
    def __init__(self, root: Path):
        self.root = root
        for folder in ("Assets", "ProjectSettings"):
            (root / folder).mkdir(parents=True)

    def add(self, path: str, image: Image.Image, border=(0, 0, 0, 0), limit=2048) -> str:
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        image.save(file)
        guid = uuid.uuid4().hex
        left, top, right, bottom = border
        (self.root / (path + ".meta")).write_text(META.format(guid=guid, sprite=uuid.uuid4().hex, limit=limit, left=left, top=top, right=right, bottom=bottom), encoding="utf-8")
        return guid

    def files(self) -> dict[str, bytes]:
        return {path.relative_to(self.root).as_posix(): path.read_bytes() for path in self.root.rglob("*") if path.is_file()}


class ImportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.project = Project(self.base / "Game")
        self.guid = self.project.add("Assets/UI/Shop/Sprites/Panel.png", picture(1), border=(5, 6, 7, 8))
        self.art = self.base / "art"
        self.art.mkdir()

    def run_import(self, source=None, **options):
        return run_import(source or self.art, self.project.root, cache_file=self.base / "index.json", **options)

    def test_new_picture_takes_neighbour_settings_and_own_identity(self):
        picture(2).save(self.art / "Coin.png")
        before = self.project.files()
        report = self.run_import(to="Assets/UI/Shop/Sprites")
        self.assertEqual(report["summary"], {"create": 1})
        self.assertEqual(self.project.files(), before)
        report = self.run_import(to="Assets/UI/Shop/Sprites", apply=True)
        row = report["images"][0]
        self.assertTrue(report["applied"])
        self.assertEqual(row["path"], "Assets/UI/Shop/Sprites/Coin.png")
        self.assertEqual((self.project.root / row["path"]).read_bytes(), (self.art / "Coin.png").read_bytes())
        meta = (self.project.root / (row["path"] + ".meta")).read_text(encoding="utf-8")
        self.assertIn(f"guid: {row['guid']}", meta)
        self.assertNotIn(self.guid, meta)
        self.assertIn("maxTextureSize: 2048", meta)
        self.assertIn("spriteBorder: {x: 0, y: 0, z: 0, w: 0}", meta)

    def test_new_folder_gets_its_own_meta_and_border_is_written_bottom_up(self):
        picture(2).save(self.art / "Coin.png")
        self.run_import(to="Assets/UI/Mail/Sprites", decisions={"Coin": {"border": [1, 2, 3, 4]}}, apply=True)
        self.assertIn("spriteBorder: {x: 1, y: 4, z: 3, w: 2}", (self.project.root / "Assets/UI/Mail/Sprites/Coin.png.meta").read_text())
        for folder in ("Assets/UI/Mail.meta", "Assets/UI/Mail/Sprites.meta"):
            self.assertIn("folderAsset: yes", (self.project.root / folder).read_text())

    def test_existing_picture_blocks_until_decided_even_at_another_size(self):
        guid = self.project.add("Assets/UI/Common/Frame.png", picture(4, (240, 160)))
        picture(4, (240, 160)).resize((120, 80), Image.Resampling.LANCZOS).save(self.art / "Frame.png")
        before = self.project.files()
        report = self.run_import(to="Assets/UI/Mail", apply=True, sheet=self.base / "sheet.png")
        self.assertEqual(report["blocked"], ["Frame"])
        self.assertFalse(report["applied"])
        self.assertIn("DUPLICATE", report["images"][0]["problems"][0])
        self.assertTrue((self.base / "sheet.png").is_file())
        self.assertEqual(self.project.files(), before)
        report = self.run_import(to="Assets/UI/Mail", decisions={"Frame": {"reuse": "Assets/UI/Common/Frame.png"}}, apply=True)
        self.assertEqual(report["images"][0]["guid"], guid)
        self.assertEqual(self.project.files(), before)
        report = self.run_import(to="Assets/UI/Mail", decisions={"Frame": {"new": True}}, apply=True)
        self.assertTrue((self.project.root / "Assets/UI/Mail/Frame.png").is_file())

    def test_same_drawing_on_another_fraction_of_a_pixel_is_found(self):
        # Thin strokes change at every edge when the drawing lands half a pixel further.
        def button(mark, shift):
            image = Image.new("RGBA", (640, 640))
            draw = ImageDraw.Draw(image)
            draw.ellipse((40, 40, 600, 600), fill=(240, 220, 180, 255), outline=(70, 40, 20, 255), width=24)
            for y in range(120, 540, 60):
                draw.line((110, y, 530, y), fill=(150, 90, 50, 255), width=16)
            for line in mark:
                draw.line(line, fill=(40, 20, 20, 255), width=40)
            return image.resize((79, 79), Image.Resampling.BOX, (shift, shift, 632 + shift, 632 + shift))
        cross, minus = [(210, 210, 430, 430), (430, 210, 210, 430)], [(210, 320, 430, 320)]
        self.project.add("Assets/UI/Common/Close.png", button(cross, 0))
        button(cross, 4).save(self.art / "Same.png")
        button(minus, 4).save(self.art / "Other.png")

        def similar():
            rows = self.run_import(to="Assets/UI/Mail")["images"]
            return [row["id"] for row in rows if any(note.startswith("SIMILAR: Assets/UI/Common/Close.png") for note in row.get("notes", []))]
        self.assertEqual(similar(), ["Same"])
        with patch("unity_ui_import.matching.MOVES", [(0, 0, 0, 0)]):
            self.assertEqual(similar(), [])

    def test_replace_keeps_guid_and_settings_and_lists_users(self):
        for name in ("A", "B"):
            (self.project.root / f"Assets/UI/{name}.prefab").write_text(f"m_Sprite: {{fileID: 21300000, guid: {self.guid}, type: 3}}")
        meta = self.project.root / "Assets/UI/Shop/Sprites/Panel.png.meta"
        before = meta.read_bytes()
        picture(3, (70, 40)).save(self.art / "x.png")
        report = self.run_import(decisions={"x": {"replace": "Assets/UI/Shop/Sprites/Panel.png"}}, apply=True)
        row = report["images"][0]
        self.assertEqual(row["guid"], self.guid)
        self.assertEqual(row["usedBy"], ["Assets/UI/A.prefab", "Assets/UI/B.prefab"])
        self.assertEqual([note.split(":")[0] for note in row["notes"]], ["SIZE_CHANGED", "SHARED"])
        self.assertEqual(meta.read_bytes(), before)
        self.assertEqual((self.project.root / row["path"]).read_bytes(), (self.art / "x.png").read_bytes())
        report = self.run_import(decisions={"x": {"replace": "Assets/UI/Shop/Sprites/Panel.png"}}, apply=True)
        self.assertEqual(report["summary"], {"keep": 1})

    def test_replace_is_refused_when_the_old_border_no_longer_fits(self):
        picture(3, (10, 40)).save(self.art / "x.png")
        report = self.run_import(decisions={"x": {"replace": "Assets/UI/Shop/Sprites/Panel.png"}})
        self.assertIn("BORDER", report["images"][0]["problems"][0])

    def test_failed_write_restores_everything(self):
        for number in (4, 5):
            picture(number).save(self.art / f"New{number}.png")
        before, real, calls = self.project.files(), os.replace, []

        def fail_late(source, target):
            if str(target).startswith(str(self.project.root)):
                calls.append(target)
                if len(calls) == 4:
                    raise OSError("disk full")
            return real(source, target)
        with patch("unity_ui_import.unity_import.os.replace", side_effect=fail_late), self.assertRaisesRegex(ExportError, "everything was restored"):
            self.run_import(to="Assets/UI/Mail", apply=True)
        self.assertEqual(self.project.files(), before)
        self.assertFalse((self.project.root / "Assets/UI/Mail").exists())

    def test_names_must_mean_something_and_not_collide(self):
        picture(2).save(self.art / "图层 32.png")
        picture(3).save(self.art / "panel.png")
        report = self.run_import(to="Assets/UI/Mail", decisions={"图层 32": {"name": "Panel"}})
        self.assertIn("same name as panel in this run", report["images"][1]["problems"][0])
        report = self.run_import(to="Assets/UI/Shop/Sprites")
        problems = {row["id"]: row["problems"][0].split(":")[0] for row in report["images"]}
        self.assertEqual(problems, {"图层 32": "NAME", "panel": "NAME_TAKEN"})
        report = self.run_import(to="Assets/UI/Shop/Sprites", decisions={"图层 32": {"name": "Star"}, "panel": {"name": "Board"}})
        self.assertEqual(report["blocked"], [])

    def test_only_accepts_the_whole_map(self):
        for name in ("One", "Two"):
            picture(len(name) + ord(name[0])).save(self.art / f"{name}.png")
        report = self.run_import(to="Assets/UI/Mail", only=["One"], decisions={"One": {"name": "First"}, "Two": {"name": "Second"}})
        self.assertEqual([row["path"] for row in report["images"]], ["Assets/UI/Mail/First.png"])
        with self.assertRaisesRegex(ExportError, "fits no image"):
            self.run_import(to="Assets/UI/Mail", decisions={"Three": {"skip": True}})

    def test_atlas_and_texture_limit_are_reported(self):
        folder = self.guid_of_folder("Assets/UI/Shop")
        (self.project.root / "Assets/UI/Shop.spriteatlas").write_text(f"SpriteAtlas:\n    packables:\n    - {{fileID: 102900000, guid: {folder}, type: 3}}\n    bindAsDefault: 1\n")
        self.project.add("Assets/UI/Shop/Large/Back.png", picture(6), limit=64)
        picture(7, (100, 60)).save(self.art / "Wide.png")
        row = self.run_import(to="Assets/UI/Shop/Large")["images"][0]
        self.assertEqual(row["atlas"], "Assets/UI/Shop.spriteatlas")
        self.assertIn("TEXTURE_LIMIT", row["notes"][0])

    def guid_of_folder(self, path):
        guid = uuid.uuid4().hex
        (self.project.root / (path + ".meta")).write_text(f"fileFormatVersion: 2\nguid: {guid}\nfolderAsset: yes\n")
        return guid

    def test_trim_and_scale(self):
        image = Image.new("RGBA", (100, 100))
        image.paste(picture(2), (20, 30))
        image.save(self.art / "Coin.png")
        self.run_import(to="Assets/UI/Mail", decisions={"*": {"trim": True, "scale": 0.5}}, apply=True)
        with Image.open(self.project.root / "Assets/UI/Mail/Coin.png") as written:
            self.assertEqual(written.size, (28, 18))
        with self.assertRaisesRegex(ExportError, "distorted"):
            self.run_import(to="Assets/UI/Other", decisions={"Coin": {"size": [50, 10]}})

    def test_package_is_imported_once_per_picture_with_positions(self):
        make_fixture(self.base / "page.psd")
        export_psd(self.base / "page.psd", self.base / "package")
        report = self.run_import(self.base / "package", to="Assets/UI/Mail", decisions={"l_30": {"name": "Red"}, "l_40": {"name": "Green"}, "l_10": {"name": "Back"}}, apply=True)
        rows = {row["id"]: row for row in report["images"]}
        self.assertEqual(rows["l_30"]["rects"], {"l_30": [30, 60, 50, 40]})
        self.assertEqual(rows["l_30"]["path"], "Assets/UI/Mail/Red.png")
        with self.assertRaisesRegex(ExportError, "has to be exported first"):
            self.run_import(self.base / "page.psd", to="Assets/UI/Mail")

    def test_zip_with_chinese_names(self):
        picture(2).save(self.base / "a.png")
        # Same length in both, so the GBK name that Chinese Windows tools store can be patched in without the UTF-8 flag.
        chinese, plain = "宝箱/金币.png".encode("gbk"), "aaaa/bbbb.png"
        with zipfile.ZipFile(self.base / "素材.zip", "w") as archive:
            archive.writestr(plain, (self.base / "a.png").read_bytes())
            archive.writestr("../evil.png", b"no")
        data = (self.base / "素材.zip").read_bytes()
        self.assertEqual(data.count(plain.encode()), 2)
        (self.base / "素材.zip").write_bytes(data.replace(plain.encode(), chinese))
        report = self.run_import(self.base / "素材.zip", to="Assets/UI/Mail")
        self.assertEqual([row["id"] for row in report["images"]], ["宝箱/金币"])
        self.assertFalse((self.base / "evil.png").exists())

    def test_cache_is_reused_and_noticed_when_a_file_changes(self):
        picture(1).save(self.art / "Same.png")
        self.assertEqual(self.run_import(to="Assets/UI/Mail")["blocked"], ["Same"])
        cache = json.loads((self.base / "index.json").read_text(encoding="utf-8"))
        self.assertIn("Assets/UI/Shop/Sprites/Panel.png", cache)
        self.project.add("Assets/UI/Shop/Sprites/Panel.png", picture(9))
        self.assertEqual(self.run_import(to="Assets/UI/Mail")["blocked"], [])


if __name__ == "__main__":
    unittest.main()
