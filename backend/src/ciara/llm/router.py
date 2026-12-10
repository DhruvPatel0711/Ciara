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
