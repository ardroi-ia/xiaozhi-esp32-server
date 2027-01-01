"""Simulated VAD / ASR / LLM / TTS doubles for Beta 1 protocol tests.

These are not real providers. They never download weights, never call
external APIs, and never read credentials. Tests patch the server factories
to return these doubles.
"""
from __future__ import annotations

import asyncio
import queue
import threading
from typing import List, Optional, Tuple

from core.providers.asr.base import ASRProviderBase
from core.providers.asr.dto.dto import InterfaceType as ASRInterfaceType
from core.providers.llm.base import LLMProviderBase
from core.providers.tts.dto.dto import ContentType, SentenceType
from core.providers.vad.base import VADProviderBase
from core.handle.sendAudioHandle import send_tts_message

SIMULATED_TRANSCRIPT = "hola desde la prueba simulada"
SIMULATED_TTS_TEXT = "respuesta simulada en espanol"
SIMULATED_AUDIO_FRAME = b"SIMULATED_TTS_FRAME"


class SimulatedVAD(VADProviderBase):
    """Marks every non-empty PCM frame as voice. Double, not Silero."""

    def __init__(self, config=None):
        self.config = config or {}

    def is_vad(self, conn, data) -> bool:
        return bool(data)


class SimulatedASR(ASRProviderBase):
    """Returns a fixed Spanish transcript. Double, not FunASR or a paid API."""

    def __init__(self, config=None, delete_audio_file=True):
        super().__init__()
        self.interface_type = ASRInterfaceType.NON_STREAM
        self.output_dir = (config or {}).get("output_dir", "tmp/")
        self.delete_audio_file = delete_audio_file
        self.calls = 0

    def requires_file(self) -> bool:
        return False

    async def speech_to_text(
        self, opus_data: List[bytes], session_id: str, artifacts=None
    ) -> Tuple[Optional[str], Optional[str]]:
        self.calls += 1
        return SIMULATED_TRANSCRIPT, None


class SimulatedLLM(LLMProviderBase):
    """Yields a fixed Spanish reply. Double, not a billed chat API."""

    def __init__(self, config=None):
        self.config = config or {}

    def response(self, session_id, dialogue, **kwargs):
        yield SIMULATED_TTS_TEXT


class SimulatedTTS:
    """Emits Xiaozhi TTS JSON events plus one fake audio frame. Double, not EdgeTTS."""

    def __init__(self, config=None, delete_audio_file=True):
        self.conn = None
        self.tts_text_queue = queue.Queue()
        self.tts_audio_queue = queue.Queue()
        self.tts_audio_first_sentence = True
        self._sentence_text_map = {}
        self._stop = threading.Event()
        self._thread = None

    async def close(self):
        self._stop.set()

    def ensure_encoder(self):
        return None

    def store_tts_text(self, sentence_id, text):
        if sentence_id and text:
            self._sentence_text_map[sentence_id] = text

    def tts_one_sentence(
        self, conn, content_type, content_detail=None, content_file=None, sentence_id=None
    ):
        from core.providers.tts.dto.dto import TTSMessageDTO

        sid = sentence_id or getattr(conn, "sentence_id", None) or "simulated"
        self.tts_text_queue.put(
            TTSMessageDTO(
                sentence_id=sid,
                sentence_type=SentenceType.MIDDLE,
                content_type=content_type,
                content_detail=content_detail,
                content_file=content_file,
            )
        )

    async def open_audio_channels(self, conn):
        self.conn = conn
        self._thread = threading.Thread(target=self._drain_loop, daemon=True)
        self._thread.start()

    def _drain_loop(self):
        while not self.conn.stop_event.is_set():
            try:
                message = self.tts_text_queue.get(timeout=0.2)
            except queue.Empty:
                continue
            fut = asyncio.run_coroutine_threadsafe(
                self._handle_message(message), self.conn.loop
            )
            try:
                fut.result(timeout=5)
            except Exception:
                continue

    async def _handle_message(self, message):
        conn = self.conn
        if message.sentence_type == SentenceType.FIRST:
            await send_tts_message(conn, "start", None, message.sentence_id)
            return
        if message.content_type == ContentType.TEXT and message.content_detail:
            await send_tts_message(
                conn, "sentence_start", message.content_detail, message.sentence_id
            )
            await conn.websocket.send(SIMULATED_AUDIO_FRAME)
            return
        if message.sentence_type == SentenceType.LAST:
            await send_tts_message(conn, "stop", None, message.sentence_id)
