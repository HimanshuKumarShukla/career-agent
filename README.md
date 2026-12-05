# CareerPilot

CareerPilot is a tool-using AI career agent built as an interview-defensible backend project. It
turns conversational requests into bounded tool calls, stores structured career preferences across
turns, and grounds job answers in either a separate `career-match-engine` REST service or an
explicitly labelled local sample catalog.

This repository is a working reference implementation, not a deployed production service. The
sample jobs are fictional development data and are never presented as live openings.

## What is implemented

- FastAPI API with typed request/response contracts, OpenAPI docs, request IDs, CORS, and safe
  error responses
- A five-stage LangGraph workflow: load memory, plan, extract preferences, execute, compose
- Optional OpenAI structured outputs for intent planning and preference extraction, with a
  deterministic no-key fallback
- Tools for `search_jobs`, `recommend_jobs`, `save_job`, `compare_jobs`, `update_preferences`, and
  `explain_match`
- PostgreSQL-compatible SQLAlchemy models for sessions, preferences, conversation events, and
  saved-job snapshots; SQLite is the zero-setup development default
- Optional Redis read-through cache; SQL remains the source of truth if Redis fails
- REST adapter for a separate Career Match Engine, including timeouts, bounded retries, health
  reporting, and an explicit sample-catalog fallback
- Alembic migration, Docker image, and Docker Compose stack for API + PostgreSQL + Redis
- Unit/API/integration tests and a data-driven offline evaluation runner
- Liveness and readiness endpoints that distinguish required and optional dependencies

## Architecture

```mermaid
flowchart LR
    Client --> API[FastAPI API]
    API --> Graph[LangGraph agent]
    Graph --> Planner[Structured planner]
    Graph --> Extractor[Preference extractor]
    Graph --> Tools[Bounded tools]
    Tools --> Memory[Memory service]
    Memory --> Postgres[(PostgreSQL / SQLite)]
    Memory -. optional cache .-> Redis[(Redis)]
    Tools --> Gateway[Career Match gateway]
    Gateway --> Engine[career-match-engine REST API]
    Gateway -. explicit fallback .-> Samples[Local sample catalog]
```

The LLM, when enabled, chooses a validated intent and extracts a Pydantic preference patch. It does
not directly generate job records. Retrieval, comparison, saving, and match explanations go through
typed tools, and the final response is composed from tool output. This keeps the boundary between
model reasoning and external facts visible in both code and API traces.

## Quick start (no external services or API key)

Python 3.11+ is required.

```bash
python -m venv .venv
# macOS/Linux: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
uvicorn app.main:app --reload
```

The default configuration creates `careerpilot.db` and uses the local sample catalog. Open
`http://127.0.0.1:8000/docs` for interactive API documentation.

Create a session and chat:

```bash
curl -X POST http://127.0.0.1:8000/v1/sessions

curl -X POST http://127.0.0.1:8000/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"I want remote Python backend internships in Bengaluru"}'
```

The chat response returns the session ID, selected intent, tool trace, current preferences, grounded
jobs, warnings, and request ID.

## Docker stack

```bash
docker compose up --build
```

This starts the API on port `8000`, PostgreSQL 16, and Redis 7. The Compose file intentionally keeps
the local sample fallback enabled so the stack can demonstrate the full agent without a second
repository running.

For schema-managed environments, set `AUTO_CREATE_SCHEMA=false` and run:

```bash
alembic upgrade head
```

## Configuration

Copy `.env.example` to `.env`. Important settings:

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | local SQLite | SQLAlchemy async connection URL |
| `REDIS_URL` | unset | Optional preference cache |
| `CAREER_MATCH_ENGINE_URL` | unset | Base URL of the external matching service |
| `ALLOW_MOCK_MATCH_FALLBACK` | `true` | Permit clearly labelled sample results on absence/failure |
| `USE_LLM` | `false` | Enable optional OpenAI planning and extraction |
| `OPENAI_API_KEY` | unset | Required only when `USE_LLM=true` |
| `OPENAI_MODEL` | `gpt-4.1-mini` | Structured-output model name |

No secrets are committed. Deterministic mode supports the whole checked-in demo flow without an
LLM key.

## API surface

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health/live` | Process liveness |
| `GET` | `/health/ready` | Database and optional dependency status |
| `POST` | `/v1/sessions` | Create a durable conversation session |
| `GET/PATCH` | `/v1/sessions/{id}/preferences` | Read or merge structured preferences |
| `GET` | `/v1/sessions/{id}/saved-jobs` | List saved job snapshots |
| `POST` | `/v1/chat` | Run the complete tool-using agent graph |
| `POST` | `/v1/jobs/search` | Direct typed search gateway |
| `POST` | `/v1/jobs/recommend` | Direct typed recommendation gateway |

## Career Match Engine contract

When `CAREER_MATCH_ENGINE_URL` is set, the adapter calls:

- `POST /v1/jobs/search`
- `POST /v1/recommendations`
- `GET /v1/jobs/{job_id}`
- `POST /v1/jobs/{job_id}/explain`
- `GET /health`

The canonical request and response models live in `app/schemas/jobs.py`. The separate engine can
evolve internally as long as it preserves this REST boundary. Remote 5xx/network failures are
retried with short exponential backoff. If fallback is enabled, the response sets `degraded=true`,
uses `source="sample_catalog"`, and includes a warning; if disabled, the API returns 503.

## Tests and evaluation

```bash
ruff check .
ruff format --check .
pytest
python -m evaluation.run
```

The evaluation datasets cover:

- tool-selection accuracy
- structured preference field accuracy
- Pydantic structured-output validity
- expected-ID retrieval recall on the committed sample catalog
- grounded-ID rate, which checks that returned IDs exist in the retrieval source

These are small deterministic development checks, not production quality claims or user metrics.
Add realistic labelled cases before using the scores to compare models or releases.

## Reliability and design choices

- External calls use timeouts and bounded retries; failures never silently become live-looking data.
- Database transactions roll back on errors, and saved jobs have a session/job uniqueness constraint.
- Redis is optional and disposable; losing it does not lose conversational preferences.
- User text is delimited in prompts, tool choices are schema-constrained, and job facts are supplied
  by providers rather than generated by the model.
- Conversation events store intent/tool metadata for debugging and future trace-based evaluation.
- The local planner is deliberately readable. It is a stable fallback and makes routing behavior
  easy to explain in an interview.

## Current limitations and roadmap

Implemented behavior above is available now. The following items are future work:

- [ ] Authentication, tenant isolation, rate limiting, and a consent/data-retention workflow
- [ ] Production observability (OpenTelemetry traces, metrics, dashboards, alerting)
- [ ] A shared versioned OpenAPI client generated with the separate match-engine repository
- [ ] More diverse human-labelled evaluation cases, adversarial prompt-injection tests, and CI gates
- [ ] Streaming responses and resumable graph checkpoints for longer workflows
- [ ] Real job-source ingestion, deduplication, freshness checks, and application tracking
- [ ] Deployment manifests and managed-secret integration for a chosen cloud platform

None of the roadmap items are claimed as implemented or deployed.
