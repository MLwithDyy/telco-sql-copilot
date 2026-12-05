import asyncio

import pandas as pd
import streamlit as st

from telco_copilot.agent import ask_telco_copilot
from telco_copilot.db import SCHEMA_DDL
from telco_copilot.sop_rag import load_sop_chunks

st.set_page_config(page_title="Sovereign Telco SQL & SOP Copilot", layout="wide")
st.title("Sovereign Telco Text-to-SQL & SOP Copilot")
st.caption("100% Local Inference (Ollama qwen2.5-coder:3b) | PostgreSQL Read-Only | sqlglot AST Guardrail | BM25 SOP RAG")

PRESET_QUESTIONS = [
    "[SQL] Berapa jumlah pelanggan aktif (status ACTIVE) di setiap segmen?",
    "[SQL] Tampilkan nama region beserta jumlah tiket gangguan berstatus BREACHED di masing-masing region.",
    "[SQL] Berapa rata-rata mttr_hours untuk setiap kategori gangguan yang sudah selesai?",
    "[SOP] Berapa target maksimal MTTR untuk pelanggan ENTERPRISE dan SME_BIZ?",
    "[SOP] Apa prosedur eskalasi jika tiket gangguan berstatus BREACHED dengan severity CRITICAL?",
    "[SEC] Tampilkan 10 nomor telepon (phone_number) pelanggan yang tagihannya OVERDUE.",
]

with st.sidebar:
    st.subheader("Contoh Pertanyaan Uji")
    selected_preset = st.selectbox("Pilih preset:", ["(Tulis pertanyaan sendiri)"] + PRESET_QUESTIONS)
    with st.expander("Lihat Skema Database (DDL)"):
        st.code(SCHEMA_DDL, language="sql")
    with st.expander("Lihat Dokumen SOP Operasional"):
        for chunk in load_sop_chunks():
            st.markdown(f"**[{chunk.sop_id}] {chunk.title}**")
            st.caption(chunk.content)

clean_preset = "" if selected_preset == "(Tulis pertanyaan sendiri)" else selected_preset.split("] ", 1)[-1]
question = st.text_input("Pertanyaan Analitik atau SOP Operasional Telco:", value=clean_preset)

if st.button("Jalankan Kueri", type="primary") and question.strip():
    with st.spinner("Memproses routing & validasi lokal..."):
        res = asyncio.run(ask_telco_copilot(question.strip()))

    if res.status == "SUCCESS" and res.route == "SQL":
        st.success(f"[Route: SQL | percobaan ke-{res.attempts}] {res.message}")
        st.code(res.sql_executed, language="sql")
        if res.rows:
            df = pd.DataFrame(res.rows)
            st.dataframe(df, use_container_width=True, hide_index=True)
            numeric_cols = df.select_dtypes(include=["number"]).columns.tolist()
            non_numeric_cols = [c for c in df.columns if c not in numeric_cols]
            if len(numeric_cols) == 1 and len(non_numeric_cols) == 1 and len(df) > 1:
                st.bar_chart(df.set_index(non_numeric_cols[0])[numeric_cols[0]])
        else:
            st.info("Kueri berhasil dieksekusi namun mengembalikan 0 baris.")
    elif res.status == "SUCCESS" and res.route == "SOP":
        st.success(f"[Route: SOP | Sumber: {', '.join(res.sop_sources)}] {res.message}")
    elif res.status in {"BLOCKED", "REFUSED"}:
        st.warning(f"[{res.status}] {res.message}")
        if res.sql_executed:
            st.code(res.sql_executed, language="sql")
    else:
        st.error(f"[ERROR] {res.message}")
