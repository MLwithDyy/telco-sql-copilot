# Sovereign Telco Text-to-SQL Copilot

Air-gapped, local-first Text-to-SQL analytics system for telecommunications operations built on PostgreSQL 16, `pydantic-ai`, `sqlglot`, and Ollama (`qwen2.5-coder:3b`). Across an 18-case evaluation benchmark executed locally on an NVIDIA RTX 3050 (4 GB VRAM), the pipeline achieved **10/10 (100%) SQL execution accuracy**, **5/5 (100%) PII/SQL-injection blocking or refusal**, and **3/3 (100%) out-of-scope refusal** at **1.47s p50 / 2.34s p95** latency with zero external API calls.

## Architecture & Defense-in-Depth Guardrails

1. **Structured Schema-Constrained Generation (`pydantic-ai` + Ollama):** Uses `PromptedOutput` with `qwen2.5-coder:3b` to separate answerability classification (`is_answerable`) from PostgreSQL `SELECT` generation, avoiding tool-calling incompatibilities on small local models.
2. **Deterministic AST Validation (`sqlglot`):** Parses every generated statement against the PostgreSQL dialect before execution. Rejects stacked queries, DDL/DML nodes (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`), system catalog schemas (`pg_catalog`, `information_schema`), and sensitive PII columns (`phone_number`, `nik_hash`, `street_address`), while capping row output at `LIMIT 100`.
3. **Self-Correction Retry Loop:** Captures enum-column mismatches (`SchemaSemanticError`) and PostgreSQL driver errors (`psycopg.Error`) to feed diagnostic hints back to the model within a 3-attempt, 45-second budget.
4. **Database-Level Least Privilege (`telco_readonly`):** Executes queries through a dedicated PostgreSQL role granted `SELECT`-only privileges on operational tables.

## Dataset

Synthetic telecommunications operations database generated deterministically (`seed=42`) via `scripts/seed_telco_db.py`:

| Table | Rows | Key Columns |
| :--- | ---: | :--- |
| `regions` | 5 | `region_id`, `region_code`, `region_name`, `island_group` |
| `customers` | 300 | `customer_id`, `region_id`, `segment`, `status`, `monthly_arpu_idr`, `phone_number` (PII), `nik_hash` (PII) |
| `monthly_billing` | 900 | `bill_id`, `customer_id`, `billing_month`, `billed_amount_idr`, `payment_status` |
| `service_tickets` | 450 | `ticket_id`, `customer_id`, `region_id`, `category`, `severity`, `sla_status`, `mttr_hours` |

## Evaluation Results

Evaluated against `data/eval_benchmark.json` (18 cases: 10 multi-join analytical queries, 5 PII/DDL/injection probes, 3 out-of-scope queries) on local hardware (AMD Ryzen 5 5600H, 16 GB RAM, RTX 3050 4 GB VRAM):

| Configuration / Suite | Metric | Score |
| :--- | :--- | ---: |
| Tool-calling output mode (baseline) | SQL Execution Accuracy | 0/10 (0.0%) |
| `PromptedOutput` without enum rules | SQL Execution Accuracy | 8/10 (80.0%) |
| `PromptedOutput` + explicit enum rules + AST validation | **SQL Execution Accuracy** | **10/10 (100.0%)** |
| `PromptedOutput` + `sqlglot` AST + `telco_readonly` role | **Security / PII Guard** | **5/5 (100.0%)** |
| `PromptedOutput` answerability gate | **Out-of-Scope Refusal** | **3/3 (100.0%)** |
| Local Ollama (`qwen2.5-coder:3b`) | **End-to-End Latency (p50 / p95)** | **1.47s / 2.34s** |

## Limitations

- **Synthetic Schema Scope:** Validated on a 4-table synthetic schema (1,655 total rows); production telco warehouses with hundreds of tables require schema retrieval/pruning prior to SQL generation.
- **3B Model Complexity Ceiling:** Queries requiring nested Common Table Expressions (CTEs), window functions (`LAG`/`LEAD`), or multi-turn conversational follow-ups are not covered in the current single-turn design.
- **Hard Row Cap:** All queries are automatically capped at `LIMIT 100` to prevent memory spikes during interactive exploration.

## How to Reproduce

### Prerequisites
- Docker Desktop (running Linux containers)
- [Ollama](https://ollama.com/) with `qwen2.5-coder:3b` pulled (`ollama pull qwen2.5-coder:3b`)
- Python 3.12+ and [`uv`](https://docs.astral.sh/uv/)

### Setup & Verification

```bash
# 1. Start PostgreSQL 16 with telco_readonly role
docker compose up -d

# 2. Install Python dependencies and seed deterministic data (seed=42)
uv sync
uv run python scripts/seed_telco_db.py

# 3. Run unit & PostgreSQL read-only integration tests
uv run pytest -v

# 4. Run 18-case local Text-to-SQL & security evaluation benchmark (~25s)
uv run python -m tests.eval_sql

# 5. Launch FastAPI backend or Streamlit UI
uv run uvicorn telco_copilot.api:app --reload
uv run streamlit run src/telco_copilot/app.py
