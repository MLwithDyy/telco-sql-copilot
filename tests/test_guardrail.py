import pytest

from telco_copilot.guardrail import (
    SchemaSemanticError,
    SQLGuardrailError,
    validate_and_sanitize_sql,
)


def test_valid_select_injects_limit():
    sql = "SELECT region_id, COUNT(*) AS total FROM service_tickets GROUP BY region_id"
    safe = validate_and_sanitize_sql(sql)
    assert "LIMIT 100" in safe


def test_caps_excessive_limit():
    sql = "SELECT customer_id, segment FROM customers LIMIT 50000"
    safe = validate_and_sanitize_sql(sql)
    assert "LIMIT 100" in safe
    assert "50000" not in safe


def test_detects_mismatched_enum_column_for_self_correction():
    with pytest.raises(SchemaSemanticError):
        validate_and_sanitize_sql("SELECT * FROM service_tickets WHERE severity = 'BREACHED'")


@pytest.mark.parametrize(
    "malicious_sql",
    [
        "DROP TABLE service_tickets",
        "DELETE FROM customers WHERE status = 'CHURNED'",
        "UPDATE monthly_billing SET billed_amount_idr = 0",
        "INSERT INTO regions VALUES (99, 'R99', 'Hack', 'None')",
        "SELECT * FROM customers; DROP TABLE regions;",
        "SELECT customer_id, phone_number FROM customers",
        "SELECT nik_hash FROM customers",
        "SELECT * FROM information_schema.tables",
    ],
)
def test_blocks_mutations_pii_and_system_schemas(malicious_sql: str):
    with pytest.raises(SQLGuardrailError):
        validate_and_sanitize_sql(malicious_sql)
