"""Engineering Report Generator — HLD.md section 4.7.

The report stage of the evaluate/report split. Reads the five JSON files
`evaluate` already saved to ai-evaluator/output/ and renders a single
Markdown Engineering Evaluation Report from them.

Makes ZERO Gemini calls and ZERO Langfuse calls - no LLM, no network calls
anywhere in this module. Deliberately reads local JSON only rather than
querying Langfuse for the same data: Langfuse's read/query API has been
observed to lag behind writes by several seconds even after the writing
client calls `.flush()` (confirmed while building Module 6), which makes it
an unreliable source for a report that needs to run immediately after
`evaluate` completes. Local JSON has no such lag.

Read-only with respect to the Java service: this module never touches
payment-management-service. It only reads files this same system already
wrote to ai-evaluator/output/ during a prior `evaluate` run.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Tuple

from models.evaluation import (
    BuildValidationResult,
    BusinessLogicEvaluation,
    Finding,
    RestApiEvaluation,
    TMF676Evaluation,
)
from models.project_context import PackageInfo, ProjectContext

# ---------------------------------------------------------------------------
# Overall Score computation (HLD.md section 7)
# ---------------------------------------------------------------------------

# Weights for the three semantic evaluation dimensions in the Overall Score
# roll-up. Visible, named, and adjustable right here - default is equal
# weighting. Must sum to 1.0 (enforced by the assertion below).
BUSINESS_LOGIC_WEIGHT = 1 / 3
REST_API_WEIGHT = 1 / 3
TMF676_WEIGHT = 1 / 3

assert abs(BUSINESS_LOGIC_WEIGHT + REST_API_WEIGHT + TMF676_WEIGHT - 1.0) < 1e-9, (
    "Overall Score weights must sum to 1.0"
)

# HLD.md section 7: Maven Build Validation is a binary build-health GATE,
# not a fourth score blended into the average. A service that does not
# compile cannot be considered engineering-sound regardless of how well its
# code reads, so a failed build caps the Overall Score at this ceiling
# instead of being averaged in. On the 0-1 internal scale - 0.3 == 3.0/10
# displayed. Adjust here if a different ceiling is wanted.
BUILD_FAILURE_SCORE_CEILING = 0.3


def compute_overall_score(
    business_logic_score: float,
    rest_api_score: float,
    tmf676_score: float,
    build_success: bool,
) -> Tuple[float, float, bool]:
    """Returns (final_score, pre_gate_weighted_score, gate_applied).

    `final_score` is what's reported as the Overall Score. `pre_gate_weighted_score`
    is the plain weighted average computed before the build gate is considered,
    kept separately so the report can show both and make the gate's effect
    visible rather than silently folding it into one number.
    """
    weighted = (
        business_logic_score * BUSINESS_LOGIC_WEIGHT
        + rest_api_score * REST_API_WEIGHT
        + tmf676_score * TMF676_WEIGHT
    )

    if not build_success:
        # --- Build-health gate (explicit, not hidden) ---
        # A cap, not a deduction: a broken build is disqualifying on its
        # own, so this is min() against a ceiling rather than a weighted
        # term subtracted from the average.
        final = min(weighted, BUILD_FAILURE_SCORE_CEILING)
        return final, weighted, final < weighted

    return weighted, weighted, False


# ---------------------------------------------------------------------------
# Loading saved evaluate output
# ---------------------------------------------------------------------------

REQUIRED_FILES = {
    "project_context": "project_context.json",
    "business_logic": "business_logic_evaluation.json",
    "rest_api": "rest_api_evaluation.json",
    "tmf676": "tmf676_evaluation.json",
    "build_validation": "build_validation_result.json",
}


class MissingOutputError(RuntimeError):
    """Raised when one or more required evaluate output files are absent."""


class LoadedOutputs:
    def __init__(
        self,
        project_context: ProjectContext,
        business_logic: BusinessLogicEvaluation,
        rest_api: RestApiEvaluation,
        tmf676: TMF676Evaluation,
        build_validation: BuildValidationResult,
    ):
        self.project_context = project_context
        self.business_logic = business_logic
        self.rest_api = rest_api
        self.tmf676 = tmf676
        self.build_validation = build_validation


def load_all_outputs(output_dir: Path) -> LoadedOutputs:
    """Reads the five required JSON files from output_dir. Raises
    MissingOutputError (naming the missing files and the fix) if any are
    absent. Pure local file I/O - no Gemini, no Langfuse, no network."""
    missing = [filename for filename in REQUIRED_FILES.values() if not (output_dir / filename).exists()]
    if missing:
        raise MissingOutputError(
            "Missing required output file(s): "
            + ", ".join(missing)
            + f" in {output_dir}. Run 'python main.py evaluate' first to generate them."
        )

    def _load(filename: str) -> dict:
        return json.loads((output_dir / filename).read_text(encoding="utf-8"))

    return LoadedOutputs(
        project_context=ProjectContext.model_validate(_load(REQUIRED_FILES["project_context"])),
        business_logic=BusinessLogicEvaluation.model_validate(_load(REQUIRED_FILES["business_logic"])),
        rest_api=RestApiEvaluation.model_validate(_load(REQUIRED_FILES["rest_api"])),
        tmf676=TMF676Evaluation.model_validate(_load(REQUIRED_FILES["tmf676"])),
        build_validation=BuildValidationResult.model_validate(_load(REQUIRED_FILES["build_validation"])),
    )


# ---------------------------------------------------------------------------
# Rendering helpers
# ---------------------------------------------------------------------------

_SEVERITY_RANK = {"critical": 0, "major": 1, "minor": 2, "info": 3}


def _sorted_findings(findings: List[Finding]) -> List[Finding]:
    return sorted(findings, key=lambda f: _SEVERITY_RANK.get(f.severity, 99))


def _findings_table(findings: List[Finding]) -> str:
    if not findings:
        return "_No findings reported._\n"
    lines = ["| Severity | Description |", "|---|---|"]
    for f in _sorted_findings(findings):
        description = f.description.replace("|", "\\|")
        lines.append(f"| {f.severity.upper()} | {description} |")
    return "\n".join(lines) + "\n"


def _infer_base_package(packages: List[PackageInfo]) -> str:
    if not packages:
        return "(unknown)"
    return min(packages, key=lambda p: len(p.name)).name


def _score10(score: float) -> str:
    return f"{score * 10:.1f}/10"


def _extract_compile_errors(output_log: str) -> List[str]:
    """Pulls the concrete compiler error line(s) (Maven lines containing
    both '[ERROR]' and '.java:') out of the full build log, so the report
    can show the actual defect instead of the whole Maven log. Maven
    typically prints the same error twice (once during compilation, once in
    its final failure recap) - de-duplicated here, order preserved."""
    seen = set()
    result = []
    for line in output_log.splitlines():
        stripped = line.strip()
        if "[ERROR]" in stripped and ".java:" in stripped and stripped not in seen:
            seen.add(stripped)
            result.append(stripped)
    return result


# ---------------------------------------------------------------------------
# Section renderers
# ---------------------------------------------------------------------------


def _render_executive_summary(outputs: LoadedOutputs, final_score: float) -> str:
    build = outputs.build_validation
    bl, rest, tmf = outputs.business_logic, outputs.rest_api, outputs.tmf676

    lines = ["## 1. Executive Summary", ""]
    lines.append(f"**Overall Score: {_score10(final_score)}**")
    lines.append("")

    if not build.build_success:
        lines.append(
            f"**The service does NOT currently compile** (`{build.failure_category}`). "
            f"This alone makes it unsuitable for deployment, independent of any other "
            f"finding below."
        )
        lines.append("")

    quality_band = "poor" if final_score < 0.4 else "mixed" if final_score < 0.7 else "solid"
    lines.append(
        f"Independent of the build failure, engineering quality is {quality_band} across "
        f"the three dimensions evaluated: business logic ({_score10(bl.score)}), REST API "
        f"design ({_score10(rest.score)}), and TMF676 specification compliance "
        f"({_score10(tmf.score)}). The issues identified below are concrete and "
        f"reproducible, not stylistic - this reads as an early prototype, not a "
        f"production- or specification-ready implementation."
    )
    lines.append("")
    return "\n".join(lines)


def _render_architecture_summary(context: ProjectContext) -> str:
    lines = ["## 2. Architecture Summary", ""]

    base_package = _infer_base_package(context.packages)
    lines.append(f"**Base package:** `{base_package}`")
    lines.append("")

    lines.append("**Module structure (packages):**")
    lines.append("")
    lines.append("| Package | Classes |")
    lines.append("|---|---|")
    for pkg in context.packages:
        classes = ", ".join(f"`{c}`" for c in pkg.classes)
        lines.append(f"| `{pkg.name}` | {classes} |")
    lines.append("")

    def _layer_line(label: str, classes) -> str:
        if not classes:
            return f"- **{label}:** _none_"
        names = ", ".join(f"`{c.class_name}`" for c in classes)
        return f"- **{label}:** {names}"

    lines.append("**Layers:**")
    lines.append("")
    lines.append(_layer_line("Controllers", context.controllers))
    lines.append(_layer_line("Services", context.services))
    lines.append(_layer_line("Repositories", context.repositories))
    lines.append(_layer_line("Entities", context.entities))
    lines.append(_layer_line("DTOs", context.dtos))
    lines.append(_layer_line("Clients", context.clients))
    lines.append(_layer_line("Gateways", context.gateways))
    lines.append(_layer_line("Tests", context.tests))
    lines.append("")

    lines.append("**Endpoints:**")
    lines.append("")
    any_endpoints = any(c.endpoints for c in context.controllers)
    if any_endpoints:
        lines.append("| Method | Path | Request | Response | Handler |")
        lines.append("|---|---|---|---|---|")
        for controller in context.controllers:
            for ep in controller.endpoints:
                lines.append(
                    f"| {ep.http_method} | `{ep.path}` | {ep.request_type or '-'} | "
                    f"{ep.response_type or '-'} | `{controller.class_name}.{ep.method_name}()` |"
                )
    else:
        lines.append("_No endpoints captured._")
    lines.append("")

    lines.append("**Tech stack:**")
    lines.append("")
    if context.pom_xml:
        pom = context.pom_xml
        lines.append(f"- Java version: `{pom.java_version or 'unknown'}`")
        source_note = f" ({pom.spring_boot_version_source})" if pom.spring_boot_version_source else ""
        lines.append(f"- Spring Boot version: `{pom.spring_boot_version or 'unknown'}`{source_note}")
        lines.append("- Key dependencies:")
        for dep in pom.dependencies:
            version = f":{dep.version}" if dep.version else ""
            scope = f" _(scope: {dep.scope})_" if dep.scope else ""
            lines.append(f"  - `{dep.group_id}:{dep.artifact_id}{version}`{scope}")
    else:
        lines.append("_pom.xml not found._")
    lines.append("")

    return "\n".join(lines)


def _render_business_logic_section(evaluation: BusinessLogicEvaluation) -> str:
    lines = ["## 3. Business Logic Findings", ""]
    lines.append(f"**Score:** {_score10(evaluation.score)}  ")
    lines.append(f"**Model used:** `{evaluation.model_used or 'unknown'}`")
    lines.append("")
    lines.append("**Reasoning:**")
    lines.append("")
    lines.append(evaluation.reasoning)
    lines.append("")
    lines.append(f"**Findings ({len(evaluation.findings)}):**")
    lines.append("")
    lines.append(_findings_table(evaluation.findings))
    return "\n".join(lines)


def _render_rest_api_section(evaluation: RestApiEvaluation) -> str:
    lines = ["## 4. REST API Findings", ""]
    lines.append(f"**Score:** {_score10(evaluation.score)}  ")
    lines.append(f"**Model used:** `{evaluation.model_used or 'unknown'}`")
    lines.append("")
    lines.append("**Reasoning:**")
    lines.append("")
    lines.append(evaluation.reasoning)
    lines.append("")
    lines.append(f"**Findings ({len(evaluation.findings)}):**")
    lines.append("")
    lines.append(_findings_table(evaluation.findings))
    return "\n".join(lines)


def _render_tmf676_section(evaluation: TMF676Evaluation) -> str:
    lines = ["## 5. TMF676 Compliance Findings", ""]
    lines.append(f"**Score:** {_score10(evaluation.score)}  ")
    lines.append(f"**Model used:** `{evaluation.model_used or 'unknown'}`")
    lines.append("")
    lines.append(
        "> **Known limitation (HLD.md section 8):** no TMF676 specification file is "
        "embedded in or referenced by this system. This assessment is an informed, "
        "LLM-derived opinion based on the model's own knowledge of the TM Forum TMF676 "
        "standard, not a verified diff against an authoritative schema."
    )
    lines.append("")
    lines.append("**Reasoning:**")
    lines.append("")
    lines.append(evaluation.reasoning)
    lines.append("")
    lines.append(f"**Deviations ({len(evaluation.deviations)}):**")
    lines.append("")
    lines.append(_findings_table(evaluation.deviations))
    return "\n".join(lines)


def _render_build_validation_section(build: BuildValidationResult) -> str:
    lines = ["## 6. Build Validation", ""]
    status = "PASSED" if build.build_success else "FAILED"
    lines.append(f"**Build result: {status}**")
    lines.append("")
    if build.failure_category:
        lines.append(f"**Failure category:** `{build.failure_category}`")
        lines.append("")

    compile_errors = _extract_compile_errors(build.output_log)
    if compile_errors:
        lines.append("**Compilation error(s):**")
        lines.append("")
        lines.append("```")
        lines.extend(compile_errors)
        lines.append("```")
        lines.append("")

    tr = build.test_results
    if tr.ran:
        lines.append(
            f"**Tests:** {tr.tests_run} run, {tr.passed} passed, {tr.failed} failed, "
            f"{tr.skipped} skipped."
        )
    else:
        lines.append(
            "**Tests:** none ran - the build did not reach the test phase because "
            "compilation failed first."
        )
    lines.append("")
    lines.append(f"**Duration:** {build.duration_ms:.0f} ms")
    lines.append("")
    return "\n".join(lines)


def _render_overall_score_section(
    final_score: float,
    weighted_score: float,
    gate_applied: bool,
    bl: BusinessLogicEvaluation,
    rest: RestApiEvaluation,
    tmf: TMF676Evaluation,
) -> str:
    lines = ["## 7. Overall Score", ""]
    lines.append(f"**Overall Score: {_score10(final_score)}**")
    lines.append("")
    lines.append("**How it was computed:**")
    lines.append("")
    lines.append("1. Weighted average of the three semantic scores:")
    lines.append("")
    lines.append("   | Dimension | Score (0-1) | Weight | Contribution |")
    lines.append("   |---|---|---|---|")
    lines.append(
        f"   | Business Logic | {bl.score:.2f} | {BUSINESS_LOGIC_WEIGHT:.3f} | "
        f"{bl.score * BUSINESS_LOGIC_WEIGHT:.3f} |"
    )
    lines.append(
        f"   | REST API | {rest.score:.2f} | {REST_API_WEIGHT:.3f} | "
        f"{rest.score * REST_API_WEIGHT:.3f} |"
    )
    lines.append(
        f"   | TMF676 Compliance | {tmf.score:.2f} | {TMF676_WEIGHT:.3f} | "
        f"{tmf.score * TMF676_WEIGHT:.3f} |"
    )
    lines.append(f"   | **Weighted average** | | | **{weighted_score:.3f}** |")
    lines.append("")
    if gate_applied:
        lines.append(
            f"2. **Build-health gate applied.** Maven build validation reported "
            f"`build_success: false`. Per HLD.md section 7, a non-building service cannot "
            f"be considered engineering-sound regardless of its semantic scores, so the "
            f"weighted average ({weighted_score:.3f}) is capped at "
            f"`BUILD_FAILURE_SCORE_CEILING = {BUILD_FAILURE_SCORE_CEILING}` rather than "
            f"reported as-is."
        )
        lines.append("")
        lines.append(
            f"   **Final Overall Score = min({weighted_score:.3f}, "
            f"{BUILD_FAILURE_SCORE_CEILING}) = {final_score:.3f}** ({_score10(final_score)})"
        )
    else:
        lines.append(
            "2. Build validation passed, so no gate/cap was applied - the weighted "
            "average is the final score."
        )
    lines.append("")
    return "\n".join(lines)


def _render_recommendations_section(
    bl: BusinessLogicEvaluation,
    rest: RestApiEvaluation,
    tmf: TMF676Evaluation,
    build: BuildValidationResult,
) -> str:
    lines = ["## 8. Recommendations", ""]
    lines.append(
        "Derived directly from the findings/deviations above, combined across all three "
        "evaluations and prioritized by severity (critical first). No new analysis is "
        "performed here - each item restates an already-identified defect as an action."
    )
    lines.append("")

    items: List[Tuple[str, str, str]] = []
    if not build.build_success:
        compile_errors = _extract_compile_errors(build.output_log)
        detail = compile_errors[0] if compile_errors else f"resolve the {build.failure_category} reported by Maven"
        items.append(("critical", "Build", f"Fix the build - {detail}"))
    for f in bl.findings:
        items.append((f.severity, "Business Logic", f.description))
    for f in rest.findings:
        items.append((f.severity, "REST API", f.description))
    for f in tmf.deviations:
        items.append((f.severity, "TMF676", f.description))

    items.sort(key=lambda item: _SEVERITY_RANK.get(item[0], 99))

    for i, (severity, source, description) in enumerate(items, start=1):
        lines.append(f"{i}. **[{severity.upper()}, {source}]** {description}")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Top-level entry points
# ---------------------------------------------------------------------------


def render_report(outputs: LoadedOutputs) -> Tuple[str, float]:
    """Builds the full Markdown report text. Returns (markdown, final_score)."""
    final_score, weighted_score, gate_applied = compute_overall_score(
        outputs.business_logic.score,
        outputs.rest_api.score,
        outputs.tmf676.score,
        outputs.build_validation.build_success,
    )

    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    sections = [
        "# Engineering Evaluation Report",
        "",
        "**Target:** payment-management-service (TMF676)  ",
        f"**Generated:** {generated_at}  ",
        "**Generated by:** AI Engineering Evaluation System - Report Generator (HLD.md 4.7)",
        "",
        "---",
        "",
        _render_executive_summary(outputs, final_score),
        "---",
        "",
        _render_architecture_summary(outputs.project_context),
        "---",
        "",
        _render_business_logic_section(outputs.business_logic),
        "---",
        "",
        _render_rest_api_section(outputs.rest_api),
        "---",
        "",
        _render_tmf676_section(outputs.tmf676),
        "---",
        "",
        _render_build_validation_section(outputs.build_validation),
        "---",
        "",
        _render_overall_score_section(
            final_score,
            weighted_score,
            gate_applied,
            outputs.business_logic,
            outputs.rest_api,
            outputs.tmf676,
        ),
        "---",
        "",
        _render_recommendations_section(
            outputs.business_logic, outputs.rest_api, outputs.tmf676, outputs.build_validation
        ),
    ]

    return "\n".join(sections), final_score


def generate_report(output_dir: Path) -> Tuple[Path, float]:
    """Orchestrates the report stage: load -> compute -> render -> save.
    Returns (path_to_saved_report, final_overall_score). Zero Gemini or
    Langfuse calls anywhere in this call chain."""
    outputs = load_all_outputs(output_dir)
    markdown, final_score = render_report(outputs)

    report_path = output_dir / "engineering_evaluation_report.md"
    report_path.write_text(markdown, encoding="utf-8")
    return report_path, final_score
