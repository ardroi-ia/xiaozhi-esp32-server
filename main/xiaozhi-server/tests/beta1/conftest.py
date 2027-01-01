"""Beta 1 tests: simulated providers, optional outbound network block."""
from __future__ import annotations

import os
import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# config.logger.setup_logging() reads data/.config.yaml at import time.
_data = ROOT / "data"
_data.mkdir(exist_ok=True)
_cfg = _data / ".config.yaml"
if not _cfg.exists():
    _cfg.write_text("{}\n", encoding="utf-8")


def pytest_configure(config):
    if os.environ.get("BETA1_BLOCK_EXTERNAL_NET") != "1":
        return
    original = socket.create_connection

    def _guarded(address, *args, **kwargs):
        host = address[0]
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise OSError(f"BETA1_BLOCK_EXTERNAL_NET: refused connection to {host}")
        return original(address, *args, **kwargs)

    socket.create_connection = _guarded  # type: ignore[assignment]


@pytest.fixture
def beta1_monkeypatch(monkeypatch):
    from tests.beta1.server_harness import install_simulated_factories

    from tests.beta1.server_harness import real_sleep

    monkeypatch.setattr("config.settings.check_config_file", lambda: None)
    monkeypatch.setattr("config.logger.check_config_file", lambda: None)
    # Parent tests/conftest.py replaces asyncio.sleep with a no-op, which
    # busy-loops SimpleHttpServer's hourly keep-alive.
    monkeypatch.setattr("asyncio.sleep", real_sleep)
    install_simulated_factories(monkeypatch)
    return monkeypatch
