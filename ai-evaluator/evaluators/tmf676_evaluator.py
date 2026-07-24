"""TMF676 Evaluator — HLD.md section 4.4.

Read-only with respect to the Java service: reads the raw .java source of
the REST-facing and data-model classes (controller, DTOs, entities) plus
the endpoint data the Project Reader already extracted
(ProjectContext.controllers[*].endpoints).

Independence from the other evaluators (HLD.md section 6, "synchronization
join, not a data handoff"): this evaluator takes ProjectContext ONLY. It
does not read, import, or accept BusinessLogicEvaluation or
RestApiEvaluation as input, so its compliance judgment is derived
independently and cannot be biased by either of the other two evaluations.

No embedded reference spec (HLD.md section 8, known limitation): there is
no local TMF676 swagger/OpenAPI contract file bundled with or referenced by
this evaluator (unlike communication-service's checked-in TMF681 contract).
Compliance is assessed using the Gemini model's own parametric knowledge of
the TM Forum TMF676 Payment Management API standard, not a schema diff.
Findings from this module should be read as an informed, LLM-derived
opinion, not a verified diff against an authoritative source.

Two Gemini calls are made per run, mirroring business_logic_evaluator.py
and rest_api_evaluator.py:
  1. A direct structured-JSON call asking for an overall assessment, a list
     of specific deviations from TMF676, and reasoning.
  2. A DeepEval GEval metric call, scored by the same Gemini model, which
     produces the numeric 0-1 score (HLD requirement: the score comes from
     DeepEval, not from free-text).

GEval is given explicit `evaluation_steps` (derived from CRITERIA below)
rather than only `criteria`, so it does not make its own extra LLM call to
auto-generate steps every run. GEval's scoring prompt uses `evaluation_steps`
only, never `criteria` - so both the anti-confusion framing and the "no
spec file, use your own knowledge" instruction must live in the steps
themselves.

The two calls are combined into a single TMF676Evaluation, which also
records which model (`model_used`) actually produced the score.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import List, Optional

from pydantic import BaseModel

from llm.gemini_deepeval import GeminiDeepEvalModel
from models.evaluation import Finding, TMF676Evaluation
from models.project_context import JavaClassInfo, ProjectContext

# Named so callers (e.g. the Streamlit presentation layer) can import the
# exact same string passed to GEval(name=...) rather than re-typing it.
METRIC_NAME = "TMF676 Compliance"

CRITERIA = (
    "The 'Actual Output' below is raw Java/Spring Boot source code (plus a "
    "summary of the endpoints it exposes) for a payment service - it is the "
    "artifact being reviewed, not a critique or evaluation written by "
    "someone else. Your job is to act as the reviewer and score the TMF676 "
    "COMPLIANCE OF THE IMPLEMENTATION ITSELF shown in Actual Output. Do not "
    "penalize Actual Output for 'not containing an evaluation' - it is "
    "expected to be plain source code and an endpoint summary.\n\n"
    "There is no TMF676 specification file provided to you. Use your own "
    "knowledge of the TM Forum TMF676 Payment Management API standard as "
    "the reference. Evaluate how closely this implementation, which claims "
    "to implement TMF676, actually conforms to it. Judge strictly against "
    "these dimensions:\n"
    "1. Resource modeling - does the implementation model a 'Payment' "
    "resource (and related sub-resources) the way TMF676 defines it, or is "
    "it a simplified, ad-hoc data model?\n"
    "2. Endpoint / URL patterns - do the exposed paths follow the TMF676 "
    "convention (e.g. a base path under /tmf-api/paymentManagement/v<major> "
    "and a /payment collection resource), or are they arbitrary?\n"
    "3. Payload / field structure - do the request/response payloads "
    "include the fields TMF676 expects for a Payment resource (e.g. id, "
    "href, standard identifiers, related party/account references, status "
    "with TMF676's defined state values), or only a minimal custom subset?\n"
    "4. Naming conventions - do resource, field, and endpoint names follow "
    "TMF676/TM Forum Open API naming conventions?\n"
    "5. Overall compliance - taken together, would this implementation "
    "pass as a genuine TMF676 Payment Management API implementation, or is "
    "it a same-domain but non-compliant custom API?\n"
    "6. Missing TMF676 features - name specific, concrete TMF676 "
    "capabilities or resource fields that are absent from this "
    "implementation (e.g. standard 'href', TMF676's payment state model, "
    "related party references, event/notification support), rather than "
    "speaking only in generalities.\n"
    "Be concrete: name the specific TMF676 expectations (fields, paths, "
    "state values, conventions) that are absent, rather than staying "
    "abstract. A low score is expected and correct if the implementation "
    "diverges substantially from TMF676 - do not inflate the score to be "
    "polite, and do not assume compliance that isn't demonstrated in the "
    "source shown."
)

# Passed to GEval as `evaluation_steps` so it skips auto-generating steps
# from CRITERIA on every run. GEval's scoring prompt only ever includes
# `evaluation_steps`, never `criteria` itself - so both the anti-confusion
# framing and the "no spec file provided" instruction must be repeated here.
EVALUATION_STEPS = [
    "Remember that 'Actual Output' is raw Java/Spring Boot source code (plus an endpoint summary) being reviewed, not a critique or evaluation written by someone else - score the TMF676 compliance of the implementation itself; do not penalize it for 'not containing an evaluation'.",
    "There is no TMF676 specification file provided - use your own knowledge of the TM Forum TMF676 Payment Management API standard as the reference, and evaluate how closely this implementation, which claims to implement TMF676, actually conforms to it.",
    "Check resource modeling: does the implementation model a 'Payment' resource (and related sub-resources) the way TMF676 defines it, or is it a simplified, ad-hoc data model?",
    "Check endpoint / URL patterns: do the exposed paths follow the TMF676 convention (e.g. a base path under /tmf-api/paymentManagement/v<major> and a /payment collection resource), or are they arbitrary?",
    "Check payload / field structure: do the request/response payloads include the fields TMF676 expects for a Payment resource (e.g. id, href, standard identifiers, related party/account references, status with TMF676's defined state values), or only a minimal custom subset?",
    "Check naming conventions: do resource, field, and endpoint names follow TMF676/TM Forum Open API naming conventions?",
    "Check overall compliance: taken together, would this implementation pass as a genuine TMF676 Payment Management API implementation, or is it a same-domain but non-compliant custom API?",
    "Name specific, concrete TMF676 capabilities or resource fields that are absent from this implementation (e.g. standard 'href', TMF676's payment state model, related party references, event/notification support), rather than speaking only in generalities.",
    "Assign a low score if the implementation diverges substantially from TMF676 - do not inflate the score to be polite, and do not assume compliance that isn't demonstrated in the source shown.",
]

_FINDINGS_PROMPT_TEMPLATE = """You are a TM Forum Open API compliance reviewer conducting a strict, honest TMF676 (Payment Management API) compliance review of a Java/Spring Boot payment service that claims to implement TMF676.

There is no TMF676 specification file attached. Rely on your own knowledge of the TMF676 standard as the reference point for this review.

Below is a summary of the endpoints this controller exposes, followed by the raw source code of the controller, its request/response DTOs, and its data-model entities.

Evaluate ONLY what is shown below against your knowledge of TMF676. Do not assume behavior that isn't there.

{criteria}

Endpoint summary:
{endpoint_summary}

Source code:
```
{source_bundle}
```

Return a strict, honest TMF676 compliance review. If the implementation diverges from TMF676 (e.g. non-standard resource paths, a payload missing standard TMF676 fields such as href or related party references, a status model that doesn't match TMF676's defined payment states, missing sub-resources or characteristics), you MUST report them as deviations - name the specific TMF676 expectation that is absent or violated, do not soften or omit them to be polite. If something genuinely does align with TMF676, do not invent a problem with it.
"""


class _StructuredAssessment(BaseModel):
    overall_assessment: str
    findings: List[Finding]
    reasoning: str


def _collect_target_classes(context: ProjectContext) -> List[JavaClassInfo]:
    """The classes central to TMF676 compliance, per HLD.md 4.4: the
    controller, its DTOs, and its data-model entities. Independent of the
    Business Logic and REST API evaluators - only ProjectContext is read."""
    return [
        *context.controllers,
        *context.dtos,
        *context.entities,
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


def _build_endpoint_summary(context: ProjectContext) -> str:
    """Renders the endpoint data already captured by the Project Reader
    (ProjectContext.controllers[*].endpoints), reused rather than
    re-derived from source."""
    lines: List[str] = []
    for controller in context.controllers:
        for ep in controller.endpoints:
            lines.append(
                f"  {ep.http_method} {ep.path}  "
                f"[request={ep.request_type or 'none'}, response={ep.response_type or 'none'}]  "
                f"-> {controller.class_name}.{ep.method_name}()"
            )
    return "\n".join(lines) if lines else "  (no endpoints captured)"


def _run_structured_assessment(
    model: GeminiDeepEvalModel, endpoint_summary: str, source_bundle: str
) -> _StructuredAssessment:
    prompt = _FINDINGS_PROMPT_TEMPLATE.format(
        criteria=CRITERIA, endpoint_summary=endpoint_summary, source_bundle=source_bundle
    )
    raw = model.generate(prompt, schema=_StructuredAssessment)
    data = json.loads(raw)
    return _StructuredAssessment(**data)


def _run_geval_score(
    model: GeminiDeepEvalModel, endpoint_summary: str, source_bundle: str
) -> tuple[float, str, Optional[str]]:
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
            "Java/Spring Boot source code and endpoint summary for a "
            "payment service that claims to implement the TM Forum TMF676 "
            "Payment Management API (controller, DTOs, and entities). No "
            "TMF676 specification file is provided; judge against your own "
            "knowledge of the standard."
        ),
        actual_output=f"Endpoint summary:\n{endpoint_summary}\n\nSource code:\n{source_bundle}",
    )
    metric.measure(test_case, _show_indicator=False)
    model_used = getattr(model, "_last_used_model", None)
    return float(metric.score), str(metric.reason), model_used


def evaluate_tmf676(
    service_path: Path,
    context: ProjectContext,
    model: Optional[GeminiDeepEvalModel] = None,
) -> TMF676Evaluation:
    """Runs the TMF676 Evaluator against the given ProjectContext only.

    `service_path` is required to resolve the relative file_path recorded
    in ProjectContext back into an absolute path so the raw source can be
    read (read-only). Deliberately does not accept BusinessLogicEvaluation
    or RestApiEvaluation - see module docstring.
    """
    model = model or GeminiDeepEvalModel()

    target_classes = _collect_target_classes(context)
    source_bundle = _build_source_bundle(service_path, target_classes)
    endpoint_summary = _build_endpoint_summary(context)

    assessment = _run_structured_assessment(model, endpoint_summary, source_bundle)
    score, geval_reason, model_used = _run_geval_score(model, endpoint_summary, source_bundle)

    reasoning = (
        f"{assessment.overall_assessment.strip()}\n\n"
        f"{assessment.reasoning.strip()}\n\n"
        f"Score rationale (DeepEval GEval): {geval_reason.strip()}"
    )

    return TMF676Evaluation(
        score=score,
        reasoning=reasoning,
        deviations=assessment.findings,
        model_used=model_used,
    )


def save_tmf676_evaluation(evaluation: TMF676Evaluation, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(evaluation.model_dump_json(indent=2), encoding="utf-8")
    return output_path
