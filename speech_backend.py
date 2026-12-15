"""Explicit, lazy speech backends for the station's offline audio worker."""
from functools import cached_property
from hashlib import file_digest
from pathlib import Path
import re

from qwen_voice import QwenVoice

KOKORO_FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")
DEFAULTS = {
    "qwen": ("cuda:0", "English", "Ryan", "Aiden"),
    "kokoro": ("cpu", "en-us", "am_michael", "am_fenrir"),
}

def speech_defaults(name):
    if not isinstance(name,str) or name not in DEFAULTS:
        raise ValueError("Speech backend must be qwen or kokoro")
    return DEFAULTS[name]

def make_speech(name, model, device, language):
    speech_defaults(name)
    if name == "qwen":
        if not re.fullmatch(r"cpu|cuda:[0-9]+", device):
            raise ValueError("Explicit CPU or CUDA device required")
        return QwenVoice(model, device, language)
    return KokoroVoice(model, device, language)

class KokoroVoice:
    """Kokoro 1.0 local ONNX inference with a CPU-only execution provider."""
    def __init__(self, model_dir, device, language):
        if device != "cpu":
            raise ValueError("Kokoro requires the CPU device")
        if language not in ("en-us", "en-gb"):
            raise ValueError("Kokoro station voices require en-us or en-gb")
        directory = Path(model_dir).resolve()
        self.graph, self.voices = (directory / n for n in KOKORO_FILES)
        if not all(p.is_file() and p.resolve() == p for p in (self.graph, self.voices)):
            raise ValueError("Kokoro requires local kokoro-v1.0.onnx and voices-v1.0.bin")
        self.language = language
        self.engine = None

    @cached_property
    def identity(self):
        # Replacing weights in place must never reuse another model's audio.
        hashes = []
        for p in (self.graph, self.voices):
            with p.open("rb") as f:
                hashes.append(file_digest(f, "sha256").hexdigest())
        return f"kokoro-onnx-v1:cpu:{self.language}:" + ":".join(hashes)

    def __call__(self, text, voice, output):
        import numpy as np
        import soundfile as sf
        if self.engine is None:
            import onnxruntime as ort
            from kokoro_onnx import Kokoro
            options = ort.SessionOptions()
            options.intra_op_num_threads = 4
            options.inter_op_num_threads = 1
            session = ort.InferenceSession(str(self.graph), sess_options=options,
                                           providers=["CPUExecutionProvider"])
            if session.get_providers() != ["CPUExecutionProvider"]:
                raise RuntimeError("Kokoro must use only the CPU execution provider")
            self.engine = Kokoro.from_session(session, str(self.voices))
        # Upstream defaults to an assertion for invalid names; give a stable error.
        if voice not in self.engine.get_voices():
            raise ValueError("Unknown Kokoro voice")
        samples, rate = self.engine.create(text, voice=voice, speed=1.0, lang=self.language)
        samples = np.asarray(samples)
        if rate != 24000 or samples.ndim != 1 or not samples.size or not np.isfinite(samples).all():
            raise ValueError("Invalid Kokoro audio")
        sf.write(str(output), samples, rate, format="WAV", subtype="PCM_16")
