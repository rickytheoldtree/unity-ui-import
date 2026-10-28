import json
import os
from pathlib import Path


def session_path() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "AutoUI/session.json"


def load_session(path: Path | None = None) -> dict:
    try:
        data = json.loads((path or session_path()).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        result = {key: value for key, value in data.items() if key in ("package", "psd", "output", "project", "module", "recipe") and isinstance(value, str)}
        # Export config chosen for each output folder, so re-exporting a page reuses it.
        configs = data.get("configs")
        if isinstance(configs, dict):
            result["configs"] = {key: value for key, value in configs.items() if isinstance(key, str) and isinstance(value, str)}
        return result
    except (OSError, ValueError):
        return {}


def save_session(data: dict, path: Path | None = None):
    target = path or session_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, target)
