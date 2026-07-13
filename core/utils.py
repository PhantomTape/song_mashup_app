import hashlib
import os
import tempfile
from typing import Iterable, List

from pydub import AudioSegment


SUPPORTED_EXTENSIONS = {".mp3", ".wav", ".flac", ".ogg", ".m4a"}


def is_supported_audio(path: str) -> bool:
    _, ext = os.path.splitext(path.lower())
    return ext in SUPPORTED_EXTENSIONS


def filter_supported(paths: Iterable[str]) -> List[str]:
    return [path for path in paths if is_supported_audio(path)]


def find_audio_files(folder: str) -> List[str]:
    results = []
    for root, _, files in os.walk(folder):
        for name in files:
            path = os.path.join(root, name)
            if is_supported_audio(path):
                results.append(path)
    return results


def load_audio_segment(path: str) -> AudioSegment:
    return AudioSegment.from_file(path)


def normalize_audio(segment: AudioSegment, target_dbfs: float = -14.0) -> AudioSegment:
    change_db = target_dbfs - segment.dBFS
    if change_db == float("inf") or change_db == float("-inf"):
        return segment
    return segment.apply_gain(change_db)


def apply_ceiling(segment: AudioSegment, ceiling_dbfs: float = -1.0) -> AudioSegment:
    """Reduce gain so peak (max_dBFS) does not exceed ceiling_dbfs. Prevents clipping."""
    try:
        peak = segment.max_dBFS
    except Exception:
        peak = segment.dBFS
    if peak != peak or peak <= -1e9:
        return segment
    if peak > ceiling_dbfs:
        return segment.apply_gain(ceiling_dbfs - peak)
    return segment


def temp_wav_path(prefix: str = "mashup_") -> str:
    fd, path = tempfile.mkstemp(prefix=prefix, suffix=".wav")
    os.close(fd)
    return path


def ensure_dir(path: str) -> str:
    os.makedirs(path, exist_ok=True)
    return path


def get_cache_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    return ensure_dir(os.path.join(base, "play_nexus_mashup_cache"))


def file_fingerprint(path: str) -> str:
    stat = os.stat(path)
    payload = f"{path}|{stat.st_size}|{stat.st_mtime}".encode("utf-8", errors="ignore")
    return hashlib.sha1(payload).hexdigest()
