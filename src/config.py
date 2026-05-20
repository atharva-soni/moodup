"""Config manager — reads config.json once at startup."""
import json
import os

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CONFIG_PATH = os.path.join(_BASE_DIR, "config.json")

def load(path=None):
    path = path or _CONFIG_PATH
    with open(path) as f:
        cfg = json.load(f)
    # Resolve relative paths to absolute
    for key in ("models_dir", "data_dir", "responses_file", "content_file", "mood_db"):
        p = cfg.get("paths", {}).get(key, "")
        if p and not os.path.isabs(p):
            cfg["paths"][key] = os.path.join(_BASE_DIR, p)
    # Enforce privacy invariants
    cfg["privacy"]["store_images"] = False
    return cfg

# Module-level singleton
_cfg = None

def get():
    global _cfg
    if _cfg is None:
        _cfg = load()
    return _cfg

def reload():
    global _cfg
    _cfg = load()
    return _cfg
