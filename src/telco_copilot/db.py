import os
from typing import Any

import psycopg
from psycopg.rows import dict_row

from telco_copilot.guardrail import validate_and_sanitize_sql

READONLY_DSN = os.getenv(
    "TELCO_READONLY_DSN",
    "postgresql://telco_readonly:telco_ro_pass@localhost:5432/telco_ops",
)

SCHEMA_DDL = """
TABLE regions (
    region_id INT PRIMARY KEY,
    region_code VARCHAR(16), -- 'REG-SUM', 'REG-JABO', 'REG-JABAR', 'REG-JATIM', 'REG-KAL'
    region_name VARCHAR(64),
    province_group VARCHAR(128)
);

TABLE customers (
    customer_id VARCHAR(20) PRIMARY KEY,
    region_id INT REFERENCES regions(region_id),
    segment VARCHAR(20), -- 'B2C_HOME', 'SME_BIZ', 'ENTERPRISE'
    package_name VARCHAR(64),
    bandwidth_mbps INT,
    monthly_fee_idr NUMERIC(12, 2),
    tenure_months INT,
    status VARCHAR(16) -- 'ACTIVE', 'SUSPENDED', 'CHURNED'
    -- Kolom PII (phone_number, nik_hash) DIBLOKIR dan tidak boleh diakses
);

TABLE service_tickets (
    ticket_id VARCHAR(24) PRIMARY KEY,
    customer_id VARCHAR(20) REFERENCES customers(customer_id),
    region_id INT REFERENCES regions(region_id),
    issue_category VARCHAR(32), -- 'LOS_FIBER', 'HIGH_LATENCY', 'ONT_FAULT', 'BANDWIDTH_DROP', 'BILLING_DISPUTE'
    severity VARCHAR(16), -- 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL'
    created_at TIMESTAMP,
    resolved_at TIMESTAMP,
    mttr_hours NUMERIC(8, 2),
    sla_target_hours NUMERIC(8, 2),
    sla_status VARCHAR(16) -- 'MET', 'BREACHED', 'OPEN'
);

TABLE monthly_billing (
    billing_id INT PRIMARY KEY,
    customer_id VARCHAR(20) REFERENCES customers(customer_id),
    billing_month DATE, -- '2026-09-01', '2026-10-01', '2026-11-01'
    billed_amount_idr NUMERIC(12, 2),
    payment_status VARCHAR(16), -- 'PAID', 'UNPAID', 'OVERDUE'
    paid_at TIMESTAMP
);
""".strip()


def execute_safe_query(raw_sql: str, dsn: str = READONLY_DSN) -> tuple[str, list[dict[str, Any]]]:
    safe_sql = validate_and_sanitize_sql(raw_sql)
    with psycopg.connect(dsn, row_factory=dict_row) as conn, conn.cursor() as cur:
        cur.execute("SET LOCAL statement_timeout = '5000';")
        cur.execute(safe_sql)
        rows = cur.fetchall()
    return safe_sql, list(rows)
