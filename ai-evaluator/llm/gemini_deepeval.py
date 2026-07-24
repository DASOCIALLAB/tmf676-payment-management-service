"""Custom DeepEval model wrapper around the Gemini API (google-genai SDK).

DeepEval's metrics (e.g. GEval) default to OpenAI. This class implements
DeepEval's custom-model interface (`DeepEvalBaseLLM`) so that any DeepEval
metric can instead be scored by Gemini, using the exact fallback model
chain and error classification validated in test_gemini.py.

Deliberately does NOT implement `generate_raw_response` /
`a_generate_raw_response` — DeepEval's GEval only uses those for its
OpenAI-specific log-probability scoring path. Omitting them causes GEval to
raise AttributeError internally and fall back to its schema-based JSON
generation path, which this class supports via `generate`/`a_generate`
accepting an optional `schema` (a Pydantic model class) and asking Gemini
for structured JSON output matching it.

Optional Langfuse instrumentation (HLD.md section 4.6/9): every actual
Gemini call any evaluator makes - our own structured-JSON findings calls,
and everything GEval triggers internally (its auto-generated evaluation
steps call and its scoring call) - funnels through generate()/a_generate()
on this one class. Passing a `langfuse_client` here is therefore the single
place that captures every real prompt + raw response across all three
LLM-driven evaluators, without any of them needing to be modified. Logging
is entirely optional and defensive: if no client is passed, or a Langfuse
call fails, behavior is identical to before this was added.
"""

from __future__ import annotations

import asyncio
import os
import time
from typing import List, Optional, Type, TypeVar

# Must be set before importing deepeval, to skip its telemetry ping.
os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "YES")

from deepeval.models import DeepEvalBaseLLM  # noqa: E402
from dotenv import load_dotenv  # noqa: E402
from pydantic import BaseModel  # noqa: E402

load_dotenv()

DEFAULT_MODEL_CHAIN: List[str] = [
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
]

# On a 429, retry the SAME model this many additional times (with the
# server-specified backoff) before giving up on it and moving to the next
# model in the chain. 2 retries = up to 3 total attempts on that model.
DEFAULT_MAX_RETRIES_PER_MODEL = 2
DEFAULT_RETRY_DELAY_SECONDS = 30.0  # used only if the API response omits RetryInfo

SchemaT = TypeVar("SchemaT", bound=BaseModel)


def classify_error(exc: Exception) -> str:
    """Classify a google-genai APIError into a short, human-readable label."""
    try:
        from google.genai import errors
    except ImportError:
        return "UNKNOWN ERROR"

    if isinstance(exc, errors.APIError):
        code = exc.code
        if code in (401, 403):
            return f"INVALID KEY ({code})"
        if code == 429:
            return f"RATE LIMITED / QUOTA EXCEEDED ({code})"
        return f"API ERROR ({code})"
    return "UNKNOWN ERROR"


def _extract_retry_delay_seconds(exc: Exception) -> float:
    """Parses the `RetryInfo.retryDelay` field (e.g. "19s") Google's API
    includes on 429 responses. Falls back to DEFAULT_RETRY_DELAY_SECONDS if
    it's missing or unparsable - never raises."""
    try:
        details = getattr(exc, "details", None) or {}
        error_details = details.get("error", {}).get("details", [])
        for detail in error_details:
            if str(detail.get("@type", "")).endswith("RetryInfo"):
                delay_str = str(detail.get("retryDelay", ""))
                if delay_str.endswith("s"):
                    return float(delay_str[:-1])
    except Exception:
        pass
    return DEFAULT_RETRY_DELAY_SECONDS


class GeminiDeepEvalModel(DeepEvalBaseLLM):
    """Wraps google-genai so DeepEval metrics can be scored by Gemini."""

    def __init__(
        self,
        model_chain: Optional[List[str]] = None,
        langfuse_client=None,
        max_retries_per_model: int = DEFAULT_MAX_RETRIES_PER_MODEL,
    ):
        self._api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not self._api_key:
            raise RuntimeError(
                "GEMINI_API_KEY is empty or missing in ai-evaluator/.env"
            )
        self._model_chain = model_chain or DEFAULT_MODEL_CHAIN
        self._max_retries_per_model = max_retries_per_model
        self._last_used_model = self._model_chain[0]
        self._langfuse_client = langfuse_client
        super().__init__(model=self._last_used_model)

    def _begin_generation(self, model_name: str, prompt: str, schema: Optional[Type[SchemaT]]):
        """Starts a Langfuse 'generation' observation wrapping one actual
        Gemini call, or a no-op if no Langfuse client was configured.

        Uses `start_observation` (manual start/end) rather than
        `start_as_current_observation` (a `with`-only context manager) -
        this class is called from both sync (`generate`) and async
        (`a_generate`) code, and Langfuse's context-manager object does not
        support `async with`. Manual start/update/end works identically
        from both.
        """
        from observability.langfuse_logger import NoOpObservation

        if self._langfuse_client is None:
            return NoOpObservation()
        try:
            return self._langfuse_client.start_observation(
                name="gemini-generate",
                as_type="generation",
                model=model_name,
                input=prompt,
                metadata={"schema": schema.__name__ if schema is not None else None},
            )
        except Exception:
            return NoOpObservation()

    @staticmethod
    def _safe_update(observation, **kwargs) -> None:
        try:
            observation.update(**kwargs)
        except Exception:
            pass

    @staticmethod
    def _safe_end(observation) -> None:
        try:
            observation.end()
        except Exception:
            pass

    def load_model(self):
        from google import genai

        return genai.Client(api_key=self._api_key)

    def get_model_name(self) -> str:
        return f"gemini ({self._last_used_model})"

    def _build_config(self, schema: Optional[Type[SchemaT]]):
        """Always sets temperature=0 for deterministic scoring/generation.

        Every LLM call this class makes - both our own structured-JSON
        findings calls and everything GEval triggers internally (its
        auto-generated evaluation steps call and its scoring call) - goes
        through this method, since they all end up calling
        generate()/a_generate() on this class. Pinning temperature here
        once covers all of them.
        """
        from google.genai import types

        if schema is not None:
            return types.GenerateContentConfig(
                temperature=0,
                response_mime_type="application/json",
                response_schema=schema,
            )
        return types.GenerateContentConfig(temperature=0)

    def generate(self, prompt: str, schema: Optional[Type[SchemaT]] = None, **kwargs) -> str:
        from google.genai import errors

        last_exc: Optional[Exception] = None
        for model_name in self._model_chain:
            attempt = 0
            while True:
                attempt += 1
                generation = self._begin_generation(model_name, prompt, schema)
                try:
                    response = self.model.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=self._build_config(schema),
                    )
                except errors.APIError as exc:
                    self._safe_update(
                        generation,
                        output=str(exc),
                        level="ERROR",
                        metadata={"success": False, "error": classify_error(exc), "attempt": attempt},
                    )
                    self._safe_end(generation)
                    last_exc = exc
                    if exc.code == 429 and attempt <= self._max_retries_per_model:
                        time.sleep(_extract_retry_delay_seconds(exc))
                        continue  # retry the same model
                    break  # give up on this model, fall back to the next one
                except Exception as exc:  # noqa: BLE001 - not retryable, move to next model
                    self._safe_update(
                        generation,
                        output=str(exc),
                        level="ERROR",
                        metadata={"success": False, "error": str(exc), "attempt": attempt},
                    )
                    self._safe_end(generation)
                    last_exc = exc
                    break

                self._safe_update(generation, output=response.text, metadata={"success": True, "attempt": attempt})
                self._safe_end(generation)
                self._last_used_model = model_name
                return response.text

        raise RuntimeError(
            f"All candidate Gemini models failed {self._model_chain}. "
            f"Last error [{classify_error(last_exc) if last_exc else 'UNKNOWN'}]: {last_exc}"
        )

    async def a_generate(self, prompt: str, schema: Optional[Type[SchemaT]] = None, **kwargs) -> str:
        from google.genai import errors

        last_exc: Optional[Exception] = None
        for model_name in self._model_chain:
            attempt = 0
            while True:
                attempt += 1
                generation = self._begin_generation(model_name, prompt, schema)
                try:
                    response = await self.model.aio.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=self._build_config(schema),
                    )
                except errors.APIError as exc:
                    self._safe_update(
                        generation,
                        output=str(exc),
                        level="ERROR",
                        metadata={"success": False, "error": classify_error(exc), "attempt": attempt},
                    )
                    self._safe_end(generation)
                    last_exc = exc
                    if exc.code == 429 and attempt <= self._max_retries_per_model:
                        await asyncio.sleep(_extract_retry_delay_seconds(exc))
                        continue  # retry the same model
                    break  # give up on this model, fall back to the next one
                except Exception as exc:  # noqa: BLE001 - not retryable, move to next model
                    self._safe_update(
                        generation,
                        output=str(exc),
                        level="ERROR",
                        metadata={"success": False, "error": str(exc), "attempt": attempt},
                    )
                    self._safe_end(generation)
                    last_exc = exc
                    break

                self._safe_update(generation, output=response.text, metadata={"success": True, "attempt": attempt})
                self._safe_end(generation)
                self._last_used_model = model_name
                return response.text

        raise RuntimeError(
            f"All candidate Gemini models failed {self._model_chain}. "
            f"Last error [{classify_error(last_exc) if last_exc else 'UNKNOWN'}]: {last_exc}"
        )
