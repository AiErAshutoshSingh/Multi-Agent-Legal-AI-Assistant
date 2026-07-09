"""
LegalMind AI – Groq LLM Client
Centralized Groq API client with streaming support, retry logic,
LangSmith tracing, and token usage tracking.
"""

import time
from typing import AsyncGenerator, Optional

from groq import AsyncGroq
from langchain_groq import ChatGroq
from langsmith import traceable
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

# ─── Singleton Groq client ───────────────────────────────────
_groq_client: Optional[AsyncGroq] = None


def get_groq_client() -> AsyncGroq:
    """Return a cached async Groq client instance."""
    global _groq_client
    if _groq_client is None:
        _groq_client = AsyncGroq(api_key=settings.groq_api_key)
    return _groq_client


def get_langchain_llm(
    model: Optional[str] = None,
    temperature: Optional[float] = None,
    streaming: bool = True,
    max_tokens: Optional[int] = None,
) -> ChatGroq:
    """
    Return a LangChain-compatible ChatGroq LLM instance.
    Used by LangGraph agents for chain/tool execution.
    """
    return ChatGroq(
        model=model or settings.groq_primary_model,
        temperature=temperature if temperature is not None else settings.groq_temperature,
        max_tokens=max_tokens or settings.groq_max_tokens,
        groq_api_key=settings.groq_api_key,
        streaming=streaming,
    )


def get_reasoning_llm() -> ChatGroq:
    """Return the DeepSeek reasoning model for complex legal analysis."""
    return get_langchain_llm(
        model=settings.groq_reasoning_model,
        temperature=0.0,
        streaming=False,
    )


@retry(
    retry=retry_if_exception_type(Exception),
    wait=wait_exponential(multiplier=1, min=2, max=30),
    stop=stop_after_attempt(3),
)
@traceable(name="groq_chat_completion")
async def groq_chat_completion(
    messages: list[dict],
    model: Optional[str] = None,
    temperature: float = 0.1,
    max_tokens: int = 4096,
    system_prompt: Optional[str] = None,
) -> dict:
    """
    Non-streaming Groq chat completion with retry and tracing.

    Returns:
        dict with 'content', 'model', 'usage' keys
    """
    client = get_groq_client()

    full_messages = []
    if system_prompt:
        full_messages.append({"role": "system", "content": system_prompt})
    full_messages.extend(messages)

    start_time = time.perf_counter()
    response = await client.chat.completions.create(
        model=model or settings.groq_primary_model,
        messages=full_messages,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    latency_ms = int((time.perf_counter() - start_time) * 1000)

    content = response.choices[0].message.content
    usage = response.usage

    logger.info(
        "Groq completion",
        model=response.model,
        tokens_in=usage.prompt_tokens,
        tokens_out=usage.completion_tokens,
        latency_ms=latency_ms,
    )

    return {
        "content": content,
        "model": response.model,
        "usage": {
            "prompt_tokens": usage.prompt_tokens,
            "completion_tokens": usage.completion_tokens,
            "total_tokens": usage.total_tokens,
        },
        "latency_ms": latency_ms,
    }


@traceable(name="groq_stream_completion")
async def groq_stream_completion(
    messages: list[dict],
    model: Optional[str] = None,
    temperature: float = 0.1,
    max_tokens: int = 4096,
    system_prompt: Optional[str] = None,
) -> AsyncGenerator[str, None]:
    """
    Streaming Groq chat completion.
    Yields text chunks as they arrive from the API.
    """
    client = get_groq_client()

    full_messages = []
    if system_prompt:
        full_messages.append({"role": "system", "content": system_prompt})
    full_messages.extend(messages)

    stream = await client.chat.completions.create(
        model=model or settings.groq_primary_model,
        messages=full_messages,
        temperature=temperature,
        max_tokens=max_tokens,
        stream=True,
    )

    async for chunk in stream:
        delta = chunk.choices[0].delta
        if delta.content:
            yield delta.content
