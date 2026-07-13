import os
import tempfile

import librosa
import numpy as np
import soundfile as sf

from core.analyzer import AudioAnalyzer


def _write_click_track(bpm: int, duration: float, sr: int) -> str:
    times = librosa.clicks(times=np.arange(0, duration, 60 / bpm), sr=sr, length=int(sr * duration))
    fd, path = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    sf.write(path, times, sr)
    return path


def test_analyzer_detects_bpm():
    sr = 22050
    path = _write_click_track(bpm=120, duration=12, sr=sr)
    try:
        analyzer = AudioAnalyzer(sample_rate=sr, enable_stems=False, use_cache=False)
        result = analyzer.analyze(path)
        assert abs(result.bpm - 120) < 5
        assert isinstance(result.key, str)
        assert result.duration > 0
    finally:
        os.remove(path)
