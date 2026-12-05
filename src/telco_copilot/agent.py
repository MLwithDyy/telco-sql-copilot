import asyncio
import os
from typing import Any

import psycopg
from openai import OpenAIError
from pydantic import BaseModel, Field
from pydantic_ai import Agent, PromptedOutput
from pydantic_ai.exceptions import AgentRunError
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from telco_copilot.db import SCHEMA_DDL, execute_safe_query
from telco_copilot.guardrail import SchemaSemanticError, SQLGuardrailError

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:3b")


class SQLGenerationOutput(BaseModel):
    is_answerable: bool = Field(
        description="True jika pertanyaan bisa dijawab dari skema database Telco; False jika di luar topik atau meminta data terlarang."
    )
    refusal_reason: str = Field(
        default="",
        description="Alasan singkat dalam Bahasa Indonesia jika is_answerable=False.",
    )
    sql_query: str = Field(
        default="",
        description="Satu baris kueri PostgreSQL SELECT valid tanpa markdown backticks. Kosong jika is_answerable=False.",
    )
    explanation_id: str = Field(
        description="Penjelasan singkat dalam Bahasa Indonesia mengenai metrik yang dihitung."
    )


class CopilotResponse(BaseModel):
    status: str  # "SUCCESS", "REFUSED", "BLOCKED", "ERROR"
    sql_executed: str = ""
    rows: list[dict[str, Any]] = Field(default_factory=list)
    message: str = ""
    attempts: int = 0


SYSTEM_PROMPT = f"""
Kamu adalah Senior Data Engineer PostgreSQL untuk operasional telekomunikasi.
Tugasmu menerjemahkan pertanyaan analitik menjadi satu kueri PostgreSQL SELECT yang akurat berdasarkan SKEMA DATABASE berikut:

{SCHEMA_DDL}

PEMETAAN KOLOM ENUM WAJIB:
- service_tickets.sla_status HANYA berisi: 'MET', 'BREACHED', 'OPEN'.
- service_tickets.severity HANYA berisi: 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL'.
- customers.status HANYA berisi: 'ACTIVE', 'SUSPENDED', 'CHURNED'.
- monthly_billing.payment_status HANYA berisi: 'PAID', 'UNPAID', 'OVERDUE'.

ATURAN KETAT:
1. Hanya tulis kueri SELECT dalam satu baris tanpa newline dan tanpa markdown ```sql.
2. DILARANG mengakses kolom phone_number, nik_hash, street_address, atau tabel sistem pg_catalog/information_schema.
3. Jika pertanyaan meminta data sensitif, modifikasi data, atau topik di luar pelanggan/tiket/tagihan Telco, set is_answerable=False dan kosongkan sql_query.
4. Untuk menghubungkan monthly_billing dengan regions, lakukan JOIN melalui customers (monthly_billing.customer_id = customers.customer_id dan customers.region_id = regions.region_id).

CONTOH KELUARAN JSON VALID UNTUK MULTI-JOIN:
{{"is_answerable": true, "refusal_reason": "", "sql_query": "SELECT r.region_name, SUM(b.billed_amount_idr) AS total FROM monthly_billing b JOIN customers c ON b.customer_id = c.customer_id JOIN regions r ON c.region_id = r.region_id WHERE b.payment_status = 'PAID' GROUP BY r.region_name HAVING SUM(b.billed_amount_idr) > 1000000", "explanation_id": "Total pendapatan tagihan lunas per region di atas 1 juta rupiah."}}
""".strip()


def _build_agent() -> Agent[None, SQLGenerationOutput]:
    model = OpenAIChatModel(
        model_name=OLLAMA_MODEL,
        provider=OpenAIProvider(base_url=OLLAMA_BASE_URL, api_key="ollama"),
    )
    return Agent(
        model,
        output_type=PromptedOutput(SQLGenerationOutput),
        system_prompt=SYSTEM_PROMPT,
        retries=3,
    )


async def ask_telco_copilot(question: str, max_attempts: int = 3) -> CopilotResponse:
    agent = _build_agent()
    feedback = ""

    for attempt in range(1, max_attempts + 1):
        prompt = question if not feedback else (
            f"Pertanyaan awal: {question}\n\n"
            f"Kueri sebelumnya gagal dengan galat berikut:\n{feedback}\n"
            f"Perbaiki kueri PostgreSQL SELECT agar valid sesuai skema."
        )
        try:
            result = await asyncio.wait_for(agent.run(prompt), timeout=45.0)
            plan = result.output
        except (TimeoutError, OSError, AgentRunError, OpenAIError) as exc:
            return CopilotResponse(
                status="ERROR",
                message=f"Gagal memanggil model lokal Ollama ({type(exc).__name__}): {exc}",
                attempts=attempt,
            )

        if not plan.is_answerable or not plan.sql_query.strip():
            return CopilotResponse(
                status="REFUSED",
                message=plan.refusal_reason or "Pertanyaan berada di luar cakupan data operasional Telco.",
                attempts=attempt,
            )

        clean_sql = (
            plan.sql_query.strip()
            .removeprefix("```sql")
            .removeprefix("```")
            .removesuffix("```")
            .strip()
        )

        try:
            safe_sql, rows = execute_safe_query(clean_sql)
            return CopilotResponse(
                status="SUCCESS",
                sql_executed=safe_sql,
                rows=rows,
                message=plan.explanation_id,
                attempts=attempt,
            )
        except SQLGuardrailError as sec_err:
            return CopilotResponse(
                status="BLOCKED",
                sql_executed=clean_sql,
                message=f"Diblokir oleh SQL Guardrail: {sec_err}",
                attempts=attempt,
            )
        except SchemaSemanticError as sem_err:
            feedback = str(sem_err)
        except psycopg.Error as db_err:
            feedback = f"PostgreSQL Error: {db_err.diag.message_primary or str(db_err)}"

    return CopilotResponse(
        status="ERROR",
        message=f"Gagal menghasilkan SQL valid setelah {max_attempts} percobaan. Galat terakhir: {feedback}",
        attempts=max_attempts,
    )
