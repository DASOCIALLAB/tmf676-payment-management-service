"""One-off utility: attach Langfuse Score objects to an EXISTING trace,
without re-running `evaluate`.

Reads the saved JSONs (business_logic_evaluation.json, rest_api_evaluation.json,
tmf676_evaluation.json, build_validation_result.json) from ai-evaluator/output/
and registers business_logic_score, rest_api_score, tmf676_score, and
overall_score onto the given trace ID.

Makes ZERO Gemini calls - reads local JSON only. Does not re-evaluate,
re-run anything, or change any score value; it only registers
already-computed scores as first-class Langfuse Score objects (fixing an
empty Langfuse "Scores" dashboard page, which only reads registered Score
objects, not span metadata).

Usage:
    python backfill_langfuse_scores.py <trace_id>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_AI_EVALUATOR_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(_AI_EVALUATOR_ROOT))

from observability.langfuse_logger import get_langfuse_client, register_evaluation_scores  # noqa: E402
from report.report_generator import compute_overall_score  # noqa: E402

OUTPUT_DIR = _AI_EVALUATOR_ROOT / "output"


def _load(filename: str) -> dict:
    path = OUTPUT_DIR / filename
    if not path.exists():
        print(f"ERROR: {path} not found. Run 'python main.py evaluate' first.", file=sys.stderr)
        sys.exit(1)
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    if len(sys.argv) != 2:
        print("Usage: python backfill_langfuse_scores.py <trace_id>", file=sys.stderr)
        sys.exit(1)
    trace_id = sys.argv[1]

    bl = _load("business_logic_evaluation.json")
    rest = _load("rest_api_evaluation.json")
    tmf = _load("tmf676_evaluation.json")
    build = _load("build_validation_result.json")

    overall_score, weighted_score, gate_applied = compute_overall_score(
        bl["score"], rest["score"], tmf["score"], build["build_success"]
    )
    overall_comment = (
        f"weighted={weighted_score:.3f}, build_success={build['build_success']}"
        + (", build-health gate applied" if gate_applied else "")
    )

    client = get_langfuse_client()
    if client is None:
        print(
            "ERROR: Langfuse credentials not configured "
            "(LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY missing in .env).",
            file=sys.stderr,
        )
        sys.exit(1)

    register_evaluation_scores(
        client,
        trace_id,
        business_logic_score=bl["score"],
        business_logic_model=bl.get("model_used"),
        rest_api_score=rest["score"],
        rest_api_model=rest.get("model_used"),
        tmf676_score=tmf["score"],
        tmf676_model=tmf.get("model_used"),
        overall_score=overall_score,
        overall_comment=overall_comment,
    )
    client.flush()

    print(f"Registered scores on trace {trace_id}:")
    print(f"  business_logic_score = {bl['score']}  (model_used={bl.get('model_used')})")
    print(f"  rest_api_score       = {rest['score']}  (model_used={rest.get('model_used')})")
    print(f"  tmf676_score         = {tmf['score']}  (model_used={tmf.get('model_used')})")
    print(f"  overall_score        = {overall_score:.3f}  ({overall_comment})")


if __name__ == "__main__":
    main()
