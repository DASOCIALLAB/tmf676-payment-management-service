"""Business Logic Evaluator — HLD.md section 4.2.

Read-only with respect to the Java service: reads the raw .java source of
the classes central to business logic (service, gateway, communication
client, repository), because the defects that matter (a discarded return
value, a status that doesn't reflect what happened, a method that's
declared but never called) live in method bodies that the Project Reader's
signature-level ProjectContext summary does not capture.

Two Gemini calls are made per run:
  1. A direct structured-JSON call asking for an overall assessment, a list
     of specific findings, and reasoning (HLD requirement: structured
     output, not just prose).
  2. A DeepEval GEval metric call, scored by the same Gemini model, which
     produces the numeric 0-1 score (HLD requirement: the score comes from
     DeepEval, not from free-text).

GEval is given explicit `evaluation_steps` (derived from CRITERIA below)
rather than only `criteria`, so it does not make its own extra LLM call to
auto-generate steps from criteria on every run - that auto-generation call
is otherwise identical (temperature=0, same criteria) every single time and
was pure wasted quota. Note that GEval's scoring prompt uses
`evaluation_steps` only - it never includes `criteria` in the prompt it
actually sends - so the "Actual Output is code to review, not a critique"
framing must live in the steps themselves, not just in CRITERIA, or the
scoring call would silently lose that framing and mis-score again (this is
exactly the bug fixed earlier in this module's history).

The two calls are combined into a single BusinessLogicEvaluation, which
also records which model (`model_used`) actually produced the score - the
fallback chain in llm/gemini_deepeval.py means this is not always the
intended primary model.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import List, Optional

from pydantic import BaseModel

from llm.gemini_deepeval import GeminiDeepEvalModel
from models.evaluation import BusinessLogicEvaluation, Finding
from models.project_context import JavaClassInfo, ProjectContext

# Named so callers (e.g. the Streamlit presentation layer) can import the
# exact same string passed to GEval(name=...) rather than re-typing it.
METRIC_NAME = "Business Logic Quality"

CRITERIA = (
    "The 'Actual Output' below is raw Java/Spring Boot source code for a "
    "payment service - it is the artifact being reviewed, not a critique or "
    "evaluation written by someone else. Your job is to act as the reviewer "
    "and score the QUALITY OF THE CODE ITSELF shown in Actual Output. Do not "
    "penalize Actual Output for 'not containing an evaluation' - it is "
    "expected to be plain source code.\n\n"
    "Evaluate the business logic quality of this Spring Boot payment service's "
    "core classes (service layer, payment gateway, communication client, and "
    "repository layer). Judge strictly against these dimensions, using only "
    "what is present in the provided source code:\n"
    "1. Payment flow correctness - does the end-to-end payment creation and "
    "retrieval flow behave correctly and consistently with the data it "
    "produces?\n"
    "2. Service logic - is the core business logic in the service layer "
    "sound, complete, and free of dead or misleading code?\n"
    "3. Status handling - is the payment status set and returned "
    "consistently with what actually happened, across all declared status "
    "values?\n"
    "4. Validation - is input validated before being acted upon?\n"
    "5. Exception handling - are error and not-found cases handled "
    "deliberately, with appropriate exception types, rather than relying on "
    "framework defaults?\n"
    "6. Repository usage - is the repository layer used correctly and "
    "sufficiently for the operations being performed?\n"
    "7. Overall code quality - readability, consistency, and adherence to "
    "sound Spring Boot / Java engineering practice.\n"
    "A low score is expected and correct if the code has real, concrete "
    "defects in these dimensions - do not inflate the score to be polite."
)

# Passed to GEval as `evaluation_steps` so it skips auto-generating steps
# from CRITERIA on every run. Step 1 carries the same anti-confusion framing
# as CRITERIA's opening paragraph - required because GEval's scoring prompt
# only ever includes `evaluation_steps`, never `criteria` itself.
EVALUATION_STEPS = [
    "Remember that 'Actual Output' is raw Java/Spring Boot source code being reviewed, not a critique or evaluation written by someone else - score the quality of the code itself; do not penalize it for 'not containing an evaluation'.",
    "Check payment flow correctness: does the end-to-end payment creation and retrieval flow behave correctly and consistently with the data it produces?",
    "Check service logic: is the core business logic in the service layer sound, complete, and free of dead or misleading code?",
    "Check status handling: is the payment status set and returned consistently with what actually happened, across all declared status values?",
    "Check validation: is input validated before being acted upon?",
    "Check exception handling: are error and not-found cases handled deliberately, with appropriate exception types, rather than relying on framework defaults?",
    "Check repository usage: is the repository layer used correctly and sufficiently for the operations being performed?",
    "Check overall code quality: readability, consistency, and adherence to sound Spring Boot / Java engineering practice.",
    "Assign a low score if the code has real, concrete defects in the dimensions above - do not inflate the score to be polite.",
]

_FINDINGS_PROMPT_TEMPLATE = """You are a senior Java/Spring Boot engineer conducting a strict, honest code review of a payment service's business logic.

Below is the raw source code of the core business-logic classes: the service layer, the payment gateway (interface + implementation), the communication client (interface + implementation), and the repository layer.

Evaluate ONLY what is shown in the source code below. Do not assume behavior that isn't there.

{criteria}

Source code:
```
{source_bundle}
```

Return a strict, honest code review. If the code has real, concrete defects (e.g. a computed value that is discarded, a status field that doesn't reflect what actually happened, a method that is declared but never called anywhere, a generic exception used where a specific one is warranted, missing input validation), you MUST report them as findings - do not soften or omit them to be polite. If something is genuinely fine, do not invent a problem with it.
"""


class _StructuredAssessment(BaseModel):
    overall_assessment: str
    findings: List[Finding]
    reasoning: str


def _collect_target_classes(context: ProjectContext) -> List[JavaClassInfo]:
    """The classes central to business logic, per HLD.md 4.2: the service
    layer plus its direct collaborators (gateway, communication client,
    repository)."""
    return [
        *context.services,
        *context.gateways,
        *context.clients,
        *context.repositories,
    ]


def _read_source(service_path: Path, class_info: JavaClassInfo) -> str:
    file_path = service_path / class_info.file_path
    try:
        return file_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return f"// Unable to read source for {class_info.class_name} ({file_path}): {exc}"


def _build_source_bundle(service_path: Path, classes: List[JavaClassInfo]) -> str:
    sections = []
    for cls in classes:
        source = _read_source(service_path, cls)
        sections.append(f"// ===== {cls.class_name} ({cls.type}) - {cls.file_path} =====\n{source}")
    return "\n\n".join(sections)


def _run_structured_assessment(model: GeminiDeepEvalModel, source_bundle: str) -> _StructuredAssessment:
    prompt = _FINDINGS_PROMPT_TEMPLATE.format(criteria=CRITERIA, source_bundle=source_bundle)
    raw = model.generate(prompt, schema=_StructuredAssessment)
    data = json.loads(raw)
    return _StructuredAssessment(**data)


def _run_geval_score(model: GeminiDeepEvalModel, source_bundle: str) -> tuple[float, str, Optional[str]]:
    from deepeval.metrics import GEval
    from deepeval.test_case import LLMTestCase, LLMTestCaseParams

    metric = GEval(
        name=METRIC_NAME,
        criteria=CRITERIA,
        evaluation_steps=EVALUATION_STEPS,
        evaluation_params=[LLMTestCaseParams.INPUT, LLMTestCaseParams.ACTUAL_OUTPUT],
        model=model,
        threshold=0.5,
    )
    test_case = LLMTestCase(
        input=(
            "Java/Spring Boot source code for a payment service's core "
            "business-logic classes (service layer, payment gateway, "
            "communication client, repository)."
        ),
        actual_output=source_bundle,
    )
    metric.measure(test_case, _show_indicator=False)
    # model._last_used_model is set by GeminiDeepEvalModel.generate/a_generate
    # right after this call's own request succeeds - it reflects whichever
    # model actually produced THIS score (may be a fallback, not the primary).
    model_used = getattr(model, "_last_used_model", None)
    return float(metric.score), str(metric.reason), model_used


def evaluate_business_logic(
    service_path: Path,
    context: ProjectContext,
    model: Optional[GeminiDeepEvalModel] = None,
) -> BusinessLogicEvaluation:
    """Runs the Business Logic Evaluator against the given ProjectContext.

    `service_path` is required to resolve the relative file_path recorded
    in ProjectContext back into an absolute path so the raw source can be
    read (read-only).
    """
    model = model or GeminiDeepEvalModel()

    target_classes = _collect_target_classes(context)
    source_bundle = _build_source_bundle(service_path, target_classes)

    assessment = _run_structured_assessment(model, source_bundle)
    score, geval_reason, model_used = _run_geval_score(model, source_bundle)

    reasoning = (
        f"{assessment.overall_assessment.strip()}\n\n"
        f"{assessment.reasoning.strip()}\n\n"
        f"Score rationale (DeepEval GEval): {geval_reason.strip()}"
    )

    return BusinessLogicEvaluation(
        score=score,
        reasoning=reasoning,
        findings=assessment.findings,
        model_used=model_used,
    )


def save_business_logic_evaluation(evaluation: BusinessLogicEvaluation, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(evaluation.model_dump_json(indent=2), encoding="utf-8")
    return output_path
