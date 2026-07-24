# High-Level Design (HLD)

## AI Engineering Evaluation System for `payment-management-service`

| | |
|---|---|
| **Document Type** | High-Level Design (HLD) |
| **Target System** | AI Engineering Evaluation System (evaluates `payment-management-service` only) |
| **Version** | 1.0 (Draft) |
| **Date** | 2026-07-21 |
| **Author** | Dhruv Arora (Apex team) |
| **Status** | For Review |
| **Related Documents** | [ARCHITECTURE.md](ARCHITECTURE.md) — reverse-engineered architecture of `apex-platform` · [SRS.md](SRS.md) — requirements for this capability |

---

## 1. Purpose & Scope

The AI Engineering Evaluation System is a **read-only** tool that analyzes the `payment-management-service` module of the `apex-platform` repository and produces exactly **one Engineering Evaluation Report** per run, covering business logic quality, REST API design, TMF676 specification compliance, and Maven build health. It reads source code, configuration, and build artifacts; it never writes to, generates, or modifies any file in `payment-management-service`, `communication-service`, or any other part of the repository. This system implements Version 1 of the capability specified in [SRS.md](SRS.md) and is scoped to `payment-management-service` alone — `communication-service` is not read or evaluated.

**Explicitly NOT built in this system:**
- A code generator (it does not write, scaffold, or template any source code).
- An automatic bug fixer or remediation engine (it reports findings; it does not patch them).
- A multi-service evaluator (only `payment-management-service` is in scope; no support for evaluating `communication-service` or any other module).
- A dashboard, UI, or trend-visualization surface (output is a single report document per run; historical comparison across runs is a future enhancement, not part of this design).

---

## 2. Technology Stack

| Layer | Technology | Role |
|---|---|---|
| **Evaluated system** | Java 17 · Spring Boot | `payment-management-service` — the target of evaluation; not part of this system's own runtime. |
| **Evaluation pipeline** | Python | Hosts the orchestration logic, project reader, evaluation modules, and report generator. |
| **LLM backend** | Google Gemini API (free tier) | Performs the semantic evaluation reasoning (business logic quality, REST API design, TMF676 compliance interpretation). |
| **Scoring engine** | DeepEval | Wraps LLM calls into structured evaluation metrics; each evaluation returns a **numeric score plus reasoning text**. |
| **Observability** | Langfuse | Logs traces (prompts, responses, scores, metadata, timing) for every evaluation run. |
| **Build validation** | Maven | Independently compiles and runs the test suite of `payment-management-service` to produce a build-health signal. |

---

## 3. Component Diagram

```
                ┌───────────────────────────────┐
                │   payment-management-service    │
                │   (Java / Spring Boot source)   │
                └────────────────┬─────────────────┘
                                 │
                                 ▼
                ┌───────────────────────────────┐
                │         Project Reader          │
                └────────────────┬─────────────────┘
                                 │
                                 ▼
                ┌───────────────────────────────┐
                │         ProjectContext          │
                └────────────────┬─────────────────┘
                                 │
                   ┌─────────────┴─────────────┐
                   ▼                           ▼
     ┌───────────────────────────┐ ┌───────────────────────────┐
     │  Business Logic Evaluation │ │   REST API Evaluation      │
     │        (parallel)          │ │        (parallel)          │
     └──────────────┬──────────────┘ └──────────────┬──────────────┘
                     │                               │
                     └───────────────┬───────────────┘
                                      ▼
                     ┌───────────────────────────────┐
                     │       TMF676 Evaluation         │
                     └────────────────┬─────────────────┘
                                      ▼
                     ┌───────────────────────────────┐
                     │    Maven Build Validation        │
                     └────────────────┬─────────────────┘
                                      ▼
                     ┌───────────────────────────────┐
                     │     Langfuse Trace Logging       │
                     └────────────────┬─────────────────┘
                                      ▼
                     ┌───────────────────────────────┐
                     │   Engineering Report Generator   │
                     └───────────────────────────────┘
```

---

## 4. Module Responsibilities

### 4.1 Project Reader

- **Responsibility:** Traverse the `payment-management-service` directory tree and extract a structured, in-memory representation of the module — source files, configuration, and tests — without executing or modifying any of it.
- **Input:** Filesystem path to `payment-management-service/` (Java source under `com.apex.payment`, `pom.xml`, `application.properties`, test sources).
- **Output:** `ProjectContext`

### 4.2 Business Logic Evaluation

- **Responsibility:** Assess the correctness, completeness, and error-handling quality of the module's core business logic — principally the payment creation and retrieval flows in `PaymentService` and its collaborators (`PaymentGateway`, `CommunicationClient`, `PaymentRepository`).
- **Input:** `ProjectContext` (specifically the `services`, `entities`, `gateways`, and `clients` sections)
- **Output:** `BusinessLogicEvaluation`

### 4.3 REST API Evaluation

- **Responsibility:** Assess the module's exposed HTTP endpoints (`PaymentController`) against REST design conventions — HTTP method usage, status codes, path design, request/response DTO shape (`PaymentCreateRequest`, `PaymentResponse`), and input validation.
- **Input:** `ProjectContext` (specifically the `controllers` and `dtos` sections)
- **Output:** `RestApiEvaluation`

### 4.4 TMF676 Evaluation

- **Responsibility:** Assess how closely the module's API surface and data model align with the TM Forum TMF676 Payment Management API specification, using the LLM's own knowledge of the standard (see §8 for the limitation this implies).
- **Input:** `ProjectContext` only (specifically `controllers`, `dtos`, `entities`). It does **not** consume the outputs of Business Logic Evaluation or REST API Evaluation — each of the three semantic evaluations is derived independently from `ProjectContext` so that no evaluation's score can bias another's (see §6).
- **Output:** `TMF676Evaluation`

### 4.5 Maven Build Validation

- **Responsibility:** Independently confirm that `payment-management-service` builds and its existing test suite (`PaymentServiceTest`) passes, via `mvn clean verify`. This module does not reason about code semantics — it only executes the build and captures the result.
- **Input:** Filesystem path to `payment-management-service/` (same source as the Project Reader, accessed directly by Maven rather than through `ProjectContext`).
- **Output:** `BuildValidationResult`
- **Note:** `payment-management-service` is a child module of the multi-module `apex-platform` Maven project. Running `mvn clean verify` scoped to this module alone may require either invoking it from the repository root with `-pl payment-management-service -am`, or having the parent POM already installed to the local repository; a bare `mvn clean verify` run from inside the module directory in isolation may fail to resolve the parent.

### 4.6 Langfuse Integration

- **Responsibility:** Record a complete, timestamped trace of the evaluation run — every prompt sent to Gemini, every raw and parsed response, every score, and execution timing — so the run is auditable after the fact, independent of the final report.
- **Input:** All prompts/responses/scores/timings produced by §4.2–§4.5 as they occur.
- **Output:** A persisted Langfuse trace (referenced by a trace ID; not a data object consumed downstream by the Report Generator's content, only linked to it — see §9).

### 4.7 Report Generator

- **Responsibility:** Consolidate `BusinessLogicEvaluation`, `RestApiEvaluation`, `TMF676Evaluation`, and `BuildValidationResult` into a single, structured, human-readable Engineering Evaluation Report, including a computed Overall Score (§7).
- **Input:** `BusinessLogicEvaluation`, `RestApiEvaluation`, `TMF676Evaluation`, `BuildValidationResult`, Langfuse trace ID.
- **Output:** Engineering Evaluation Report (the system's single deliverable per run).

---

## 5. Data Models

The models below describe the structured data that flows between modules. They are presented as field schemas (Pydantic-style, i.e., typed and validated in the eventual implementation) — this section defines their shape, not their implementation.

### 5.1 `ProjectContext`

| Field | Type | Description |
|---|---|---|
| `packages` | list of package summaries | Package hierarchy under `com.apex.payment` (`controller`, `service`, `client`, `gateway`, `entity`, `dto`, `repository`). |
| `controllers` | list of class summaries | `PaymentController` — endpoints, HTTP methods, request/response types. |
| `services` | list of class summaries | `PaymentService` — methods, dependencies, business logic body. |
| `repositories` | list of class summaries | `PaymentRepository` — persistence interface and query methods. |
| `entities` | list of class summaries | `Payment`, `PaymentItem`, `PaymentPlan`, `PaymentStatus` — fields, relationships, annotations. |
| `dtos` | list of class summaries | `PaymentCreateRequest`, `PaymentResponse` — fields, getters/setters. |
| `clients` | list of class summaries | `CommunicationClient` / `CommunicationClientImpl` — interface and implementation. |
| `gateways` | list of class summaries | `PaymentGateway` / `MockPaymentGateway` — interface and implementation. |
| `tests` | list of class summaries | `PaymentServiceTest` — test methods and what they assert. |
| `pom_xml` | structured document | Parsed Maven coordinates, parent, dependencies, plugins. **Note:** `payment-management-service`'s own `pom.xml` does not pin a Spring Boot version directly — it is inherited from the `apex-platform` parent POM's `spring-boot-dependencies` BOM import. The Project Reader must resolve the effective Spring Boot version from the parent, not report it as absent. |
| `application_properties` | key-value map | Parsed runtime configuration (server port, datasource URL, JPA settings). |

### 5.2 `BusinessLogicEvaluation`

| Field | Type | Description |
|---|---|---|
| `score` | number, 0–1 | DeepEval-native numeric score for business logic quality (see §7 for display scaling). |
| `reasoning` | text | LLM-generated explanation supporting the score. |
| `findings` | list of findings | Specific issues identified (e.g., discarded gateway result, hardcoded response status). |

### 5.3 `RestApiEvaluation`

| Field | Type | Description |
|---|---|---|
| `score` | number, 0–1 | DeepEval-native numeric score for REST API design quality (see §7 for display scaling). |
| `reasoning` | text | LLM-generated explanation supporting the score. |
| `findings` | list of findings | Specific issues (e.g., HTTP status code usage, missing validation annotations). |

### 5.4 `TMF676Evaluation`

| Field | Type | Description |
|---|---|---|
| `score` | number, 0–1 | DeepEval-native numeric score for TMF676 compliance (see §7 for display scaling). |
| `reasoning` | text | LLM-generated explanation supporting the score. |
| `deviations` | list of findings | Specific deviations from TMF676 conventions (resource naming, path structure, payload shape). |

### 5.5 `BuildValidationResult`

| Field | Type | Description |
|---|---|---|
| `build_success` | boolean | Overall result of `mvn clean verify` (compile + test + package). |
| `test_results` | summary | Summary of the test run (tests run / passed / failed) as reported by Maven Surefire. |
| `output_log` | text | Captured Maven console output. |
| `duration_ms` | number | Total time taken to run the build validation step. |

### 5.6 `EvaluationTrace` (Langfuse-bound)

| Field | Type | Description |
|---|---|---|
| `run_id` | identifier | Unique identifier for the evaluation run. |
| `module_name` | text | Which module (§4.2–§4.5) the trace entry belongs to. |
| `prompt` | text | Prompt sent to the Gemini API. |
| `response` | text | Raw response received. |
| `score` | number (optional) | Parsed score, where applicable. |
| `started_at` / `completed_at` | timestamp | Start and end time of the step. |
| `execution_time_ms` | number | Duration of the step. |

### 5.7 `EngineeringEvaluationReport`

| Field | Type | Description |
|---|---|---|
| `overall_score` | number, /10 display (0–1 internal) | Computed roll-up score, build-gated (§7). |
| `business_logic` | `BusinessLogicEvaluation` | Embedded section. |
| `rest_api` | `RestApiEvaluation` | Embedded section. |
| `tmf676_compliance` | `TMF676Evaluation` | Embedded section. |
| `build_validation` | `BuildValidationResult` | Embedded section. |
| `trace_id` | identifier | Reference to the corresponding Langfuse trace. |
| `generated_at` | timestamp | Report generation time. |

---

## 6. Orchestration Flow

1. **Project Reader** runs first and produces `ProjectContext`. No downstream module can begin until this step completes, since every other module consumes `ProjectContext` (directly or indirectly).
2. **Business Logic Evaluation** and **REST API Evaluation** are mutually independent — neither consumes the other's output — and **may execute in parallel** once `ProjectContext` is available. The point where they merge (step 3) is a **synchronization join only**: it waits for both to finish, but no data passes between them or forward from them into TMF676 Evaluation. Each of the three semantic evaluations is derived independently from `ProjectContext` alone, so that no evaluation's score or reasoning can bias another's.
3. **TMF676 Evaluation** runs after both of the above complete (a timing dependency only, not a data dependency), reading `ProjectContext` directly rather than the outputs of steps 2. This step is sequential, not parallel.
4. **Maven Build Validation** runs next. It does not depend on the outputs of steps 2–3 (it operates directly on the filesystem via Maven), but is sequenced after them in this design so that the report is assembled in a single, predictable pass, and so that a build failure can be clearly flagged alongside — rather than ahead of — the semantic findings.
5. **Langfuse Trace Logging** finalizes and persists the full trace of the run — every prompt, response, score, and timing captured during steps 1–4 — once all evaluation activity has concluded.
6. **Engineering Report Generator** runs last, consolidating all four evaluation outputs plus the Langfuse trace ID into the single Engineering Evaluation Report.

Only step 2 contains parallelism; steps 1, 3, 4, 5, and 6 are strictly sequential.

---

## 7. Scoring Approach

Each of the three semantic evaluation modules — Business Logic Evaluation, REST API Evaluation, and TMF676 Evaluation — invokes DeepEval, which in turn calls the Gemini API and returns a **numeric score, on DeepEval's native 0–1 scale, together with reasoning text** for that module's dimension. These per-module scores are independent of one another; each reflects only its own evaluation dimension, computed solely from `ProjectContext` (§6).

Internally, all module scores are stored and computed on the 0–1 scale. For display in the Engineering Evaluation Report, each score is scaled to an **/10 value** (`displayed_score = raw_score × 10`) purely for human readability; the 0–1 value remains the value logged to Langfuse and used in the roll-up computation below.

Maven Build Validation does not produce a DeepEval-style numeric score. It produces a binary `build_success` result (from `mvn clean verify`, §4.5). This binary result is not averaged into the 0–1 numeric scores; instead, it acts as a **gate/cap** on the Overall Score — a failed build is surfaced prominently in the report and caps or visibly discounts the Overall Score, regardless of how the three semantic modules scored, since a non-building service cannot be considered engineering-sound irrespective of its code quality narrative.

The **Overall Score** is computed explicitly as follows:
1. Take the three independent 0–1 scores from Business Logic Evaluation, REST API Evaluation, and TMF676 Evaluation.
2. Combine them into a single 0–1 semantic score via a weighted average (exact weights are a configuration concern, per [SRS.md](SRS.md) §7, "Evaluation configuration" — not a fixed design constant).
3. Apply the Build Validation gate: if `build_success` is `false`, the combined score is capped/discounted (the specific cap policy, e.g. a hard ceiling vs. a proportional penalty, is a configuration concern); if `build_success` is `true`, the combined semantic score passes through unchanged.
4. Scale the resulting 0–1 Overall Score to /10 for display in the report, alongside the three underlying /10 module scores and the raw `build_success` flag.

---

## 8. TMF676 Evaluation Note (Known Limitation)

The system does **not** embed, bundle, or reference a machine-readable TMF676 specification file (no local swagger/OpenAPI contract exists for `payment-management-service`, unlike `communication-service`'s checked-in TMF681 contract — see [ARCHITECTURE.md](ARCHITECTURE.md) §4.1). The TMF676 Evaluation module instead relies entirely on the **Gemini LLM's own parametric knowledge** of the TMF676 standard to assess compliance.

This is recorded here as a **known limitation, not an oversight**: compliance findings from this module should be read as an informed, LLM-derived opinion rather than a verified diff against an authoritative schema. This is consistent with the risk already identified in [SRS.md](SRS.md) §13 ("No machine-readable TMF676 contract").

---

## 9. Langfuse Logging

Every evaluation run logs the following to Langfuse, at the granularity of each module (§4.2–§4.5):

- **Prompts** — the exact text sent to the Gemini API for each evaluation call.
- **Responses** — the raw LLM output received, prior to parsing.
- **Scores** — the parsed numeric score (and reasoning) extracted from each DeepEval-backed evaluation, where applicable.
- **Metadata** — module name, run identifier, and which section of `ProjectContext` was supplied as input.
- **Timestamps** — start time and completion time of each step.
- **Execution time** — duration of each individual module's evaluation, plus total run duration.

The resulting trace is retrievable independently of the Engineering Evaluation Report and is linked to it via the report's `trace_id` field (§5.7), supporting the auditability objective in [SRS.md](SRS.md) §2 (O7).

---

## 10. Assumptions & Constraints

- **Free-tier rate limits:** The Google Gemini API is used under its free tier, which imposes request-rate and/or daily-quota limits. The evaluation pipeline must operate within these limits for a single run against a module of `payment-management-service`'s size; it is not designed to accommodate high-frequency or bulk evaluation workloads under the free tier.
- **Read-only guarantee:** No module in this system holds or exercises write access to the repository. The Project Reader and Maven Build Validation module both require only read/execute access to `payment-management-service/`; none of the evaluation, logging, or reporting modules touch the filesystem of the evaluated service.
- **Single-service scope:** This design evaluates `payment-management-service` exclusively. `communication-service` and all other repository modules are out of scope for this system, consistent with [SRS.md](SRS.md) §3.
- **Toolchain availability:** A Java 17 / Maven toolchain capable of building `payment-management-service` is assumed to be present in the execution environment for the Maven Build Validation module to function.
- **External service reachability:** The system depends on network access to the Gemini API and to a reachable Langfuse instance; unavailability of either blocks completion of the affected step (evaluation or trace logging, respectively).
- **No reference contract for TMF676:** As noted in §8, compliance evaluation is knowledge-based rather than schema-based, since no TMF676 contract file is bundled with or referenced by this system.
- **Snapshot-in-time evaluation:** The system evaluates the state of `payment-management-service` as read at the start of a run; it does not track or react to concurrent code changes during that run.
