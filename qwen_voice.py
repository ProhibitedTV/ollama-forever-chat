"""Optional local Qwen3-TTS CustomVoice backend (lazy, one model per worker)."""


class QwenVoice:
    def __init__(self, model, device="cuda:0", language="English"):
        self.model_id = model
        self.device = device
        self.language = language
        self.model = None

    @property
    def identity(self):
        return f"qwen-customvoice-v2:{self.model_id}:{self.device}:{self.language}"

    def __call__(self, text, voice, output):
        import torch
        import soundfile as sf
        import numpy as np
        from qwen_tts import Qwen3TTSModel

        if self.model is None:
            dtype = torch.float32 if self.device == "cpu" else torch.float16
            if self.device.startswith("cuda"):
                with torch.cuda.device(self.device):
                    if torch.cuda.is_bf16_supported():
                        dtype = torch.bfloat16
            self.model = Qwen3TTSModel.from_pretrained(
                self.model_id, device_map=self.device, dtype=dtype,
                attn_implementation="sdpa", local_files_only=True,
            )
        wavs, sample_rate = self.model.generate_custom_voice(
            text=text, speaker=voice, language=self.language,
        )
        if len(wavs) != 1:
            raise ValueError("Expected one synthesized utterance")
        samples = np.asarray(wavs[0])
        if samples.size == 0 or not np.isfinite(samples).all():
            raise ValueError("Invalid synthesized audio")
        sf.write(str(output), samples, sample_rate, format="WAV", subtype="PCM_16")
