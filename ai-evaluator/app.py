"""Streamlit presentation layer — V2, explicitly beyond V1 scope.

HLD.md's Version 1 module set is Modules 1-7 (Project Reader through the
Report Generator); this file is a demo/presentation UI layered on top of
them for live walkthroughs, not an evaluation module itself. It performs
no evaluation of its own.

Reads the saved JSON files from ai-evaluator/output/ and displays them.
Makes ZERO Gemini calls and ZERO Langfuse calls - no model, no client, no
network request anywhere in this file. It only reads files that a prior
`python main.py evaluate` run already wrote to disk, plus (for the score
math) reuses the pure-computation `compute_overall_score` function from
report/report_generator.py, which is likewise LLM/network-free. It never
re-runs an evaluator, never recomputes a finding, and never touches
payment-management-service.

Run with:
    streamlit run app.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import List

import streamlit as st
from dotenv import load_dotenv

_AI_EVALUATOR_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(_AI_EVALUATOR_ROOT))

from evaluators.business_logic_evaluator import (  # noqa: E402
    CRITERIA as BL_CRITERIA,
    EVALUATION_STEPS as BL_EVALUATION_STEPS,
    METRIC_NAME as BL_METRIC_NAME,
)
from evaluators.rest_api_evaluator import (  # noqa: E402
    CRITERIA as REST_CRITERIA,
    EVALUATION_STEPS as REST_EVALUATION_STEPS,
    METRIC_NAME as REST_METRIC_NAME,
)
from evaluators.tmf676_evaluator import (  # noqa: E402
    CRITERIA as TMF676_CRITERIA,
    EVALUATION_STEPS as TMF676_EVALUATION_STEPS,
    METRIC_NAME as TMF676_METRIC_NAME,
)
from models.evaluation import (  # noqa: E402
    BuildValidationResult,
    BusinessLogicEvaluation,
    Finding,
    RestApiEvaluation,
    TMF676Evaluation,
)
from models.project_context import ProjectContext  # noqa: E402
from report.report_generator import (  # noqa: E402
    BUILD_FAILURE_SCORE_CEILING,
    BUSINESS_LOGIC_WEIGHT,
    REST_API_WEIGHT,
    TMF676_WEIGHT,
    compute_overall_score,
)

OUTPUT_DIR = _AI_EVALUATOR_ROOT / "output"
REPORT_PATH = OUTPUT_DIR / "engineering_evaluation_report.md"

SEVERITY_ORDER = {"critical": 0, "major": 1, "minor": 2, "info": 3}
SEVERITY_ICON = {"critical": "\U0001f534", "major": "\U0001f7e0", "minor": "\U0001f7e1", "info": "\U0001f535"}

st.set_page_config(page_title="AI Engineering Evaluation System", page_icon="\U0001f50d", layout="wide")


# ---------------------------------------------------------------------------
# Load saved output (read-only; zero Gemini/Langfuse calls)
# ---------------------------------------------------------------------------


def _load_json(filename: str):
    path = OUTPUT_DIR / filename
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


_REQUIRED_FILES = {
    "project_context.json": "project_context",
    "business_logic_evaluation.json": "business_logic",
    "rest_api_evaluation.json": "rest_api",
    "tmf676_evaluation.json": "tmf676",
    "build_validation_result.json": "build_validation",
}

_raw = {filename: _load_json(filename) for filename in _REQUIRED_FILES}
_missing = [filename for filename, data in _raw.items() if data is None]


def _render_findings(findings: List[Finding]) -> None:
    if not findings:
        st.success("No findings reported.")
        return
    for f in sorted(findings, key=lambda item: SEVERITY_ORDER.get(item.severity, 99)):
        icon = SEVERITY_ICON.get(f.severity, "⚪")
        text = f"{icon} **{f.severity.upper()}** — {f.description}"
        if f.severity == "critical":
            st.error(text)
        elif f.severity == "major":
            st.warning(text)
        elif f.severity == "minor":
            st.info(text)
        else:
            st.write(text)


def _render_geval_rubric_expander(metric_name: str, criteria: str, steps: List[str]) -> None:
    """Shows the exact GEval rubric a module's score was judged against.

    `metric_name`, `criteria`, and `steps` are imported directly from the
    evaluator module's own CRITERIA/EVALUATION_STEPS/METRIC_NAME constants -
    the literal values passed into GEval(...) - not re-typed here, so this
    can never drift from what DeepEval actually used.
    """
    with st.expander("How DeepEval scored this — evaluation criteria"):
        st.caption(
            "DeepEval's GEval uses an LLM to score the code against these fixed, "
            "human-written steps — the steps are the rubric, the LLM is the grader."
        )
        st.write(f"**GEval metric name:** `{metric_name}`")
        st.write("**Criteria** (context given to DeepEval; not itself sent in the scoring prompt — see steps below):")
        st.code(criteria, language="text")
        st.write(
            "**Evaluation steps** (this is what GEval's scoring prompt actually contains "
            "on every run — deterministic, temperature 0, identical rubric every time):"
        )
        st.code("\n".join(f"{i}. {step}" for i, step in enumerate(steps, start=1)), language="text")


# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------

st.title("\U0001f50d AI Engineering Evaluation System")
st.caption(
    "Read-only AI evaluation of `payment-management-service` (TMF676) — Business Logic, "
    "REST API design, TMF676 compliance, and Maven build health."
)

if _missing:
    st.error(
        "Missing required output file(s): "
        + ", ".join(_missing)
        + f"\n\nRun `python main.py evaluate` first (from `{_AI_EVALUATOR_ROOT}`) to generate them."
    )
    st.stop()

context = ProjectContext.model_validate(_raw["project_context.json"])
bl = BusinessLogicEvaluation.model_validate(_raw["business_logic_evaluation.json"])
rest = RestApiEvaluation.model_validate(_raw["rest_api_evaluation.json"])
tmf = TMF676Evaluation.model_validate(_raw["tmf676_evaluation.json"])
build = BuildValidationResult.model_validate(_raw["build_validation_result.json"])

st.divider()

# ---------------------------------------------------------------------------
# 1. Project Reader
# ---------------------------------------------------------------------------

st.header("1. Project Reader")

base_package = min(context.packages, key=lambda p: len(p.name)).name if context.packages else "(unknown)"
st.write(f"**Base package:** `{base_package}`")

layer_cols = st.columns(8)
layer_counts = [
    ("Controllers", len(context.controllers)),
    ("Services", len(context.services)),
    ("Repositories", len(context.repositories)),
    ("Entities", len(context.entities)),
    ("DTOs", len(context.dtos)),
    ("Clients", len(context.clients)),
    ("Gateways", len(context.gateways)),
    ("Tests", len(context.tests)),
]
for col, (label, count) in zip(layer_cols, layer_counts):
    col.metric(label, count)

st.subheader("Endpoints")
endpoint_rows = [
    {
        "Method": ep.http_method,
        "Path": ep.path,
        "Request": ep.request_type or "-",
        "Response": ep.response_type or "-",
        "Handler": f"{controller.class_name}.{ep.method_name}()",
    }
    for controller in context.controllers
    for ep in controller.endpoints
]
if endpoint_rows:
    st.dataframe(endpoint_rows, width="stretch", hide_index=True)
else:
    st.info("No endpoints captured.")

st.subheader("Tech stack")
if context.pom_xml:
    pom = context.pom_xml
    tcol1, tcol2 = st.columns(2)
    tcol1.write(f"**Java version:** `{pom.java_version or 'unknown'}`")
    tcol2.write(f"**Spring Boot version:** `{pom.spring_boot_version or 'unknown'}`")
    if pom.spring_boot_version_source:
        st.caption(pom.spring_boot_version_source)
    with st.expander(f"Dependencies ({len(pom.dependencies)})"):
        dep_rows = [
            {
                "Group": d.group_id,
                "Artifact": d.artifact_id,
                "Version": d.version or "-",
                "Scope": d.scope or "compile",
            }
            for d in pom.dependencies
        ]
        st.dataframe(dep_rows, width="stretch", hide_index=True)
else:
    st.warning("pom.xml data not found in project_context.json.")

st.divider()

# ---------------------------------------------------------------------------
# 2. Business Logic Evaluation
# ---------------------------------------------------------------------------

st.header("2. Business Logic Evaluation")
c1, c2 = st.columns([1, 3])
c1.metric("Score", f"{bl.score * 10:.1f} / 10")
c2.write(f"**Model used:** `{bl.model_used or 'unknown'}`")
st.caption(
    "Score produced by DeepEval's GEval metric on a 0–10 internal scale (normalized "
    "to 0–1 here → ×10 for display). The same evaluation steps drive it every run — "
    "deterministic, temperature 0."
)
_render_geval_rubric_expander(BL_METRIC_NAME, BL_CRITERIA, BL_EVALUATION_STEPS)
with st.expander("Reasoning", expanded=True):
    st.write(bl.reasoning)
st.subheader(f"Findings ({len(bl.findings)})")
_render_findings(bl.findings)

st.divider()

# ---------------------------------------------------------------------------
# 3. REST API Evaluation
# ---------------------------------------------------------------------------

st.header("3. REST API Evaluation")
c1, c2 = st.columns([1, 3])
c1.metric("Score", f"{rest.score * 10:.1f} / 10")
c2.write(f"**Model used:** `{rest.model_used or 'unknown'}`")
st.caption(
    "Score produced by DeepEval's GEval metric on a 0–10 internal scale (normalized "
    "to 0–1 here → ×10 for display). The same evaluation steps drive it every run — "
    "deterministic, temperature 0."
)
_render_geval_rubric_expander(REST_METRIC_NAME, REST_CRITERIA, REST_EVALUATION_STEPS)
with st.expander("Reasoning", expanded=True):
    st.write(rest.reasoning)
st.subheader(f"Findings ({len(rest.findings)})")
_render_findings(rest.findings)

st.divider()

# ---------------------------------------------------------------------------
# 4. TMF676 Evaluation
# ---------------------------------------------------------------------------

st.header("4. TMF676 Compliance Evaluation")
c1, c2 = st.columns([1, 3])
c1.metric("Score", f"{tmf.score * 10:.1f} / 10")
c2.write(f"**Model used:** `{tmf.model_used or 'unknown'}`")
st.caption(
    "Score produced by DeepEval's GEval metric on a 0–10 internal scale (normalized "
    "to 0–1 here → ×10 for display). The same evaluation steps drive it every run — "
    "deterministic, temperature 0."
)
st.info(
    "**Known limitation (HLD.md §8):** no TMF676 specification file is embedded in or "
    "referenced by this system. This is an informed, LLM-derived assessment based on the "
    "model's own knowledge of the TM Forum TMF676 standard, not a verified diff against "
    "an authoritative schema."
)
_render_geval_rubric_expander(TMF676_METRIC_NAME, TMF676_CRITERIA, TMF676_EVALUATION_STEPS)
with st.expander("Reasoning", expanded=True):
    st.write(tmf.reasoning)
st.subheader(f"Deviations ({len(tmf.deviations)})")
_render_findings(tmf.deviations)

st.divider()

# ---------------------------------------------------------------------------
# 5. Maven Build Validation
# ---------------------------------------------------------------------------

st.header("5. Maven Build Validation")

if build.build_success:
    st.success("✅ BUILD PASSED")
else:
    st.error(f"❌ BUILD FAILED  —  failure_category: `{build.failure_category}`")

_seen_errors = set()
_compile_errors = []
for line in build.output_log.splitlines():
    stripped = line.strip()
    if "[ERROR]" in stripped and ".java:" in stripped and stripped not in _seen_errors:
        _seen_errors.add(stripped)
        _compile_errors.append(stripped)

if _compile_errors:
    st.subheader("Compilation error(s)")
    st.code("\n".join(_compile_errors), language="text")

tr = build.test_results
if tr.ran:
    st.write(f"**Tests:** {tr.tests_run} run, {tr.passed} passed, {tr.failed} failed, {tr.skipped} skipped.")
else:
    st.warning(
        "**Tests:** none ran — the build did not reach the test phase because compilation "
        "failed first."
    )
st.caption(f"Duration: {build.duration_ms:.0f} ms")

with st.expander("Full Maven output log"):
    st.code(build.output_log, language="text")

st.divider()

# ---------------------------------------------------------------------------
# 6. Langfuse
# ---------------------------------------------------------------------------

st.header("6. Langfuse Tracing")

load_dotenv(_AI_EVALUATOR_ROOT / ".env")
_langfuse_base_url = os.getenv("LANGFUSE_BASE_URL", "").strip() or os.getenv("LANGFUSE_HOST", "").strip()
# No trace_id/trace_url is currently persisted to any saved output file (it
# is only printed to the console at the end of an `evaluate` run) - so this
# always takes the fallback path described in the build request, rather
# than linking a specific trace.
if _langfuse_base_url:
    st.info(
        "Each `python main.py evaluate` run logs one trace to Langfuse (a root span, one "
        "child span per module, and a `gemini-generate` generation - with full prompt, "
        "response, and score - for every real LLM call). The trace URL is printed to the "
        "console at the end of that run; it is not currently saved to a file, so it can't "
        "be linked here directly."
    )
    st.markdown(f"**Langfuse project:** [{_langfuse_base_url}]({_langfuse_base_url})")
else:
    st.info(
        "Langfuse tracing is configured per `evaluate` run (see the console output after "
        "running it); no LANGFUSE_BASE_URL is configured in this environment's .env, and no "
        "trace URL is persisted to a file for display here."
    )

st.divider()

# ---------------------------------------------------------------------------
# 7. Overall Score
# ---------------------------------------------------------------------------

st.header("7. Overall Score")

final_score, weighted_score, gate_applied = compute_overall_score(
    bl.score, rest.score, tmf.score, build.build_success
)

st.metric("Overall Score", f"{final_score * 10:.1f} / 10")

st.subheader("How it was computed")
score_table = [
    {
        "Dimension": "Business Logic",
        "Score (0-1)": round(bl.score, 2),
        "Weight": round(BUSINESS_LOGIC_WEIGHT, 3),
        "Contribution": round(bl.score * BUSINESS_LOGIC_WEIGHT, 3),
    },
    {
        "Dimension": "REST API",
        "Score (0-1)": round(rest.score, 2),
        "Weight": round(REST_API_WEIGHT, 3),
        "Contribution": round(rest.score * REST_API_WEIGHT, 3),
    },
    {
        "Dimension": "TMF676 Compliance",
        "Score (0-1)": round(tmf.score, 2),
        "Weight": round(TMF676_WEIGHT, 3),
        "Contribution": round(tmf.score * TMF676_WEIGHT, 3),
    },
]
st.dataframe(score_table, width="stretch", hide_index=True)

if gate_applied:
    st.warning(
        f"**Build-health gate applied.** Pre-gate weighted average was "
        f"**{weighted_score:.3f}** ({weighted_score * 10:.1f}/10), but because the build "
        f"FAILED, the Overall Score is capped at "
        f"`BUILD_FAILURE_SCORE_CEILING = {BUILD_FAILURE_SCORE_CEILING}` "
        f"({BUILD_FAILURE_SCORE_CEILING * 10:.1f}/10)."
    )
    gate_table = [
        {"Stage": "Weighted average (pre-gate)", "Score (0-1)": round(weighted_score, 3), "×10": round(weighted_score * 10, 1)},
        {"Stage": "Final (post build-health gate)", "Score (0-1)": round(final_score, 3), "×10": round(final_score * 10, 1)},
    ]
    st.dataframe(gate_table, width="stretch", hide_index=True)
else:
    st.success("Build passed — no gate/cap applied. The weighted average is the final score.")

st.divider()

# ---------------------------------------------------------------------------
# 8. Full report
# ---------------------------------------------------------------------------

st.header("8. Full Report")
if REPORT_PATH.exists():
    report_text = REPORT_PATH.read_text(encoding="utf-8")
    st.download_button(
        label="\U0001f4c4 Download engineering_evaluation_report.md",
        data=report_text,
        file_name="engineering_evaluation_report.md",
        mime="text/markdown",
    )
    with st.expander("Preview full report"):
        st.markdown(report_text)
else:
    st.warning("Report not yet generated. Run `python main.py report` first.")
