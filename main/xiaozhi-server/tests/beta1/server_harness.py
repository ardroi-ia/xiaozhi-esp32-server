"""Start the real OTA HTTP server and WebSocket server with simulated modules."""
from __future__ import annotations

import asyncio
import os
import socket
from copy import deepcopy
from pathlib import Path

import yaml

from config.config_loader import merge_configs, read_config
from core.http_server import SimpleHttpServer
from core.websocket_server import WebSocketServer
from tests.beta1.simulated_providers import (
    SimulatedASR,
    SimulatedLLM,
    SimulatedTTS,
    SimulatedVAD,
)

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_CONFIG = ROOT / "config.beta1-waveshare-31261.example.yaml"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def load_beta1_config(ws_port: int, http_port: int) -> dict:
    default = read_config(str(ROOT / "config.yaml"))
    overlay = yaml.safe_load(EXAMPLE_CONFIG.read_text(encoding="utf-8")) or {}
    config = merge_configs(default, overlay)
    config["server"]["ip"] = "127.0.0.1"
    config["server"]["port"] = ws_port
    config["server"]["http_port"] = http_port
    config["server"]["websocket"] = f"ws://127.0.0.1:{ws_port}/xiaozhi/v1/"
    config["server"]["auth_key"] = "beta1-test-auth-not-a-secret"
    config["server"]["auth"] = {"enabled": False, "allowed_devices": []}
    config["selected_module"]["VAD"] = "SimulatedVAD"
    config["selected_module"]["ASR"] = "SimulatedASR"
    config["selected_module"]["LLM"] = "SimulatedLLM"
    config["selected_module"]["TTS"] = "SimulatedTTS"
    config["selected_module"]["Memory"] = "nomem"
    config["selected_module"]["Intent"] = "nointent"
    config.setdefault("VAD", {})["SimulatedVAD"] = {"type": "simulated"}
    config.setdefault("ASR", {})["SimulatedASR"] = {
        "type": "simulated",
        "output_dir": "tmp/",
    }
    config.setdefault("LLM", {})["SimulatedLLM"] = {"type": "simulated"}
    config.setdefault("TTS", {})["SimulatedTTS"] = {
        "type": "simulated",
        "output_dir": "tmp/",
    }
    config["read_config_from_api"] = False
    config["enable_greeting"] = False
    return config


def install_simulated_factories(monkeypatch=None):
    """Replace module factories with simulated doubles. monkeypatch is optional."""

    def _vad(class_name, *args, **kwargs):
        return SimulatedVAD(*(args[:1] or ({},)))

    def _asr(config):
        return SimulatedASR({"output_dir": "tmp/"}, True)

    def _llm(class_name, *args, **kwargs):
        return SimulatedLLM(*(args[:1] or ({},)))

    def _tts(config):
        return SimulatedTTS(config.get("TTS", {}).get("SimulatedTTS", {}), True)

    targets = []
    import core.websocket_server as ws_mod
    import core.connection as conn_mod
    import core.utils.modules_initialize as init_mod

    patches = [
        (ws_mod, "initialize_modules", _simulated_initialize_modules),
        (conn_mod, "initialize_tts", lambda config: SimulatedTTS({}, True)),
        (conn_mod, "initialize_asr", lambda config: SimulatedASR({"output_dir": "tmp/"}, True)),
        (init_mod, "initialize_tts", lambda config: SimulatedTTS({}, True)),
        (init_mod, "initialize_asr", lambda config: SimulatedASR({"output_dir": "tmp/"}, True)),
    ]
    if monkeypatch is not None:
        for obj, name, value in patches:
            monkeypatch.setattr(obj, name, value)
    else:
        for obj, name, value in patches:
            setattr(obj, name, value)
    return patches


def _simulated_initialize_modules(
    logger,
    config,
    init_vad=False,
    init_asr=False,
    init_llm=False,
    init_tts=False,
    init_memory=False,
    init_intent=False,
):
    from core.utils.modules_initialize import initialize_modules as real_init

    modules = {}
    if init_vad:
        modules["vad"] = SimulatedVAD({})
    if init_asr:
        modules["asr"] = SimulatedASR({"output_dir": "tmp/"}, True)
    if init_llm:
        modules["llm"] = SimulatedLLM({})
    if init_tts:
        modules["tts"] = SimulatedTTS({}, True)
    if init_memory or init_intent:
        real = real_init(
            logger,
            config,
            False,
            False,
            False,
            False,
            init_memory,
            init_intent,
        )
        modules.update(real)
    return modules


class Beta1Servers:
    def __init__(self):
        self.ws_port = _free_port()
        self.http_port = _free_port()
        self.config = load_beta1_config(self.ws_port, self.http_port)
        self.http_task = None
        self.ws_task = None

    @property
    def ota_url(self) -> str:
        return f"http://127.0.0.1:{self.http_port}/xiaozhi/ota/"

    @property
    def websocket_url(self) -> str:
        return self.config["server"]["websocket"]

    async def start(self):
        os.makedirs("tmp", exist_ok=True)
        os.makedirs("data", exist_ok=True)
        from config.logger import setup_logging
        from core.utils.cache.manager import cache_manager, CacheType

        cache_manager.set(CacheType.CONFIG, "main_config", self.config)
        setup_logging(self.config)
        http = SimpleHttpServer(self.config)
        ws = WebSocketServer(self.config)
        self.http_task = asyncio.create_task(http.start())
        self.ws_task = asyncio.create_task(ws.start())
        await _wait_port("127.0.0.1", self.http_port)
        await _wait_port("127.0.0.1", self.ws_port)

    async def stop(self):
        for task in (self.http_task, self.ws_task):
            if task:
                task.cancel()
        await real_sleep(0.05)


async def real_sleep(seconds: float, result=None):
    """Sleep even if a parent conftest replaced asyncio.sleep with a no-op."""
    loop = asyncio.get_running_loop()
    fut = loop.create_future()
    if seconds <= 0:
        loop.call_soon(fut.set_result, result)
    else:
        loop.call_later(seconds, fut.set_result, result)
    return await fut


async def _wait_port(host: str, port: int, timeout: float = 5.0):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        try:
            reader, writer = await asyncio.open_connection(host, port)
            writer.close()
            await writer.wait_closed()
            return
        except OSError:
            await real_sleep(0.05)
    raise TimeoutError(f"server did not listen on {host}:{port}")
