"""plan_json fallback order: Groq, then Gemini, then local Ollama; personal-data files never reach a cloud model."""

import io
import json
import urllib.error
import urllib.request

import pytest

from ciara.config import settings
from ciara.llm import router


@pytest.fixture
def net(monkeypatch):
    """Fake network: Groq is down, every other host answers. Records the hosts called."""
    hosts: list[str] = []

    def urlopen(req, timeout=None):
        hosts.append(req.full_url)
        if "groq" in req.full_url:
            raise urllib.error.URLError("down")
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": '{"action": "sql"}'}}]}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(settings, "llm_provider", "groq")
    monkeypatch.setattr(settings, "planner_enabled", True)
    monkeypatch.setattr(settings, "groq_api_key", "g")
    monkeypatch.setattr(settings, "google_api_key", "k")
    return hosts


def test_groq_down_falls_back_to_gemini(net):
    obj, env = router.plan_json("s", "u", {})
    assert obj == {"action": "sql"} and env["provider"] == "gemini" and env["model"] == settings.model_plan_fallback
    assert env["fallback_from"] == ["groq: URLError"]


def test_no_cloud_never_calls_gemini_or_groq(net):
    _, env = router.plan_json("s", "u", {}, allow_cloud=False)
    assert env["provider"] == "ollama"
    assert not any("groq" in h or "googleapis" in h for h in net)
