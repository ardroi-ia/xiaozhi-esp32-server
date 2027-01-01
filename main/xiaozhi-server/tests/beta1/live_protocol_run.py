#!/usr/bin/env python3
"""Live Beta 1 protocol run against the real OTA and WebSocket servers.

Uses simulated providers (doubles). Prints the three proof transcripts.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import aiohttp
import websockets

from tests.beta1.server_harness import (
    Beta1Servers,
    install_simulated_factories,
    real_sleep,
)
from tests.beta1.simulated_providers import (
    SIMULATED_AUDIO_FRAME,
    SIMULATED_TRANSCRIPT,
    SIMULATED_TTS_TEXT,
)

DEVICE_ID = "11:22:33:44:55:66"
CLIENT_ID = "beta1-live-client"


async def main() -> int:
    data_dir = ROOT / "data"
    data_dir.mkdir(exist_ok=True)
    cfg = data_dir / ".config.yaml"
    if not cfg.exists():
        cfg.write_text("{}\n", encoding="utf-8")

    install_simulated_factories()
    import asyncio as _asyncio
    from config import settings as _settings

    _settings.check_config_file = lambda: None
    servers = Beta1Servers()
    await servers.start()
    print("LIVE_SERVER_OTA", servers.ota_url)
    print("LIVE_SERVER_WS", servers.websocket_url)
    print("DOUBLES SimulatedVAD SimulatedASR SimulatedLLM SimulatedTTS")
    try:
        headers = {
            "device-id": DEVICE_ID,
            "client-id": CLIENT_ID,
            "device-version": "2.6.1",
        }
        body = {
            "application": {"version": "2.6.1"},
            "board": {"type": "esp32-s3-touch-amold-1.75", "sku": "31261"},
        }
        async with aiohttp.ClientSession() as session:
            async with session.post(servers.ota_url, json=body, headers=headers) as resp:
                text = await resp.text()
                print("OTA_STATUS", resp.status)
                print("OTA_BODY", text)
                payload = json.loads(text)
        assert payload["websocket"]["url"] == servers.websocket_url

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
        events = []
        async with websockets.connect(
            servers.websocket_url,
            additional_headers={"device-id": DEVICE_ID, "client-id": CLIENT_ID},
        ) as ws:
            await ws.send(json.dumps(hello))
            hello_raw = await asyncio.wait_for(ws.recv(), timeout=5)
            print("HELLO_REPLY", hello_raw)
            hello_reply = json.loads(hello_raw)
            assert hello_reply["type"] == "hello"
            await real_sleep(1.0)
            await ws.send(
                json.dumps({"type": "listen", "state": "start", "mode": "manual"})
            )
            await ws.send(b"\x00\x00" * 960)
            await real_sleep(0.4)
            await ws.send(json.dumps({"type": "listen", "state": "stop"}))
            deadline = asyncio.get_running_loop().time() + 8
            while asyncio.get_running_loop().time() < deadline:
                try:
                    msg = await asyncio.wait_for(ws.recv(), timeout=1)
                except asyncio.TimeoutError:
                    continue
                if isinstance(msg, bytes):
                    print("WS_BINARY", msg)
                    events.append(("binary", msg))
                    continue
                print("WS_TEXT", msg)
                data = json.loads(msg)
                events.append(data)
                if data.get("type") == "tts" and data.get("state") == "stop":
                    break
            await ws.close()
            print("WS_CLOSE", ws.close_code)
            assert ws.close_code == 1000

        types = []
        for item in events:
            if isinstance(item, tuple):
                types.append("binary")
            else:
                types.append(f"{item.get('type')}:{item.get('state') or item.get('text')}")
        print("EVENT_ORDER", types)
        assert any(
            isinstance(e, dict) and e.get("type") == "stt" for e in events
        ), events
        assert any(
            isinstance(e, dict)
            and e.get("type") == "tts"
            and e.get("state") == "start"
            for e in events
        )
        assert any(e == ("binary", SIMULATED_AUDIO_FRAME) for e in events)
        assert any(
            isinstance(e, dict) and e.get("type") == "tts" and e.get("state") == "stop"
            for e in events
        )
        print("LIVE_OK", SIMULATED_TRANSCRIPT, SIMULATED_TTS_TEXT)
        return 0
    finally:
        await servers.stop()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
