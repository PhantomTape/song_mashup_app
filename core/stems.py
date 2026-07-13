import os
from typing import Dict, Optional

from core.utils import ensure_dir, file_fingerprint, get_cache_dir


class StemSeparator:
    def __init__(self, model_name: str = "htdemucs", prefer_gpu: bool = True):
        self.model_name = model_name
        self.prefer_gpu = prefer_gpu
        self._model = None
        self._device = "cpu"
        self.available = False
        self._init_model()

    def _init_model(self) -> None:
        try:
            import torch
            from demucs.pretrained import get_model

            self._model = get_model(self.model_name)
            self._model.eval()
            if self.prefer_gpu and torch.cuda.is_available():
                self._model.to("cuda")
                self._device = "cuda"
            self.available = True
        except Exception:
            self.available = False
            self._model = None
            self._device = "cpu"

    def separate(self, path: str) -> Dict[str, str]:
        if not self.available or self._model is None:
            return {}

        cache_root = get_cache_dir()
        fingerprint = file_fingerprint(path)
        out_dir = ensure_dir(os.path.join(cache_root, "stems", fingerprint))

        cached = self._cached_stems(out_dir)
        if cached:
            return cached

        return self._run_demucs(path, out_dir)

    def _cached_stems(self, out_dir: str) -> Dict[str, str]:
        stems = {}
        for stem_name in ("drums", "bass", "other", "vocals"):
            stem_path = os.path.join(out_dir, f"{stem_name}.wav")
            if os.path.exists(stem_path):
                stems[stem_name] = stem_path
        return stems

    def _run_demucs(self, path: str, out_dir: str) -> Dict[str, str]:
        try:
            import torch
            import soundfile as sf
            from demucs.apply import apply_model
            from demucs.audio import AudioFile

            audio = AudioFile(path).read(
                streams=0, samplerate=self._model.samplerate, channels=self._model.audio_channels
            )
            if not isinstance(audio, torch.Tensor):
                audio = torch.tensor(audio, dtype=torch.float32)
            audio = audio.to(self._device)
            if audio.dim() == 1:
                audio = audio.unsqueeze(0)

            with torch.no_grad():
                sources = apply_model(self._model, audio.unsqueeze(0), device=self._device)

            stems = {}
            for idx, name in enumerate(self._model.sources):
                stem = sources[0, idx].detach().cpu().transpose(0, 1).numpy()
                stem_path = os.path.join(out_dir, f"{name}.wav")
                sf.write(stem_path, stem, self._model.samplerate)
                stems[name] = stem_path
            return stems
        except Exception:
            return {}
