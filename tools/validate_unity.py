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


def apply(unity_exe, package, page, module):
    plan = make_plan(package, PROJECT, PROJECT / "Assets/Editor/AutoUI/autoui.profile.json", module, page, WORK / "index.json")
    path = write_plan(plan, WORK / f"{page}-plan.json")
    unity(unity_exe, "AutoUI.Editor.AutoUiPlanImporter.ApplyFromCommandLine", "-autoUiPlan", str(path), "-autoUiAcceptReview")
    return plan, json.loads((PROJECT / f"Assets/Editor/AutoUI/Manifests/{page}.json").read_text(encoding="utf-8"))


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

    plan, _ = apply(unity_exe, WORK / "other_export", "UIOther", "Page")
    reused = [a for a in plan["assets"] if a["action"] == "reuse"]
    check(len(reused) == 1 and reused[0]["guid"] in first_guids.values(), "second page reuses the identical sprite of the first page")

    out = WORK / "preview.png"
    unity(unity_exe, "AutoUI.Editor.AutoUiPreview.RenderFromCommandLine", "-autoUiPrefab", prefab, "-autoUiOut", str(out))
    expected = Image.new("RGBA", (200, 300), (40, 47, 60, 255))
    expected.alpha_composite(Image.open(package / "reconstructed.png").convert("RGBA"))
    delta = np.abs(np.asarray(expected.convert("RGB"), dtype=np.int16) - np.asarray(Image.open(out).convert("RGB"), dtype=np.int16))
    check(float((delta.max(axis=2) > 3).mean()) < 0.001, "rendered prefab matches the exported reconstruction")

    (WORK / "result.json").write_text(json.dumps({"passed": all(c["ok"] for c in checks), "checks": checks}, indent=2), encoding="utf-8")
    print(f"{sum(c['ok'] for c in checks)}/{len(checks)} checks passed")
    return 0 if all(c["ok"] for c in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
