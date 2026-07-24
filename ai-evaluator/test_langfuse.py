"""One-off, read-only smoke test for Langfuse credentials.

Not part of the evaluation pipeline. Loads LANGFUSE_PUBLIC_KEY,
LANGFUSE_SECRET_KEY, LANGFUSE_BASE_URL from .env, verifies them via
auth_check(), and sends ONE minimal test trace: a root span named
"connection_test" containing one child event.

Uses the current Langfuse Python SDK (v4, OpenTelemetry-based) - the older
v2 SDK expected LANGFUSE_HOST, but v4 expects LANGFUSE_BASE_URL (with
LANGFUSE_HOST as a fallback), which is what's actually in .env.
"""

from __future__ import annotations

import os
import sys

from dotenv import load_dotenv

load_dotenv()

TRACE_NAME = "connection_test"


def main() -> None:
    public_key = os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
    secret_key = os.getenv("LANGFUSE_SECRET_KEY", "").strip()
    base_url = os.getenv("LANGFUSE_BASE_URL", "").strip() or os.getenv("LANGFUSE_HOST", "").strip()

    missing = [
        name
        for name, value in (
            ("LANGFUSE_PUBLIC_KEY", public_key),
            ("LANGFUSE_SECRET_KEY", secret_key),
        )
        if not value
    ]
    if missing:
        print("RESULT: MISSING CREDENTIALS")
        print(
            "The following required variable(s) are empty or missing in "
            f"ai-evaluator/.env: {', '.join(missing)}"
        )
        print("Nothing was sent to Langfuse.")
        sys.exit(1)

    try:
        from langfuse import Langfuse

        client = Langfuse(
            public_key=public_key,
            secret_key=secret_key,
            base_url=base_url or None,
        )

        print("=" * 60)
        print("STEP 1: Verifying credentials (auth_check)")
        print("=" * 60)
        is_authenticated = client.auth_check()
        print(f"auth_check() -> {is_authenticated}")

        if not is_authenticated:
            print("RESULT: INVALID CREDENTIALS")
            print("auth_check() returned False - the public/secret key pair was rejected by Langfuse.")
            sys.exit(1)

        print()
        print("=" * 60)
        print("STEP 2: Sending one minimal test trace")
        print("=" * 60)
        with client.start_as_current_observation(name=TRACE_NAME, as_type="span") as span:
            trace_id = client.get_current_trace_id()
            span.create_event(
                name="connection_test_event",
                metadata={"purpose": "credential smoke test"},
            )

        client.flush()

        print("RESULT: SUCCESS")
        print(f"Trace name : {TRACE_NAME}")
        print(f"Trace ID   : {trace_id}")
        print(f"View at    : {client.get_trace_url(trace_id=trace_id)}")

    except Exception as exc:  # noqa: BLE001 - diagnostic script, want full visibility
        message = str(exc)
        lowered = message.lower()
        if "401" in message or "unauthoriz" in lowered or "invalid" in lowered:
            print("RESULT: INVALID CREDENTIALS (401)")
        elif "403" in message or "forbidden" in lowered:
            print("RESULT: FORBIDDEN (403)")
        elif "429" in message or "rate limit" in lowered:
            print("RESULT: RATE LIMITED (429)")
        else:
            print("RESULT: UNKNOWN ERROR")
        print(f"Exception type : {type(exc).__name__}")
        print("Full error:")
        print(message)
        sys.exit(1)


if __name__ == "__main__":
    main()
