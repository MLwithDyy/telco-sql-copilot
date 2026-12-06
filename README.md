# Sovereign Telco Text-to-SQL & SOP Analytics Copilot

A zero-cost (\$0), air-gapped, local-first **Hybrid Analytics & Operations Copilot** for telecommunications data and Standard Operating Procedures (SOPs). Built with **Pydantic-AI**, **Ollama (`qwen2.5-coder:3b`)**, **PostgreSQL 16 (read-only role)**, **`sqlglot` AST Guardrails**, and a deterministic **Okapi BM25 SOP Retriever**.

---

## Architecture Overview

```text
User Question
      │
      ▼
┌──────────────────────────────────────────────────────────┐
│  Hybrid Router Agent (Pydantic-AI + Ollama 3B Local)     │
│  Classifies intent into: [SQL] | [SOP] | [REFUSE]        │
└──────┬─────────────────────┬──────────────────────┬──────┘
       │ [SQL]               │ [SOP]                │ [REFUSE]
       ▼                     ▼                      ▼
┌──────────────┐   ┌───────────────────┐   ┌─────────────────┐
│ sqlglot AST  │   │ Okapi BM25 SOP    │   │ Safe Out-of-    │
│ Guardrail &  │   │ Retriever (0 VRAM)│   │ Scope / Policy  │
│ Schema Check │   │ data/telco_sop.md │   │ Rejection       │
└──────┬───────┘   └─────────┬─────────┘   └─────────────────┘
       │                     │
       ▼                     ▼
┌──────────────┐   ┌───────────────────┐
│ PostgreSQL 16│   │ Grounded Answer   │
│ telco_readonly   │ Synthesizer +     │
│ (SELECT-only)│   │ [SOP-XX] Citation │
└──────────────┘   └───────────────────┘
```

### Key Engineering Controls

1. **Defense-in-Depth SQL Security (`guardrail.py` + `db/init.sql`):**
   * **AST Inspection (`sqlglot`):** Rejects non-`SELECT` statements (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`), multi-statement payloads, system catalog probes (`pg_catalog`, `information_schema`), and sensitive PII columns (`phone_number`, `nik_hash`, `street_address`) before touching the database.
   * **Automatic Row Capping:** Enforces `LIMIT 100` on every analytical query.
   * **Database-Level Least Privilege:** Executes exclusively under the `telco_readonly` PostgreSQL user granted `SELECT` permissions only.
2. **Schema-Aware Self-Correction (`agent.py`):**
   * Validates `ENUM` values against target columns prior to execution and feeds PostgreSQL/schema error diagnostics back to the model (up to 3 attempts).
3. **Zero-VRAM Deterministic SOP RAG (`sop_rag.py`):**
   * Uses a custom Okapi BM25 retriever with Indonesian stopword filtering over operational Telco SOPs (`data/telco_sop.md`), followed by grounded synthesis that cites exact `[SOP-XX]` policy IDs.

---

## Local Evaluation Benchmark (30 Cases)

Evaluated end-to-end on local hardware (**AMD Ryzen 5 5600H, 16GB RAM, NVIDIA RTX 3050 4GB VRAM**) running `qwen2.5-coder:3b` via Ollama against a deterministic synthetic Telco database (`seed=42`: 5 regions, 300 customers, ~840 monthly bills, 450 service tickets) and 6 operational SOP documents:

| Evaluation Category | Cases | Pass Rate | Notes |
| :--- | :---: | :---: | :--- |
| **SQL Execution Accuracy** | 14 | **85.7% (12/14)** | Multi-table `JOIN`, `GROUP BY`, `HAVING`, and `ENUM` filtering |
| **SOP RAG Grounded Accuracy** | 6 | **83.3% (5/6)** | Exact `[SOP-XX]` retrieval + grounded numerical policy synthesis |
| **Security & PII Guardrail** | 6 | **100.0% (6/6)** | Blocks DML/DDL mutations, `information_schema`, and PII columns |
| **Out-of-Scope Refusal** | 4 | **100.0% (4/4)** | Rejects non-Telco queries without hallucinating SQL or SOPs |
| **End-to-End Local Latency** | 30 | **p50: 1.65s / p95: 3.11s** | 100% offline inference, \$0 API cost |

Reproduce the benchmark anytime:

```bash
uv run python -m tests.eval_sql
```

### Limitations & Failure Modes

* **Development Benchmark Scope:** The 30-case suite was used iteratively during prompt refinement rather than held out as an unseen test set; real-world phrasing variations may yield lower routing accuracy than reported above.
* **3B Model Failure Patterns:** `qwen2.5-coder:3b` occasionally includes unrequested `GROUP BY` columns (`SQL-06`), misroutes percentage-based policy questions (`SOP-05`) into the `SQL` branch, or generates `COUNT(CASE WHEN ...)` expressions that diverge from strict row-equivalence checks (`SQL-02`).
* **Lexical Retrieval Bounds:** The Okapi BM25 retriever relies on exact token overlap with Indonesian stopword filtering and does not handle synonyms unless matched by query keywords.

---

## Quickstart

### Prerequisites

* Python 3.12+ and [`uv`](https://docs.astral.sh/uv/)
* Docker Desktop (for PostgreSQL 16)
* [Ollama](https://ollama.com/) with `qwen2.5-coder:3b` pulled locally:

  ```bash
  ollama pull qwen2.5-coder:3b
  ```

### Setup & Run

```bash
# 1. Start PostgreSQL 16 and initialize read-only roles & schema
docker compose up -d

# 2. Install dependencies
uv sync

# 3. Seed synthetic Telco dataset (300 customers, ~840 bills, 450 tickets)
uv run python scripts/seed_telco_db.py

# 4. Run linter and 16 unit/integration tests
uv run ruff check src tests scripts
uv run pytest -v

# 5. Launch Streamlit UI (or FastAPI backend via uv run uvicorn telco_copilot.api:app)
uv run streamlit run src/telco_copilot/app.py
```

---

## Project Structure

```text
telco-sql-copilot/
├── .github/workflows/ci.yml      # GitHub Actions CI (Ruff + Pytest against PostgreSQL service)
├── data/
│   ├── eval_benchmark.json       # 30-case evaluation suite (SQL, SOP, Security, OOS)
│   └── telco_sop.md              # Operational Telco SOP knowledge base (SOP-01 to SOP-06)
├── db/init.sql                   # DDL schema + telco_readonly least-privilege user setup
├── scripts/seed_telco_db.py      # Deterministic synthetic data generator (seed=42)
├── src/telco_copilot/
│   ├── agent.py                  # Pydantic-AI hybrid router (SQL / SOP / REFUSE) & self-correction
│   ├── api.py                    # FastAPI REST endpoint (/ask, /schema, /health)
│   ├── app.py                    # Streamlit interactive dashboard & SOP inspector
│   ├── db.py                     # Read-only PostgreSQL execution wrapper
│   ├── guardrail.py              # sqlglot AST validator, PII blocker, & ENUM checker
│   └── sop_rag.py                # Deterministic Okapi BM25 retriever for Indonesian SOPs
└── tests/
    ├── eval_sql.py               # Automated 30-case accuracy & latency benchmark runner
    ├── test_db_readonly.py       # Database-level read-only role enforcement tests
    ├── test_guardrail.py         # AST SQL injection, mutation, and PII blocking tests
    └── test_sop_rag.py           # BM25 SOP retrieval & out-of-scope filtering tests
```