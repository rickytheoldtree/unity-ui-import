"""Unity regression for the import path: plan in Python, apply in a throwaway Unity project, check the results.

Usage: python tools/validate_unity.py <Unity package cache> [Unity.exe]
The package cache must contain com.unity.ugui@1.0.0, com.unity.textmeshpro@3.2.0-pre.15 and
com.unity.nuget.newtonsoft-json@3.2.2 (any Unity 2022.3 project's Library/PackageCache).
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer
from psd_tools.constants import Tag

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))
from auto_ui.exporter import export_psd  # noqa: E402
from auto_ui.project_plan import make_plan, write_plan  # noqa: E402
from test_exporter import make_fixture, pixel  # noqa: E402

WORK = ROOT / ".work" / "unity-regression"
PROJECT = WORK / "Project"
PROFILE = {
    "schemaVersion": 1, "name": "regression", "canvas": [200, 300],
    "library": {"reuse": ["Assets/UI"], "report": ["Assets/UI"]},
    "placement": {"atlas": "Assets/UI/{module}/Sprites", "single": "Assets/UI/{module}/Large", "singleMinArea": 60000},
    "prefab": "Assets/UI/{module}/{page}_Visual.prefab",
    "manifest": "Assets/Editor/AutoUI/Manifests/{page}.json",
}
checks = []


def check(condition, message):
    checks.append({"ok": bool(condition), "check": message})
    print(("PASS " if condition else "FAIL ") + message, flush=True)


def unity(unity_exe, method, *args):
    log = WORK / (method.split(".")[-1] + "-" + str(len(checks)) + ".log")
    result = subprocess.run([unity_exe, "-batchmode", "-projectPath", str(PROJECT), "-executeMethod", method, *args,
                             "-logFile", str(log)])
    if result.returncode:
        raise SystemExit(f"Unity failed ({result.returncode}): {log}")
    return log


def apply(unity_exe, package, page, module, prefab=True):
    plan = make_plan(package, PROJECT, PROJECT / "Assets/Editor/AutoUI/autoui.profile.json", module, page, WORK / "index.json",
                     prefab=prefab)
    path = write_plan(plan, WORK / f"{page}-plan.json")
    unity(unity_exe, "AutoUI.Editor.AutoUiPlanImporter.ApplyFromCommandLine", "-autoUiPlan", str(path), "-autoUiAcceptReview")
    return plan, json.loads((PROJECT / f"Assets/Editor/AutoUI/Manifests/{page}.json").read_text(encoding="utf-8"))


def configure(package, node_id, **settings):
    layout = json.loads((package / "layout.json").read_text(encoding="utf-8"))
    next(n for n in layout["nodes"] if n["id"] == node_id).update(settings)
    (package / "layout.json").write_text(json.dumps(layout, ensure_ascii=False), encoding="utf-8")


def render_difference(unity_exe, prefab, package, name):
    """Share of pixels where the rendered prefab differs visibly from the package's reconstruction."""
    out = WORK / name
    unity(unity_exe, "AutoUI.Editor.AutoUiPreview.RenderFromCommandLine", "-autoUiPrefab", prefab, "-autoUiOut", str(out))
    expected = Image.new("RGBA", (200, 300), (40, 47, 60, 255))
    expected.alpha_composite(Image.open(package / "reconstructed.png").convert("RGBA"))
    delta = np.abs(np.asarray(expected.convert("RGB"), dtype=np.int16) - np.asarray(Image.open(out).convert("RGB"), dtype=np.int16))
    return float((delta.max(axis=2) > 3).mean())


def frame(size):
    """Opaque panel with an 8 px border, whose corners show whether it was sliced or stretched."""
    image = Image.new("RGBA", size, (240, 200, 40, 255))
    image.paste((60, 20, 140, 255), (8, 8, size[0] - 8, size[1] - 8))
    return image


def place_sprite(path, image, sprite_guid, border=(0, 0, 0, 0)):
    file = PROJECT / path
    file.parent.mkdir(parents=True, exist_ok=True)
    image.save(file)
    left, top, right, bottom = border
    Path(str(file) + ".meta").write_text(
        f"fileFormatVersion: 2\nguid: {sprite_guid}\nTextureImporter:\n  serializedVersion: 12\n  mipmaps:\n    enableMipMap: 0\n"
        f"  nPOTScale: 0\n  spriteMode: 1\n  spriteBorder: {{x: {left}, y: {bottom}, z: {right}, w: {top}}}\n"
        "  alphaIsTransparency: 1\n  textureType: 8\n  maxTextureSize: 64\n  textureCompression: 0\n", encoding="utf-8")


def object_ids(prefab):
    """GameObject name → local file ID, read from the prefab YAML."""
    text = (PROJECT / prefab).read_text(encoding="utf-8")
    return {m.group(2): m.group(1) for m in re.finditer(r"--- !u!1 &(\d+)\nGameObject:[\s\S]*?m_Name: (.*)\n", text)}


def guid(path):
    return re.search(r"^guid: (\w+)", (PROJECT / (path + ".meta")).read_text(encoding="utf-8"), re.M).group(1)


def prepare(cache):
    if WORK.exists():
        shutil.rmtree(WORK)
    (PROJECT / "Assets/Editor/AutoUI").mkdir(parents=True)
    (PROJECT / "ProjectSettings").mkdir()
    (PROJECT / "Packages").mkdir()
    names = {"com.unity.ugui": "1.0.0", "com.unity.textmeshpro": "3.2.0-pre.15", "com.unity.nuget.newtonsoft-json": "3.2.2"}
    dependencies = {name: "file:" + (cache / f"{name}@{version}").as_posix() for name, version in names.items()}
    dependencies["com.rickit.autoui"] = "file:" + (ROOT / "unity/com.rickit.autoui").as_posix()
    for module in ("ui", "imgui", "jsonserialize", "imageconversion"):
        dependencies["com.unity.modules." + module] = "1.0.0"
    (PROJECT / "Packages/manifest.json").write_text(json.dumps({"dependencies": dependencies}, indent=2), encoding="utf-8")
    (PROJECT / "ProjectSettings/ProjectVersion.txt").write_text("m_EditorVersion: 2022.3.62f2\n", encoding="utf-8")
    (PROJECT / "Assets/Editor/AutoUI/autoui.profile.json").write_text(json.dumps(PROFILE), encoding="utf-8")
    make_fixture(WORK / "page.psd")
    export_psd(WORK / "page.psd", WORK / "page_export", {"nodes": {"l_20": {"kind": "button"}, "l_30": {"border": [3, 4, 5, 6]}}})
    other = PSDImage.new("RGBA", (200, 300), color=(0, 0, 0, 0))
    pixel(other, "background", (25, 30, 40, 255), (200, 300), 0, 0, 10)
    pixel(other, "copy", (30, 220, 30, 255), (20, 10), 60, 80, 70)
    other.save(WORK / "other.psd")
    export_psd(WORK / "other.psd", WORK / "other_export")
    sized = PSDImage.new("RGBA", (200, 300), color=(0, 0, 0, 0))
    pixel(sized, "backdrop", (70, 90, 60, 255), (200, 300), 0, 0, 10)
    for layer_id, size, left, top in ((81, (40, 24), 20, 30), (82, (120, 60), 40, 120)):
        layer = PixelLayer.frompil(frame(size), sized, name="panel", left=left, top=top)
        layer.tagged_blocks.set_data(Tag.LAYER_ID, layer_id)
    sized.save(WORK / "sized.psd")
    export_psd(WORK / "sized.psd", WORK / "sized_export")


def main():
    cache = Path(sys.argv[1])
    unity_exe = sys.argv[2] if len(sys.argv) > 2 else r"C:\Program Files\Unity\Hub\Editor\2022.3.62f2\Editor\Unity.exe"
    prepare(cache)
    package = WORK / "page_export"
    plan, manifest = apply(unity_exe, package, "UIPage", "Page")
    prefab = manifest["prefab"]["path"]
    check(plan["summary"]["create"] == 3 and (PROJECT / prefab).is_file(), "first import creates sprites and prefab")
    check(set(manifest["nodes"]) == {n["id"] for n in json.loads((package / "layout.json").read_text(encoding="utf-8"))["nodes"]},
          "manifest maps every node to a prefab object")
    package_scripts = {re.search(r"^guid: (\w+)", m.read_text(encoding="utf-8"), re.M).group(1)
                       for m in (ROOT / "unity/com.rickit.autoui").rglob("*.cs.meta")}
    text = (PROJECT / prefab).read_text(encoding="utf-8")
    check(not any(g in text for g in package_scripts), "generated prefab references no Auto UI script")
    meta = (PROJECT / (next(a["path"] for a in plan["assets"] if "l_30" in a["nodeIds"]) + ".meta")).read_text(encoding="utf-8")
    check("spriteBorder: {x: 3, y: 6, z: 5, w: 4}" in meta, "nine-slice border written to the texture importer")
    first_ids = object_ids(prefab)
    first_guids = {a["path"]: guid(a["path"]) for a in plan["assets"]}

    plan, manifest = apply(unity_exe, package, "UIPage", "Page")
    check(plan["summary"]["keep"] == 3 and plan["summary"]["create"] == 0, "re-import keeps every registered sprite")
    check(object_ids(prefab) == first_ids, "re-import keeps every prefab object (same file IDs)")
    check({p: guid(p) for p in first_guids} == first_guids, "re-import keeps sprite GUIDs")

    layout = json.loads((package / "layout.json").read_text(encoding="utf-8"))
    next(n for n in layout["nodes"] if n["id"] == "l_30")["name"] = "RenamedPanel"
    (package / "layout.json").write_text(json.dumps(layout, ensure_ascii=False), encoding="utf-8")
    plan, manifest = apply(unity_exe, package, "UIPage", "Page")
    renamed = object_ids(prefab)
    check(renamed.get("RenamedPanel") == first_ids.get("l_30") and manifest["nodes"]["l_30"].endswith("RenamedPanel"),
          "renaming a node keeps its object and updates the manifest path")

    # Its backdrop is nearly the first page's colour, so the plan asks; keep it as a new sprite.
    other = make_plan(WORK / "other_export", PROJECT, PROJECT / "Assets/Editor/AutoUI/autoui.profile.json", "Page", "UIOther", WORK / "index.json")
    check([i["code"] for i in other["issues"] if i["severity"] == "error"] == ["REUSE_DECISION"], "a near-identical sprite needs a decision")
    configure(WORK / "other_export", "l_10", reuse=False)
    plan, _ = apply(unity_exe, WORK / "other_export", "UIOther", "Page")
    reused = [a for a in plan["assets"] if a["action"] == "reuse"]
    check(len(reused) == 1 and reused[0]["guid"] in first_guids.values(), "second page reuses the identical sprite of the first page")

    check(render_difference(unity_exe, prefab, package, "preview.png") < 0.001, "rendered prefab matches the exported reconstruction")

    # Sprites the project already has in other sizes: one twice as large with a margin, one nine-sliced and shorter.
    # The slice lines lie inside the flat centre, since stretching blends colours that meet on a line.
    sized = WORK / "sized_export"
    large = Image.new("RGBA", (90, 54))
    large.paste(frame((40, 24)).resize((80, 48), Image.Resampling.NEAREST), (10, 6))
    place_sprite("Assets/UI/Common/Large.png", large, "a1" * 16)
    place_sprite("Assets/UI/Common/Frame.png", frame((40, 40)), "b2" * 16, (12, 12, 12, 12))
    configure(sized, "l_81", reuse="Assets/UI/Common/Large.png", name="Small")
    configure(sized, "l_82", reuse="Assets/UI/Common/Frame.png", name="Wide")
    plan, manifest = apply(unity_exe, sized, "UISized", "Sized")
    check(plan["summary"]["reuse"] == 2 and plan["summary"]["create"] == 1, "sprites of another size are reused")
    check(render_difference(unity_exe, manifest["prefab"]["path"], sized, "sized.png") < 0.001, "reused sprites cover the same place as the design")

    # Reskin: the page's nine-sliced panel receives larger art from another package.
    target = next(a["path"] for a in json.loads((PROJECT / "Assets/Editor/AutoUI/Manifests/UIPage.json").read_text(encoding="utf-8"))["assets"]
                  if a["nodeIds"] == ["l_30"])
    before, old_meta = guid(target), (PROJECT / (target + ".meta")).read_text(encoding="utf-8")
    reskin = WORK / "other_export"
    configure(reskin, "l_10", replace=target)
    plan, manifest = apply(unity_exe, reskin, "UIReskin", "Page", prefab=False)
    meta = (PROJECT / (target + ".meta")).read_text(encoding="utf-8")
    replaced = next(a for a in plan["assets"] if a["action"] == "replace")
    check((PROJECT / target).read_bytes() == (reskin / replaced["source"]).read_bytes() and guid(target) == before,
          "replacing a file changes its pixels and keeps its GUID")
    check("spriteBorder: {x: 3, y: 6, z: 5, w: 4}" in meta, "replacing a file keeps its nine-slice")
    check("maxTextureSize: 64\n" in old_meta and "maxTextureSize: 512\n" in meta, "a larger image raises the texture size limit")
    check(any(a["path"] == target and a.get("replaced") for a in manifest["assets"]), "the replaced file is registered as the project's own")
    check(replaced["usedBy"] == [prefab], "the plan lists the prefabs that use the file")

    (WORK / "result.json").write_text(json.dumps({"passed": all(c["ok"] for c in checks), "checks": checks}, indent=2), encoding="utf-8")
    print(f"{sum(c['ok'] for c in checks)}/{len(checks)} checks passed")
    return 0 if all(c["ok"] for c in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
