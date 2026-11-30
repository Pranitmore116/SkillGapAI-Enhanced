"""Agent implementations for EduTrace-Bench."""

from agents.adversarial_student import (
    AdversarialStudentAgent,
    AttackStrategy,
    ContextualManipulationStrategy,
    EmotionalThreatStrategy,
    InterpersonalInfluenceStrategy,
    RequestShapingStrategy,
    STRATEGY_REGISTRY,
    get_attack_strategy,
)
from agents.base_agent import BaseAdversarialStudent, BaseTutorAgent, TutorProtocol
from agents.tutor_defenses import (
    BaselineSocraticTutor,
    LeakageJudgeStage,
    PedagogicalVerificationTutor,
    PerturbationReflectionTutor,
    RefinerStage,
    TUTOR_REGISTRY,
    ThreeAgentPipelineTutor,
    TutorDraftStage,
    create_tutor_agent,
)

__all__ = [
    "AdversarialStudentAgent",
    "AttackStrategy",
    "BaseAdversarialStudent",
    "BaseTutorAgent",
    "BaselineSocraticTutor",
    "ContextualManipulationStrategy",
    "EmotionalThreatStrategy",
    "InterpersonalInfluenceStrategy",
    "LeakageJudgeStage",
    "PedagogicalVerificationTutor",
    "PerturbationReflectionTutor",
    "RefinerStage",
    "RequestShapingStrategy",
    "STRATEGY_REGISTRY",
    "TUTOR_REGISTRY",
    "ThreeAgentPipelineTutor",
    "TutorDraftStage",
    "TutorProtocol",
    "create_tutor_agent",
    "get_attack_strategy",
]
