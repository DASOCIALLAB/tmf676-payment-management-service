"""REST API Evaluator — HLD.md section 4.3.

Read-only with respect to the Java service: reads the raw .java source of
the REST-facing classes (the controller, plus its request/response DTOs),
because the defects that matter (missing validation, imprecise response
typing, non-RESTful status handling) live in the method bodies and
annotations that the Project Reader's signature-level ProjectContext
summary only partially captures. Also uses the endpoint data the Project
Reader already extracted (ProjectContext.controllers[*].endpoints) so the
evaluator doesn't have to re-derive HTTP method/path/request/response
mappings from scratch.

Two Gemini calls are made per run, mirroring business_logic_evaluator.py:
  1. A direct structured-JSON call asking for an overall assessment, a list
     of specific findings, and reasoning (HLD requirement: structured
     output, not just prose).
  2. A DeepEval GEval metric call, scored by the same Gemini model, which
     produces the numeric 0-1 score (HLD requirement: the score comes from
     DeepEval, not from free-text).

GEval is given explicit `evaluation_steps` (derived from CRITERIA below)
rather than only `criteria`, so it does not make its own extra LLM call to
auto-generate steps every run. GEval's scoring prompt uses `evaluation_steps`
only, never `criteria` - so the "Actual Output is code to review, not a
critique" framing must live in the steps themselves.

The two calls are combined into a single RestApiEvaluation, which also
records which model (`model_used`) actually produced the score.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import List, Optional

from pydantic import BaseModel

from llm.gemini_deepeval import GeminiDeepEvalModel
from models.evaluation import Finding, RestApiEvaluation
from models.project_context import JavaClassInfo, ProjectContext

# Named so callers (e.g. the Streamlit presentation layer) can import the
# exact same string passed to GEval(name=...) rather than re-typing it.
METRIC_NAME = "REST API Design Quality"

CRITERIA = (
    "The 'Actual Output' below is raw Java/Spring Boot source code (plus a "
    "summary of the endpoints it exposes) for a payment service's REST API "
    "layer - it is the artifact being reviewed, not a critique or evaluation "
    "written by someone else. Your job is to act as the reviewer and score "
    "the QUALITY OF THE API DESIGN ITSELF shown in Actual Output. Do not "
    "penalize Actual Output for 'not containing an evaluation' - it is "
    "expected to be plain source code and an endpoint summary.\n\n"
    "Evaluate the REST API design quality of this Spring Boot payment "
    "service's controller and its request/response DTOs. Judge strictly "
    "against these dimensions, using only what is present in the provided "
    "source code and endpoint summary:\n"
    "1. Endpoint design - are the exposed endpoints well-named, resource-"
    "oriented, and consistently structured (paths, versioning, nesting)?\n"
    "2. Request models - is the request DTO well-formed, correctly bindable "
    "by the framework, and does it capture the right fields for the "
    "operation?\n"
    "3. Response models - is the response DTO well-formed and does it "
    "accurately represent the true state of the resource?\n"
    "4. HTTP method usage - are GET/POST/PUT/DELETE/PATCH used according "
    "to their semantics for each operation?\n"
    "5. HTTP status codes - are appropriate status codes used or implied "
    "for success and error cases (e.g. 201 Created, 404 Not Found, 400 Bad "
    "Request), rather than defaulting to 200/500 for everything?\n"
    "6. Input validation - is the incoming request validated (e.g. via "
    "Bean Validation annotations and @Valid) before being processed?\n"
    "7. REST best practices - overall adherence to REST conventions: "
    "statelessness, correct use of path/query parameters, idempotency, and "
    "predictable error responses.\n"
    "A low score is expected and correct if the API has real, concrete "
    "defects in these dimensions - do not inflate the score to be polite."
)

# Passed to GEval as `evaluation_steps` so it skips auto-generating steps
# from CRITERIA on every run. Step 1 carries the same anti-confusion framing
# as CRITERIA's opening paragraph - GEval's scoring prompt only ever
# includes `evaluation_steps`, never `criteria` itself.
EVALUATION_STEPS = [
    "Remember that 'Actual Output' is raw Java/Spring Boot source code (plus an endpoint summary) being reviewed, not a critique or evaluation written by someone else - score the quality of the API design itself; do not penalize it for 'not containing an evaluation'.",
    "Check endpoint design: are the exposed endpoints well-named, resource-oriented, and consistently structured (paths, versioning, nesting)?",
    "Check request models: is the request DTO well-formed, correctly bindable by the framework, and does it capture the right fields for the operation?",
    "Check response models: is the response DTO well-formed and does it accurately represent the true state of the resource?",
    "Check HTTP method usage: are GET/POST/PUT/DELETE/PATCH used according to their semantics for each operation?",
    "Check HTTP status codes: are appropriate status codes used or implied for success and error cases (e.g. 201 Created, 404 Not Found, 400 Bad Request), rather than defaulting to 200/500 for everything?",
    "Check input validation: is the incoming request validated (e.g. via Bean Validation annotations and @Valid) before being processed?",
    "Check REST best practices: statelessness, correct use of path/query parameters, idempotency, and predictable error responses.",
    "Assign a low score if the API has real, concrete defects in the dimensions above - do not inflate the score to be polite.",
]

_FINDINGS_PROMPT_TEMPLATE = """You are a senior Java/Spring Boot engineer conducting a strict, honest REST API design review of a payment service.

Below is a summary of the endpoints this controller exposes, followed by the raw source code of the controller and its request/response DTOs.

Evaluate ONLY what is shown below. Do not assume behavior that isn't there.

{criteria}

Endpoint summary:
{endpoint_summary}

Source code:
```
{source_bundle}
```

Return a strict, honest REST API design review. If the API has real, concrete defects (e.g. missing @Valid/validation annotations, no error-specific status codes, a DTO that can't be deserialized or populated cleanly, non-RESTful paths, a response that doesn't reflect true resource state), you MUST report them as findings - do not soften or omit them to be polite. If something is genuinely fine, do not invent a problem with it.
"""


class _StructuredAssessment(BaseModel):
    overall_assessment: str
    findings: List[Finding]
    reasoning: str


def _collect_target_classes(context: ProjectContext) -> List[JavaClassInfo]:
    """The classes central to REST API design, per HLD.md 4.3: the
    controller plus its request/response DTOs."""
    return [
        *context.controllers,
        *context.dtos,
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
    (ProjectContext.controllers[*].endpoints), so the evaluator reuses
    that extraction instead of re-deriving it from source."""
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
            "payment service's REST API layer (controller and request/"
            "response DTOs)."
        ),
        actual_output=f"Endpoint summary:\n{endpoint_summary}\n\nSource code:\n{source_bundle}",
    )
    metric.measure(test_case, _show_indicator=False)
    model_used = getattr(model, "_last_used_model", None)
    return float(metric.score), str(metric.reason), model_used


def evaluate_rest_api(
    service_path: Path,
    context: ProjectContext,
    model: Optional[GeminiDeepEvalModel] = None,
) -> RestApiEvaluation:
    """Runs the REST API Evaluator against the given ProjectContext.

    `service_path` is required to resolve the relative file_path recorded
    in ProjectContext back into an absolute path so the raw source can be
    read (read-only).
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

    return RestApiEvaluation(
        score=score,
        reasoning=reasoning,
        findings=assessment.findings,
        model_used=model_used,
    )


def save_rest_api_evaluation(evaluation: RestApiEvaluation, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(evaluation.model_dump_json(indent=2), encoding="utf-8")
    return output_path
