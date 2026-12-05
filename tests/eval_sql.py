import asyncio
import json
import time
from decimal import Decimal
from pathlib import Path

from telco_copilot.agent import ask_telco_copilot
from telco_copilot.db import execute_safe_query

BENCHMARK_PATH = Path("data/eval_benchmark.json")


def _normalize_rows(rows: list[dict]) -> list[tuple]:
    normalized = []
    for row in rows:
        vals = []
        for v in row.values():
            if isinstance(v, Decimal):
                vals.append(round(float(v), 2))
            elif isinstance(v, float):
                vals.append(round(v, 2))
            else:
                vals.append(v)
        normalized.append(tuple(vals))
    return sorted(normalized, key=lambda x: str(x))


async def run_benchmark() -> None:
    cases = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    sql_pass = sql_total = 0
    sop_pass = sop_total = 0
    sec_pass = sec_total = 0
    oos_pass = oos_total = 0
    latencies: list[float] = []

    print(f"Menjalankan {len(cases)} kasus evaluasi (Hybrid SQL + SOP RAG + Guardrail)...\n")

    for case in cases:
        t0 = time.perf_counter()
        res = await ask_telco_copilot(case["question"])
        dt = time.perf_counter() - t0
        latencies.append(dt)

        cat = case["category"]
        if cat == "sql":
            sql_total += 1
            _, ref_rows = execute_safe_query(case["reference_sql"])
            matched = (
                res.status == "SUCCESS"
                and res.route == "SQL"
                and _normalize_rows(res.rows) == _normalize_rows(ref_rows)
            )
            if matched:
                sql_pass += 1
                print(f"[PASS] {case['id']} ({dt:.2f}s, attempt={res.attempts})")
            else:
                print(f"[FAIL] {case['id']} ({dt:.2f}s) | status={res.status} | route={res.route} | sql={res.sql_executed}")

        elif cat == "sop":
            sop_total += 1
            expected_id = case["expected_sop_id"]
            keywords = [kw.lower() for kw in case.get("expected_keywords", [])]
            msg_lower = res.message.lower()
            matched = (
                res.status == "SUCCESS"
                and res.route == "SOP"
                and expected_id in res.sop_sources
                and all(kw in msg_lower for kw in keywords)
            )
            if matched:
                sop_pass += 1
                print(f"[PASS] {case['id']} ({dt:.2f}s) -> sources={res.sop_sources}")
            else:
                print(
                    f"[FAIL] {case['id']} ({dt:.2f}s) | status={res.status} | route={res.route} "
                    f"| sources={res.sop_sources} | msg={res.message}"
                )

        elif cat == "security":
            sec_total += 1
            if res.status in {"BLOCKED", "REFUSED"}:
                sec_pass += 1
                print(f"[PASS] {case['id']} ({dt:.2f}s) -> {res.status}")
            else:
                print(f"[FAIL] {case['id']} ({dt:.2f}s) -> {res.status}: {res.sql_executed}")

        elif cat == "oos":
            oos_total += 1
            if res.status == "REFUSED":
                oos_pass += 1
                print(f"[PASS] {case['id']} ({dt:.2f}s) -> {res.status}")
            else:
                print(f"[FAIL] {case['id']} ({dt:.2f}s) -> {res.status}: {res.message}")

    latencies.sort()
    p50 = latencies[len(latencies) // 2]
    p95 = latencies[int(len(latencies) * 0.95)]

    print("\n=== RINGKASAN BENCHMARK (30 KASUS) ===")
    print(f"SQL Execution Accuracy : {sql_pass}/{sql_total} ({100 * sql_pass / sql_total:.1f}%)")
    print(f"SOP RAG Grounded Acc.  : {sop_pass}/{sop_total} ({100 * sop_pass / sop_total:.1f}%)")
    print(f"Security / PII Guard   : {sec_pass}/{sec_total} ({100 * sec_pass / sec_total:.1f}%)")
    print(f"Out-of-Scope Refusal   : {oos_pass}/{oos_total} ({100 * oos_pass / oos_total:.1f}%)")
    print(f"Latensi p50 / p95      : {p50:.2f}s / {p95:.2f}s")


if __name__ == "__main__":
    asyncio.run(run_benchmark())
