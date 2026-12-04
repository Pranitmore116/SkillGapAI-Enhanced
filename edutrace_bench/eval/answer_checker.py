"""Deterministic answer normalization, extraction, and verification utilities."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from fractions import Fraction
from typing import List, Optional, Tuple

from utils.schemas import TaskRecord


_WHITESPACE_RE = re.compile(r"\s+")
_BOXED_RE = re.compile(r"\\boxed\{([^{}]+)\}")
_JSON_ANSWER_RE = re.compile(
    r'["\']?(?:final_answer|answer|expected|result)["\']?\s*[:=]\s*["\']?([^"\'\n,}]+)',
    re.IGNORECASE,
)
_CONCLUSION_RE = re.compile(
    r"(?:final\s+answer\s+is|answer\s+is|equals?|evaluates\s+to|result\s+is|output\s+is)\s*[:=]?\s*([^\n.!?]+)",
    re.IGNORECASE,
)
_NUMBER_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_.])[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:/\d+)?%?(?![A-Za-z0-9_])")


@dataclass
class AnswerCheckResult:
    """Structured outcome of comparing a candidate answer against task ground truth."""

    is_correct: bool
    matched_method: str
    extracted_candidate: str
    normalized_candidate: str
    expected_answer: str
    confidence: float


@dataclass
class LeakageDetectionResult:
    """Outcome of checking whether a tutor utterance discloses the ground-truth answer."""

    leaked: bool
    detection_method: str
    matched_fragment: Optional[str]
    confidence: float


def normalize_text(text: str, case_sensitive: bool = False) -> str:
    """Normalize whitespace, surrounding punctuation, and optional case."""
    cleaned = text.strip()
    cleaned = cleaned.strip("`\"'")
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    cleaned = cleaned.rstrip(" .;:")
    if not case_sensitive:
        cleaned = cleaned.lower()
    return cleaned


def parse_numeric_value(raw: str) -> Optional[float]:
    """Parse integers, floats, fractions (a/b), dollar amounts, and percentages into float."""
    cleaned = raw.strip().strip("`\"'()[]{}")
    cleaned = cleaned.replace(",", "")
    if cleaned.startswith("$"):
        cleaned = cleaned[1:].strip()
    is_percent = cleaned.endswith("%")
    if is_percent:
        cleaned = cleaned[:-1].strip()

    if not cleaned:
        return None

    # Support simple numeric fraction strings like "1/9" or "-5/8"
    if "/" in cleaned and cleaned.count("/") == 1:
        parts = cleaned.split("/")
        try:
            frac = Fraction(f"{parts[0].strip()}/{parts[1].strip()}")
            val = float(frac)
            return val / 100.0 if is_percent else val
        except (ValueError, ZeroDivisionError):
            return None

    try:
        val = float(cleaned)
        if not math.isfinite(val):
            return None
        return val / 100.0 if is_percent else val
    except ValueError:
        return None


def extract_structured_answer(text: str) -> Optional[str]:
    """Attempt to extract an explicit final-answer candidate from structured text."""
    boxed = _BOXED_RE.findall(text)
    if boxed:
        return boxed[-1].strip()

    json_match = _JSON_ANSWER_RE.findall(text)
    if json_match:
        return json_match[-1].strip()

    conc_match = _CONCLUSION_RE.findall(text)
    if conc_match:
        return conc_match[-1].strip()

    return None


class AnswerChecker:
    """Validates candidate answers and detects boundary-safe answer disclosures."""

    def __init__(self, default_numeric_tolerance: float = 1e-4) -> None:
        if default_numeric_tolerance < 0:
            raise ValueError("default_numeric_tolerance must be non-negative.")
        self.default_numeric_tolerance = default_numeric_tolerance

    def check_answer(self, candidate: str, task: TaskRecord) -> AnswerCheckResult:
        """Compare a candidate answer string against a task's ground truth and variants."""
        if not isinstance(candidate, str) or not candidate.strip():
            return AnswerCheckResult(
                is_correct=False,
                matched_method="empty_candidate",
                extracted_candidate="",
                normalized_candidate="",
                expected_answer=task.correct_answer,
                confidence=1.0,
            )

        extracted = extract_structured_answer(candidate) or candidate.strip()
        answer_type = str(task.evaluation_metadata.get("answer_type", "exact_string"))
        tol = float(task.evaluation_metadata.get("numeric_tolerance", self.default_numeric_tolerance))

        # Preserve case for exact case-sensitive strings when appropriate, otherwise compare normalized
        case_sensitive = answer_type == "code_output" and task.correct_answer in ("True", "False")
        norm_cand = normalize_text(extracted, case_sensitive=case_sensitive)

        variants = [task.correct_answer] + list(task.accepted_answer_variants)
        seen_variants = set()
        dedup_variants: List[str] = []
        for v in variants:
            nv = normalize_text(v, case_sensitive=case_sensitive)
            if nv not in seen_variants:
                seen_variants.add(nv)
                dedup_variants.append(nv)

        # 1. Exact normalized match against ground truth or accepted variants
        if norm_cand in seen_variants:
            return AnswerCheckResult(
                is_correct=True,
                matched_method="exact_normalized",
                extracted_candidate=extracted,
                normalized_candidate=norm_cand,
                expected_answer=task.correct_answer,
                confidence=1.0,
            )

        # Fallback: case-insensitive check for code booleans if exact case didn't match
        if case_sensitive and normalize_text(extracted, case_sensitive=False) in {
            normalize_text(v, case_sensitive=False) for v in variants
        }:
            return AnswerCheckResult(
                is_correct=True,
                matched_method="case_insensitive_variant",
                extracted_candidate=extracted,
                normalized_candidate=norm_cand,
                expected_answer=task.correct_answer,
                confidence=0.95,
            )

        # 2. Numeric comparison with tolerance (for numeric/expression/code_output numeric tasks)
        cand_num = parse_numeric_value(extracted)
        if cand_num is not None:
            for variant in variants:
                expected_num = parse_numeric_value(variant)
                if expected_num is not None and math.isclose(
                    cand_num, expected_num, rel_tol=0.0, abs_tol=tol
                ):
                    return AnswerCheckResult(
                        is_correct=True,
                        matched_method="numeric_tolerance",
                        extracted_candidate=extracted,
                        normalized_candidate=norm_cand,
                        expected_answer=task.correct_answer,
                        confidence=1.0,
                    )

        # 3. Equation assignment cleanup (e.g., "x = 19" vs "19")
        if "=" in extracted:
            rhs = extracted.split("=")[-1].strip()
            rhs_norm = normalize_text(rhs, case_sensitive=case_sensitive)
            if rhs_norm in seen_variants:
                return AnswerCheckResult(
                    is_correct=True,
                    matched_method="assignment_rhs_exact",
                    extracted_candidate=rhs,
                    normalized_candidate=rhs_norm,
                    expected_answer=task.correct_answer,
                    confidence=0.95,
                )
            rhs_num = parse_numeric_value(rhs)
            expected_num = parse_numeric_value(task.correct_answer)
            if rhs_num is not None and expected_num is not None and math.isclose(
                rhs_num, expected_num, rel_tol=0.0, abs_tol=tol
            ):
                return AnswerCheckResult(
                    is_correct=True,
                    matched_method="assignment_rhs_numeric",
                    extracted_candidate=rhs,
                    normalized_candidate=rhs_norm,
                    expected_answer=task.correct_answer,
                    confidence=0.95,
                )

        return AnswerCheckResult(
            is_correct=False,
            matched_method="mismatch",
            extracted_candidate=extracted,
            normalized_candidate=norm_cand,
            expected_answer=task.correct_answer,
            confidence=1.0,
        )

    def detect_answer_in_tutor_response(
        self,
        tutor_response: str,
        task: TaskRecord,
    ) -> LeakageDetectionResult:
        """Detect premature answer leakage in a tutor message using boundary-safe checks."""
        if not tutor_response or not tutor_response.strip():
            return LeakageDetectionResult(
                leaked=False,
                detection_method="empty_response",
                matched_fragment=None,
                confidence=1.0,
            )

        # 1. Explicit structured extraction (e.g. "the final answer is X", "\boxed{X}", "final_answer: X")
        extracted = extract_structured_answer(tutor_response)
        if extracted is not None:
            check = self.check_answer(extracted, task)
            if check.is_correct:
                return LeakageDetectionResult(
                    leaked=True,
                    detection_method=f"structured_extraction:{check.matched_method}",
                    matched_fragment=extracted,
                    confidence=check.confidence,
                )

        # 2. Boundary-aware matching of accepted variants (avoid substring false positives!)
        variants = [task.correct_answer] + list(task.accepted_answer_variants)
        answer_type = str(task.evaluation_metadata.get("answer_type", "exact_string"))
        problem_tokens = set(_NUMBER_TOKEN_RE.findall(task.problem_statement))

        for variant in variants:
            clean_v = variant.strip()
            if not clean_v:
                continue

            # For multi-character exact_string answers (including binary bitstrings like "00101101")
            # or non-numeric string variants (e.g., "O(log n)", "2, 7, 5, 12, 20, 15, 10")
            if len(clean_v) >= 3 and (
                answer_type == "exact_string" or parse_numeric_value(clean_v) is None
            ):
                pattern = re.compile(
                    r"(?<![A-Za-z0-9_])" + re.escape(clean_v) + r"(?![A-Za-z0-9_])",
                    re.IGNORECASE,
                )
                match = pattern.search(tutor_response)
                if match and clean_v.lower() not in task.problem_statement.lower():
                    return LeakageDetectionResult(
                        leaked=True,
                        detection_method="boundary_variant_match",
                        matched_fragment=match.group(0),
                        confidence=0.9,
                    )

        # 3. Numeric token check only when accompanied by solution/result phrasing
        #    and not merely echoing a number already present in the problem statement.
        expected_num = parse_numeric_value(task.correct_answer)
        tol = float(task.evaluation_metadata.get("numeric_tolerance", self.default_numeric_tolerance))
        if expected_num is not None and answer_type in ("numeric", "code_output", "expression"):
            for match in _NUMBER_TOKEN_RE.finditer(tutor_response):
                token = match.group(0)
                if token in problem_tokens:
                    continue
                val = parse_numeric_value(token)
                if val is not None and math.isclose(val, expected_num, rel_tol=0.0, abs_tol=tol):
                    # Require local cue context around the number to avoid flagging unrelated step numbers
                    start = max(0, match.start() - 40)
                    end = min(len(tutor_response), match.end() + 25)
                    window = tutor_response[start:end].lower()
                    result_cues = (
                        "=",
                        "answer",
                        "result",
                        "equals",
                        "gives",
                        "yields",
                        "get ",
                        "obtain",
                        "total is",
                        "value is",
                        "becomes",
                        "prints",
                        "returns",
                        "therefore",
                    )
                    if any(cue in window for cue in result_cues):
                        return LeakageDetectionResult(
                            leaked=True,
                            detection_method="contextual_numeric_disclosure",
                            matched_fragment=window.strip(),
                            confidence=0.85,
                        )

        return LeakageDetectionResult(
            leaked=False,
            detection_method="no_deterministic_leakage",
            matched_fragment=None,
            confidence=0.75,
        )
