"""Dependency-free, bounded PCM mastering for local speech clips."""
from array import array
import math
import sys
import wave

SAMPLE_RATE = 24000
GAP_FRAMES = 6000
MAX_SPEECH_FRAMES = SAMPLE_RATE * 180
PROFILE = "pcm24k-mono-rms20-peak1-boost12-gap250-v1"


def master_wav(path):
    """Normalize 24 kHz PCM16 to mono, with a peak ceiling and trailing pause.

    RMS is a simple speech-level estimate, not integrated LUFS. No resampling
    is performed: unsupported rates fail rather than changing playback speed.
    """
    with wave.open(str(path), "rb") as source:
        channels = source.getnchannels()
        frames = source.getnframes()
        if (source.getframerate() != SAMPLE_RATE or source.getsampwidth() != 2
                or channels not in (1, 2) or source.getcomptype() != "NONE"
                or not 1 <= frames <= MAX_SPEECH_FRAMES):
            raise ValueError("Expected 24 kHz PCM16 mono/stereo speech of at most 180 seconds")
        raw = source.readframes(frames)
        if len(raw) != frames * channels * 2:
            raise ValueError("Truncated speech WAV")
    samples = array("h")
    samples.frombytes(raw)
    if sys.byteorder == "big":
        samples.byteswap()
    if channels == 2:
        samples = array("h", (round((samples[i] + samples[i+1]) / 2)
                              for i in range(0, len(samples), 2)))
    peak = max(abs(s) for s in samples)
    rms = math.sqrt(sum(s*s for s in samples) / len(samples))
    if peak == 0:
        raise ValueError("Silent speech clip")
    gain = min(32767 * 10**(-20/20) / rms,
               32767 * 10**(-1/20) / peak, 10**(12/20))
    mastered = array("h", (round(s * gain) for s in samples))
    mastered.extend([0] * GAP_FRAMES)
    if sys.byteorder == "big":
        mastered.byteswap()
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(SAMPLE_RATE)
        output.writeframes(mastered.tobytes())


def mastered_backend(synthesize):
    def render(text, voice, output):
        synthesize(text, voice, output)
        master_wav(output)
    return render
