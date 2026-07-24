"""Entry point for the AI Engineering Evaluation System.

Two commands, deliberately separated so LLM quota is only spent when
explicitly asked for:

    python main.py evaluate [path-to-payment-management-service]
        Runs Project Reader (HLD.md 4.1) -> Business Logic Evaluator
        (HLD.md 4.2) -> REST API Evaluator (HLD.md 4.3) -> TMF676 Evaluator
        (HLD.md 4.4) -> Maven Build Validation (HLD.md 4.5) -> Langfuse
        Trace Logging (HLD.md 4.6), and saves all outputs to
        ai-evaluator/output/*.json. This is the ONLY command that calls
        Gemini. The Java source under evaluation doesn't change between
        runs, so re-running this repeatedly to reproduce identical scores
        just burns quota for nothing - run it once, then use `report`
        against the saved outputs as many times as needed.

    python main.py report
        Reads the JSON files evaluate already saved and will (in a later
        module) render the Engineering Evaluation Report from them. Makes
        ZERO Gemini/Langfuse calls - it only reads files already on disk.

Business Logic and REST API are independent evaluations of ProjectContext
(conceptually parallel, run sequentially here); the point where both are
done is a synchronization join only - the TMF676 Evaluator that follows
reads ProjectContext alone, never their outputs, so its compliance
judgment is not biased by either of them (HLD.md 6). Maven Build
Validation runs no LLM and produces no score - it's a build-health gate,
not a scored dimension. One Langfuse trace is created per `evaluate` run,
with one child span per module (a "generation" sub-span for each actual
Gemini call within the three LLM-driven evaluators); if Langfuse
credentials aren't configured, tracing is skipped entirely and the
pipeline still runs identically. Read-only with respect to the Java
service: it reads payment-management-service from disk and writes only
inside ai-evaluator/output/. `mvn clean` deletes payment-management-
service's generated target/ directory (build output), but no source file,
pom.xml, or config file is ever modified.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_AI_EVALUATOR_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(_AI_EVALUATOR_ROOT))

from evaluators.business_logic_evaluator import (  # noqa: E402
    evaluate_business_logic,
    save_business_logic_evaluation,
)
from evaluators.rest_api_evaluator import (  # noqa: E402
    evaluate_rest_api,
    save_rest_api_evaluation,
)
from evaluators.tmf676_evaluator import (  # noqa: E402
    evaluate_tmf676,
    save_tmf676_evaluation,
)
from llm.gemini_deepeval import GeminiDeepEvalModel  # noqa: E402
from models.evaluation import (  # noqa: E402
    BuildValidationResult,
    BusinessLogicEvaluation,
    RestApiEvaluation,
    TMF676Evaluation,
)
from models.project_context import ProjectContext  # noqa: E402
from observability.langfuse_logger import (  # noqa: E402
    get_current_trace_id,
    get_langfuse_client,
    get_trace_url,
    register_evaluation_scores,
    start_module_span,
    start_pipeline_trace,
)
from reader.project_reader import ProjectReader  # noqa: E402
from report.report_generator import compute_overall_score  # noqa: E402
from validators.maven_validator import save_build_validation_result, validate_build  # noqa: E402

DEFAULT_SERVICE_PATH = _AI_EVALUATOR_ROOT.parent / "payment-management-service"
OUTPUT_DIR = _AI_EVALUATOR_ROOT / "output"
OUTPUT_FILE = OUTPUT_DIR / "project_context.json"
BUSINESS_LOGIC_OUTPUT_FILE = OUTPUT_DIR / "business_logic_evaluation.json"
REST_API_OUTPUT_FILE = OUTPUT_DIR / "rest_api_evaluation.json"
TMF676_OUTPUT_FILE = OUTPUT_DIR / "tmf676_evaluation.json"
BUILD_VALIDATION_OUTPUT_FILE = OUTPUT_DIR / "build_validation_result.json"


def run(service_path: Path) -> ProjectContext:
    return ProjectReader(service_path).read()


def write_output(context: ProjectContext) -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(context.model_dump_json(indent=2), encoding="utf-8")
    return OUTPUT_FILE


def print_summary(service_path: Path, context: ProjectContext, output_file: Path) -> None:
    line = "-" * 60
    print("=" * 60)
    print("AI Engineering Evaluation System - Project Reader")
    print("=" * 60)
    print(f"Service evaluated : {service_path}")
    print(f"Base package      : com.apex.payment")
    print(line)
    print(f"Packages          : {len(context.packages)}")
    print(f"Controllers       : {len(context.controllers)}")
    print(f"Services          : {len(context.services)}")
    print(f"Repositories      : {len(context.repositories)}")
    print(f"Entities          : {len(context.entities)}")
    print(f"DTOs              : {len(context.dtos)}")
    print(f"Clients           : {len(context.clients)}")
    print(f"Gateways          : {len(context.gateways)}")
    print(f"Tests             : {len(context.tests)}")
    print(line)
    if context.pom_xml:
        print(f"Java version      : {context.pom_xml.java_version}")
        print(
            f"Spring Boot ver.  : {context.pom_xml.spring_boot_version} "
            f"({context.pom_xml.spring_boot_version_source})"
        )
        print(f"Maven dependencies: {len(context.pom_xml.dependencies)}")
    else:
        print("pom.xml           : NOT FOUND")
    print(f"application.properties keys: {len(context.application_properties)}")
    print(line)
    print("Endpoints:")
    for controller in context.controllers:
        for ep in controller.endpoints:
            print(f"  {ep.http_method:<6} {ep.path:<20} -> {controller.class_name}.{ep.method_name}()")
    print(line)
    print(f"Output written to : {output_file}")
    print("=" * 60)


def print_business_logic_summary(evaluation: BusinessLogicEvaluation, output_file: Path) -> None:
    _print_evaluation_summary(
        "Business Logic Evaluator", evaluation, output_file, items=evaluation.findings
    )


def print_rest_api_summary(evaluation: RestApiEvaluation, output_file: Path) -> None:
    _print_evaluation_summary("REST API Evaluator", evaluation, output_file, items=evaluation.findings)


def print_tmf676_summary(evaluation: TMF676Evaluation, output_file: Path) -> None:
    _print_evaluation_summary(
        "TMF676 Evaluator",
        evaluation,
        output_file,
        items=evaluation.deviations,
        items_label="Deviations",
    )


def _print_evaluation_summary(title: str, evaluation, output_file: Path, items, items_label: str = "Findings") -> None:
    line = "-" * 60
    print("=" * 60)
    print(title)
    print("=" * 60)
    print(f"Score (0-1)       : {evaluation.score:.2f}   ({evaluation.score * 10:.1f} / 10)")
    print(f"Model used        : {evaluation.model_used or 'unknown'}")
    print(line)
    print("Reasoning:")
    print(evaluation.reasoning)
    print(line)
    print(f"{items_label} ({len(items)}):")
    severity_rank = {"critical": 0, "major": 1, "minor": 2, "info": 3}
    top_items = sorted(items, key=lambda f: severity_rank.get(f.severity, 99))
    for item in top_items:
        print(f"  [{item.severity.upper():<8}] {item.description}")
    print(line)
    print(f"Output written to : {output_file}")
    print("=" * 60)


def print_build_validation_summary(result: BuildValidationResult, output_file: Path) -> None:
    line = "-" * 60
    print("=" * 60)
    print("Maven Build Validation  (build-health gate - not a scored dimension)")
    print("=" * 60)
    status = "SUCCESS" if result.build_success else "FAILURE"
    print(f"Build result      : {status}")
    if result.failure_category:
        print(f"Failure category  : {result.failure_category}")
    print(f"Duration          : {result.duration_ms:.0f} ms")
    print(line)
    tr = result.test_results
    if tr.ran:
        print(f"Tests run: {tr.tests_run}  Passed: {tr.passed}  Failed: {tr.failed}  Skipped: {tr.skipped}")
    else:
        print("Tests run: none (test phase did not execute)")
    print(line)
    print(f"Output written to : {output_file}")
    print("=" * 60)


def run_evaluate(service_path: Path) -> None:
    """Runs the full evaluate stage: Project Reader + the 3 LLM evaluators +
    Maven + Langfuse tracing. The only code path in this file that calls
    Gemini or Langfuse."""
    import time
    from datetime import datetime, timezone

    if not service_path.exists():
        print(f"ERROR: service path does not exist: {service_path}", file=sys.stderr)
        sys.exit(1)

    context = run(service_path)
    output_file = write_output(context)
    print_summary(service_path, context, output_file)

    langfuse_client = get_langfuse_client()
    trace_id: Optional[str] = None

    with start_pipeline_trace(langfuse_client, str(service_path)) as root_span:
        trace_id = get_current_trace_id(langfuse_client)

        # One shared, Langfuse-instrumented Gemini model for all three
        # LLM-driven evaluators - see llm/gemini_deepeval.py docstring for
        # why instrumenting the shared model wrapper (rather than each
        # evaluator) is the minimal-touch way to capture every real
        # prompt/response per HLD.md 9.
        model = GeminiDeepEvalModel(langfuse_client=langfuse_client)

        print()
        started_at = datetime.now(timezone.utc)
        t0 = time.monotonic()
        with start_module_span(
            langfuse_client, "Business Logic Evaluation", input_data={"service_path": str(service_path)}
        ) as span:
            business_logic_evaluation = evaluate_business_logic(service_path, context, model=model)
            span.update(
                output=business_logic_evaluation.model_dump(),
                metadata={
                    "score": business_logic_evaluation.score,
                    "reasoning": business_logic_evaluation.reasoning,
                    "findings": [f.model_dump() for f in business_logic_evaluation.findings],
                    "started_at": started_at.isoformat(),
                    "completed_at": datetime.now(timezone.utc).isoformat(),
                    "duration_ms": (time.monotonic() - t0) * 1000,
                },
            )
        business_logic_output_file = save_business_logic_evaluation(
            business_logic_evaluation, BUSINESS_LOGIC_OUTPUT_FILE
        )
        print_business_logic_summary(business_logic_evaluation, business_logic_output_file)

        print()
        started_at = datetime.now(timezone.utc)
        t0 = time.monotonic()
        with start_module_span(
            langfuse_client, "REST API Evaluation", input_data={"service_path": str(service_path)}
        ) as span:
            rest_api_evaluation = evaluate_rest_api(service_path, context, model=model)
            span.update(
                output=rest_api_evaluation.model_dump(),
                metadata={
                    "score": rest_api_evaluation.score,
                    "reasoning": rest_api_evaluation.reasoning,
                    "findings": [f.model_dump() for f in rest_api_evaluation.findings],
                    "started_at": started_at.isoformat(),
                    "completed_at": datetime.now(timezone.utc).isoformat(),
                    "duration_ms": (time.monotonic() - t0) * 1000,
                },
            )
        rest_api_output_file = save_rest_api_evaluation(rest_api_evaluation, REST_API_OUTPUT_FILE)
        print_rest_api_summary(rest_api_evaluation, rest_api_output_file)

        # Synchronization join: Business Logic and REST API are both done
        # here. TMF676 reads ProjectContext only - not either evaluation
        # above - see evaluators/tmf676_evaluator.py.
        print()
        started_at = datetime.now(timezone.utc)
        t0 = time.monotonic()
        with start_module_span(
            langfuse_client, "TMF676 Evaluation", input_data={"service_path": str(service_path)}
        ) as span:
            tmf676_evaluation = evaluate_tmf676(service_path, context, model=model)
            span.update(
                output=tmf676_evaluation.model_dump(),
                metadata={
                    "score": tmf676_evaluation.score,
                    "reasoning": tmf676_evaluation.reasoning,
                    "deviations": [d.model_dump() for d in tmf676_evaluation.deviations],
                    "started_at": started_at.isoformat(),
                    "completed_at": datetime.now(timezone.utc).isoformat(),
                    "duration_ms": (time.monotonic() - t0) * 1000,
                },
            )
        tmf676_output_file = save_tmf676_evaluation(tmf676_evaluation, TMF676_OUTPUT_FILE)
        print_tmf676_summary(tmf676_evaluation, tmf676_output_file)

        print()
        started_at = datetime.now(timezone.utc)
        with start_module_span(
            langfuse_client, "Maven Build Validation", input_data={"service_path": str(service_path)}
        ) as span:
            build_validation_result = validate_build(service_path)
            span.update(
                output=build_validation_result.model_dump(),
                metadata={
                    "build_success": build_validation_result.build_success,
                    "failure_category": build_validation_result.failure_category,
                    "test_results": build_validation_result.test_results.model_dump(),
                    "started_at": started_at.isoformat(),
                    "completed_at": datetime.now(timezone.utc).isoformat(),
                    "duration_ms": build_validation_result.duration_ms,
                },
            )
        build_validation_output_file = save_build_validation_result(
            build_validation_result, BUILD_VALIDATION_OUTPUT_FILE
        )
        print_build_validation_summary(build_validation_result, build_validation_output_file)

        # Purely observational summary of the run just performed - does not
        # feed back into, alter, or recompute any evaluation result.
        root_span.update(
            output={
                "business_logic_score": business_logic_evaluation.score,
                "rest_api_score": rest_api_evaluation.score,
                "tmf676_score": tmf676_evaluation.score,
                "build_success": build_validation_result.build_success,
                "build_failure_category": build_validation_result.failure_category,
            }
        )

        # Register the same four numbers as first-class Langfuse Score
        # objects (not just span metadata/output above) so they appear on
        # Langfuse's Scores dashboard page, which only reads registered
        # Score objects. Purely additive logging - does not alter any score.
        overall_score, weighted_score, gate_applied = compute_overall_score(
            business_logic_evaluation.score,
            rest_api_evaluation.score,
            tmf676_evaluation.score,
            build_validation_result.build_success,
        )
        register_evaluation_scores(
            langfuse_client,
            trace_id,
            business_logic_score=business_logic_evaluation.score,
            business_logic_model=business_logic_evaluation.model_used,
            rest_api_score=rest_api_evaluation.score,
            rest_api_model=rest_api_evaluation.model_used,
            tmf676_score=tmf676_evaluation.score,
            tmf676_model=tmf676_evaluation.model_used,
            overall_score=overall_score,
            overall_comment=(
                f"weighted={weighted_score:.3f}, build_success={build_validation_result.build_success}"
                + (", build-health gate applied" if gate_applied else "")
            ),
        )

    if langfuse_client is not None:
        langfuse_client.flush()

    print()
    print("=" * 60)
    print("Langfuse Trace")
    print("=" * 60)
    if langfuse_client is None:
        print("Tracing disabled: LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY not configured in .env.")
    elif trace_id is None:
        print("Tracing was enabled but no trace_id was captured (check Langfuse connectivity).")
    else:
        url = get_trace_url(langfuse_client, trace_id)
        print(f"Trace ID  : {trace_id}")
        print(f"Trace URL : {url}")
    print("=" * 60)


def run_report() -> None:
    """Runs the report stage (HLD.md 4.7): renders the Engineering
    Evaluation Report from already-saved evaluate output. Makes ZERO Gemini
    or Langfuse calls - no model, no client, no network is touched anywhere
    in this function or report/report_generator.py; it only reads files
    already on disk and writes one Markdown file."""
    from report.report_generator import MissingOutputError, generate_report

    try:
        report_path, final_score = generate_report(OUTPUT_DIR)
    except MissingOutputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    print("=" * 60)
    print("Engineering Evaluation Report")
    print("=" * 60)
    print(f"Overall Score     : {final_score * 10:.1f} / 10")
    print(f"Report written to : {report_path}")
    print("=" * 60)


def main() -> None:
    parser = argparse.ArgumentParser(description="AI Engineering Evaluation System")
    subparsers = parser.add_subparsers(dest="command")

    evaluate_parser = subparsers.add_parser(
        "evaluate", help="Run Project Reader + LLM evaluators + Maven; saves outputs. Calls Gemini/Langfuse."
    )
    evaluate_parser.add_argument(
        "service_path", nargs="?", default=None, help="Path to payment-management-service (default: repo's own copy)"
    )

    subparsers.add_parser("report", help="Read saved outputs and summarize them. Makes no Gemini/Langfuse calls.")

    args = parser.parse_args()
    command = args.command or "evaluate"

    if command == "evaluate":
        service_path = (
            Path(args.service_path).resolve() if getattr(args, "service_path", None) else DEFAULT_SERVICE_PATH.resolve()
        )
        run_evaluate(service_path)
    elif command == "report":
        run_report()


if __name__ == "__main__":
    main()
