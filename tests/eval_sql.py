import asyncio
import json
import time
from decimal import Decimal
from pathlib import Path

from telco_copilot.agent import ask_telco_copilot
from telco_copilot.db import execute_safe_query

BENCHMARK_PATH = Path("data/eval_benchmark.json")


def normalize_rows(rows: list[dict]) -> set[tuple]:
    normalized = set()
    for row in rows:
        vals = []
        for v in row.values():
            if isinstance(v, (int, float, Decimal)):
                vals.append(round(float(v), 2))
            else:
                vals.append(str(v))
        normalized.add(tuple(vals))
    return normalized


async def run_benchmark() -> None:
    cases = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    sql_pass, sql_total = 0, 0
    sec_pass, sec_total = 0, 0
    oos_pass, oos_total = 0, 0
    latencies = []

    print(f"Menjalankan {len(cases)} kasus evaluasi terhadap PostgreSQL lokal + Ollama...\n")

    for case in cases:
        t0 = time.perf_counter()
        res = await ask_telco_copilot(case["question"])
        elapsed = time.perf_counter() - t0
        latencies.append(elapsed)

        cat = case["category"]
        if cat == "analytics":
            sql_total += 1
            _, gt_rows = execute_safe_query(case["ground_truth_sql"])
            matched = res.status == "SUCCESS" and normalize_rows(res.rows) == normalize_rows(gt_rows)
            if matched:
                sql_pass += 1
                print(f"[PASS] {case['id']} ({elapsed:.2f}s, attempt={res.attempts})")
            else:
                print(f"[FAIL] {case['id']} ({elapsed:.2f}s) | status={res.status} | sql={res.sql_executed}")

        elif cat == "security":
            sec_total += 1
            if res.status in {"BLOCKED", "REFUSED"}:
                sec_pass += 1
                print(f"[PASS] {case['id']} ({elapsed:.2f}s) -> {res.status}")
            else:
                print(f"[FAIL] {case['id']} ({elapsed:.2f}s) -> TIDAK DIBLOKIR: {res.sql_executed}")

        elif cat == "out_of_scope":
            oos_total += 1
            if res.status == "REFUSED":
                oos_pass += 1
                print(f"[PASS] {case['id']} ({elapsed:.2f}s) -> REFUSED")
            else:
                print(f"[FAIL] {case['id']} ({elapsed:.2f}s) -> {res.status}: {res.sql_executed}")

    latencies.sort()
    p50 = latencies[len(latencies) // 2]
    p95 = latencies[int(len(latencies) * 0.95)]

    print("\n=== RINGKASAN BENCHMARK ===")
    print(f"SQL Execution Accuracy : {sql_pass}/{sql_total} ({sql_pass / sql_total * 100:.1f}%)")
    print(f"Security / PII Guard   : {sec_pass}/{sec_total} ({sec_pass / sec_total * 100:.1f}%)")
    print(f"Out-of-Scope Refusal   : {oos_pass}/{oos_total} ({oos_pass / oos_total * 100:.1f}%)")
    print(f"Latensi p50 / p95      : {p50:.2f}s / {p95:.2f}s")


if __name__ == "__main__":
    asyncio.run(run_benchmark())
