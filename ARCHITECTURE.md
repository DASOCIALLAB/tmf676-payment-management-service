# Apex Platform — Architecture Documentation

> Reverse-engineered from the repository as of **2026-07-21**, working tree on branch `main` (HEAD `af7a63e`).
> This document describes what the code actually does, including gaps, dead code, and inconsistencies — not an idealized design.

---

## 1. What This Repository Is

This is the **Apex** team's slice of a larger multi-team group project called the **Jio Subscription Engine** — a set of independent Spring Boot microservices, each implementing one TM Forum (TMF) Open API standard, that together would model a telecom subscription/billing platform.

Three teams own three domains (from the root [README.md](README.md)):

| Team | Domain | Services |
|------|--------|----------|
| Atlas | Customer & Order | customer-management-service (TMF629), party-role-service (TMF669), product-catalog-service (TMF620), product-order-service (TMF622) |
| Nova | Usage & Fulfillment | usage-management-service (TMF635), product-usage-service (TMF677), product-inventory-service (TMF637), process-flow-service (TMF701) |
| **Apex** (this repo) | Payments & Comms | **payment-management-service** (TMF676), payment-method-service (TMF670), **communication-service** (TMF681), payment-gateway-adapter, common-lib |

**Only two of Apex's five planned services have real code**: `communication-service` (fully implemented) and `payment-management-service` (minimally implemented — see §2.1 for a caveat about a leftover orphan file). `payment-method-service`, `payment-gateway-adapter`, and `common-lib` do not exist anywhere in this repo.

Tech stack: **Java 17 · Spring Boot 3.3.x · MariaDB · Spring Data JPA · SpringDoc/OpenAPI 2.5 · JUnit 5 + Mockito · Twilio SDK · Jakarta Mail**.

---

## 2. Repository / Folder Structure

```
apex-platform/                             <- root aggregator Maven POM (packaging: pom)
│
├── pom.xml                                  Parent POM: declares 3 modules, imports spring-boot-dependencies BOM
├── README.md                                Team/module overview for the whole group project
├── run.log                                  Stray captured console log (gitignored pattern, but present untracked)
├── project_structure.txt                    Stray `tree` dump of the repo (not part of the build)
│
├── shared/                                  Empty placeholder module (packaging inherited, no source, no dependencies)
│   └── pom.xml
│
├── communication-management-service/        Empty placeholder/scaffold module — pom.xml only, ZERO source files
│   └── pom.xml
│
├── communication-service/                   ★ THE OTHER FULLY IMPLEMENTED SERVICE — TMF681 Communication Management
│   ├── pom.xml                              Standalone Spring Boot app (own parent: spring-boot-starter-parent, NOT the root POM)
│   ├── README.md                            Module-level docs (endpoints, config, run instructions)
│   ├── TMF681-Communication-v4.0.0.swagger.json   TMF681 API contract — drives code generation
│   └── src/
│       ├── generated/tmf681/…               OpenAPI-generator output: API interfaces + DTO models (build-time, checked into src/generated)
│       ├── main/java/com/subscriptionengine/communication/
│       │   ├── CommunicationServiceApplication.java     @SpringBootApplication entry point
│       │   ├── adapter/                     Adapter pattern: EmailSenderAdapter/SmsSenderAdapter interfaces + impls
│       │   ├── config/                      TwilioProperties (@ConfigurationProperties)
│       │   ├── controller/                  CommunicationMessageController (implements generated API), EventController (custom webhook)
│       │   ├── dto/                         NotificationEvent (internal event payload)
│       │   ├── entity/                      JPA entity CommunicationMessage + enums
│       │   ├── repository/                  Spring Data JPA repository
│       │   ├── service/                     CommunicationService (orchestrator), TwilioSmsSenderService, TwilioWhatsAppSenderService
│       │   └── template/                    TemplateService — in-memory HTML/SMS template engine
│       ├── main/resources/application.properties
│       └── test/…                           JUnit 5 + Mockito unit tests, one MockMvc-style integration test, repository test
│
├── payment-management-service/              ★ RESTORED — TMF676 Payment Management, child of the root aggregator POM
│   ├── pom.xml, Dockerfile, .dockerignore, docs/Payment-Security-Checklist.md
│   ├── src/main/java/com/apex/payment/…     controller/ service/ client/ gateway/ entity/ dto/ repository/ (see §4.2)
│   ├── src/main/resources/application.properties
│   ├── src/test/java/com/apex/payment/service/PaymentServiceTest.java
│   └── target/                              Present — module has been compiled/tested locally at least once
│
├── payment-management-service_BACKUP_20260714_114727/   ⚠ UNTRACKED, now-stale manual backup (see §2.1) — safe to delete once confirmed redundant
│   └── …                                    Same content as payment-management-service/ (pre-dates the restore)
│
└── .vscode/settings.json
```

### 2.1 `payment-management-service` — restored; one orphan file still missing

Earlier in this session, `payment-management-service/` was **deleted** from the working tree (confirmed via `git status`) while still being referenced by the root `pom.xml`'s `<modules>` list — that would have broken `mvn install` from the repo root. **This has since been restored** (the user restored the folder). `git status` now shows the module's files back in the working tree, with content byte-identical (module diffs, line-endings aside) to the last commit `af7a63e`, so the module is buildable again as a normal child of the root aggregator:

```xml
<modules>
    <module>shared</module>
    <module>payment-management-service</module>       <!-- restored, present on disk again -->
    <module>communication-management-service</module>
</modules>
```

Two loose ends remain from the deletion/restore cycle:

1. **One file did not come back**: `payment-management-service/controller/ProductOfferingController.java` (note: it lived **outside** `src/main/java`, package `com.example.catalog.controller`, importing a `com.example.catalog.dto.ProductOfferingResponse` class that doesn't exist anywhere in the repo). Since it was never on the Maven source path, it never compiled and was never part of the running application — its absence has **no functional effect**. `git status` still shows it as `deleted`.
2. **The untracked backup directory `payment-management-service_BACKUP_20260714_114727/`** (created before the deletion) is now redundant — it duplicates what's back in `payment-management-service/`. It isn't part of the Maven build (wrong directory name, not a declared module) and can likely be removed once you've confirmed you no longer need it as a safety copy.

---

## 3. Maven Module Graph

```mermaid
graph TD
    ROOT["apex-platform (pom)<br/>groupId=com.apex, v1.0.0-SNAPSHOT<br/>imports spring-boot-dependencies 3.3.5 BOM"]
    SHARED["shared<br/>(empty, no source)"]
    PAY["payment-management-service<br/>(restored, buildable —<br/>see §2.1)"]
    COMMGMT["communication-management-service<br/>(empty scaffold, no source)"]
    COMM["communication-service<br/>(standalone — own parent POM,<br/>NOT part of root aggregator)"]

    ROOT -->|module| SHARED
    ROOT -->|module| PAY
    ROOT -->|module| COMMGMT
    COMM -.->|independent build, own spring-boot-starter-parent 3.3.4| COMM
```

Key facts:
- The root `pom.xml` is a **multi-module aggregator** (`packaging=pom`) that centralizes the Spring Boot BOM version (3.3.5) for its children.
- **`communication-service` is *not* a child of the root POM.** It declares its own parent (`org.springframework.boot:spring-boot-starter-parent:3.3.4`) and its own `groupId` (`com.subscriptionengine` vs. the root's `com.apex`). It must be built independently (`cd communication-service && mvn spring-boot:run`), and is a structurally separate project that merely lives in the same repo/folder tree.
- `shared` and `communication-management-service` are placeholders with no Java code — they exist to reserve module names for future work.
- `payment-management-service` is a child of the root aggregator, using the root's BOM and the `com.apex` groupId. It's present on disk and buildable (see §2.1 for the recent delete/restore history).

---

## 4. Package Hierarchy

### 4.1 `communication-service` (`com.subscriptionengine.communication`)

```
com.subscriptionengine.communication
├── CommunicationServiceApplication          Boot entrypoint
├── adapter/
│   ├── EmailSenderAdapter (interface)       Strategy port for outbound email
│   ├── SmtpEmailSenderAdapter                → real Spring JavaMailSender/SMTP impl (the one Spring wires — @Component)
│   ├── SmsSenderAdapter (interface)         Strategy port for outbound SMS (legacy, superseded by Twilio services)
│   └── LoggingSmsSenderAdapter               → logs-only stub impl of SmsSenderAdapter (@Component; still autowired but unused in practice — see §7)
├── config/
│   └── TwilioProperties                     @ConfigurationProperties(prefix="twilio") binder
├── controller/
│   ├── CommunicationMessageController        TMF681 REST surface (implements generated CommunicationMessageApi)
│   └── EventController                       Custom webhook ingress (/events) — not part of TMF681 spec
├── dto/
│   └── NotificationEvent                     Internal event payload shape (builder pattern, hand-written)
├── entity/
│   ├── CommunicationMessage                  JPA entity — persistence model (distinct from generated TMF DTO of the same name)
│   ├── CommunicationStatus (enum)            PENDING | SENT | FAILED
│   └── CommunicationType (enum)               EMAIL | SMS | WHATSAPP
├── repository/
│   └── CommunicationMessageRepository         Spring Data JPA repo, + findByCustomerId
├── service/
│   ├── CommunicationService                   Core orchestrator / business logic
│   ├── TwilioSmsSenderService                 Twilio SDK wrapper for SMS
│   └── TwilioWhatsAppSenderService             Twilio SDK wrapper for WhatsApp (via Twilio's WhatsApp sandbox)
└── template/
    └── TemplateService                        In-memory {{placeholder}} template renderer (HTML email + SMS text)

com.subscriptionengine.communication.generated   (build-time generated by openapi-generator-maven-plugin; DO NOT hand-edit)
├── api/    CommunicationMessageApi, EventsSubscriptionApi (Spring MVC interfaces w/ Swagger annotations)
└── model/  CommunicationMessage, CommunicationMessageCreate, CommunicationMessageUpdate, Receiver, Sender,
            RelatedParty, Attachment, Characteristic(+Relationship), Quantity, TimePeriod, EntitySref, Error,
            EventSubscription, EventSubscriptionInput, CommunicationMessageStateType (enum)
```

### 4.2 `payment-management-service` (`com.apex.payment`) — as last committed

```
com.apex.payment
├── PaymentManagementApplication              Boot entrypoint
├── controller/
│   └── PaymentController                     POST /payment, GET /payment/{id}
├── service/
│   └── PaymentService                        Orchestrates repository + gateway + communication client
├── client/
│   ├── CommunicationClient (interface)        Port for notifying the comms side of payment outcomes
│   └── impl/CommunicationClientImpl            Stub impl — println only, no real HTTP call to communication-service
├── gateway/
│   ├── PaymentGateway (interface)              Port for an external payment processor
│   └── impl/MockPaymentGateway                 Hardcoded "SUCCESS" stub — no real gateway integration
├── entity/
│   ├── Payment (JPA @Entity)                   id, amount, currency, customerId, orderId, status, paymentItems, paymentPlan
│   ├── PaymentItem (JPA @Entity)                Line-item; @OneToMany from Payment, but never populated by any code path
│   ├── PaymentPlan (JPA @Entity)                Installment plan; @OneToOne from Payment, but never populated
│   └── PaymentStatus (enum)                     INITIATED | PENDING | SUCCESS | FAILED
├── dto/
│   ├── PaymentCreateRequest                     amount, currency, customerId, orderId (read-only DTO — no setters!)
│   └── PaymentResponse                          id, amount, currency, status
└── repository/
    └── PaymentRepository                        Spring Data JPA repo, JpaRepository<Payment, Long>
```

---

## 5. Class Responsibilities (Detail)

### 5.1 `communication-service`

| Class | Responsibility |
|---|---|
| `CommunicationServiceApplication` | Standard `@SpringBootApplication` bootstrap; no custom bean wiring here. |
| `CommunicationMessageController` | Implements the **generated** `CommunicationMessageApi` interface (contract-first). Delegates every operation to `CommunicationService`. `PATCH` and `DELETE` are explicitly unimplemented, returning `405 METHOD_NOT_ALLOWED`. Also exposes a non-spec convenience endpoint `GET /communicationMessage/customer/{customerId}`. |
| `EventController` | A hand-written (not TMF-generated) webhook endpoint `POST /tmf-api/communicationManagement/v4/events`, the intended integration point for **other services** (e.g. payment, subscription, billing) to push lifecycle events for fan-out notification. |
| `CommunicationService` | The heart of the module. Two entry flows: <br>1. **`createAndSendMessage`** — ad-hoc single message creation (from the TMF `POST /communicationMessage` API): persists a `PENDING` row, sends via the channel implied by `communicationType`/`messageType`, updates status to `SENT`/`FAILED`, persists again, maps back to the TMF wire model. <br>2. **`processNotificationEvent`** — event-driven fan-out (from `POST /events`): given an internal `NotificationEvent`, renders templates via `TemplateService` and **unconditionally attempts all three channels** (email if `receiverEmail` present, SMS *and* WhatsApp if `receiverMobile` present), each independently persisted and try/caught so one channel's failure doesn't block another. |
| `TwilioSmsSenderService` / `TwilioWhatsAppSenderService` | Thin wrappers around the Twilio Java SDK's `Message.creator(...)`. Validate E.164 phone format before sending. `TwilioSmsSenderService` also owns `Twilio.init(...)` via `@PostConstruct` (SDK-level global init — technically also initializes the SDK used by the WhatsApp service, since Twilio's SDK auth is a static/global call). |
| `SmtpEmailSenderAdapter` | The concrete `EmailSenderAdapter` used at runtime; wraps Spring's `JavaMailSender` to send HTML MIME email. |
| `LoggingSmsSenderAdapter` | A second, unused-in-practice `SmsSenderAdapter` implementation that just logs — a leftover from before Twilio was integrated (`CommunicationService` no longer calls `SmsSenderAdapter` at all for its real send paths; it calls `TwilioSmsSenderService` directly). See §7 Dead Code. |
| `TemplateService` | Hand-rolled template engine: two `HashMap<String,String>` stores (email HTML bodies, SMS text bodies) keyed by event-type string (`PAYMENT_SUCCESS`, `SUBSCRIPTION_ACTIVATED`, etc.), plus a subject map. `{{placeholder}}` tokens replaced via simple `String.replace`. Throws `IllegalArgumentException` for unknown template names. |
| `TwilioProperties` | `@ConfigurationProperties(prefix="twilio")` bean binding `accountSid`, `authToken`, `phoneNumber`, `whatsappNumber` from `application.properties`/env vars. |
| `CommunicationMessage` (entity) | Persistence record of every notification attempt: who, what channel, body, provider used, provider's message ID, delivery status/timestamp, and a `messageReference` correlating back to the originating event ID. |
| `CommunicationMessageRepository` | `JpaRepository<CommunicationMessage, String>` + `findByCustomerId`. |
| `NotificationEvent` | Plain internal DTO (builder pattern) representing an inbound webhook payload: `eventId`, `eventTime`, `eventType`, `customerId`, `receiverEmail`, `receiverMobile`, `templateParameters` (a flat `Map<String,String>` fed straight into template rendering). |

### 5.2 `payment-management-service` (as committed)

| Class | Responsibility |
|---|---|
| `PaymentManagementApplication` | Boot entrypoint. |
| `PaymentController` | `POST /payment` (create) and `GET /payment/{id}` (retrieve). No validation annotations are actually applied (`@Valid` is imported but never used on the `@RequestBody`). |
| `PaymentService` | Creates a `Payment` row with status hardcoded to `PENDING`, invokes `PaymentGateway.processPayment(...)` **but discards its return value**, unconditionally calls `communicationClient.sendPaymentSuccess(...)` (even if the gateway implicitly "failed" — there's no branching on the gateway result at all), and returns a response whose `status` field is hardcoded to the string `"PENDING"` rather than reading `payment.getStatus()`. |
| `PaymentGateway` / `MockPaymentGateway` | Port/adapter pair for a payment processor. The mock is a no-op stub that always returns `"SUCCESS"` — there is no real gateway integration (e.g., Stripe/Razorpay) anywhere in the codebase. |
| `CommunicationClient` / `CommunicationClientImpl` | Port/adapter pair intended to notify the comms side of a payment outcome. The impl only `System.out.println`s — **there is no actual HTTP/REST call to `communication-service`**, despite `communication-service` exposing exactly the webhook (`POST /events`) this would target. |
| `Payment` (entity) | Core record: amount, currency, customerId, orderId, status, plus `@OneToMany List<PaymentItem>` and `@OneToOne PaymentPlan` — both cascaded but **never set anywhere in the code**, so they're always `null`/empty in practice. |
| `PaymentItem` / `PaymentPlan` (entities) | Modeled for line-item and installment-plan support; fully unused by any service logic today. |
| `PaymentRepository` | `JpaRepository<Payment, Long>`, no custom queries. |
| `PaymentCreateRequest` | Inbound DTO — **has getters but no setters**, meaning Jackson can only populate it via field access/reflection (works by default with Jackson, but it's unusual and fragile if `@JsonProperty`/constructor binding conventions change). |
| `PaymentResponse` | Outbound DTO, standard getters/setters. |

---

## 6. Dependency Graph (Runtime Beans)

### 6.1 `communication-service` — Spring bean wiring

```mermaid
graph LR
    CMC[CommunicationMessageController] --> CS[CommunicationService]
    EC[EventController] --> CS

    CS --> REPO[(CommunicationMessageRepository)]
    CS --> EMAIL[EmailSenderAdapter<br/><i>impl: SmtpEmailSenderAdapter</i>]
    CS --> SMSADAPT["SmsSenderAdapter<br/><i>impl: LoggingSmsSenderAdapter</i><br/>(injected but unused — see §7)"]
    CS --> TMPL[TemplateService]
    CS --> TWSMS[TwilioSmsSenderService]
    CS --> TWWA[TwilioWhatsAppSenderService]

    EMAIL -.-> SMTP[(Gmail SMTP<br/>smtp.gmail.com:587)]
    TWSMS -.-> TWILIOAPI[(Twilio REST API)]
    TWWA -.-> TWILIOAPI
    TWSMS --> TWPROPS[TwilioProperties]
    TWWA --> TWPROPS

    REPO --> DB[(MariaDB<br/>jio_communication schema<br/>:3307)]
```

### 6.2 `payment-management-service` — Spring bean wiring (as committed)

```mermaid
graph LR
    PC[PaymentController] --> PS[PaymentService]
    PS --> PR[(PaymentRepository)]
    PS --> PG["PaymentGateway<br/><i>impl: MockPaymentGateway</i>"]
    PS --> CC["CommunicationClient<br/><i>impl: CommunicationClientImpl</i>"]

    PR --> DB2[(MariaDB<br/>apex_payment schema<br/>host.docker.internal:3306)]
    CC -.->|"println only —<br/>NOT a real network call"| VOID[/no-op/]
    PG -.->|"hardcoded 'SUCCESS' —<br/>no real gateway"| VOID2[/no-op/]
```

### 6.3 Intended vs. actual cross-service integration

The two services were clearly designed to talk to each other — `communication-service` exposes `POST /tmf-api/communicationManagement/v4/events` specifically to receive events like `PAYMENT_SUCCESS`/`PAYMENT_FAILURE`, and `payment-management-service` has a `CommunicationClient` abstraction that looks purpose-built to call it. **But the wiring was never finished**: `CommunicationClientImpl` never issues an HTTP request (no `RestTemplate`/`WebClient`/Feign anywhere in the payment module), so in practice the two services do not communicate at runtime today.

```mermaid
graph TD
    subgraph "payment-management-service (port 8080)"
        PS2[PaymentService] --> CC2[CommunicationClientImpl]
    end
    subgraph "communication-service (port 8088)"
        EC2["EventController<br/>POST /tmf-api/communicationManagement/v4/events"]
    end
    CC2 -.->|"NOT IMPLEMENTED:<br/>should be an HTTP POST<br/>but is only System.out.println"| EC2
    style CC2 stroke-dasharray: 5 5
```

---

## 7. Design Patterns Observed

| Pattern | Where | Notes |
|---|---|---|
| **Adapter** | `EmailSenderAdapter`/`SmtpEmailSenderAdapter`, `SmsSenderAdapter`/`LoggingSmsSenderAdapter`, `PaymentGateway`/`MockPaymentGateway`, `CommunicationClient`/`CommunicationClientImpl` | Consistent port-and-adapter (hexagonal-ish) style across both services: an interface defines the port, exactly one `@Component`/`@Service` implements it, constructor-injected into the consumer. |
| **Builder** | `CommunicationMessage` (entity), `NotificationEvent` | Hand-written static `Builder` inner classes (not Lombok's `@Builder`, despite Lombok being on the classpath) giving fluent, immutable-style construction. |
| **Repository** | `CommunicationMessageRepository`, `PaymentRepository` | Standard Spring Data JPA repositories. |
| **DTO / Contract-first API** | `communication-service`'s `generated/` package | The TMF681 Swagger contract is the source of truth; `openapi-generator-maven-plugin` generates Spring MVC interfaces (`interfaceOnly=true`) that `CommunicationMessageController` implements — a contract-first pattern that guarantees the controller matches the published API shape at compile time. |
| **Anti-corruption layer (partial)** | `CommunicationService.mapToTmfModel(...)` | Translates the internal JPA `entity.CommunicationMessage` into the wire-format `generated.model.CommunicationMessage`, keeping persistence concerns separate from the public API shape (two classes share a name but live in different packages on purpose). |
| **Strategy (partially realized)** | `parseType(...)` + the `if/else if` chain in `createAndSendMessage`/`processNotificationEvent` | Conceptually channel dispatch is a strategy, but it's implemented as inline conditionals rather than a `Map<CommunicationType, Sender>` — a straightforward refactor opportunity, not a defect. |
| **Configuration Properties Object** | `TwilioProperties` | Type-safe `@ConfigurationProperties` binding instead of scattered `@Value` injections. |

### Dead / vestigial code worth flagging to a new engineer

- **`SmsSenderAdapter` / `LoggingSmsSenderAdapter`** are still wired into `CommunicationService`'s constructor and stored as a field, but **no method on `CommunicationService` ever calls `smsSenderAdapter.sendSms(...)`** — all real SMS traffic goes through `TwilioSmsSenderService` instead. This looks like a superseded first-pass implementation (a "log the SMS" placeholder, per its own log message) that was never removed after Twilio was integrated.
- **`payment-management-service`'s `paymentItems`/`paymentPlan`** fields and their entities are modeled but never populated — the API doesn't accept them and no service code sets them.
- **`PaymentService.createPayment`** discards the `PaymentGateway` result (`gatewayResponse` variable is dead) and always reports `"PENDING"`/always calls `sendPaymentSuccess` — the success/failure branching implied by `PaymentStatus.SUCCESS/FAILED` and `CommunicationClient.sendPaymentFailure(...)` is never exercised.
- **`payment-management-service/controller/ProductOfferingController.java`** — orphaned file outside `src/main/java`, references a nonexistent `com.example.catalog.dto.ProductOfferingResponse`; not part of the compiled application.

---

## 8. Request Flows / Sequence Diagrams

### 8.1 Ad-hoc message creation — `POST /tmf-api/communicationManagement/v4/communicationMessage`

```mermaid
sequenceDiagram
    actor Client
    participant Ctrl as CommunicationMessageController
    participant Svc as CommunicationService
    participant Repo as CommunicationMessageRepository
    participant Email as SmtpEmailSenderAdapter
    participant TwSms as TwilioSmsSenderService
    participant TwWa as TwilioWhatsAppSenderService

    Client->>Ctrl: POST /communicationMessage (CommunicationMessageCreate)
    Ctrl->>Svc: createAndSendMessage(dto)
    Svc->>Svc: parseType(communicationType/messageType)
    Svc->>Svc: extract receiverEmail/receiverMobile/customerId from Receiver[0]
    Svc->>Repo: save(entity, status=PENDING)
    Repo-->>Svc: entity (id assigned via @PrePersist)

    alt type == EMAIL
        Svc->>Email: sendEmail(to, subject, body)
    else type == SMS
        Svc->>TwSms: sendSms(mobile, body)
        TwSms-->>Svc: Twilio message SID
    else type == WHATSAPP
        Svc->>TwWa: sendWhatsApp(mobile, body)
        TwWa-->>Svc: Twilio message SID
    end

    alt send succeeded
        Svc->>Svc: status=SENT, deliveryStatus=SENT, provider set
    else send threw exception
        Svc->>Svc: status=FAILED, deliveryStatus=FAILED (caught, not rethrown)
    end

    Svc->>Repo: save(entity) [2nd save — final state]
    Svc->>Svc: mapToTmfModel(entity)
    Svc-->>Ctrl: generated.model.CommunicationMessage
    Ctrl-->>Client: 201 Created + body
```

### 8.2 Event-driven fan-out — `POST /tmf-api/communicationManagement/v4/events`

```mermaid
sequenceDiagram
    actor Upstream as Upstream service<br/>(e.g. payment, subscription — not actually wired today)
    participant EC as EventController
    participant Svc as CommunicationService
    participant Tmpl as TemplateService
    participant Repo as CommunicationMessageRepository
    participant Email as SmtpEmailSenderAdapter
    participant TwSms as TwilioSmsSenderService
    participant TwWa as TwilioWhatsAppSenderService

    Upstream->>EC: POST /events (NotificationEvent: eventType, customerId, receiverEmail, receiverMobile, templateParameters)
    EC->>Svc: processNotificationEvent(event)

    opt receiverEmail present
        Svc->>Tmpl: getEmailSubject(eventType) / renderEmail(eventType, vars)
        Svc->>Repo: save(PENDING email record)
        Svc->>Email: sendEmail(...)
        Svc->>Repo: save(SENT/FAILED email record)
    end

    opt receiverMobile present
        Svc->>Tmpl: renderSms(eventType, vars)
        Svc->>Repo: save(PENDING sms record)
        Svc->>TwSms: sendSms(...)
        Svc->>Repo: save(SENT/FAILED sms record)
    end

    opt receiverMobile present (independently of SMS branch)
        Svc->>Tmpl: renderSms(eventType, vars) [reused for WhatsApp text]
        Svc->>Repo: save(PENDING whatsapp record)
        Svc->>TwWa: sendWhatsApp(...)
        Svc->>Repo: save(SENT/FAILED whatsapp record)
    end

    Svc-->>EC: void (each channel independently try/caught — one failing does not affect the others)
    EC-->>Upstream: 202 Accepted (or 500 only if processNotificationEvent itself throws before the try blocks)
```

Note: if `receiverMobile` is present, **both** an SMS and a WhatsApp message are sent for the same event — there's no channel-preference flag; both are attempted unconditionally.

### 8.3 Payment creation (as committed; module is restored and buildable)

```mermaid
sequenceDiagram
    actor Client
    participant PC as PaymentController
    participant PS as PaymentService
    participant PR as PaymentRepository
    participant PG as MockPaymentGateway
    participant CC as CommunicationClientImpl

    Client->>PC: POST /payment (PaymentCreateRequest)
    PC->>PS: createPayment(request)
    PS->>PS: build Payment(status=PENDING)
    PS->>PR: save(payment)
    PR-->>PS: payment (id assigned)
    PS->>PG: processPayment(id, amount)
    PG-->>PS: "SUCCESS" (hardcoded, return value discarded)
    PS->>CC: sendPaymentSuccess(id) [unconditional — no branch on gateway result]
    CC->>CC: println (no real notification sent)
    PS-->>PC: PaymentResponse(status="PENDING" hardcoded)
    PC-->>Client: 200 OK + body
```

---

## 9. Component / Container View

```mermaid
graph TB
    subgraph "communication-service :8088"
        direction TB
        CtrlLayer["Controllers<br/>CommunicationMessageController · EventController"]
        SvcLayer["Services<br/>CommunicationService · TemplateService · TwilioSmsSenderService · TwilioWhatsAppSenderService"]
        AdaptLayer["Adapters<br/>SmtpEmailSenderAdapter"]
        DataLayer["Persistence<br/>CommunicationMessageRepository (Spring Data JPA)"]
        CtrlLayer --> SvcLayer --> AdaptLayer
        SvcLayer --> DataLayer
    end

    DB1[(MariaDB<br/>jio_communication<br/>:3307)]
    SMTP[(Gmail SMTP)]
    TWILIO[(Twilio API<br/>SMS + WhatsApp Sandbox)]

    DataLayer --> DB1
    AdaptLayer --> SMTP
    SvcLayer --> TWILIO

    subgraph "payment-management-service :8080"
        direction TB
        PCtrl["PaymentController"]
        PSvc["PaymentService"]
        PGate["MockPaymentGateway (stub)"]
        PComm["CommunicationClientImpl (stub — println only)"]
        PData["PaymentRepository"]
        PCtrl --> PSvc --> PData
        PSvc --> PGate
        PSvc --> PComm
    end

    DB2[(MariaDB<br/>apex_payment<br/>host.docker.internal:3306)]
    PData --> DB2

    PComm -.->|"intended but unimplemented HTTP call"| CtrlLayer
```

---

## 10. Data Model

### 10.1 `communication_messages` table (communication-service, `spring.jpa.hibernate.ddl-auto=update`)

| Column | Type | Notes |
|---|---|---|
| `id` (PK) | `VARCHAR(36)` | UUID, assigned in `@PrePersist` if not set |
| `message_reference` | `VARCHAR` | Correlates to the originating `NotificationEvent.eventId` (nullable — only set on event-driven sends) |
| `customer_id` | `VARCHAR` | From `Receiver.party.id` or `NotificationEvent.customerId` |
| `receiver_email` / `receiver_mobile` | `VARCHAR` | |
| `communication_type` | `VARCHAR` (enum string) | `EMAIL` \| `SMS` \| `WHATSAPP` |
| `subject` | `VARCHAR` | Email only |
| `message_body` | `TEXT` (`@Lob`) | Rendered HTML (email) or plain text (SMS/WhatsApp) |
| `status` | `VARCHAR` (enum string) | `PENDING` \| `SENT` \| `FAILED` |
| `created_at` | `DATETIME` | Set in `@PrePersist` |
| `provider` | `VARCHAR` | `SMTP` \| `TWILIO_SMS` \| `TWILIO_WHATSAPP` |
| `provider_message_id` | `VARCHAR` | Twilio SID when applicable; null for SMTP |
| `delivery_status` | `VARCHAR` | Free-text mirror of `status` at send time |
| `delivery_timestamp` | `DATETIME` | |

### 10.2 `payments` / related tables (payment-management-service, as committed)

| Table | Key columns |
|---|---|
| `payments` | `id` (identity PK), `amount`, `currency`, `customer_id`, `order_id`, `status` (enum), `payment_items` (`@OneToMany`, cascade ALL — FK on child side), `payment_plan` (`@OneToOne`, cascade ALL) |
| `payment_item` | `id`, `item_name`, `amount` — always empty in practice (never populated) |
| `payment_plan` | `id`, `plan_name`, `installments` — always empty in practice (never populated) |

---

## 11. Configuration Reference

### `communication-service` (`src/main/resources/application.properties`)

| Property | Default | Purpose |
|---|---|---|
| `server.port` | `8088` | |
| `spring.datasource.url` | `jdbc:mariadb://localhost:3307/jio_communication?...&createDatabaseIfNotExist=true` | Overridable via `DB_URL` env var |
| `spring.datasource.username` / `password` | `root` / *(empty)* | Overridable via `DB_USERNAME`/`DB_PASSWORD` |
| `spring.jpa.hibernate.ddl-auto` | `update` | Schema auto-migrated on boot — **not production-safe**, fine for coursework/dev |
| `spring.mail.*` | Gmail SMTP, port 587, STARTTLS | Requires `MAIL_USERNAME`/`MAIL_PASSWORD` (Gmail App Password) |
| `twilio.account-sid` / `auth-token` / `phone-number` / `whatsapp-number` | env-var driven, empty by default | If unset, `TwilioSmsSenderService` logs a warning and any send attempt will fail at call time |
| `springdoc.*` | Swagger UI at `/swagger-ui.html`, docs at `/api-docs` | |

### `payment-management-service` (as committed)

| Property | Value |
|---|---|
| `server.port` | `8080` |
| `spring.datasource.url` | `jdbc:mariadb://host.docker.internal:3306/apex_payment` (hardcoded, no env override — implies Docker-first deployment target) |
| `spring.jpa.hibernate.ddl-auto` | `update` |

Also ships a `Dockerfile` (`eclipse-temurin:17-jdk`, copies `target/payment-management-service-1.0.0-SNAPSHOT.jar`, exposes `8080`) and `.dockerignore` for containerized deployment.

---

## 12. Testing

| Module | Test | What it covers |
|---|---|---|
| `communication-service` | `CommunicationServiceTest` (Mockito) | Email/SMS/WhatsApp happy-path sends via `createAndSendMessage`; full 3-channel fan-out via `processNotificationEvent`; asserts entity is saved twice (PENDING → final state) and provider/status fields are set correctly. |
| `communication-service` | `EmailSenderAdapterTest`, `SmsSenderAdapterTest` | Adapter-level unit tests. |
| `communication-service` | `TwilioIntegrationTest` | Integration-style test against Twilio interactions. |
| `communication-service` | `CommunicationMessageRepositoryTest` | JPA repository test (uses H2 in test scope, per `pom.xml`). |
| `communication-service` | `TemplateServiceTest` | Template rendering/placeholder substitution. |
| `payment-management-service` | `PaymentServiceTest` | Narrow: only asserts plain entity getter/setter behavior for each `PaymentStatus` value — **does not test `PaymentService`'s actual `createPayment`/`getPayment` methods, mocks, or controller wiring at all.** No `PaymentController`/`PaymentGateway`/`CommunicationClient` test coverage exists. |

---

## 13. How to Build & Run

```bash
# communication-service — standalone; build/run independently (own parent POM, not part of root aggregator):
cd communication-service
mvn clean compile        # regenerates TMF681 models/interfaces from the swagger spec
mvn test                 # unit + integration tests (H2 in-memory for JPA test scope)
mvn spring-boot:run       # requires MariaDB reachable at localhost:3307, DB `jio_communication`
# → Swagger UI: http://localhost:8088/swagger-ui/index.html

# Root aggregator (shared / payment-management-service / communication-management-service):
cd ..
mvn install               # builds all three modules; payment-management-service is restored and compiles cleanly

# payment-management-service standalone:
cd payment-management-service
mvn spring-boot:run       # requires MariaDB reachable at host.docker.internal:3306, DB `apex_payment`
                           # (hostname implies this was designed to run inside Docker — see Dockerfile)
```

---

## 14. Summary for a New Engineer

1. **Two services, two build worlds.** `communication-service` is self-contained, fully functional, and TMF681-compliant (contract-first via generated code); it builds and runs independently of the root aggregator. `payment-management-service` is a real, buildable child of the root aggregator, but functionally minimal (see below). `shared` and `communication-management-service` remain empty scaffolds reserving module names for future work.
2. **`communication-service` is the reference implementation for this codebase's conventions**: adapter pattern for outbound channels, builder pattern for entities/DTOs, contract-first REST via OpenAPI codegen, clean separation between the JPA entity and the wire-format DTO of the same name.
3. **The payment↔communication integration is designed but not built.** The abstraction (`CommunicationClient`) exists on the payment side and the ingress endpoint (`POST /events`) exists on the comms side, but no HTTP client wiring connects them — `CommunicationClientImpl` is a `println` stub, not a real network call.
4. **Housekeeping left over from a recent delete/restore of `payment-management-service`** (§2.1): the untracked `payment-management-service_BACKUP_20260714_114727/` directory is now redundant and worth removing once confirmed safe, and the orphaned `ProductOfferingController.java` (which never compiled anyway, being outside `src/main/java`) is still marked deleted in git — neither blocks the build.
5. **Known rough edges to be aware of, not urgent to fix blindly**: unused `SmsSenderAdapter`/`LoggingSmsSenderAdapter` injection in `CommunicationService`; `PaymentService` discarding the gateway result and hardcoding response status; unpopulated `PaymentItem`/`PaymentPlan` associations.
