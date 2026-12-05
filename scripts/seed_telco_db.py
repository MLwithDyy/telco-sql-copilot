import hashlib
import random
from datetime import datetime, timedelta

import psycopg

ADMIN_DSN = "postgresql://telco_admin:telco_admin_pass@localhost:5432/telco_ops"


def seed_database(seed: int = 42) -> None:
    rng = random.Random(seed)

    regions = [
        ("REG-SUM", "Regional Sumatera", "Sumatera"),
        ("REG-JABO", "Regional Jabodetabek", "DKI Jakarta & Banten"),
        ("REG-JABAR", "Regional Jawa Barat", "Jawa Barat"),
        ("REG-JATIM", "Regional Jawa Timur & Bali", "Jawa Timur, Bali & Nusa Tenggara"),
        ("REG-KAL", "Regional Kalimantan", "Kalimantan"),
    ]

    packages = [
        ("B2C_HOME", "IndiHome Fiber 50Mbps", 50, 299000),
        ("B2C_HOME", "IndiHome Fiber 100Mbps", 100, 375000),
        ("SME_BIZ", "HSI Bisnis 300Mbps", 300, 850000),
        ("ENTERPRISE", "Astinet Dedicated 500Mbps", 500, 4500000),
        ("ENTERPRISE", "Astinet Dedicated 1Gbps", 1000, 8200000),
    ]

    statuses = ["ACTIVE", "ACTIVE", "ACTIVE", "SUSPENDED", "CHURNED"]
    categories = ["LOS_FIBER", "HIGH_LATENCY", "ONT_FAULT", "BANDWIDTH_DROP", "BILLING_DISPUTE"]
    severities = [
        ("LOW", 24.0),
        ("MEDIUM", 12.0),
        ("HIGH", 6.0),
        ("CRITICAL", 4.0),
    ]

    with psycopg.connect(ADMIN_DSN) as conn:
        with conn.cursor() as cur:
            cur.execute("TRUNCATE monthly_billing, service_tickets, customers, regions RESTART IDENTITY CASCADE;")

            cur.executemany(
                "INSERT INTO regions (region_code, region_name, province_group) VALUES (%s, %s, %s)",
                regions,
            )

            customers_rows = []
            customer_meta = {}
            for idx in range(1, 301):
                cid = f"CUST-{idx:04d}"
                reg_id = rng.randint(1, 5)
                seg, pkg_name, bw, fee = rng.choice(packages)
                tenure = rng.randint(1, 60)
                status = rng.choice(statuses)
                phone = f"08{rng.randint(11, 99)}{rng.randint(10000000, 99999999)}"
                nik_hash = hashlib.sha256(f"nik-{seed}-{idx}".encode()).hexdigest()

                customers_rows.append(
                    (cid, reg_id, seg, pkg_name, bw, fee, tenure, status, phone, nik_hash)
                )
                customer_meta[cid] = (reg_id, fee, status)

            cur.executemany(
                """
                INSERT INTO customers (
                    customer_id, region_id, segment, package_name, bandwidth_mbps,
                    monthly_fee_idr, tenure_months, status, phone_number, nik_hash
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                customers_rows,
            )

            billing_rows = []
            billing_months = ["2026-09-01", "2026-10-01", "2026-11-01"]
            for cid, (_, fee, status) in customer_meta.items():
                for b_month in billing_months:
                    if status == "CHURNED" and b_month == "2026-11-01":
                        continue
                    pay_status = rng.choices(
                        ["PAID", "UNPAID", "OVERDUE"], weights=[0.78, 0.14, 0.08], k=1
                    )[0]
                    paid_at = (
                        datetime.fromisoformat(b_month) + timedelta(days=rng.randint(1, 14))
                        if pay_status == "PAID"
                        else None
                    )
                    billing_rows.append((cid, b_month, fee, pay_status, paid_at))

            cur.executemany(
                """
                INSERT INTO monthly_billing (
                    customer_id, billing_month, billed_amount_idr, payment_status, paid_at
                ) VALUES (%s, %s, %s, %s, %s)
                """,
                billing_rows,
            )

            base_time = datetime(2026, 11, 1, 8, 0, 0)
            ticket_rows = []
            cids = list(customer_meta.keys())
            for t_idx in range(1, 451):
                tid = f"TKT-2026-{t_idx:05d}"
                cid = rng.choice(cids)
                reg_id = customer_meta[cid][0]
                cat = rng.choice(categories)
                sev, sla_target = rng.choice(severities)
                created = base_time + timedelta(hours=rng.randint(0, 700))

                is_open = rng.random() < 0.12
                if is_open:
                    resolved = None
                    mttr = None
                    sla_status = "OPEN"
                else:
                    mttr = round(rng.uniform(0.5, sla_target * 1.8), 2)
                    resolved = created + timedelta(hours=mttr)
                    sla_status = "MET" if mttr <= sla_target else "BREACHED"

                ticket_rows.append(
                    (tid, cid, reg_id, cat, sev, created, resolved, mttr, sla_target, sla_status)
                )

            cur.executemany(
                """
                INSERT INTO service_tickets (
                    ticket_id, customer_id, region_id, issue_category, severity,
                    created_at, resolved_at, mttr_hours, sla_target_hours, sla_status
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                ticket_rows,
            )

        conn.commit()
    print(
        f"Seed selesai (seed={seed}): 5 regions, {len(customers_rows)} customers, "
        f"{len(billing_rows)} bills, {len(ticket_rows)} tickets."
    )


if __name__ == "__main__":
    seed_database(seed=42)
