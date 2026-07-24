"""Langfuse Trace Logging — HLD.md section 4.6.

This module does not evaluate anything - it only observes and logs what
the other modules (Business Logic, REST API, TMF676, Maven Build
Validation) already did. It provides:

  - get_langfuse_client(): a shared, lazily-created client (or None if
    credentials aren't configured).
  - start_pipeline_trace(): the one root span for a full pipeline run.
  - start_module_span(): a child span for one module, nested under
    whatever span is currently active.
  - get_trace_url(): the dashboard URL for a completed trace.
  - create_numeric_score() / register_evaluation_scores(): register
    first-class Langfuse Score objects on a trace (by trace_id, so this
    works both live during an `evaluate` run and standalone as a backfill
    against an already-completed trace). Scores logged only as span
    metadata never show up on Langfuse's "Scores" dashboard page - that
    page reads registered Score objects specifically, which is why this
    was added.

Tracing must never be able to break evaluation (HLD.md 10, "read-only /
non-invasive"): every function here is defensive - if credentials are
missing or any Langfuse call fails, callers get None or a no-op context
manager instead of an exception, and the pipeline keeps running normally.
"""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

from dotenv import load_dotenv

load_dotenv()

# Langfuse's OTel TracerProvider falls back to the standard OTEL_SERVICE_NAME
# env var when building its Resource; if unset, every trace shows
# service.name = "unknown_service" in the dashboard. Must be set before the
# client (and its TracerProvider) is first created - setdefault so an
# operator's own OTEL_SERVICE_NAME, if any, is never overridden.
os.environ.setdefault("OTEL_SERVICE_NAME", "ai-engineering-evaluation-system")

_client = None
_client_attempted = False


class NoOpObservation:
    """Stand-in for a Langfuse span/generation when tracing is unavailable.
    Supports the same `with`/`async with` + `.update(...)` + `.end()`
    surface as a real observation, but does nothing."""

    def update(self, **kwargs) -> "NoOpObservation":
        return self

    def end(self, **kwargs) -> "NoOpObservation":
        return self

    def __enter__(self) -> "NoOpObservation":
        return self

    def __exit__(self, *exc_info) -> bool:
        return False

    async def __aenter__(self) -> "NoOpObservation":
        return self

    async def __aexit__(self, *exc_info) -> bool:
        return False


def get_langfuse_client():
    """Returns a shared Langfuse client, or None if LANGFUSE_PUBLIC_KEY /
    LANGFUSE_SECRET_KEY are absent or client creation fails. Never raises."""
    global _client, _client_attempted
    if _client_attempted:
        return _client
    _client_attempted = True

    public_key = os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
    secret_key = os.getenv("LANGFUSE_SECRET_KEY", "").strip()
    if not public_key or not secret_key:
        return None

    base_url = os.getenv("LANGFUSE_BASE_URL", "").strip() or os.getenv("LANGFUSE_HOST", "").strip()

    try:
        from langfuse import Langfuse

        _client = Langfuse(public_key=public_key, secret_key=secret_key, base_url=base_url or None)
    except Exception:
        _client = None
    return _client


def start_pipeline_trace(client, service_path: str):
    """The one root span for a full pipeline run. Every module span
    (Business Logic, REST API, TMF676, Maven Build Validation) nests under
    this via OpenTelemetry context propagation. Returns a no-op if
    `client` is None."""
    if client is None:
        return NoOpObservation()
    try:
        return client.start_as_current_observation(
            name="ai-engineering-evaluation-pipeline",
            as_type="span",
            input={"service_path": service_path},
        )
    except Exception:
        return NoOpObservation()


def start_module_span(client, name: str, input_data: Optional[Dict[str, Any]] = None):
    """A child span for one pipeline module, nested under whatever span is
    currently active (the root pipeline trace). Returns a no-op if
    `client` is None."""
    if client is None:
        return NoOpObservation()
    try:
        return client.start_as_current_observation(name=name, as_type="span", input=input_data)
    except Exception:
        return NoOpObservation()


def get_current_trace_id(client) -> Optional[str]:
    if client is None:
        return None
    try:
        return client.get_current_trace_id()
    except Exception:
        return None


def get_trace_url(client, trace_id: Optional[str]) -> Optional[str]:
    if client is None or not trace_id:
        return None
    try:
        return client.get_trace_url(trace_id=trace_id)
    except Exception:
        return None


def create_numeric_score(
    client, trace_id: Optional[str], name: str, value: float, comment: Optional[str] = None
) -> None:
    """Registers a single first-class Langfuse Score (data_type=NUMERIC)
    attached to `trace_id`. Works identically whether the trace is still
    live (called from within the `evaluate` run that created it) or
    already completed (a standalone backfill against a past trace_id) -
    `create_score` takes an explicit trace_id, no active span context is
    required. Never raises: a missing client/trace_id or any API failure
    is a silent no-op."""
    if client is None or not trace_id:
        return
    try:
        client.create_score(
            name=name,
            value=value,
            trace_id=trace_id,
            data_type="NUMERIC",
            comment=comment,
        )
    except Exception:
        pass


def register_evaluation_scores(
    client,
    trace_id: Optional[str],
    business_logic_score: float,
    business_logic_model: Optional[str],
    rest_api_score: float,
    rest_api_model: Optional[str],
    tmf676_score: float,
    tmf676_model: Optional[str],
    overall_score: Optional[float] = None,
    overall_comment: Optional[str] = None,
) -> None:
    """Registers business_logic_score, rest_api_score, tmf676_score, and
    (if provided) overall_score as Score objects on `trace_id`, so
    Langfuse's Scores dashboard page populates. Each score's comment notes
    which model actually produced it."""
    create_numeric_score(
        client,
        trace_id,
        "business_logic_score",
        business_logic_score,
        comment=f"model_used={business_logic_model or 'unknown'}",
    )
    create_numeric_score(
        client,
        trace_id,
        "rest_api_score",
        rest_api_score,
        comment=f"model_used={rest_api_model or 'unknown'}",
    )
    create_numeric_score(
        client,
        trace_id,
        "tmf676_score",
        tmf676_score,
        comment=f"model_used={tmf676_model or 'unknown'}",
    )
    if overall_score is not None:
        create_numeric_score(
            client,
            trace_id,
            "overall_score",
            overall_score,
            comment=overall_comment or "weighted average of the three semantic scores, gated by build health",
        )
