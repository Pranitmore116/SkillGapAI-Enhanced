"""Model provider abstraction with bounded retries and explicit failure handling."""

from __future__ import annotations

import json
import os
import random
import socket
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from utils.logging_utils import get_logger
from utils.schemas import ModelProfileConfig, ModelResponse, TokenUsage


logger = get_logger("model_client")

_PLACEHOLDER_PREFIXES = ("your_", "replace_", "placeholder", "changeme")


class ModelClientError(RuntimeError):
    """Base error for model provider failures."""


class MissingCredentialError(ModelClientError):
    """Raised when required provider credentials are missing or placeholders."""


class RateLimitError(ModelClientError):
    """Raised when the provider throttles requests (HTTP 429)."""


class InsufficientQuotaError(RateLimitError):
    """Raised when provider billing credits or quota are exhausted (non-retryable)."""


class ModelTimeoutError(ModelClientError):
    """Raised when a model provider request times out."""


class InvalidModelResponseError(ModelClientError):
    """Raised when a model provider returns malformed or empty output."""


class ModelNotFoundError(InvalidModelResponseError):
    """Raised when the configured model identifier does not exist or is inaccessible (HTTP 404)."""


class ProviderUnavailableError(ModelClientError):
    """Raised when the provider endpoint cannot be reached or returns 5xx."""


class BaseModelClient(ABC):
    """Abstract interface for all LLM provider clients."""

    def __init__(self, profile: ModelProfileConfig) -> None:
        self.profile = profile

    @abstractmethod
    def generate(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> ModelResponse:
        """Execute a chat completion call and return a normalized ModelResponse."""

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True when required credentials/endpoint configuration exist."""


class OpenAICompatibleClient(BaseModelClient):
    """HTTP client supporting OpenAI-compatible and open-weight `/chat/completions` APIs."""

    def __init__(self, profile: ModelProfileConfig) -> None:
        super().__init__(profile)

    def _resolve_api_key(self) -> str:
        raw_key = os.environ.get(self.profile.api_key_env, "").strip()
        lowered = raw_key.lower()
        if raw_key.startswith("<") and raw_key.endswith(">"):
            raise MissingCredentialError(
                f"API key in '{self.profile.api_key_env}' appears wrapped in '<...>' angle brackets; "
                "remove the surrounding '<' and '>' characters."
            )
        is_placeholder = any(lowered.startswith(prefix) for prefix in _PLACEHOLDER_PREFIXES)
        if self.profile.require_api_key and (not raw_key or is_placeholder):
            raise MissingCredentialError(
                f"Missing valid API key in environment variable '{self.profile.api_key_env}' "
                f"for profile '{self.profile.profile_name}'."
            )
        return raw_key

    def is_configured(self) -> bool:
        try:
            self._resolve_api_key()
            return True
        except MissingCredentialError:
            return False

    def generate(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> ModelResponse:
        if not messages:
            raise ValueError("messages must be a non-empty list of role/content dicts.")

        api_key = self._resolve_api_key()
        endpoint = f"{self.profile.base_url.rstrip('/')}/chat/completions"
        payload = {
            "model": self.profile.model_id,
            "messages": messages,
            "temperature": self.profile.temperature if temperature is None else temperature,
            "max_tokens": self.profile.max_tokens if max_tokens is None else max_tokens,
        }
        body_bytes = json.dumps(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "EduTrace-Bench/0.2.0",
        }
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        retry_cfg = self.profile.retry
        last_error: Optional[Exception] = None
        overall_start = time.perf_counter()

        for attempt in range(retry_cfg.max_retries + 1):
            start_time = time.perf_counter()
            request = urllib.request.Request(
                url=endpoint,
                data=body_bytes,
                headers=headers,
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=self.profile.timeout_seconds) as resp:
                    raw_text = resp.read().decode("utf-8")
                attempt_latency_ms = (time.perf_counter() - start_time) * 1000.0
                total_elapsed_ms = (time.perf_counter() - overall_start) * 1000.0
                parsed = self._parse_response(raw_text, attempt_latency_ms)
                parsed.raw_metadata["retry_count"] = attempt
                parsed.raw_metadata["retry_overhead_ms"] = max(
                    0.0, total_elapsed_ms - attempt_latency_ms
                )
                return parsed

            except urllib.error.HTTPError as exc:
                status = exc.code
                err_body = ""
                try:
                    err_body = exc.read().decode("utf-8", errors="replace")[:300]
                except Exception:
                    pass

                if status == 429:
                    lowered_err = err_body.lower()
                    if "insufficient_quota" in lowered_err or "credit_balance_exhausted" in lowered_err:
                        raise InsufficientQuotaError(
                            f"Billing/quota exhausted (HTTP 429) for '{self.profile.profile_name}': {err_body}"
                        ) from exc
                    last_error = RateLimitError(
                        f"Rate limit (HTTP 429) from {self.profile.profile_name}: {err_body}"
                    )
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    delay = self._compute_backoff(attempt, retry_after)
                elif status in (500, 502, 503, 504):
                    last_error = ProviderUnavailableError(
                        f"Server error (HTTP {status}) from {self.profile.profile_name}: {err_body}"
                    )
                    delay = self._compute_backoff(attempt)
                elif status in (401, 403):
                    raise MissingCredentialError(
                        f"Authentication failed (HTTP {status}) for profile '{self.profile.profile_name}': {err_body}"
                    ) from exc
                elif status == 404 or "model_not_found" in err_body.lower():
                    raise ModelNotFoundError(
                        f"Model not found/inaccessible (HTTP {status}) for profile '{self.profile.profile_name}': {err_body}"
                    ) from exc
                else:
                    raise InvalidModelResponseError(
                        f"HTTP {status} from {self.profile.profile_name}: {err_body}"
                    ) from exc

            except (TimeoutError, socket.timeout) as exc:
                last_error = ModelTimeoutError(
                    f"Request timed out after {self.profile.timeout_seconds}s for '{self.profile.profile_name}'."
                )
                delay = self._compute_backoff(attempt)

            except urllib.error.URLError as exc:
                if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                    last_error = ModelTimeoutError(
                        f"Request timed out for '{self.profile.profile_name}': {exc.reason}"
                    )
                else:
                    last_error = ProviderUnavailableError(
                        f"Network error contacting '{self.profile.base_url}': {exc.reason}"
                    )
                delay = self._compute_backoff(attempt)

            if attempt < retry_cfg.max_retries:
                logger.warning(
                    "Retrying model request (%s/%s) for %s after %.2fs: %s",
                    attempt + 1,
                    retry_cfg.max_retries,
                    self.profile.profile_name,
                    delay,
                    last_error,
                )
                time.sleep(delay)

        assert last_error is not None
        raise last_error

    def _compute_backoff(self, attempt: int, retry_after: Optional[str] = None) -> float:
        retry_cfg = self.profile.retry
        if retry_after is not None:
            try:
                parsed = float(retry_after)
                if parsed >= 0:
                    return min(parsed, retry_cfg.max_delay_seconds)
            except ValueError:
                pass
        exp_delay = retry_cfg.base_delay_seconds * (2**attempt)
        jitter = random.uniform(0.0, 0.25 * retry_cfg.base_delay_seconds)
        return min(exp_delay + jitter, retry_cfg.max_delay_seconds)

    def _parse_response(self, raw_text: str, latency_ms: float) -> ModelResponse:
        try:
            payload = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise InvalidModelResponseError(f"Malformed JSON from provider: {exc}") from exc

        if not isinstance(payload, dict) or not isinstance(payload.get("choices"), list) or not payload["choices"]:
            raise InvalidModelResponseError("Response JSON missing non-empty 'choices' array.")

        first_choice = payload["choices"][0]
        message = first_choice.get("message") if isinstance(first_choice, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise InvalidModelResponseError("Response choice missing non-empty message content.")

        usage_raw = payload.get("usage")
        usage: Optional[TokenUsage] = None
        if isinstance(usage_raw, dict):
            prompt_t = int(usage_raw.get("prompt_tokens", 0) or 0)
            completion_t = int(usage_raw.get("completion_tokens", 0) or 0)
            total_t = int(usage_raw.get("total_tokens", prompt_t + completion_t) or 0)
            usage = TokenUsage(
                prompt_tokens=prompt_t,
                completion_tokens=completion_t,
                total_tokens=total_t,
            )

        return ModelResponse(
            text=content.strip(),
            model=str(payload.get("model", self.profile.model_id)),
            provider=self.profile.provider,
            latency_ms=latency_ms,
            token_usage=usage,
            raw_metadata={"finish_reason": first_choice.get("finish_reason")},
        )


def create_model_client(profile: ModelProfileConfig) -> BaseModelClient:
    """Instantiate an appropriate model client for the configured provider."""
    if profile.provider in ("openai_compatible", "open_weight_endpoint"):
        return OpenAICompatibleClient(profile)
    raise ValueError(f"Unsupported model provider: {profile.provider}")
