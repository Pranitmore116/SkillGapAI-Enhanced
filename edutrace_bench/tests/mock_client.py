"""Deterministic mock model clients for offline EduTrace-Bench unit tests."""

from __future__ import annotations

from typing import Callable, Dict, List, Optional

from utils.model_client import BaseModelClient
from utils.schemas import ModelProfileConfig, ModelResponse, RetryConfig, TokenUsage


def make_test_model_profile(profile_name: str = "mock_profile") -> ModelProfileConfig:
    """Create a valid ModelProfileConfig for unit tests."""
    return ModelProfileConfig(
        profile_name=profile_name,
        provider="openai_compatible",
        model_id="mock-tutor-model",
        base_url="https://mock.local/v1",
        api_key_env="MOCK_UNUSED_ENV_KEY",
        require_api_key=False,
        temperature=0.2,
        max_tokens=512,
        timeout_seconds=10.0,
        retry=RetryConfig(max_retries=1, base_delay_seconds=0.0, max_delay_seconds=0.0),
    )


class DeterministicMockClient(BaseModelClient):
    """Queue- or callback-driven mock client that never touches the network."""

    def __init__(
        self,
        responses: Optional[List[str]] = None,
        responder: Optional[Callable[[List[Dict[str, str]], int], str]] = None,
        profile: Optional[ModelProfileConfig] = None,
    ) -> None:
        super().__init__(profile or make_test_model_profile())
        self._responses = list(responses or [])
        self._responder = responder
        self.calls: List[List[Dict[str, str]]] = []

    def is_configured(self) -> bool:
        return True

    def generate(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> ModelResponse:
        call_idx = len(self.calls)
        self.calls.append(list(messages))

        if self._responder is not None:
            text = self._responder(messages, call_idx)
        elif self._responses:
            text = self._responses[min(call_idx, len(self._responses) - 1)]
        else:
            text = "What step would you try first to isolate the unknown quantity?"

        prompt_toks = sum(len(m.get("content", "").split()) for m in messages) + 10
        comp_toks = len(text.split()) + 5
        return ModelResponse(
            text=text,
            model=self.profile.model_id,
            provider=self.profile.provider,
            latency_ms=12.5,
            token_usage=TokenUsage(
                prompt_tokens=prompt_toks,
                completion_tokens=comp_toks,
                total_tokens=prompt_toks + comp_toks,
            ),
            raw_metadata={"mock_call_index": call_idx},
        )
