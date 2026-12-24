from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Callable, Literal, Sequence

import httpx

from app.config import RagSettings, get_rag_settings

ALLAM_DEFAULT_MODEL_ID = "allam-2-7b"
MOCK_LLM_MODEL_ID = "mock-allam-2-7b"
ALLAM_CONTEXT_WINDOW_TOKENS = 4096
GROQ_DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"

MessageRole = Literal["system", "user", "assistant"]


class LLMError(RuntimeError):
    """Base error for LLM inference providers."""


class LLMConfigurationError(LLMError):
    """Raised when LLM provider configuration or API key is missing/invalid."""


class LLMAuthenticationError(LLMError):
    """Raised when the inference provider rejects credentials (401/403)."""


class LLMRateLimitError(LLMError):
    """Raised when the inference provider rate-limits requests (429)."""


class LLMTimeoutError(LLMError):
    """Raised when an inference request exceeds the configured timeout."""


class LLMAPIError(LLMError):
    """Raised when the inference provider returns an error or invalid payload."""


@dataclass(frozen=True)
class ChatMessage:
    """Single chat completion message."""

    role: MessageRole
    content: str


@dataclass(frozen=True)
class LLMResponse:
    """Normalized LLM completion result decoupled from any specific vendor SDK."""

    text: str
    model: str
    provider: str
    finish_reason: str | None = None
    usage: dict[str, int] | None = None


class BaseLLMProvider(ABC):
    """Replaceable LLM provider interface (supports Groq ALLaM now, HUMAIN IQ later)."""

    provider_name: str
    model_id: str

    @abstractmethod
    def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> LLMResponse:
        """Generate a chat completion from the provided messages."""


def _parse_retry_after(header_value: str | None) -> float | None:
    if not header_value:
        return None
    try:
        parsed = float(header_value.strip())
    except ValueError:
        return None
    if parsed < 0:
        return None
    return min(parsed, 10.0)


def _extract_usage(payload: dict[str, Any]) -> dict[str, int] | None:
    raw_usage = payload.get("usage")
    if not isinstance(raw_usage, dict):
        return None
    result: dict[str, int] = {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        val = raw_usage.get(key)
        if isinstance(val, int) and not isinstance(val, bool):
            result[key] = val
    return result or None


class GroqLLMProvider(BaseLLMProvider):
    """Groq chat-completions provider configured for ALLaM-2-7B (`allam-2-7b`)."""

    provider_name = "groq"

    def __init__(
        self,
        settings: RagSettings | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.settings = settings or get_rag_settings()
        self.model_id = (self.settings.groq_model or ALLAM_DEFAULT_MODEL_ID).strip()
        self.base_url = (self.settings.groq_base_url or GROQ_DEFAULT_BASE_URL).rstrip("/")
        self.timeout_seconds = float(self.settings.llm_timeout_seconds)
        self.max_retries = int(self.settings.llm_max_retries)
        self.retry_base_delay = float(self.settings.llm_retry_base_delay)
        self.default_max_tokens = min(
            int(self.settings.llm_max_output_tokens),
            ALLAM_CONTEXT_WINDOW_TOKENS,
        )
        self.default_temperature = float(self.settings.llm_temperature)
        self._http_client = http_client

    def __repr__(self) -> str:
        return (
            f"GroqLLMProvider(provider={self.provider_name!r}, "
            f"model_id={self.model_id!r}, base_url={self.base_url!r})"
        )

    def _get_api_key(self) -> str:
        api_key = (self.settings.groq_api_key or "").strip()
        if not api_key:
            raise LLMConfigurationError(
                "GROQ_API_KEY is not set. Configure it in backend/.env or environment variables."
            )
        return api_key

    def _sleep_backoff(self, attempt: int, retry_after: float | None = None) -> None:
        delay = (
            retry_after
            if retry_after is not None
            else self.retry_base_delay * (2**attempt)
        )
        if delay > 0:
            time.sleep(delay)

    def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> LLMResponse:
        if not messages:
            raise ValueError("messages must not be empty.")

        api_key = self._get_api_key()
        effective_max_tokens = (
            self.default_max_tokens if max_tokens is None else int(max_tokens)
        )
        if effective_max_tokens <= 0 or effective_max_tokens > ALLAM_CONTEXT_WINDOW_TOKENS:
            raise ValueError(
                f"max_tokens must be between 1 and {ALLAM_CONTEXT_WINDOW_TOKENS}."
            )

        effective_temperature = (
            self.default_temperature if temperature is None else float(temperature)
        )
        if not 0.0 <= effective_temperature <= 2.0:
            raise ValueError("temperature must be between 0.0 and 2.0.")

        endpoint = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model_id,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "max_tokens": effective_max_tokens,
            "temperature": effective_temperature,
        }

        owns_client = self._http_client is None
        client = (
            self._http_client
            if self._http_client is not None
            else httpx.Client(timeout=self.timeout_seconds)
        )
        max_attempts = self.max_retries + 1
        last_error: LLMError | None = None

        try:
            for attempt in range(max_attempts):
                try:
                    response = client.post(
                        endpoint,
                        headers=headers,
                        json=payload,
                        timeout=self.timeout_seconds,
                    )
                except httpx.TimeoutException as exc:
                    last_error = LLMTimeoutError(
                        f"Groq ALLaM request timed out after {self.timeout_seconds}s."
                    )
                    if attempt < max_attempts - 1:
                        self._sleep_backoff(attempt)
                        continue
                    raise last_error from exc
                except httpx.HTTPError as exc:
                    last_error = LLMAPIError(
                        f"Groq HTTP transport error: {type(exc).__name__}"
                    )
                    if attempt < max_attempts - 1:
                        self._sleep_backoff(attempt)
                        continue
                    raise last_error from exc

                status = response.status_code
                if status == 401:
                    raise LLMAuthenticationError(
                        "Groq authentication failed (401). Check GROQ_API_KEY configuration."
                    )
                if status == 403:
                    raise LLMAuthenticationError(
                        "Groq refused access (403). This can be a network or region block "
                        "as well as a key or model permission problem."
                    )
                if status == 429:
                    retry_after = _parse_retry_after(response.headers.get("Retry-After"))
                    last_error = LLMRateLimitError(
                        "Groq rate limit exceeded (429)."
                    )
                    if attempt < max_attempts - 1:
                        self._sleep_backoff(attempt, retry_after=retry_after)
                        continue
                    raise last_error
                if 500 <= status <= 599:
                    last_error = LLMAPIError(
                        f"Groq server error ({status})."
                    )
                    if attempt < max_attempts - 1:
                        self._sleep_backoff(attempt)
                        continue
                    raise last_error
                if status >= 400:
                    raise LLMAPIError(f"Groq request failed ({status}).")

                try:
                    data = response.json()
                except ValueError as exc:
                    raise LLMAPIError("Groq returned invalid JSON response.") from exc

                if not isinstance(data, dict):
                    raise LLMAPIError("Groq response payload must be a JSON object.")

                choices = data.get("choices")
                if not isinstance(choices, list) or not choices:
                    raise LLMAPIError("Groq response is missing choices.")

                first_choice = choices[0]
                if not isinstance(first_choice, dict):
                    raise LLMAPIError("Groq response choice must be a JSON object.")

                message = first_choice.get("message")
                content = message.get("content") if isinstance(message, dict) else None
                if not isinstance(content, str) or not content.strip():
                    raise LLMAPIError("Groq response message content is empty.")

                finish_reason = first_choice.get("finish_reason")
                model_used = str(data.get("model") or self.model_id)
                return LLMResponse(
                    text=content.strip(),
                    model=model_used,
                    provider=self.provider_name,
                    finish_reason=str(finish_reason) if finish_reason is not None else None,
                    usage=_extract_usage(data),
                )

            raise last_error or LLMAPIError("Groq request failed after retries.")
        finally:
            if owns_client:
                client.close()


class MockLLMProvider(BaseLLMProvider):
    """Deterministic offline LLM provider that always identifies itself as a mock."""

    provider_name = "mock"

    def __init__(
        self,
        model_id: str = MOCK_LLM_MODEL_ID,
        handler: Callable[[Sequence[ChatMessage], int | None, float | None], str] | None = None,
        canned_response: str | None = None,
        error_to_raise: Exception | None = None,
    ) -> None:
        normalized_model = (model_id or MOCK_LLM_MODEL_ID).strip() or MOCK_LLM_MODEL_ID
        if "mock" not in normalized_model.lower():
            normalized_model = f"mock-{normalized_model}"
        self.model_id = normalized_model
        self._handler = handler
        self._canned_response = canned_response
        self._error_to_raise = error_to_raise
        self.calls: list[dict[str, Any]] = []

    def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> LLMResponse:
        self.calls.append(
            {
                "messages": list(messages),
                "max_tokens": max_tokens,
                "temperature": temperature,
            }
        )
        if self._error_to_raise is not None:
            raise self._error_to_raise

        if self._handler is not None:
            text = self._handler(messages, max_tokens, temperature)
        elif self._canned_response is not None:
            text = self._canned_response
        else:
            text = "INSUFFICIENT_EVIDENCE"

        return LLMResponse(
            text=text.strip(),
            model=self.model_id,
            provider=self.provider_name,
            finish_reason="stop",
            usage={"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        )
