# Subscription Engine — Apex Team (Payments & Comms)

Jio Subscription Engine — TMF Open API microservices (group project). This repository's active focus is the Apex team's **`payment-management-service`** (TMF676) and a **read-only AI engineering evaluation system** (`ai-evaluator/`) built to analyze it and produce a scored engineering report.

---

## Team & Module Overview

*(Original project-wide context, preserved from the team README.)*

### Teams

| Team | Domain |
|------|--------|
| Atlas | Customer & Order |
| Nova | Usage & Fulfillment |
| Apex | Payments & Comms |

### Modules

| Service | TMF API | Team |
|---------|---------|------|
| customer-management-service | TMF629 | Atlas |
| party-role-service | TMF669 | Atlas |
| product-catalog-service | TMF620 | Atlas |
| product-order-service | TMF622 | Atlas |
| usage-management-service | TMF635 | Nova |
| product-usage-service | TMF677 | Nova |
| product-inventory-service | TMF637 | Nova |
| process-flow-service | TMF701 | Nova |
| payment-management-service | TMF676 | Apex |
| payment-method-service | TMF670 | Apex |
| communication-service | TMF681 | Apex |
| payment-gateway-adapter | N/A | Apex |
| common-lib | N/A | Apex |

### Tech Stack (group project target)

Java 17 · Spring Boot 3.3.13 · MariaDB · Spring Data JPA · SpringDoc 2.6 · JUnit 5 · Testcontainers

> This is the stack targeted across the whole group project. `payment-management-service` specifically (see below) currently depends on a narrower set — see its own Tech Stack note.

---

## Repository structure

Of the modules listed above, this repository currently contains real code for **`payment-management-service`** and **`communication-service`**; `communication-management-service` and `shared` exist as empty scaffold modules (a `pom.xml` reserving the name, no source yet). This repo also adds an evaluation system not in the original module list:

```
apex-platform/
├── payment-management-service/        TMF676 payment service (Apex) — this README's primary focus
├── ai-evaluator/                      Read-only AI evaluation system for payment-management-service
├── communication-service/             TMF681 communication service (Apex) — implemented, out of scope for the evaluator
├── communication-management-service/  Scaffold module (pom.xml only)
├── shared/                            Scaffold module (pom.xml only)
├── pom.xml                            Root Maven aggregator (parent POM)
├── ARCHITECTURE.md                    Reverse-engineered architecture of the full repository
├── SRS.md                             Requirements spec for the AI evaluation system
├── HLD.md                             High-level design of the evaluation pipeline
└── README.md                          This file
```

---

## `payment-management-service` — TMF676 Payment Management Service

A Java 17 / Spring Boot payment service, built as a child module of the root Maven aggregator (`pom.xml`), which pins Spring Boot to **3.3.5** via its dependency-management BOM.

### Structure

```
com.apex.payment
├── PaymentManagementApplication      @SpringBootApplication entry point
├── controller/  PaymentController    POST /payment, GET /payment/{id}
├── service/     PaymentService       Payment creation/retrieval business logic
├── gateway/     PaymentGateway, MockPaymentGateway
├── client/      CommunicationClient, CommunicationClientImpl
├── entity/      Payment, PaymentItem, PaymentPlan, PaymentStatus
├── dto/         PaymentCreateRequest, PaymentResponse
└── repository/  PaymentRepository    Spring Data JPA
```

### Endpoints

| Method | Path | Request body | Response |
|---|---|---|---|
| `POST` | `/payment` | `PaymentCreateRequest` | `PaymentResponse` |
| `GET` | `/payment/{id}` | — | `PaymentResponse` |

### Entity

`Payment`: `id`, `amount`, `currency`, `customerId`, `orderId`, `status` (`PaymentStatus`: `INITIATED`, `PENDING`, `SUCCESS`, `FAILED`), plus `paymentItems` and `paymentPlan` associations.

### Configuration (`src/main/resources/application.properties`)

```properties
spring.application.name=payment-management-service
server.port=8080
spring.datasource.url=jdbc:mariadb://host.docker.internal:3306/apex_payment
spring.datasource.username=root
spring.datasource.password=
spring.jpa.hibernate.ddl-auto=update
spring.jpa.show-sql=true
```

### Tech stack (this module's actual `pom.xml`)

Java 17 · Spring Boot 3.3.5 (inherited from the root aggregator's BOM) · `spring-boot-starter-web` · `spring-boot-starter-data-jpa` · `mariadb-java-client` (runtime) · `spring-boot-starter-test` (test)

### Build & run

```bash
# From the repo root (resolves the parent aggregator correctly):
mvn -pl payment-management-service -am clean verify

# Requires a MariaDB instance reachable at the datasource URL above.
```

A `Dockerfile` is also provided (`eclipse-temurin:17-jdk`, exposes port `8080`).

> **Note:** as of this writing, the build does **not** currently compile — see [Sample results](#sample-results) below, which the AI evaluator caught directly.

---

## `ai-evaluator` — AI Engineering Evaluation System

A **read-only** Python system that analyzes `payment-management-service` and produces a scored engineering report. It never modifies, generates, or writes to any file under `payment-management-service/`.

### Pipeline

Seven stages:

```
payment-management-service
        │
        ▼
Project Reader                    → extracts structure (packages, classes, endpoints, pom.xml)
        │
        ▼
Business Logic Evaluation         → scores the service/gateway/client/repository layer
        │
        ▼
REST API Evaluation               → scores the controller and its DTOs against REST conventions
        │
        ▼
TMF676 Compliance Evaluation      → scores conformance to the TM Forum TMF676 standard
        │
        ▼
Maven Build Validation            → actually compiles the service and runs its tests
        │
        ▼
Langfuse Trace Logging            → logs every prompt, response, and score to Langfuse
        │
        ▼
Engineering Report Generator      → reads the saved results and renders one Markdown report
```

### How scoring works

- Business Logic, REST API, and TMF676 are each scored by **DeepEval's `GEval` metric** against a fixed, human-written rubric (`criteria` + `evaluation_steps`), at **temperature 0** — deterministic, same code gives the same score every run.
- Each score is internally **0–1**, displayed as **×10** (e.g. `0.4` → `4.0/10`).
- **Overall Score** = a weighted average of the three semantic scores, then **gated by the Maven build result**: a service that doesn't compile is capped at a low ceiling regardless of its other scores — a non-building service can't be considered engineering-sound.
- Every evaluation result records `model_used` — the actual model that produced that specific score, since a fallback chain means it isn't always guaranteed to be the intended primary model.

### Tech stack

Python · [DeepEval](https://github.com/confident-ai/deepeval) (GEval metric) · Google Gemini (`gemini-3.5-flash`) · [Langfuse](https://langfuse.com/) (trace logging) · [Streamlit](https://streamlit.io/) (dashboard)

### Setup & run

**Prerequisites:** Python, Java 17 + Maven (for build validation), a Google Gemini API key, optionally a Langfuse account.

1. Create `ai-evaluator/.env` with these variable names (fill in your own values — never commit this file):
   ```
   GEMINI_API_KEY=
   LANGFUSE_PUBLIC_KEY=
   LANGFUSE_SECRET_KEY=
   LANGFUSE_BASE_URL=
   ```
   The three `LANGFUSE_*` variables are optional — if omitted, tracing is skipped and the pipeline still runs.

2. Install dependencies:
   ```bash
   pip install -r ai-evaluator/requirements.txt
   ```

3. Run the pipeline (calls Gemini — roughly 6 calls per run):
   ```bash
   python ai-evaluator/main.py evaluate
   ```

4. Regenerate the report from saved results any time, with zero API calls:
   ```bash
   python ai-evaluator/main.py report
   ```

5. Launch the visual dashboard:
   ```bash
   streamlit run ai-evaluator/app.py
   ```

---

## Sample results

A real evaluation run is included under [`ai-evaluator/output/`](ai-evaluator/output/) — the raw JSON result for each pipeline stage, plus the rendered `engineering_evaluation_report.md`.

**Headline finding:** the service currently scores **3.0/10 overall**, gated down from its underlying weighted average because **the Maven build fails on a real compilation error** — `PaymentController.java` imports `jakarta.validation.Valid`, but the module's `pom.xml` never declares a validation dependency, so the import doesn't resolve. This is a genuine, reproducible defect, not a style nitpick — the evaluator caught a real engineering problem, not just surface-level critique.

---

## Design docs

- [`ARCHITECTURE.md`](ARCHITECTURE.md) — reverse-engineered architecture of the full repository
- [`SRS.md`](SRS.md) — Software Requirements Specification for the AI Engineering Evaluation System
- [`HLD.md`](HLD.md) — High-Level Design of the evaluation pipeline

---

## How it was built

The evaluator was built module-by-module and deliberately, not all at once: design docs (architecture, SRS, HLD) were written first, then each pipeline stage — Project Reader, the three GEval-based evaluators, Maven Build Validation, Langfuse tracing, and the Report Generator — was built and independently verified against the real service before moving to the next.
