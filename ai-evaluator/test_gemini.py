"""One-off, read-only smoke test for the Google Gemini API key.

Not part of the evaluation pipeline. Uses the current `google-genai` SDK
(the deprecated `google-generativeai` package has been fully migrated
away from). Loads GEMINI_API_KEY from .env, lists the models available to
this key that support generateContent, then tries a minimal
generate_content call against a short list of candidate models until one
succeeds.
"""

from __future__ import annotations

import os
import sys

from dotenv import load_dotenv

load_dotenv()

CANDIDATE_MODELS = [
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
]
PROMPT = "Reply with the single word: OK"


def classify_error(exc: Exception) -> str:
    from google.genai import errors

    if isinstance(exc, errors.APIError):
        code = exc.code
        if code in (401, 403):
            return f"INVALID KEY ({code})"
        if code == 429:
            return f"RATE LIMITED / QUOTA EXCEEDED ({code})"
        return f"API ERROR ({code})"
    return "UNKNOWN ERROR"


def main() -> None:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()

    if not api_key:
        print("RESULT: NO KEY FOUND")
        print("GEMINI_API_KEY is empty or missing in ai-evaluator/.env — nothing was sent to Gemini.")
        sys.exit(1)

    from google import genai
    from google.genai import errors

    client = genai.Client(api_key=api_key)

    # --- Step 1: list models available to this key that support generateContent ---
    print("=" * 60)
    print("STEP 1: Models available to this key (generateContent support)")
    print("=" * 60)

    available_models: list[str] = []
    try:
        for model in client.models.list():
            actions = model.supported_actions or []
            if "generateContent" in actions:
                available_models.append(model.name)
                print(f"  {model.name}")
        if not available_models:
            print("  (no models supporting generateContent were returned)")
    except errors.APIError as exc:
        print(f"RESULT: {classify_error(exc)}")
        print(f"Exception type : {type(exc).__name__}")
        print("Full error:")
        print(exc)
        sys.exit(1)
    except Exception as exc:  # noqa: BLE001 - diagnostic script, want full visibility
        print("RESULT: UNKNOWN ERROR")
        print(f"Exception type : {type(exc).__name__}")
        print("Full error:")
        print(exc)
        sys.exit(1)

    # --- Step 2: try candidate models in order until one succeeds ---
    print()
    print("=" * 60)
    print("STEP 2: Attempting generate_content on candidate models")
    print("=" * 60)

    for model_name in CANDIDATE_MODELS:
        print(f"Trying model: {model_name} ...")
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=PROMPT,
            )
            print("RESULT: SUCCESS")
            print(f"Model    : {model_name}")
            print(f"Prompt   : {PROMPT}")
            print(f"Response : {response.text!r}")
            return
        except errors.APIError as exc:
            label = classify_error(exc)
            print(f"  -> {label}")
            print(f"  Exception type : {type(exc).__name__}")
            print(f"  Full error: {exc}")
        except Exception as exc:  # noqa: BLE001
            print("  -> UNKNOWN ERROR")
            print(f"  Exception type : {type(exc).__name__}")
            print(f"  Full error: {exc}")

    print()
    print("RESULT: ALL CANDIDATE MODELS FAILED")
    sys.exit(1)


if __name__ == "__main__":
    main()
