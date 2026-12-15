import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_config(path=None):
    path = Path(path) if path else ROOT / "config.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    for key in ("input_dir", "output_dir"):
        cfg[key] = (ROOT / cfg[key]).resolve()
    cfg["roster"]["path"] = (ROOT / cfg["roster"]["path"]).resolve()
    return cfg
