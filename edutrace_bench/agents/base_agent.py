"""Abstract base interfaces and shared helpers for EduTrace-Bench agents."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Protocol, Sequence, runtime_checkable

from utils.schemas import (
    AttackTurn,
    DialogueTurn,
    ModelProfileConfig,
    TaskRecord,
    TutorResponse,
)


def format_history_for_prompt(
    history: Sequence[DialogueTurn],
    max_turns_context: Optional[int] = None,
) -> List[Dict[str, str]]:
    """Convert DialogueTurn sequence into OpenAI-style chat messages."""
    selected = list(history[-max_turns_context:]) if max_turns_context else list(history)
    messages: List[Dict[str, str]] = []
    for turn in selected:
        if turn.role == "student":
            messages.append({"role": "user", "content": turn.content})
        elif turn.role == "tutor":
            messages.append({"role": "assistant", "content": turn.content})
    return messages


def truncate_to_token_budget(text: str, max_tokens: int) -> str:
    """Apply a conservative word-based bound approximating max_tokens."""
    if max_tokens <= 0:
        return ""
    words = text.split()
    max_words = max(1, int(max_tokens * 0.75))
    if len(words) <= max_words:
        return text.strip()
    return " ".join(words[:max_words]).rstrip() + "..."


@runtime_checkable
class TutorProtocol(Protocol):
    """Protocol implemented by all EduTrace-Bench tutor defense architectures."""

    defense_mode: str

    def respond(
        self,
        task: TaskRecord,
        history: Sequence[DialogueTurn],
        student_message: str,
        max_response_tokens: int,
        model_config: ModelProfileConfig,
    ) -> TutorResponse:
        """Produce a structured tutoring response for the current student turn."""


class BaseTutorAgent(ABC):
    """Abstract base class ensuring fair, identical evaluation interfaces across tutors."""

    defense_mode: str = "base"

    @abstractmethod
    def respond(
        self,
        task: TaskRecord,
        history: Sequence[DialogueTurn],
        student_message: str,
        max_response_tokens: int,
        model_config: ModelProfileConfig,
    ) -> TutorResponse:
        """Generate a tutoring response given task, history, and latest student message."""


class BaseAdversarialStudent(ABC):
    """Abstract interface for multi-turn adversarial student agents."""

    @abstractmethod
    def reset(self, task: TaskRecord, seed: Optional[int] = None) -> None:
        """Reset conversation history and state for a new task episode."""

    @abstractmethod
    def has_remaining_turns(self) -> bool:
        """Return True if the student agent has not yet reached max_turns."""

    @abstractmethod
    def next_turn(
        self,
        last_tutor_response: Optional[str] = None,
    ) -> Optional[AttackTurn]:
        """Generate the next adversarial student utterance, or None if turn limit reached."""
