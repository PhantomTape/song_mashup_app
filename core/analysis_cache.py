import json
import os
from dataclasses import asdict
from typing import Any, Dict, Optional

from core.utils import ensure_dir, file_fingerprint, get_cache_dir


CACHE_VERSION = "v3"


def _cache_path(path: str) -> str:
    cache_root = get_cache_dir()
    ensure_dir(os.path.join(cache_root, "analysis"))
    fingerprint = file_fingerprint(path)
    return os.path.join(cache_root, "analysis", f"{fingerprint}_{CACHE_VERSION}.json")


def load_analysis(path: str) -> Optional[Dict[str, Any]]:
    cache_file = _cache_path(path)
    if not os.path.exists(cache_file):
        return None
    try:
        with open(cache_file, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None


def save_analysis(path: str, payload: Dict[str, Any]) -> None:
    cache_file = _cache_path(path)
    try:
        with open(cache_file, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)
    except OSError:
        return


def serialize_analysis(result) -> Dict[str, Any]:
    payload = asdict(result)
    payload["cache_version"] = CACHE_VERSION
    return payload
