"""Maven Build Validation — HLD.md section 4.5.

Runs `mvn clean verify` against payment-management-service and captures the
result. This module runs no LLM, no DeepEval, and produces no score - it
only executes the Maven build and reports what actually happened.

Read-only note: `mvn clean` deletes payment-management-service/target/,
which is generated build OUTPUT, not source. This module never modifies a
.java file, pom.xml, or any other config file.

payment-management-service is a child module of the multi-module
apex-platform Maven project - its pom.xml inherits from the root aggregator
pom.xml via <parent>. Running `mvn clean verify` from inside the module
directory in isolation can fail to resolve that parent unless it has
already been `mvn install`-ed to the local repository. To avoid depending
on that, this module's primary strategy runs Maven from the repo root with
`-pl <module> -am`, which lets Maven's reactor resolve the parent from the
multi-module build itself. If that specifically fails because the parent
POM can't be resolved, it falls back to installing just the parent POM
(`mvn install -N` from the repo root) and retrying the module build
directly from the module directory.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import List, Optional

from models.evaluation import BuildValidationResult, FailureCategory, TestResultsSummary

DEFAULT_TIMEOUT_SECONDS = 300

_TEST_SUMMARY_RE = re.compile(
    r"Tests run:\s*(\d+),\s*Failures:\s*(\d+),\s*Errors:\s*(\d+),\s*Skipped:\s*(\d+)"
)

_PARENT_UNRESOLVED_MARKERS = (
    "Non-resolvable parent POM",
    "Could not find artifact",
    "was not found in the reactor",
)


def _find_maven_executable() -> Optional[str]:
    return shutil.which("mvn")


def _run_maven(mvn: str, args: List[str], cwd: Path, timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run(
        [mvn, *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _parse_test_summary(output: str) -> TestResultsSummary:
    """Parses Maven Surefire's `Tests run: X, Failures: Y, Errors: Z,
    Skipped: W` line(s). Surefire prints one such line per test class and
    then a final aggregate in its "Results:" section - the LAST match in
    the output is that aggregate, so it's the one used here. If no such
    line is present at all (e.g. the build failed before the test phase
    ran), this returns ran=False rather than assuming zero tests failed."""
    matches = _TEST_SUMMARY_RE.findall(output)
    if not matches:
        return TestResultsSummary(ran=False)

    tests_run, failures, errors, skipped = (int(x) for x in matches[-1])
    failed = failures + errors
    passed = max(tests_run - failed - skipped, 0)
    return TestResultsSummary(
        ran=True, tests_run=tests_run, passed=passed, failed=failed, skipped=skipped
    )


def _classify_failure(returncode: int, output: str) -> Optional[FailureCategory]:
    if returncode == 0:
        return None
    if any(marker in output for marker in _PARENT_UNRESOLVED_MARKERS):
        return "environment_failure"
    if "COMPILATION ERROR" in output:
        return "compilation_failure"
    test_summary = _parse_test_summary(output)
    if test_summary.ran and test_summary.failed > 0:
        return "test_failure"
    return "other_failure"


def validate_build(
    service_path: Path, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS
) -> BuildValidationResult:
    """Runs `mvn clean verify` against the given service and reports what
    happened. `service_path` is expected to be a direct child module
    directory of the repo root (i.e. repo_root/pom.xml is the aggregator
    that declares it as a <module>)."""
    repo_root = service_path.parent
    module_name = service_path.name
    root_pom = repo_root / "pom.xml"

    start = time.monotonic()

    mvn = _find_maven_executable()
    if mvn is None:
        return BuildValidationResult(
            build_success=False,
            test_results=TestResultsSummary(ran=False),
            output_log="ERROR: Maven executable ('mvn') was not found on PATH.",
            duration_ms=(time.monotonic() - start) * 1000,
            failure_category="environment_failure",
        )

    if not root_pom.exists():
        return BuildValidationResult(
            build_success=False,
            test_results=TestResultsSummary(ran=False),
            output_log=f"ERROR: Root aggregator pom.xml not found at {root_pom}.",
            duration_ms=(time.monotonic() - start) * 1000,
            failure_category="environment_failure",
        )

    primary_args = ["-f", str(root_pom), "-pl", module_name, "-am", "clean", "verify"]

    try:
        result = _run_maven(mvn, primary_args, cwd=repo_root, timeout=timeout_seconds)
        combined_output = result.stdout + result.stderr
        returncode = result.returncode
    except subprocess.TimeoutExpired as exc:
        partial = (exc.stdout or "") + (exc.stderr or "")
        return BuildValidationResult(
            build_success=False,
            test_results=_parse_test_summary(partial),
            output_log=f"ERROR: Maven build timed out after {timeout_seconds}s.\n\n{partial}",
            duration_ms=(time.monotonic() - start) * 1000,
            failure_category="environment_failure",
        )

    failure_category = _classify_failure(returncode, combined_output)
    full_log = combined_output

    # Fallback: parent POM specifically unresolved via the reactor path -
    # try installing just the parent, then retry the module build directly.
    if failure_category == "environment_failure":
        install_result = _run_maven(
            mvn, ["-f", str(root_pom), "install", "-N"], cwd=repo_root, timeout=timeout_seconds
        )
        full_log += (
            "\n\n--- Fallback: parent POM unresolved via reactor build. "
            "Installing parent POM only (mvn install -N) ---\n"
            + install_result.stdout
            + install_result.stderr
        )
        if install_result.returncode == 0:
            retry_result = _run_maven(mvn, ["clean", "verify"], cwd=service_path, timeout=timeout_seconds)
            full_log += (
                "\n\n--- Retry: mvn clean verify (from module directory, parent now installed) ---\n"
                + retry_result.stdout
                + retry_result.stderr
            )
            returncode = retry_result.returncode
            combined_output = retry_result.stdout + retry_result.stderr
            failure_category = _classify_failure(returncode, combined_output)
        else:
            full_log += "\n\nFallback also failed: could not install parent POM."

    return BuildValidationResult(
        build_success=(returncode == 0),
        test_results=_parse_test_summary(combined_output),
        output_log=full_log,
        duration_ms=(time.monotonic() - start) * 1000,
        failure_category=failure_category,
    )


def save_build_validation_result(result: BuildValidationResult, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return output_path
