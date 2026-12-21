"""
Voice Command Skill - Low-latency voice input with Faster-Whisper STT
and fast regex intent matching for instant commands.
"""

import importlib.util
import logging
import os
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

import numpy as np

logger = logging.getLogger(__name__)


def _resolve_whisper_root() -> str:
    """Resolve offline Whisper model root across packaged exe, PyInstaller, env override, and dev tree."""
    env_dir = os.getenv("DUKAAN_WHISPER_DIR", "").strip()
    if env_dir:
        return env_dir
    import sys
    candidates = [
        Path(sys.executable).resolve().parent / "models" / "whisper",
    ]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "models" / "whisper")
    candidates.append(Path(__file__).resolve().parent.parent / "models" / "whisper")
    for cand in candidates:
        if cand.exists():
            return str(cand)
    return str(candidates[0])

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
    error_code: Optional[str] = None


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
        download_root: Optional[str] = None,
    ):
        self.model_size = model_size or os.getenv("DUKAAN_WHISPER_MODEL", "small")
        self.device = device
        self.compute_type = compute_type
        self.download_root = download_root or _resolve_whisper_root()
        self._model = None
        self._load_lock = threading.Lock()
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
        # Requests run in worker threads; two at once must not load the model twice.
        with self._load_lock:
            self._load_model_locked(force_cpu)

    def _load_model_locked(self, force_cpu: bool) -> None:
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
                        # An offline shop never starts a large download by pressing the mic.
                        local_files_only=True,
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
            logger.error("Speech recognition is not available; nothing was transcribed.")
            return VoiceResult(transcript="", processing_ms=int((time.perf_counter() - start) * 1000), error_code="speech_model_missing")

        try:
            audio_data = pcm

            whisper_prompt = (
                "Dukaan Sarthi retail business & hands-free voice command in Hindi, Hinglish, or English: "
                "billing kholo, khata dikhao, dashboard kholo, data sources kholo, settings kholo, "
                "neeche scroll karo, upar jao, pdf export karo, excel nikalo, "
                "Sharma ji ke 500 udhaar likh do, Verma ji ke 250 jama kar do, "
                "pichle mahine ki sales, agle mahine kya bikega, sabse kam bikne wala product, "
                "sabse zyada bikne wala item, top 5 products batao, sabse mehenga, sabse sasta, "
                "kam stock, udhaar, overdue payment, total sales, least selling product, most expensive, forecast, GST."
            )
            try:
                segments, info = self._model.transcribe(
                    audio_data,
                    language=None if language == "auto" else language,
                    initial_prompt=whisper_prompt,
                    vad_filter=True,
                    vad_parameters=dict(threshold=0.35, min_speech_duration_ms=120, min_silence_duration_ms=1200, speech_pad_ms=600),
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

            # Spoken Hindi/Hinglish is often misclassified by Whisper 'auto' as Urdu ('ur', Arabic script).
            # Re-transcribe with language='hi' whenever Urdu/Arabic script appears under 'auto'.
            detected_lang = getattr(info, "language", "") if info else ""
            if language == "auto" and (
                detected_lang in ("ur", "ar", "fa", "pa", "sd")
                or bool(re.search(r"[\u0600-\u06FF]", transcript))
            ):
                hi_segs, hi_info = self._model.transcribe(
                    audio_data,
                    language="hi",
                    initial_prompt=whisper_prompt,
                    vad_filter=True,
                    vad_parameters=dict(threshold=0.35, min_speech_duration_ms=120, min_silence_duration_ms=1200, speech_pad_ms=600),
                    condition_on_previous_text=False,
                )
                hi_kept: List[str] = []
                for seg in list(hi_segs):
                    nsp = float(getattr(seg, "no_speech_prob", 0.0) or 0.0)
                    stxt = seg.text.strip()
                    if not stxt or nsp > 0.75 or stxt.lower() in _WHISPER_HALLUCINATIONS:
                        continue
                    hi_kept.append(stxt)
                if hi_kept:
                    transcript = " ".join(hi_kept).strip()
                    info = hi_info

            transcript = self._clean_whisper_hinglish(transcript)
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

    def spot_wake_word(self, audio_data: np.ndarray) -> VoiceResult:
        """
        Ultra-low-latency (~150-300ms) local wake-word transcription for 'Sarthi':
        skips language auto-detect, skips Silero VAD (caller already RMS-gated), and uses greedy beam_size=1.
        """
        start = time.perf_counter()
        if audio_data is None or audio_data.size == 0:
            return VoiceResult(transcript="", fast_path_action=None, language="en", confidence=0.0, processing_ms=0)
        pcm = audio_data.astype(np.float32) if audio_data.dtype != np.float32 else audio_data
        if len(pcm.shape) > 1:
            pcm = pcm.mean(axis=1)
        rms = float(np.sqrt(np.mean(pcm ** 2)))
        if rms < self._silence_threshold:
            return VoiceResult(transcript="", fast_path_action=None, language="en", confidence=0.0, processing_ms=0)

        if WHISPER_AVAILABLE and self._model is None:
            self._load_model()
        if not WHISPER_AVAILABLE or self._model is None:
            return VoiceResult(transcript="", fast_path_action=None, language="en", confidence=0.0, processing_ms=0)

        try:
            segs, _ = self._model.transcribe(
                pcm,
                language="en",
                beam_size=1,
                best_of=1,
                without_timestamps=True,
                vad_filter=False,
                condition_on_previous_text=False,
                initial_prompt="Sarthi, Saarthi, Sarti, Saathi, confirm kar do, billing kholo, top 5 products",
            )
            texts = [s.text.strip() for s in list(segs) if s.text.strip() and float(getattr(s, "no_speech_prob", 0.0) or 0.0) <= 0.78]
            transcript = self._clean_whisper_hinglish(" ".join(texts).strip())
            return VoiceResult(
                transcript=transcript,
                fast_path_action=None,
                language="en",
                confidence=0.9,
                processing_ms=int((time.perf_counter() - start) * 1000),
            )
        except Exception:
            return self.transcribe_audio(pcm, language="en")

    @staticmethod
    def _clean_whisper_hinglish(text: str) -> str:
        """Fix frequent Faster-Whisper phonetic glitches for Hinglish speech without altering semantics."""
        if not text:
            return text
        out = re.sub(r"\b(?:to|top)\s+of\s+(\d+)\b", r"top \1", text, flags=re.IGNORECASE)
        out = re.sub(r"\b(?:dhikharo|dikharo|dikaro|dikao)\b", "dikhao", out, flags=re.IGNORECASE)
        out = re.sub(r"\b(?:batau|btau)\b", "batao", out, flags=re.IGNORECASE)
        out = re.sub(r"\b(?:kolo|kulu|khulo)\b", "kholo", out, flags=re.IGNORECASE)
        out = re.sub(r"\b(?:liktu|likhdu)\b", "likh do", out, flags=re.IGNORECASE)
        # If Whisper clipped initial "top" before a small count ("5 products batao" -> "top 5 products batao"), restore it safely
        if not re.search(r"\b(kam|least|low|lowest|sasta|mehenga|stock|due|udhaar)\b", out, flags=re.IGNORECASE):
            m_top = re.match(r"^(?:show\s+|give\s+me\s+)?(\d{1,2})\s+(products?|items?|cheez(?:en)?|saaman)\b", out.strip(), flags=re.IGNORECASE)
            if m_top and int(m_top.group(1)) <= 20:
                out = f"top {out.strip()}"
        return out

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
