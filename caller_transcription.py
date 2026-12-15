"""Optional local Whisper adapter; no downloads, subprocess or cloud API."""
import io
from pathlib import Path


class LocalWhisper:
    def __init__(self,model_dir,device="cpu"):
        path=Path(model_dir).resolve(strict=True)
        if not path.is_dir() or not (path/"model.bin").is_file():
            raise ValueError("Supply an existing local faster-whisper model directory")
        from faster_whisper import WhisperModel
        self.model=WhisperModel(str(path),device=device,compute_type="int8",
                                local_files_only=True)

    def __call__(self,audio):
        segments,info=self.model.transcribe(io.BytesIO(audio),language="en",
                                           beam_size=1,vad_filter=True,
                                           condition_on_previous_text=False)
        text=[]
        total=0
        for segment in segments:
            if segment.no_speech_prob>.6 or segment.avg_logprob < -1.0:
                raise ValueError("Uncertain caller transcription")
            total+=len(segment.text)
            if total>3000:
                raise ValueError("Caller transcript too long")
            text.append(segment.text)
        result=" ".join(text).strip()
        if not result:
            raise ValueError("No reliable speech")
        return result
