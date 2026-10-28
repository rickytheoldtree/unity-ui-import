import json
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
results = {}
for name, source, target in (
    ("fixture", ROOT / ".work/fixture_export/reconstructed.png", ROOT / "output/unity-fixture.png"),
    ("background", ROOT / "output/background_top960_v2/reconstructed.png", ROOT / "output/unity-background-v2.png"),
):
    def rgba(path):
        with Image.open(path) as image:
            values = np.asarray(image.convert("RGBA"), dtype=np.float32) / 255
        values[..., :3] *= values[..., 3:4]
        return values
    delta = np.abs(rgba(source) - rgba(target))
    results[name] = {"differentPixelFraction": float(np.mean(np.max(delta, axis=2) > 3 / 255)),
                     "maxChannelDelta": float(delta.max())}
path = ROOT / "output/unity-render-comparison.json"
path.write_text(json.dumps(results, indent=2), encoding="utf-8")
print(json.dumps(results))
if any(value["differentPixelFraction"] > 0.002 for value in results.values()):
    raise SystemExit(1)
