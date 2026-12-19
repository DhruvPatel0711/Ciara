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


def plan_json(system: str, user: str, schema: dict, allow_cloud: bool = True, quick: bool = False) -> tuple[dict, dict]:
    """Schema-constrained JSON from Groq, then Gemini (cloud, if allowed and keyed), else local Ollama. Temperature 0.
    `quick` is for a call the answer can do without: cloud only, and a short wait.
    Returns (object, envelope) where the envelope records what ran, for reproducibility (gap_research §6)."""
    import hashlib
    import http.client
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
    if not quick:
        attempts.append(("ollama", settings.model_local, f"{settings.ollama_base_url}/v1/chat/completions", None))
    errors, again = [], None
    while attempts:
        if again and attempts[0][0] == "ollama":  # the local model takes longer than this wait and plans worse (S1 bench)
            attempts.insert(0, again[0])
            time.sleep(max(0, again[1] - time.time()))
            again = None
        provider, model, url, key = attempts.pop(0)
        body = {"model": model, "temperature": 0, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "response_format": {"type": "json_schema", "json_schema": {"name": "plan", "schema": schema, "strict": True}}}
        if provider == "ollama":
            body["max_tokens"] = 600  # a plan takes under 200; at temperature 0 a small model can repeat itself until the timeout
        headers = {"Content-Type": "application/json", "User-Agent": "ciara/0.1"}  # Groq rejects urllib's default agent
        if key:
            headers["Authorization"] = f"Bearer {key}"
        t0 = time.time()
        try:
            req = urllib.request.Request(url, json.dumps(body).encode(), headers)
            try:
                r = urllib.request.urlopen(req, timeout=60 if provider == "ollama" else 10 if quick else 20)
            except urllib.error.HTTPError as e:  # a rate limit that clears in seconds is faster to wait out than the next model
                wait = float(e.headers.get("retry-after") or 99) if e.code == 429 and not quick else 99
                if wait > 10:
                    if wait <= 30 and not any(e.startswith(provider) for e in errors):
                        again = ((provider, model, url, key), time.time() + wait)
                    raise
                time.sleep(wait)
                r = urllib.request.urlopen(req, timeout=20)
            with r:
                resp = json.load(r)
            obj = json.loads(resp["choices"][0]["message"]["content"])
        except (OSError, http.client.HTTPException, KeyError, ValueError, IndexError, TypeError) as e:  # OSError: refused, dropped, timed out, 4xx, 5xx
            errors.append(f"{provider}: {type(e).__name__}" + (f" {e.code}" if isinstance(e, urllib.error.HTTPError) else ""))
            continue
        return obj, {"provider": provider, "model": model, "temperature": 0, "latency_s": round(time.time() - t0, 2),
                     "prompt_sha256": hashlib.sha256((system + "\n" + user).encode()).hexdigest(),
                     "usage": resp.get("usage"), "fallback_from": errors or None}
    raise PlannerUnavailable("; ".join(errors))
