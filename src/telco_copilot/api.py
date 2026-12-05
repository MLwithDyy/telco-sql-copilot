from fastapi import FastAPI
from pydantic import BaseModel, Field

from telco_copilot.agent import CopilotResponse, ask_telco_copilot
from telco_copilot.db import SCHEMA_DDL

app = FastAPI(
    title="Sovereign Telco Text-to-SQL Copilot",
    version="0.1.0",
    description="Local-first guardrailed Text-to-SQL analytics API backed by PostgreSQL and Ollama.",
)


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=5, max_length=500)


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/schema")
def get_schema() -> dict[str, str]:
    return {"schema_ddl": SCHEMA_DDL}


@app.post("/ask", response_model=CopilotResponse)
async def query_telco_data(payload: QueryRequest) -> CopilotResponse:
    return await ask_telco_copilot(payload.question)
