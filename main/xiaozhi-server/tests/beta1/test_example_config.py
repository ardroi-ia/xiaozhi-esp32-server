"""Example overlays stay secret-free and off heavy local models."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
LOOPBACK = ROOT / "config.beta1-waveshare-31261.example.yaml"
LAN = ROOT / "config.beta1-waveshare-31261.lan.example.yaml"


def _assert_common(data, path: Path):
    selected = data["selected_module"]
    assert selected["ASR"] == "GroqASR"
    assert selected["TTS"] != "EdgeTTS"
    assert selected["ASR"] != "FunASR"
    dumped = path.read_text(encoding="utf-8").lower()
    for needle in ("sk-", "api_key: sk", "bearer ", "ghp_"):
        assert needle not in dumped
    assert data["ASR"]["GroqASR"]["api_key"] == ""
    assert data["ASR"]["GroqASR"]["model_name"] == "whisper-large-v3-turbo"
    assert data["ASR"]["GroqASR"]["language"] == "es"
    assert data["ASR"]["OpenaiASR"]["api_key"] == ""
    assert data["ASR"]["OpenaiASR"]["languages"] == ["es"]
    assert data["LLM"]["OpenAILLM"]["api_key"] == ""
    assert data["LLM"]["OpenAILLM"]["model_name"] == ""
    assert data["TTS"]["OpenAITTS"]["api_key"] == ""
    assert "español" in data["prompt"].lower() or "espanol" in data["prompt"].lower()
    assert data["server"]["port"] == 8000
    assert data["server"]["http_port"] == 8003


def test_loopback_example_config():
    data = yaml.safe_load(LOOPBACK.read_text(encoding="utf-8"))
    _assert_common(data, LOOPBACK)
    assert data["server"]["ip"] == "127.0.0.1"
    assert data["server"]["websocket"] == "ws://127.0.0.1:8000/xiaozhi/v1/"


def test_lan_example_config_binds_and_advertises_same_private_host():
    data = yaml.safe_load(LAN.read_text(encoding="utf-8"))
    _assert_common(data, LAN)
    host = data["server"]["ip"]
    assert host == "192.168.1.10"
    assert host != "127.0.0.1"
    assert host != "0.0.0.0"
    assert data["server"]["websocket"] == f"ws://{host}:8000/xiaozhi/v1/"
    assert data["server"]["vision_explain"] == f"http://{host}:8003/mcp/vision/explain"
