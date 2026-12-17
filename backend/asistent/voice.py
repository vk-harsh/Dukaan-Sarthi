"""
Voice Command Skill - Low-latency voice input with Faster-Whisper STT
and fast regex intent matching for instant commands.
"""

import importlib.util
import logging
import os
import re
import time
from dataclasses import dataclass
from typing import Callable, List, Optional

import numpy as np

logger = logging.getLogger(__name__)

# E6: Check availability cleanly without importing faster_whisper / ctranslate2 at startup (Lite safe)
WHISPER_AVAILABLE = importlib.util.find_spec("faster_whisper") is not None


_WHISPER_HALLUCINATIONS = {
    "thank you", "thank you.", "thanks for watching", "thanks for watching.",
    "subtitles by", "amara.org", "you", "you.", "bye", "bye.", "mbc", "।",
    "subscribe", "like and subscribe", "thank you for watching", "thank you for watching.",
}


@dataclass
class VoiceResult:
    """Result of voice command processing."""
    transcript: str
    fast_path_action: Optional[str] = None
    language: str = "en"
    confidence: float = 0.0
    processing_ms: int = 0


class VoiceCommandSkill:
    """
    Voice command processing with Faster-Whisper STT.
    Fast-path regex matching for instant commands before LLM routing.
    """

    FAST_PATH_PATTERNS = {
        r"^(stop|cancel|abort|halt)$": "stop",
        r"^(approve|confirm|yes|ok|okay|sure)$": "approve",
        r"^(reject|deny|no|nope)$": "cancel",
        r"^(scroll up|up|page up)$": "scroll up",
        r"^(scroll down|down|page down)$": "scroll down",
        r"^(scroll left|left)$": "scroll left",
        r"^(scroll right|right)$": "scroll right",
        r"^(export pdf|save as pdf|pdf export)$": "export pdf",
        r"^(export excel|save as excel|excel export)$": "export excel",
        r"^(export csv|save as csv|csv export)$": "export csv",
        r"^(undo)$": "undo",
        r"^(redo)$": "redo",
        r"^(refresh|reload)$": "refresh",
        r"^(back|go back)$": "back",
        r"^(home|go home|dashboard)$": "home",
        r"^(guide mode|guide)$": "mode guide",
        r"^(approve mode)$": "mode approve",
        r"^(hands.?free|hands free mode)$": "mode handsfree",
        r"^(voice on|start listening|listen)$": "voice on",
        r"^(voice off|stop listening|mute)$": "voice off",
    }

    HINDI_FAST_PATHS = {
        r"^(रुको|बंद करो|रद्द करो)$": "stop",
        r"^(हाँ|ठीक है|ओके|करो)$": "approve",
        r"^(नहीं|ना|मत करो)$": "cancel",
        r"^(ऊपर|ऊपर जाओ)$": "scroll up",
        r"^(नीचे|नीचे जाओ)$": "scroll down",
        r"^(पीडीएफ|पीडीएफ सेव)$": "export pdf",
        r"^(एक्सेल|एक्सेल सेव)$": "export excel",
        r"^(वापस|पीछे जाओ)$": "back",
        r"^(होम|डैशबोर्ड)$": "home",
        r"^(samjhao|samjhao ye|explain|explain this|samjha do|समझाओ)$": "samjhao",
    }

    def __init__(
        self,
        model_size: Optional[str] = None,
        device: str = "auto",
        compute_type: str = "int8",
        download_root: str = "./models/whisper",
    ):
        self.model_size = model_size or os.getenv("DUKAAN_WHISPER_MODEL", "small")
        self.device = device
        self.compute_type = compute_type
        self.download_root = download_root
        self._model = None
        self._is_listening = False
        self._audio_buffer: List[np.ndarray] = []
        self._silence_chunks: int = 0
        self._sample_rate = 16000
        self._silence_threshold = 0.01

    def _can_use_cuda(self) -> bool:
        try:
            import ctypes
            import ctranslate2
            if ctranslate2.get_cuda_device_count() <= 0:
                return False
            ctypes.WinDLL("cublas64_12.dll")
            return True
        except Exception:
            return False

    def _load_model(self, force_cpu: bool = False) -> None:
        if (self._model is not None and not force_cpu) or not WHISPER_AVAILABLE:
            return
        if force_cpu:
            candidates = ["cpu"]
        elif self.device == "auto":
            candidates = ["cuda", "cpu"] if self._can_use_cuda() else ["cpu"]
        else:
            candidates = [self.device, "cpu"] if self.device != "cpu" else ["cpu"]

        from faster_whisper import WhisperModel
        for size in ([self.model_size, "base"] if self.model_size != "base" else ["base"]):
            for dev in candidates:
                try:
                    self._model = WhisperModel(
                        size,
                        device=dev,
                        compute_type=self.compute_type,
                        download_root=self.download_root,
                    )
                    self._active_device = dev
                    self.model_size = size
                    logger.info(f"Loaded Whisper '{size}' on {dev}")
                    return
                except Exception as e:
                    logger.warning(f"Whisper '{size}' load failed on {dev}: {e}")
        self._model = None

    def transcribe_audio(self, audio_data: np.ndarray, language: str = "auto") -> VoiceResult:
        start = time.perf_counter()
        if audio_data is None or audio_data.size == 0:
            return VoiceResult(transcript="", fast_path_action=None, language="en", confidence=0.0, processing_ms=0)

        pcm = audio_data.astype(np.float32) if audio_data.dtype != np.float32 else audio_data
        if len(pcm.shape) > 1:
            pcm = pcm.mean(axis=1)
        # H2: Silence RMS acoustic gate BEFORE Whisper inference to block dead-air hallucinations
        rms = float(np.sqrt(np.mean(pcm ** 2)))
        if rms < self._silence_threshold:
            return VoiceResult(
                transcript="",
                fast_path_action=None,
                language="en",
                confidence=0.0,
                processing_ms=int((time.perf_counter() - start) * 1000),
            )

        if WHISPER_AVAILABLE and self._model is None:
            self._load_model()

        if not WHISPER_AVAILABLE or self._model is None:
            return self._mock_transcribe(pcm)

        try:
            audio_data = pcm

            whisper_prompt = (
                "Dukaan Sarthi retail business query in Hindi, Hinglish, or English: "
                "pichle mahine ki sales, agle mahine kya bikega, sabse kam bikne wala product, "
                "sabse zyada bikne wala item, sabse mehenga, sabse sasta, kam stock, udhaar, overdue payment, "
                "total sales, least selling product, most expensive, forecast, pricing, GST."
            )
            try:
                segments, info = self._model.transcribe(
                    audio_data,
                    language=None if language == "auto" else language,
                    initial_prompt=whisper_prompt,
                    vad_filter=True,
                    vad_parameters=dict(min_silence_duration_ms=1200, speech_pad_ms=400),
                    condition_on_previous_text=False,
                )
                segments = list(segments)
            except Exception as exc:
                err_l = str(exc).lower()
                if getattr(self, "_active_device", "cpu") != "cpu" and any(k in err_l for k in ("cublas", "cudnn", "cuda", "dll")):
                    logger.warning(f"CUDA inference failed ({exc}); falling back to CPU")
                    self._load_model(force_cpu=True)
                    if self._model is None:
                        raise
                    segments_iter, info = self._model.transcribe(
                        audio_data,
                        language=None if language == "auto" else language,
                        initial_prompt=whisper_prompt,
                        vad_filter=True,
                        vad_parameters=dict(min_silence_duration_ms=1200, speech_pad_ms=400),
                        condition_on_previous_text=False,
                    )
                    segments = list(segments_iter)
                else:
                    raise

            kept_texts: List[str] = []
            for seg in segments:
                nsp = float(getattr(seg, "no_speech_prob", 0.0) or 0.0)
                stxt = seg.text.strip()
                if not stxt or nsp > 0.75 or stxt.lower() in _WHISPER_HALLUCINATIONS:
                    continue
                kept_texts.append(stxt)
            transcript = " ".join(kept_texts).strip()
            fast_action = self._match_fast_path(transcript)

            return VoiceResult(
                transcript=transcript,
                fast_path_action=fast_action,
                language=info.language if info else "en",
                confidence=float(info.language_probability) if info else 0.0,
                processing_ms=int((time.perf_counter() - start) * 1000),
            )
        except Exception as e:
            logger.error(f"Transcription error: {e}")
            return VoiceResult(
                transcript="",
                fast_path_action=None,
                language="en",
                confidence=0.0,
                processing_ms=int((time.perf_counter() - start) * 1000),
            )

    def _mock_transcribe(self, audio_data: np.ndarray) -> VoiceResult:
        duration = len(audio_data) / self._sample_rate
        rms = float(np.sqrt(np.mean(audio_data.astype(np.float32) ** 2))) if len(audio_data) else 0.0
        if duration > 1.0 and rms >= self._silence_threshold:
            transcript = "show me top selling products"
            return VoiceResult(
                transcript=transcript,
                fast_path_action=self._match_fast_path(transcript),
                language="en",
                confidence=0.9,
                processing_ms=50,
            )
        return VoiceResult(transcript="", fast_path_action=None, language="en", confidence=0.0, processing_ms=5)

    def _match_fast_path(self, transcript: str) -> Optional[str]:
        text = re.sub(r"[.?!,।\"']+$", "", transcript.lower().strip()).strip()
        if not text:
            return None

        for pattern, action in self.FAST_PATH_PATTERNS.items():
            if re.match(pattern, text):
                return action
        for pattern, action in self.HINDI_FAST_PATHS.items():
            if re.match(pattern, text):
                return action
        return None

    def process_stream_chunk(
        self,
        audio_chunk: bytes,
        language: str = "auto",
        on_partial: Optional[Callable[[str], None]] = None,
    ) -> Optional[VoiceResult]:
        if not audio_chunk:
            return None

        chunk_array = np.frombuffer(audio_chunk, dtype=np.int16).astype(np.float32) / 32768.0
        if chunk_array.size == 0:
            return None

        rms = float(np.sqrt(np.mean(chunk_array ** 2)))
        is_silence = rms < self._silence_threshold

        if not is_silence:
            self._audio_buffer.append(chunk_array)
            self._silence_chunks = 0
        else:
            self._silence_chunks += 1

        if self._audio_buffer and self._silence_chunks >= 3:
            full_audio = np.concatenate(self._audio_buffer)
            self._audio_buffer = []
            self._silence_chunks = 0
            if len(full_audio) > self._sample_rate * 0.5:
                return self.transcribe_audio(full_audio, language)

        return None

    def start_listening(self) -> None:
        self._is_listening = True
        self._audio_buffer = []
        self._silence_chunks = 0
        self._load_model()

    def stop_listening(self) -> None:
        self._is_listening = False
        self._audio_buffer = []
        self._silence_chunks = 0

    def is_listening(self) -> bool:
        return self._is_listening

    def get_supported_languages(self) -> List[str]:
        return ["en", "hi", "auto"]


def create_voice_skill(
    model_size: str = "base",
    device: str = "auto",
    compute_type: str = "int8",
) -> VoiceCommandSkill:
    return VoiceCommandSkill(model_size, device, compute_type)
