"""Pick a chat model per task. Personal/sensitive data must use local=True (gap_research.md §6, research 12)."""

from typing import Literal

from langchain_core.language_models import BaseChatModel

from ..config import settings

Task = Literal["plan", "narrate"]


def chat_model(task: Task, local: bool = False) -> BaseChatModel:
    if local or settings.llm_provider == "ollama":
        from langchain_ollama import ChatOllama

        name = settings.model_narrate if task == "narrate" else settings.model_local
        return ChatOllama(model=name, base_url=settings.ollama_base_url, temperature=0)
    if settings.llm_provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(model=settings.model_plan_fallback, api_key=settings.google_api_key, temperature=0)
    from langchain_groq import ChatGroq

    return ChatGroq(model=settings.model_plan, api_key=settings.groq_api_key, temperature=0)


class PlannerUnavailable(Exception):
    pass


def plan_json(system: str, user: str, schema: dict, allow_cloud: bool = True) -> tuple[dict, dict]:
    """Schema-constrained JSON from Groq, then Gemini (cloud, if allowed and keyed), else local Ollama. Temperature 0.
    Returns (object, envelope) where the envelope records what ran, for reproducibility (gap_research §6)."""
    import hashlib
    import json
    import time
    import urllib.error
    import urllib.request

    if not settings.planner_enabled:
        raise PlannerUnavailable("planner disabled")
    attempts = []
    if allow_cloud and settings.llm_provider != "ollama" and settings.groq_api_key:
        attempts.append(("groq", settings.model_plan, "https://api.groq.com/openai/v1/chat/completions", settings.groq_api_key))
    if allow_cloud and settings.llm_provider != "ollama" and settings.google_api_key:
        attempts.append(("gemini", settings.model_plan_fallback, "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", settings.google_api_key))
    attempts.append(("ollama", settings.model_local, f"{settings.ollama_base_url}/v1/chat/completions", None))
    errors = []
    for provider, model, url, key in attempts:
        body = {"model": model, "temperature": 0, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "response_format": {"type": "json_schema", "json_schema": {"name": "plan", "schema": schema, "strict": True}}}
        headers = {"Content-Type": "application/json", "User-Agent": "ciara/0.1"}  # Groq rejects urllib's default agent
        if key:
            headers["Authorization"] = f"Bearer {key}"
        t0 = time.time()
        try:
            req = urllib.request.Request(url, json.dumps(body).encode(), headers)
            with urllib.request.urlopen(req, timeout=60 if provider == "ollama" else 20) as r:
                resp = json.load(r)
            obj = json.loads(resp["choices"][0]["message"]["content"])
        except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as e:
            errors.append(f"{provider}: {type(e).__name__}")
            continue
        return obj, {"provider": provider, "model": model, "temperature": 0, "latency_s": round(time.time() - t0, 2),
                     "prompt_sha256": hashlib.sha256((system + "\n" + user).encode()).hexdigest(),
                     "usage": resp.get("usage"), "fallback_from": errors or None}
    raise PlannerUnavailable("; ".join(errors))
