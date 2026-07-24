"""Pydantic data models for evaluator outputs.

BusinessLogicEvaluation matches HLD.md section 5.2 exactly.
RestApiEvaluation matches HLD.md section 5.3 exactly.
TMF676Evaluation matches HLD.md section 5.4 exactly.
BuildValidationResult matches HLD.md section 5.5 exactly (plus one small,
explicitly-justified addition - see its docstring).
"""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field

Severity = Literal["critical", "major", "minor", "info"]


class Finding(BaseModel):
    """A single, specific issue identified during evaluation."""

    description: str
    severity: Severity


class BusinessLogicEvaluation(BaseModel):
    """Output of the Business Logic Evaluator. Fields match HLD.md section 5.2,
    plus `model_used` (see its docstring on TMF676Evaluation - same reasoning
    applies to all three LLM-driven evaluations)."""

    score: float = Field(ge=0.0, le=1.0)
    reasoning: str
    findings: List[Finding] = Field(default_factory=list)
    model_used: Optional[str] = None


class RestApiEvaluation(BaseModel):
    """Output of the REST API Evaluator. Fields match HLD.md section 5.3,
    plus `model_used` (see TMF676Evaluation's docstring)."""

    score: float = Field(ge=0.0, le=1.0)
    reasoning: str
    findings: List[Finding] = Field(default_factory=list)
    model_used: Optional[str] = None


class TMF676Evaluation(BaseModel):
    """Output of the TMF676 Evaluator. Fields match HLD.md section 5.4.

    `deviations` is semantically the same shape as `Finding` (description +
    severity) - named `deviations` here because each entry represents a
    specific way the implementation diverges from the TMF676 specification,
    per HLD.md section 5.4.

    `model_used` is an addition beyond the HLD field list: the fallback
    chain in llm/gemini_deepeval.py means the model that actually produced
    a given score is not always the intended primary (gemini-3.5-flash) -
    it may have fallen back to a Lite model after retries were exhausted on
    a 429. Recording which model actually computed the score is necessary
    for the report to state that honestly rather than silently implying the
    primary model was always used.
    """

    score: float = Field(ge=0.0, le=1.0)
    reasoning: str
    deviations: List[Finding] = Field(default_factory=list)
    model_used: Optional[str] = None


FailureCategory = Literal[
    "compilation_failure", "test_failure", "environment_failure", "other_failure"
]


class TestResultsSummary(BaseModel):
    """Summary of the test run, as reported by Maven Surefire."""

    ran: bool = False
    tests_run: int = 0
    passed: int = 0
    failed: int = 0
    skipped: int = 0


class BuildValidationResult(BaseModel):
    """Output of Maven Build Validation. Fields match HLD.md section 5.5:
    build_success, test_results, output_log, duration_ms.

    `failure_category` is one small addition beyond the HLD field list,
    added because HLD.md section 4.5's own requirement is to "distinguish
    clearly between build success, compilation failure, test failure, and
    environment failure" - that distinction has to live somewhere typed
    rather than only be inferable by re-parsing output_log, so it's exposed
    here explicitly. None when build_success is True.
    """

    build_success: bool
    test_results: TestResultsSummary
    output_log: str
    duration_ms: float
    failure_category: Optional[FailureCategory] = None
