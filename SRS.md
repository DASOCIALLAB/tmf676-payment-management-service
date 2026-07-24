# Software Requirements Specification

## AI Engineering Evaluation Capability for `payment-management-service`

| | |
|---|---|
| **Document Type** | Software Requirements Specification (SRS) |
| **Target System** | `payment-management-service` (TMF676) — module of the `apex-platform` repository |
| **Version** | 1.0 (Draft) |
| **Date** | 2026-07-21 |
| **Author** | Dhruv Arora (Apex team) |
| **Status** | For Review |
| **Related Documents** | [ARCHITECTURE.md](ARCHITECTURE.md) — reverse-engineered architecture of `apex-platform` |

---

## 1. Project Overview

### 1.1 Purpose

This document specifies the requirements for an **AI Engineering Evaluation capability** — a tool that automatically analyzes the `payment-management-service` module and produces a structured **Engineering Evaluation Report** covering its architecture, business logic, REST API design, TMF676 specification compliance, and build health.

The capability is an **analysis-only** tool. It reads and evaluates existing source code; it does not generate, refactor, or modify any code in `payment-management-service` or any other part of the repository.

### 1.2 Background

`apex-platform` is a multi-module Spring Boot repository built as part of a larger, multi-team group project (the "Jio Subscription Engine"), in which each module implements one TM Forum (TMF) Open API standard. The Apex team owns the Payments & Communications domain. Within that domain, two modules currently contain real code:

- **`communication-service`** (TMF681) — a fully implemented, contract-first service that generates its REST API from an official TMF681 Swagger specification.
- **`payment-management-service`** (TMF676) — a smaller, hand-written service exposing `POST /payment` and `GET /payment/{id}`, backed by JPA entities, a mock payment gateway, and a stub communication client. Unlike `communication-service`, it does not follow a contract-first approach and does not visibly derive its endpoints from the official TMF676 specification.

A prior reverse-engineering effort (documented in [ARCHITECTURE.md](ARCHITECTURE.md)) produced a detailed, human-authored architectural analysis of the full repository, including known gaps in `payment-management-service` (e.g., a discarded payment-gateway result, hardcoded response status, unpopulated entity associations, and a stubbed communication client that never issues a real network call).

### 1.3 Problem Statement

Producing that architectural analysis was a manual, one-time effort. There is currently no repeatable, automated way to:

- Re-evaluate `payment-management-service` as it evolves over time.
- Objectively and consistently score its alignment with the TMF676 specification.
- Verify, on demand, that the module still builds and passes its tests.
- Produce a structured, shareable evaluation artifact without a human re-reading the entire codebase each time.
- Retain an auditable record (trace) of what was evaluated, how, and with what result, across multiple evaluation runs.

The AI Engineering Evaluation capability addresses this gap by automating the analysis and reporting process while keeping a human-reviewable, traceable record of every evaluation run.

---

## 2. Objectives

The AI Engineering Evaluation capability shall:

1. **O1** — Automatically read and structurally parse the `payment-management-service` codebase without requiring manual input of file contents.
2. **O2** — Produce a consistent, repeatable architectural summary of the module (structure, packages, classes, dependencies).
3. **O3** — Assess the quality of the module's business logic against sound engineering practice.
4. **O4** — Assess the module's REST API design against standard REST conventions.
5. **O5** — Assess the module's compliance with the TMF676 Payment Management API specification.
6. **O6** — Validate that the module builds and its test suite executes successfully via Maven.
7. **O7** — Persist a durable, queryable trace of each evaluation run (inputs, intermediate findings, scores) in Langfuse.
8. **O8** — Generate a single, human-readable Engineering Evaluation Report summarizing all findings.
9. **O9** — Perform all of the above without modifying, generating, or refactoring any source file in the repository.

---

## 3. Scope

### 3.1 In Scope (Version 1)

- Evaluation of the **`payment-management-service`** module only, as it exists in the `apex-platform` repository.
- Static, read-only analysis of:
  - Project/folder structure and Maven configuration (`pom.xml`).
  - Java source code (controllers, services, entities, DTOs, repositories, gateway/client adapters).
  - Application configuration (`application.properties`).
  - Existing test code (`PaymentServiceTest`).
- Architectural evaluation (layering, design patterns, dependency wiring).
- Business logic evaluation (correctness, completeness, error handling of the payment creation/retrieval flows).
- REST API evaluation (endpoint design, HTTP method/status usage, request/response contracts).
- TMF676 specification compliance evaluation (resource naming, path conventions, payload shape, relative to the published TM Forum TMF676 API).
- Maven build validation (compile and test execution) as a build-health signal feeding into the report.
- Persistence of evaluation traces in Langfuse for observability and auditability.
- Generation of a single consolidated Engineering Evaluation Report as the primary deliverable of each run.

### 3.2 Out of Scope (Version 1)

- **`communication-service`** — explicitly excluded from evaluation in Version 1. It is mentioned in this document only as context: it exists in the repository and represents a contrasting, contract-first implementation style. It shall not be read, analyzed, or scored by this capability in V1.
- Any other planned-but-unimplemented Apex module (`payment-method-service`, `payment-gateway-adapter`, `common-lib`) or any Atlas/Nova team module.
- Code generation, auto-fixing, or automated refactoring of `payment-management-service` or any other file.
- Redesign or re-architecture of `payment-management-service`.
- Dynamic/runtime evaluation (e.g., deploying the service, issuing live HTTP requests against a running instance, load testing).
- Security penetration testing or vulnerability scanning beyond what naturally surfaces from static code review.
- Database-level evaluation (schema migration correctness, live data validation) — the module uses `ddl-auto=update` and no evaluation of live database state is performed.
- Any user interface, IDE plugin, or interactive editing experience.
- Multi-service comparative benchmarking (reserved for a future version — see §14).

---

## 4. Stakeholders

| Stakeholder | Interest / Role |
|---|---|
| **Apex team (payments & communications engineers)** | Primary users; consume evaluation reports to understand and improve `payment-management-service`. |
| **Project reviewers / academic evaluators** | Assess the quality and TMF676 compliance of the Apex team's deliverable as part of project review. |
| **Engineering leads / cross-team reviewers (Atlas, Nova)** | Interested in whether Apex's payment module meets the shared TMF conventions used across the wider Jio Subscription Engine project. |
| **Future maintainers of `payment-management-service`** | Rely on historical evaluation reports and Langfuse traces to understand how the module's quality has evolved. |
| **Capability owner/operator** | Configures, runs, and maintains the evaluation capability itself (distinct from the maintainers of the service being evaluated). |

---

## 5. Functional Requirements

Each requirement is uniquely identified and independently verifiable.

| ID | Requirement |
|---|---|
| **FR-1** | The system **shall** read the `payment-management-service` project from the local repository, including all Java source files, `pom.xml`, and `application.properties`, without requiring manual copy/paste of file contents. |
| **FR-2** | The system **shall** extract and represent the project structure of `payment-management-service`, including its directory layout, Maven module identity, and package hierarchy (`controller`, `service`, `client`, `gateway`, `entity`, `dto`, `repository`). |
| **FR-3** | The system **shall** analyze the architecture of `payment-management-service`, identifying its layering (controller → service → repository/gateway/client), the design patterns in use (e.g., adapter/port pattern for `PaymentGateway` and `CommunicationClient`), and the dependency relationships between its classes. |
| **FR-4** | The system **shall** evaluate the business logic of `payment-management-service`, including the payment-creation flow (`PaymentService.createPayment`) and payment-retrieval flow (`PaymentService.getPayment`), assessing correctness, completeness of status handling, and error-handling behavior. |
| **FR-5** | The system **shall** evaluate the REST APIs exposed by `payment-management-service` (`POST /payment`, `GET /payment/{id}`), assessing adherence to REST conventions such as HTTP method usage, status code usage, request/response payload design, and input validation. |
| **FR-6** | The system **shall** evaluate the compliance of `payment-management-service`'s exposed API and data model against the TM Forum **TMF676 Payment Management API** specification, identifying deviations in resource naming, URI structure, and payload structure. |
| **FR-7** | The system **shall** run a Maven build validation against `payment-management-service` (compile and test execution) and incorporate the build/test outcome as an input to the evaluation. |
| **FR-8** | The system **shall** store a trace of each evaluation run — including the evaluation inputs, intermediate analysis steps, and produced scores/findings — in **Langfuse**, such that individual evaluation runs are retrievable and auditable after the fact. |
| **FR-9** | The system **shall** generate a single **Engineering Evaluation Report** that consolidates the outputs of FR-2 through FR-7 into a structured, human-readable document. |
| **FR-10** | The system **shall not** write to, modify, delete, or generate any file within `payment-management-service` or any other module of the repository during the course of an evaluation run. |

---

## 6. Non-Functional Requirements

| Category | Requirement |
|---|---|
| **Performance** | A full evaluation run of `payment-management-service` (a small, single module) shall complete within a bounded, predictable time window suitable for on-demand use (i.e., not requiring overnight/batch scheduling for a module of this size). |
| **Scalability** | The internal design of the evaluation capability shall not structurally preclude evaluating additional modules or larger codebases in future versions, even though Version 1 is limited to a single module (see §3.1, §14). |
| **Reliability** | An evaluation run shall either complete and produce a full Engineering Evaluation Report, or fail explicitly with a clear reason (e.g., build failure, unreachable Langfuse endpoint); it shall not silently produce a partial or misleading report. |
| **Maintainability** | The evaluation criteria for each functional requirement (business logic quality, REST conventions, TMF676 compliance) shall be defined and adjustable independently of one another, so that criteria can be refined without redesigning the whole capability. |
| **Security** | The evaluation capability shall operate in a read-only capacity against the source repository, requiring no elevated or write permissions, and shall not transmit source code to any destination other than the configured LLM evaluation backend and Langfuse trace store. |
| **Extensibility** | The capability shall be designed so that a future version can add support for additional services, evaluation dimensions, or output formats without requiring a full redesign (see §14). |

---

## 7. System Inputs

| Input | Description |
|---|---|
| **`payment-management-service` source tree** | All files under `payment-management-service/`, including `pom.xml`, Java source (`src/main/java`), resources (`src/main/resources`), and tests (`src/test/java`). |
| **TMF676 reference specification** | The published TM Forum TMF676 Payment Management API specification, used as the compliance baseline (analogous to the `TMF681-Communication-v4.0.0.swagger.json` contract used by `communication-service`, but no equivalent file currently exists for `payment-management-service`). |
| **Maven build environment** | A Java 17 / Maven toolchain capable of running `mvn compile` and `mvn test` against `payment-management-service`. |
| **Evaluation configuration** | Configuration defining evaluation criteria/rubrics for business logic, REST API, and TMF676 compliance scoring. |
| **Langfuse connection configuration** | Credentials/endpoint required to write evaluation traces to a Langfuse instance. |

---

## 8. System Outputs

| Output | Description |
|---|---|
| **Engineering Evaluation Report** | The primary deliverable: a structured document summarizing project structure, architectural findings, business logic evaluation, REST API evaluation, TMF676 compliance findings, and Maven build/test results for `payment-management-service`. |
| **Langfuse evaluation trace** | A persisted, timestamped record of the evaluation run, retrievable independently of the report, supporting audit and historical comparison. |
| **Build validation result** | A pass/fail signal (with details on failure) from the Maven compile/test step, included in the Engineering Evaluation Report. |
| **Compliance findings summary** | The subset of the report specifically listing TMF676 deviations identified for `payment-management-service`. |

---

## 9. Assumptions

- The `apex-platform` repository, including `payment-management-service`, is available locally and accessible in a readable state at evaluation time.
- A Java 17 and Maven toolchain compatible with `payment-management-service`'s `pom.xml` is available in the environment running the evaluation.
- `payment-management-service`'s existing test suite (`PaymentServiceTest`) is sufficient to be executed as-is for build validation; the evaluation capability does not need to author new tests.
- A reference copy or accessible description of the TMF676 specification is available to serve as the compliance baseline.
- A Langfuse instance (self-hosted or managed) is reachable from the environment running the evaluation.
- The evaluation is performed on a snapshot of the codebase at a point in time; it does not need to react to concurrent, in-flight code changes during a single run.
- No live database connection is required to perform the evaluation, since analysis is static/structural rather than a live integration test.

---

## 10. Constraints

- The evaluation capability **must** operate strictly in read-only mode with respect to the repository; no requirement in this document may be satisfied by writing to, or generating, source files.
- Evaluation in Version 1 is scoped to exactly one module, `payment-management-service`; the capability is not required to support multi-module evaluation in this version.
- `payment-management-service` builds under its own module POM, itself a child of the root `apex-platform` aggregator (Spring Boot BOM 3.3.5), while previous analysis noted the module's own effective Spring Boot version pin differs from `communication-service`'s independent parent POM (3.3.4) — the evaluation capability must tolerate and correctly report on this kind of module-local configuration without assuming a single, repository-wide dependency version.
- TMF676 compliance evaluation is constrained by the absence of a machine-readable contract (e.g., no swagger/OpenAPI file exists for `payment-management-service`, unlike `communication-service`'s TMF681 contract); compliance must therefore be assessed against the published specification document rather than a local schema file.
- The capability depends on external services (an LLM evaluation backend and Langfuse) being reachable; it is constrained by their availability and response times.
- The project timeline and resourcing (final-year/academic project context) constrain Version 1 to the functional scope defined in §3.1; broader capability is deferred to §14.

---

## 11. High-Level Evaluation Workflow

The workflow below is described **conceptually only**; it does not prescribe implementation technology, class design, or code structure.

```mermaid
flowchart TD
    A["payment-management-service<br/>(source, structure, config, tests)"] --> B["Project Reader<br/>(structural extraction)"]
    T["TMF676 Reference Specification"] --> D
    B --> C["Maven Build Validation<br/>(compile + test)"]
    B --> D["Evaluation Engine<br/>(DeepEval)"]
    C --> D
    D --> E["Langfuse<br/>(evaluation trace store)"]
    D --> F["Engineering Evaluation Report"]
    E -.->|trace linked to| F
```

**Conceptual flow:**

1. The **Project Reader** ingests the `payment-management-service` module — its structure, source code, configuration, and existing tests.
2. **Maven Build Validation** independently confirms the module compiles and its tests pass, feeding a build-health signal into the evaluation.
3. The **Evaluation Engine** analyzes the extracted project information against the TMF676 reference specification and the defined evaluation criteria (architecture, business logic, REST API design, compliance).
4. Each evaluation run's inputs, intermediate findings, and scores are recorded as a **trace in Langfuse**, independent of and traceable back to the final report.
5. The **Engineering Evaluation Report** is produced as the consolidated, human-readable output of the run.

---

## 12. Success Criteria

The AI Engineering Evaluation capability, Version 1, is considered successful when:

1. It can be run against `payment-management-service` end-to-end without any manual intervention beyond initiating the run.
2. It completes an evaluation run **without modifying, deleting, or generating any file** in the repository.
3. The produced Engineering Evaluation Report addresses, at minimum, project structure, architecture, business logic, REST API design, TMF676 compliance, and Maven build/test outcome.
4. Every evaluation run produces a corresponding, retrievable trace in Langfuse.
5. Running the capability twice against an unchanged codebase produces materially consistent findings (i.e., the evaluation is repeatable, not arbitrary).
6. A reviewer unfamiliar with the codebase can read the Engineering Evaluation Report and understand the current state of `payment-management-service` without needing to read the source code directly.
7. `communication-service` is not read, analyzed, or referenced as an evaluation target by the capability in Version 1.

---

## 13. Risks and Limitations

| Risk / Limitation | Description | Potential Impact |
|---|---|---|
| **LLM evaluation variability** | LLM-based assessment of business logic and compliance may vary in wording or emphasis between runs even when using consistent criteria. | Reports may differ in phrasing/detail across runs, complicating strict diffing. |
| **No machine-readable TMF676 contract** | Unlike `communication-service` (which has a checked-in TMF681 swagger file), `payment-management-service` has no equivalent TMF676 contract file to diff against; compliance evaluation relies on interpreting the published specification. | Compliance findings are inherently more interpretive than a pure schema diff would be. |
| **Static analysis blind spots** | The evaluation is read-only and does not execute the running service; issues that only manifest at runtime (e.g., actual gateway/network failures) cannot be observed directly. | Some real-world defects may be under- or over-estimated relative to their static-code footprint. |
| **Build environment dependency** | Maven build validation requires a correctly configured local Java 17/Maven toolchain; environment misconfiguration could produce a false build-failure signal unrelated to the code itself. | Report could incorrectly attribute a build issue to the module rather than the environment. |
| **External service dependency** | The capability depends on an external LLM evaluation backend and a reachable Langfuse instance. | Unavailability of either blocks evaluation completion or trace persistence. |
| **Single-module scope** | Version 1 evaluates `payment-management-service` in isolation; it does not evaluate the (currently unimplemented) integration with `communication-service`, even though architectural analysis shows the two were designed to interact. | The report cannot assess cross-service integration correctness in V1. |
| **Subjectivity in scoring** | "Business logic quality" and "REST API design quality" involve a degree of judgment; different evaluation criteria configurations could yield different scores for the same code. | Scores should be read as directional/comparative rather than absolute, objective measurements. |

---

## 14. Future Enhancements

The following are explicitly **out of scope for Version 1** and are **not to be implemented** as part of this SRS. They are recorded to guide future planning only:

- **Support for multiple services** — extending evaluation coverage to `communication-service` and any future Apex modules (`payment-method-service`, `payment-gateway-adapter`, `common-lib`), and eventually to Atlas/Nova team modules.
- **Cross-service integration evaluation** — assessing whether the intended `payment-management-service` ↔ `communication-service` integration (currently unimplemented, per [ARCHITECTURE.md](ARCHITECTURE.md) §6.3) is realized correctly once/if it is built.
- **Automatic code suggestions** — proposing (but not applying) concrete remediation suggestions alongside findings.
- **Evaluation dashboard** — a visual interface for browsing historical evaluation reports and Langfuse traces.
- **Trend analysis** — tracking evaluation scores and compliance findings over time/across commits to visualize whether module quality is improving or regressing.
- **CI/CD integration** — triggering evaluation runs automatically on pull requests or merges.
- **Configurable evaluation rubrics** — allowing stakeholders to adjust scoring weightings per evaluation dimension.
- **Comparative benchmarking** — comparing `payment-management-service`'s TMF676 compliance approach against `communication-service`'s contract-first TMF681 approach as a model of best practice.
