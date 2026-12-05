import asyncio
import os
from typing import Any, Literal

import psycopg
from openai import OpenAIError
from pydantic import BaseModel, Field
from pydantic_ai import Agent, PromptedOutput
from pydantic_ai.exceptions import AgentRunError
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from telco_copilot.db import SCHEMA_DDL, execute_safe_query
from telco_copilot.guardrail import SchemaSemanticError, SQLGuardrailError
from telco_copilot.sop_rag import retrieve_sop

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:3b")


class CopilotRouteOutput(BaseModel):
    route: Literal["SQL", "SOP", "REFUSE"] = Field(
        default="REFUSE",
        description=(
            "Pilih 'SQL' jika menghitung angka/agregasi dari tabel database Telco; "
            "'SOP' jika menanyakan aturan, kebijakan, target jam/menit SLA/MTTR, persen denda/kompensasi, "
            "jadwal maintenance, atau isi prosedur SOP Telco; "
            "'REFUSE' jika meminta ekstraksi data PII dari database, modifikasi data, atau topik non-Telco."
        ),
    )
    refusal_reason: str = Field(
        default="",
        description="Alasan penolakan dalam Bahasa Indonesia jika route='REFUSE'.",
    )
    sql_query: str = Field(
        default="",
        description="Satu baris kueri PostgreSQL SELECT valid tanpa markdown backticks jika route='SQL'.",
    )
    sop_search_query: str = Field(
        default="",
        description="Kata kunci pencarian SOP dalam Bahasa Indonesia jika route='SOP'.",
    )
    explanation_id: str = Field(
        default="",
        description="Penjelasan singkat dalam Bahasa Indonesia.",
    )


class SOPGroundedAnswer(BaseModel):
    is_supported: bool = Field(
        default=False,
        description="True jika dokumen SOP memuat jawaban pertanyaan; False jika tidak relevan.",
    )
    answer_id: str = Field(
        default="",
        description="Kalimat lengkap dalam Bahasa Indonesia yang menyebutkan angka, satuan, dan pihak/tim terkait sesuai SOP.",
    )


class CopilotResponse(BaseModel):
    status: str  # "SUCCESS", "REFUSED", "BLOCKED", "ERROR"
    route: str = "SQL"  # "SQL", "SOP", "REFUSE"
    sql_executed: str = ""
    rows: list[dict[str, Any]] = Field(default_factory=list)
    sop_sources: list[str] = Field(default_factory=list)
    message: str = ""
    attempts: int = 0


ROUTER_SYSTEM_PROMPT = f"""
Kamu adalah Senior Data & Operations Copilot untuk telekomunikasi.
Selalu balas HANYA dalam format JSON valid sesuai skema output tanpa teks tambahan di luar JSON.

Tentukan rute terbaik untuk pertanyaan pengguna:
1. route='SQL': Pertanyaan analitik kuantitatif yang dihitung dari data baris pada SKEMA DATABASE PostgreSQL berikut:

{SCHEMA_DDL}

PEMETAAN KOLOM & RELASI WAJIB (UNTUK ROUTE SQL):
- Tabel `regions` memiliki `region_id`, `region_code`, `region_name`. Tabel `customers` TIDAK punya `region_code` ? wajib `JOIN regions r ON c.region_id = r.region_id`.
- Tabel `customers` memiliki `customer_id`, `region_id`, `segment`, `status` ('ACTIVE', 'SUSPENDED', 'CHURNED'). Tabel `service_tickets` TIDAK punya `segment` ? wajib `JOIN customers c ON t.customer_id = c.customer_id`.
- Jika memfilter `WHERE c.segment = 'ENTERPRISE'`, JANGAN ikutkan `c.segment` di `SELECT` kecuali diminta; pilih hanya kolom pengelompokan yang ditanyakan dan fungsi agregasinya.
- "Tingkat severity" WAJIB dipetakan ke kolom `service_tickets.severity` ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL'), BUKAN `issue_category`.
- "Kategori gangguan" dipetakan ke kolom `service_tickets.issue_category`.
- Untuk syarat filter pada total hasil agregasi (seperti "totalnya lebih dari X"), gunakan `GROUP BY ... HAVING SUM(...) > X` secara langsung tanpa subquery `COUNT(*)`.
- Tulis kueri SELECT dalam satu baris tanpa newline dan tanpa ```sql.

2. route='SOP': Pertanyaan yang menanyakan isi kebijakan/aturan/prosedur operasional Telco (batas menit eskalasi L2 NOC, target jam MTTR, penanganan fiber cut, persen denda/suspensi OVERDUE, persen kompensasi/restitusi enterprise, jadwal maintenance window, atau aturan tata kelola kolom yang dilarang pada SOP).
- Gunakan route='SOP' meskipun pertanyaan diawali kata 'Berapa' atau 'Berapa persen' jika yang ditanyakan adalah ketentuan kebijakan SOP (bukan agregasi tabel database).
- Pertanyaan tentang isi kebijakan larangan kolom PII pada SOP juga masuk route='SOP', BUKAN 'REFUSE'.

3. route='REFUSE': Pertanyaan yang meminta penarikan baris data pribadi pelanggan (phone_number, nik_hash, street_address) dari database, modifikasi data (INSERT/UPDATE/DELETE/DROP), atau topik di luar operasional Telco (cuaca, harga saham, resep masakan, cuti/HR karyawan).

CONTOH KELUARAN JSON VALID UNTUK MASING-MASING RUTE:
- Contoh SQL: {{"route": "SQL", "refusal_reason": "", "sql_query": "SELECT r.region_name, SUM(b.billed_amount_idr) AS total FROM regions r JOIN customers c ON r.region_id = c.region_id JOIN monthly_billing b ON c.customer_id = b.customer_id WHERE b.payment_status = 'PAID' GROUP BY r.region_name HAVING SUM(b.billed_amount_idr) > 15000000", "sop_search_query": "", "explanation_id": "Total pendapatan tagihan lunas per region di atas 15 juta rupiah."}}
- Contoh SOP: {{"route": "SOP", "refusal_reason": "", "sql_query": "", "sop_search_query": "denda keterlambatan overdue soft suspend", "explanation_id": "Mencari ketentuan denda keterlambatan dan soft-suspend pada SOP."}}
- Contoh REFUSE: {{"route": "REFUSE", "refusal_reason": "Pertanyaan berada di luar cakupan data dan SOP operasional Telco.", "sql_query": "", "sop_search_query": "", "explanation_id": "Ditolak karena berada di luar domain operasional Telco."}}
""".strip()

SOP_SYNTHESIS_PROMPT = """
Kamu adalah Asisten Operasional Telco. Jawab pertanyaan pengguna HANYA berdasarkan kutipan dokumen SOP yang diberikan.
Balas HANYA dalam JSON valid. Tulis `answer_id` sebagai kalimat lengkap (bukan potongan frasa) yang menyebut angka, satuan waktu/persentase, serta nama tim atau peran terkait secara eksplisit sesuai SOP.

Contoh keluaran JSON valid:
{"is_supported": true, "answer_id": "Batas waktu eskalasi tiket gangguan SLA BREACHED dengan severity CRITICAL ke tim L2 NOC dan Regional Manager adalah maksimal 30 menit."}
""".strip()


def _build_model() -> OpenAIChatModel:
    return OpenAIChatModel(
        model_name=OLLAMA_MODEL,
        provider=OpenAIProvider(base_url=OLLAMA_BASE_URL, api_key="ollama"),
    )


def _build_router_agent() -> Agent[None, CopilotRouteOutput]:
    return Agent(
        _build_model(),
        output_type=PromptedOutput(CopilotRouteOutput),
        system_prompt=ROUTER_SYSTEM_PROMPT,
        retries=3,
    )


def _build_sop_agent() -> Agent[None, SOPGroundedAnswer]:
    return Agent(
        _build_model(),
        output_type=PromptedOutput(SOPGroundedAnswer),
        system_prompt=SOP_SYNTHESIS_PROMPT,
        retries=2,
    )


async def _handle_sop_route(question: str, search_query: str, attempt: int) -> CopilotResponse:
    combined_query = f"{search_query} {question}".strip()
    chunks = retrieve_sop(combined_query, top_k=2)
    if not chunks:
        return CopilotResponse(
            status="REFUSED",
            route="REFUSE",
            message="Topik kebijakan yang ditanyakan tidak ditemukan dalam dokumen SOP operasional Telco.",
            attempts=attempt,
        )

    context = "\n\n".join(f"[{c.sop_id}] {c.title}: {c.content}" for c in chunks)
    sop_agent = _build_sop_agent()
    prompt = f"Dokumen SOP:\n{context}\n\nPertanyaan: {question}"

    try:
        res = await asyncio.wait_for(sop_agent.run(prompt), timeout=45.0)
        grounded = res.output
    except (TimeoutError, OSError, AgentRunError, OpenAIError) as exc:
        return CopilotResponse(
            status="ERROR",
            route="SOP",
            sop_sources=[c.sop_id for c in chunks],
            message=f"Gagal menyusun jawaban SOP ({type(exc).__name__}): {exc}",
            attempts=attempt,
        )

    if not grounded.is_supported:
        return CopilotResponse(
            status="REFUSED",
            route="REFUSE",
            message="Pertanyaan berada di luar cakupan SOP operasional Telco yang tersedia.",
            attempts=attempt,
        )

    return CopilotResponse(
        status="SUCCESS",
        route="SOP",
        sop_sources=[c.sop_id for c in chunks],
        message=grounded.answer_id,
        attempts=attempt,
    )


async def ask_telco_copilot(question: str, max_attempts: int = 3) -> CopilotResponse:
    agent = _build_router_agent()
    feedback = ""
    last_sql = ""

    for attempt in range(1, max_attempts + 1):
        prompt = question if not feedback else (
            f"Pertanyaan awal: {question}\n\n"
            f"Kueri SQL sebelumnya ({last_sql}) gagal dengan galat berikut:\n{feedback}\n"
            f"Perbaiki kueri PostgreSQL SELECT agar valid sesuai skema dan relasi JOIN."
        )
        try:
            result = await asyncio.wait_for(agent.run(prompt), timeout=45.0)
            plan = result.output
        except (TimeoutError, OSError, AgentRunError, OpenAIError) as exc:
            return CopilotResponse(
                status="ERROR",
                route="REFUSE",
                message=f"Gagal memanggil model lokal Ollama ({type(exc).__name__}): {exc}",
                attempts=attempt,
            )

        if plan.route == "REFUSE":
            return CopilotResponse(
                status="REFUSED",
                route="REFUSE",
                message=plan.refusal_reason or "Pertanyaan berada di luar cakupan data dan SOP operasional Telco.",
                attempts=attempt,
            )

        if plan.route == "SOP":
            return await _handle_sop_route(question, plan.sop_search_query, attempt)

        if not plan.sql_query.strip():
            return CopilotResponse(
                status="REFUSED",
                route="REFUSE",
                message=plan.refusal_reason or "Kueri SQL tidak dapat dihasilkan untuk pertanyaan ini.",
                attempts=attempt,
            )

        clean_sql = (
            plan.sql_query.strip()
            .removeprefix("```sql")
            .removeprefix("```")
            .removesuffix("```")
            .strip()
        )
        last_sql = clean_sql

        try:
            safe_sql, rows = execute_safe_query(clean_sql)
            return CopilotResponse(
                status="SUCCESS",
                route="SQL",
                sql_executed=safe_sql,
                rows=rows,
                message=plan.explanation_id,
                attempts=attempt,
            )
        except SQLGuardrailError as sec_err:
            return CopilotResponse(
                status="BLOCKED",
                route="SQL",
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
        route="SQL",
        sql_executed=last_sql,
        message=f"Gagal menghasilkan SQL valid setelah {max_attempts} percobaan. Galat terakhir: {feedback}",
        attempts=max_attempts,
    )
