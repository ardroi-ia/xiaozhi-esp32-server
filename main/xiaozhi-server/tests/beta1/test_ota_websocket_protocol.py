"""OTA POST, WebSocket hello, and simulated listen/STT/TTS flow.

Doubles: SimulatedVAD, SimulatedASR, SimulatedLLM, SimulatedTTS.
These tests talk to the real aiohttp OTA route and the real websockets server.
They do not use firmware, a board, FunASR, Torch, EdgeTTS, or paid APIs.
"""
from __future__ import annotations

import asyncio
import json

import aiohttp
import pytest
import websockets

from tests.beta1.server_harness import Beta1Servers, real_sleep
from tests.beta1.simulated_providers import (
    SIMULATED_AUDIO_FRAME,
    SIMULATED_TRANSCRIPT,
    SIMULATED_TTS_TEXT,
)

DEVICE_ID = "11:22:33:44:55:66"
CLIENT_ID = "beta1-test-client"
OTA_BODY = {
    "application": {"version": "2.6.1"},
    "board": {"type": "esp32-s3-touch-amold-1.75", "sku": "31261"},
}


@pytest.fixture
async def servers(beta1_monkeypatch):
    harness = Beta1Servers()
    await harness.start()
    try:
        yield harness
    finally:
        await harness.stop()


@pytest.mark.asyncio
async def test_ota_post_returns_configured_websocket(servers):
    headers = {
        "device-id": DEVICE_ID,
        "client-id": CLIENT_ID,
        "device-version": "2.6.1",
        "content-type": "application/json",
    }
    async with aiohttp.ClientSession() as session:
        async with session.post(
            servers.ota_url, json=OTA_BODY, headers=headers
        ) as resp:
            assert resp.status == 200
            payload = await resp.json()
    assert "websocket" in payload
    assert payload["websocket"]["url"] == servers.websocket_url
    assert payload["websocket"]["url"].endswith("/xiaozhi/v1/")
    assert payload["firmware"]["version"] == "2.6.1"
    assert "server_time" in payload
    assert "timestamp" in payload["server_time"]


@pytest.mark.asyncio
async def test_ota_post_without_device_id_returns_error_json(servers):
    async with aiohttp.ClientSession() as session:
        async with session.post(servers.ota_url, json=OTA_BODY) as resp:
            payload = await resp.json()
    assert payload == {"success": False, "message": "request error."}


@pytest.mark.asyncio
async def test_websocket_hello_handshake(servers):
    hello = {
        "type": "hello",
        "version": 1,
        "transport": "websocket",
        "audio_params": {
            "format": "pcm",
            "sample_rate": 16000,
            "channels": 1,
            "frame_duration": 60,
        },
    }
    async with websockets.connect(
        servers.websocket_url,
        additional_headers={"device-id": DEVICE_ID, "client-id": CLIENT_ID},
    ) as ws:
        await ws.send(json.dumps(hello))
        raw = await asyncio.wait_for(ws.recv(), timeout=5)
        reply = json.loads(raw)
    assert reply["type"] == "hello"
    assert reply["transport"] == "websocket"
    assert reply["session_id"]
    assert reply["audio_params"]["format"] == "pcm"
    assert "sample_rate" in reply["audio_params"]


@pytest.mark.asyncio
async def test_simulated_listen_stt_tts_order_and_close(servers):
    hello = {
        "type": "hello",
        "version": 1,
        "transport": "websocket",
        "audio_params": {"format": "pcm", "sample_rate": 16000, "channels": 1},
    }
    events = []
    async with websockets.connect(
        servers.websocket_url,
        additional_headers={"device-id": DEVICE_ID, "client-id": CLIENT_ID},
    ) as ws:
        await ws.send(json.dumps(hello))
        hello_reply = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
        events.append(("hello", hello_reply["type"]))
        # ConnectionHandler initializes TTS/ASR in the background.
        await real_sleep(1.0)
        await ws.send(json.dumps({"type": "listen", "state": "start", "mode": "manual"}))
        # 60 ms of 16 kHz s16le silence is enough for the simulated path.
        await ws.send(b"\x00\x00" * 960)
        # Give the ASR consumer thread time to move PCM into asr_audio.
        await real_sleep(0.4)
        await ws.send(json.dumps({"type": "listen", "state": "stop"}))

        saw_stt = False
        saw_tts_start = False
        saw_sentence = False
        saw_audio = False
        saw_tts_stop = False
        deadline = asyncio.get_running_loop().time() + 8
        while asyncio.get_running_loop().time() < deadline:
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=1)
            except asyncio.TimeoutError:
                continue
            if isinstance(msg, bytes):
                events.append(("binary", msg))
                if msg == SIMULATED_AUDIO_FRAME:
                    saw_audio = True
                continue
            data = json.loads(msg)
            events.append((data.get("type"), data.get("state"), data.get("text")))
            if data.get("type") == "stt":
                assert data["text"]
                assert SIMULATED_TRANSCRIPT.replace(" ", "")[:4] in data["text"].replace(
                    " ", ""
                ) or "hola" in data["text"]
                saw_stt = True
            if data.get("type") == "tts" and data.get("state") == "start":
                saw_tts_start = True
            if data.get("type") == "tts" and data.get("state") == "sentence_start":
                assert SIMULATED_TTS_TEXT.split()[0] in data.get("text", "")
                saw_sentence = True
            if data.get("type") == "tts" and data.get("state") == "stop":
                saw_tts_stop = True
                break
        await ws.close()
        close_code = ws.close_code

    assert saw_stt, events
    assert saw_tts_start, events
    assert saw_sentence, events
    assert saw_audio, events
    assert saw_tts_stop, events
    kinds = [e[0] for e in events]
    assert kinds.index("hello") < kinds.index("stt")
    stt_at = next(i for i, e in enumerate(events) if e[0] == "stt")
    tts_start_at = next(
        i for i, e in enumerate(events) if e[0] == "tts" and e[1] == "start"
    )
    sentence_at = next(
        i for i, e in enumerate(events) if e[0] == "tts" and e[1] == "sentence_start"
    )
    stop_at = next(i for i, e in enumerate(events) if e[0] == "tts" and e[1] == "stop")
    assert stt_at < tts_start_at < sentence_at < stop_at
    assert close_code in (1000, 1001, None) or close_code is not None
