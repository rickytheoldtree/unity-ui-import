"""Create an isolated Unity project using the user's existing local package cache."""
import json
import sys
from pathlib import Path

from psd_tools import PSDImage

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_exporter import make_fixture, pixel
from auto_ui.exporter import export_psd


def main():
    work = ROOT / ".work"
    work.mkdir(exist_ok=True)
    source = work / "fixture.psd"
    make_fixture(source)
    export_psd(source, work / "fixture_export", {"nodes": {"l_20": {"kind": "button"}, "l_30": {"border": [3, 4, 5, 6]}}})
    for name in ("reuse_a", "reuse_b"):
        document = PSDImage.new("RGBA", (120, 80), color=(0, 0, 0, 0))
        pixel(document, "background", (10, 20, 30, 255), document.size, 0, 0, 10)
        pixel(document, "icon", (220, 40, 20, 255), (10, 10), 10, 20, 20)
        pixel(document, "different_name", (220, 40, 20, 255), (10, 10), 30, 20, 30)
        pixel(document, "different_border", (220, 40, 20, 255), (10, 10), 50, 20, 40)
        reuse_source = work / (name + ".psd")
        document.save(reuse_source)
        export_psd(reuse_source, work / (name + "_export"), {"nodes": {"l_20": {"border": [1, 2, 1, 2]}, "l_30": {"border": [1, 2, 1, 2]}}})
    project = work / "UnityValidation"
    (project / "Assets/Editor").mkdir(parents=True, exist_ok=True)
    (project / "Packages").mkdir(exist_ok=True)
    (project / "ProjectSettings").mkdir(exist_ok=True)
    cache = Path(sys.argv[1])
    names = {"com.unity.ugui": "1.0.0", "com.unity.textmeshpro": "3.2.0-pre.15", "com.unity.nuget.newtonsoft-json": "3.2.2"}
    dependencies = {name: "file:" + str(cache / f"{name}@{version}").replace("\\", "/") for name, version in names.items()}
    dependencies["com.autoui.pipeline"] = "file:" + (ROOT / "unity/com.autoui.pipeline").as_posix()
    for module in ("ui", "imgui", "jsonserialize", "imageconversion", "audio", "physics", "animation"):
        dependencies["com.unity.modules." + module] = "1.0.0"
    (project / "Packages/manifest.json").write_text(json.dumps({"dependencies": dependencies}, indent=2), encoding="utf-8")
    (project / "ProjectSettings/ProjectVersion.txt").write_text("m_EditorVersion: 2022.3.62f2\n", encoding="utf-8")
    (project / "Assets/Editor/PipelineValidation.cs").write_text((ROOT / "tests/unity/PipelineValidation.cs").read_text(encoding="utf-8"), encoding="utf-8")
    (project / "Assets/Editor/RenderValidation.cs").write_text((ROOT / "tests/unity/RenderValidation.cs").read_text(encoding="utf-8"), encoding="utf-8")
    print(project)


if __name__ == "__main__":
    main()
