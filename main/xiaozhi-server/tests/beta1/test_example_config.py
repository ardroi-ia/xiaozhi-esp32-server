"""Example overlay stays local, secret-free, and off heavy local models."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "config.beta1-waveshare-31261.example.yaml"


def test_example_config_bind_route_and_no_secrets():
    data = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    server = data["server"]
    assert server["ip"] == "127.0.0.1"
    assert server["port"] == 8000
    assert server["http_port"] == 8003
    assert server["websocket"] == "ws://127.0.0.1:8000/xiaozhi/v1/"
    selected = data["selected_module"]
    assert selected["ASR"] == "ASR_PENDING"
    assert selected["TTS"] != "EdgeTTS"
    assert selected["ASR"] != "FunASR"
    dumped = EXAMPLE.read_text(encoding="utf-8").lower()
    for needle in ("sk-", "api_key: sk", "bearer ", "ghp_"):
        assert needle not in dumped
    assert data["ASR"]["OpenaiASR"]["api_key"] == ""
    assert data["ASR"]["GroqASR"]["api_key"] == ""
    assert data["LLM"]["OpenAILLM"]["api_key"] == ""
    assert data["TTS"]["OpenAITTS"]["api_key"] == ""
    assert data["ASR"]["OpenaiASR"]["languages"] == ["es"]
    assert data["ASR"]["GroqASR"]["language"] == "es"
    assert "español" in data["prompt"].lower() or "espanol" in data["prompt"].lower()
