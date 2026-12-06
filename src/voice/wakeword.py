import time
import numpy as np
import sounddevice as sd
from openwakeword.model import Model


class WakeWordDetector:
    def __init__(
        self,
        model_path: str = "models/hey_orvyn.onnx",
        threshold: float = 0.60,
        cooldown_sec: float = 1.5,
        vad_threshold: float = 0.5,
    ) -> None:
        self.model = Model(
            wakeword_models=[model_path],
            inference_framework="onnx",
            vad_threshold=vad_threshold,
        )
        self.model_key = list(self.model.models.keys())[0]
        self.threshold = threshold
        self.cooldown_sec = cooldown_sec
        self._last_trigger = 0.0

    def reset(self) -> None:
        self.model.reset()

    def process_chunk(self, pcm_int16: np.ndarray) -> tuple[bool, float]:
        audio_1d = np.asarray(pcm_int16, dtype=np.int16).reshape(-1)
        scores = self.model.predict(audio_1d)
        score = float(scores.get(self.model_key, 0.0))

        now = time.monotonic()
        if score >= self.threshold and (now - self._last_trigger) >= self.cooldown_sec:
            self._last_trigger = now
            self.model.reset()
            return True, score
        return False, score


def wait_for_wake_word(
    detector: WakeWordDetector,
    sample_rate: int = 16000,
    chunk_samples: int = 1280,
    device=None,
    on_wake=None,
) -> float:
    """Block until the wake word is detected, then close the input stream."""
    detector.reset()
    with sd.InputStream(
        samplerate=sample_rate,
        channels=1,
        dtype="int16",
        blocksize=chunk_samples,
        device=device,
    ) as stream:
        while True:
            data, overflowed = stream.read(chunk_samples)
            if overflowed:
                continue
            detected, score = detector.process_chunk(data)
            if detected:
                if on_wake is not None:
                    on_wake(score)
                return score
