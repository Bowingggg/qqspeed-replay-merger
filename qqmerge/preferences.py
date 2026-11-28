"""Remember source and output directories independently without changing the SAV."""
from __future__ import annotations
import json
import os
from pathlib import Path

def settings_path():
    home = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(home) / "QQSpeedReplayMerger" / "preferences.json"

def read_preferences():
    try:
        settings = json.loads(settings_path().read_text(encoding="utf-8"))
        if isinstance(settings, dict):
            return {key: value for key in ("source_dir", "output_dir")
                    if isinstance((value := settings.get(key)), str) and value}
    except (OSError, ValueError, TypeError):
        pass
    return {}

def remember_folder(key, folder):
    if key not in ("source_dir", "output_dir"):
        raise ValueError("invalid preference key")
    value = str(Path(folder).expanduser())
    current = read_preferences()
    current[key] = value
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    try:
        temp.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
