# TrailCraft — Multi-Agent Backcountry Expedition & Safety Concierge

> **Synthetic Educational Project:** TrailCraft is a strictly synthetic, standalone multi-agent demonstration built with the **Google Agent Development Kit (ADK)** and **Google Agents CLI (`agents-cli`)** best practices. All trail conditions, alpine weather hazards, hut permits, and Search-and-Rescue (SAR) float plans use synthetic mock datasets with zero real-world or private data.

---

## Problem & Solution

Planning a multi-day alpine trek requires cross-checking trail conditions, weather & avalanche forecasts, pack weight and calorie math, hiker history, and safety registrations. Overlooking a single compounding risk (e.g., high wind + sub-zero overnight lows + underweight shelter) leads to preventable backcountry emergencies.

**TrailCraft** orchestrates specialized ADK sub-agents to:
1. Run **parallel trail & weather reconnaissance** (`ParallelAgent`).
2. Calculate **ergonomic pack weight, daily calories, and mandatory safety gear** (`SequentialAgent`).
3. Perform a **deep-reasoning alpine safety audit** (`GO` / `CONDITIONAL_GO` / `NO_GO`) backed by prompt-injection & self-eval guardrails.
4. Pause for **explicit Human-in-the-Loop (HITL) confirmation** before filing a synthetic SAR float plan or reserving a backcountry hut permit.
5. Persist hiker preferences asynchronously in a **PII-redacted semantic vector store** without blocking user responses.

---

## Architecture

```mermaid
flowchart TD
    User["Hiker / ADK Playground / CLI"] --> App["ADK App + EventsCompactionConfig"]
    App --> Plugins["Plugins: TrailSafetyPolicyPlugin + IntentOutcomePlugin + OpenTelemetry + PII Redactor"]
    Plugins --> Coord["expedition_coordinator (gemini-2.5-pro)"]

    Coord --> Pipeline["expedition_planning_pipeline (SequentialAgent)"]
    subgraph Pipeline
        direction TB
        Parallel["parallel_recon_stage (ParallelAgent)"]
        Parallel --> Scout["route_scout_agent (gemini-2.5-flash)"]
        Parallel --> Weather["weather_hazard_agent (gemini-2.5-flash)"]
        Scout --> Gear["gear_quartermaster_agent (gemini-2.5-flash)"]
        Weather --> Gear
        Gear --> Auditor["safety_auditor_agent (gemini-2.5-pro)"]
    end

    Auditor --> HITL["Human-in-the-Loop Gate (ToolConfirmation)"]
    HITL --> FloatPlan["register_emergency_beacon_float_plan"]
    HITL --> Permit["reserve_backcountry_hut_permit"]

    App <--> SessionDB["Persistent DatabaseSessionService (SQLite / Cloud SQL)"]
    App --> AsyncMem["AsyncMemoryConsolidator (asyncio background task)"]
    AsyncMem --> VecStore["ExpeditionVectorStore (PII-Redacted SQLite Vector Store)"]
```

---

## AgentOps & Production Best Practices Coverage

| Category | Capability | Implementation |
| :--- | :--- | :--- |
| **1. Tool & Interface Design** | Comprehensive docstrings, descriptive tool names, strict Pydantic v2 JSON schemas, and guided error recovery (`ToolErrorResponse`) | [`app/tools/`](app/tools/), [`app/schemas/models.py`](app/schemas/models.py) |
| **2. Context & Memory** | Modular Markdown constitutions, ADK `EventsCompactionConfig` + `HistoryCompactor`, persistent `DatabaseSessionService` + SQLite semantic vector store, and non-blocking `asyncio` memory consolidation | [`app/prompts/`](app/prompts/), [`app/memory/`](app/memory/), [`app/app_utils/compaction.py`](app/app_utils/compaction.py) |
| **3. Orchestration & Logic** | Coordinator + `SequentialAgent` + `ParallelAgent`, strategic Flash vs. Pro model routing, `TrailSafetyPolicyPlugin` (prompt-injection defense + `SelfEvalGate` + optional Model Armor), and `ToolContext.request_confirmation()` HITL gates | [`app/agent.py`](app/agent.py), [`app/config.py`](app/config.py), [`app/plugins/policy_guardrails.py`](app/plugins/policy_guardrails.py), [`app/tools/booking_tools.py`](app/tools/booking_tools.py) |
| **4. Observability & Tracing** | Cloud Logging–compatible structured JSON logs, `IntentOutcomePlugin` capturing matched `TOOL_INTENT` / `TOOL_OUTCOME` pairs, OpenTelemetry distributed tracing, and active PII redaction (local + Google Cloud DLP adapter) | [`app/observability/`](app/observability/) |
| **5. Infrastructure & CI/CD** | Automated golden-dataset evaluation suite, modular Terraform IaC (Cloud Run, Artifact Registry, Secret Manager, least-privilege IAM, log-based metrics), GitHub Actions CI/CD, and Google Agents CLI (`agents-cli`) workflow | [`tests/`](tests/), [`deployment/terraform/`](deployment/terraform/), [`.github/workflows/ci-cd.yaml`](.github/workflows/ci-cd.yaml), [`app/app_utils/secrets.py`](app/app_utils/secrets.py) |

---

## Quick Start (Local Development & `agents-cli`)

### 1. Prerequisites
- Python 3.11+ and [`uv`](https://docs.astral.sh/uv/)
- (Optional) [`google-agents-cli`](https://github.com/GoogleCloudPlatform/agent-starter-pack) for evaluation & Google Cloud deployment:
  ```bash
  uv tool install google-agents-cli
  ```

### 2. Install & Configure Environment
```bash
cp .env.example .env
# Authenticate with Google Cloud Application Default Credentials (no hardcoded keys):
gcloud auth application-default login

# Install runtime and dev dependencies
make install
```

### 3. Run Unit Tests & Golden-Dataset Evaluation
```bash
# Run unit tests (schemas, tools, PII redactor, guardrails, HITL, async memory, compaction)
make test

# Run automated golden-dataset regression evaluation
make eval

# Run evaluation via Google Agents CLI
make eval-cli
```

### 4. Launch Local Interactive ADK Playground
```bash
make playground
```

### 5. Validate Infrastructure as Code & Deploy
```bash
# Validate Terraform configuration
make tf-validate

# Deploy to Google Cloud Agent Runtime via Google Agents CLI
make deploy
```

---

## License

Licensed under the [Apache License 2.0](LICENSE).
