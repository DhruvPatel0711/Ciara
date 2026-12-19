"""plan_json fallback order: Groq, then Gemini, then local Ollama; personal-data files never reach a cloud model."""

import http.client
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


def test_a_dropped_connection_moves_on_and_a_quick_call_never_waits_for_the_local_model(net, monkeypatch):
    def dropped(req, timeout=None):
        net.append(req.full_url)
        raise http.client.RemoteDisconnected("closed")
    monkeypatch.setattr(urllib.request, "urlopen", dropped)
    with pytest.raises(router.PlannerUnavailable):
        router.plan_json("s", "u", {}, quick=True)
    assert len(net) == 2 and not any("11434" in h for h in net)


def test_a_short_rate_limit_is_waited_out_and_a_long_one_is_not(net, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    for wait, provider in (("3", "groq"), ("600", "gemini")):
        net.clear()

        def limited(req, timeout=None):
            net.append(req.full_url)
            if len(net) == 1:
                raise urllib.error.HTTPError(req.full_url, 429, "slow down", {"retry-after": wait}, None)
            return io.BytesIO(json.dumps({"choices": [{"message": {"content": "{}"}}]}).encode())
        monkeypatch.setattr(urllib.request, "urlopen", limited)
        assert router.plan_json("s", "u", {})[1]["provider"] == provider


def test_a_half_minute_limit_is_waited_out_before_the_local_model(net, monkeypatch):
    """Both clouds are out; Groq is free again in 20 s, which is sooner and better than the local model."""
    slept = []
    monkeypatch.setattr("time.sleep", slept.append)

    def limited(req, timeout=None):
        net.append(req.full_url)
        if len(net) <= 2:
            raise urllib.error.HTTPError(req.full_url, 429, "slow down", {"retry-after": "20"} if "groq" in req.full_url else {}, None)
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": "{}"}}]}).encode())
    monkeypatch.setattr(urllib.request, "urlopen", limited)
    assert router.plan_json("s", "u", {})[1]["provider"] == "groq" and 15 < slept[0] <= 20
    assert ["groq" in h for h in net] == [True, False, True]


def test_no_cloud_never_calls_gemini_or_groq(net):
    _, env = router.plan_json("s", "u", {}, allow_cloud=False)
    assert env["provider"] == "ollama"
    assert not any("groq" in h or "googleapis" in h for h in net)
