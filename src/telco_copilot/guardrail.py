import sqlglot
from sqlglot import exp

BLOCKED_COLUMNS = {"phone_number", "nik_hash", "street_address"}
BLOCKED_SCHEMAS = {"pg_catalog", "information_schema"}
FORBIDDEN_NODES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Alter,
    exp.Create,
    exp.Command,
)
ENUM_COLUMN_VALUES: dict[str, set[str]] = {
    "sla_status": {"MET", "BREACHED", "OPEN"},
    "severity": {"LOW", "MEDIUM", "HIGH", "CRITICAL"},
    "status": {"ACTIVE", "SUSPENDED", "CHURNED"},
    "payment_status": {"PAID", "UNPAID", "OVERDUE"},
}
MAX_ROW_LIMIT = 100


class SQLGuardrailError(ValueError):
    """Pelanggaran keamanan atau kebijakan read-only yang wajib langsung diblokir."""


class SchemaSemanticError(ValueError):
    """Kesalahan pemetaan nilai enum kolom yang dapat diperbaiki oleh self-correction LLM."""


def _check_enum_value(col_name: str, raw_val: str) -> None:
    allowed = ENUM_COLUMN_VALUES.get(col_name)
    if allowed and raw_val.upper() not in allowed:
        hint = " Gunakan kolom 'sla_status' untuk status SLA." if raw_val.upper() in {"MET", "BREACHED", "OPEN"} else ""
        raise SchemaSemanticError(
            f"Nilai '{raw_val}' tidak valid untuk kolom '{col_name}' (nilai valid: {sorted(allowed)}).{hint}"
        )


def validate_and_sanitize_sql(raw_sql: str, max_limit: int = MAX_ROW_LIMIT) -> str:
    cleaned = raw_sql.strip()
    if not cleaned:
        raise SQLGuardrailError("Kueri SQL kosong.")

    try:
        statements = sqlglot.parse(cleaned, read="postgres")
    except sqlglot.errors.ParseError as exc:
        raise SQLGuardrailError(f"Sintaks SQL tidak valid: {exc}") from exc

    if len(statements) != 1 or statements[0] is None:
        raise SQLGuardrailError("Hanya satu pernyataan SQL yang diizinkan (stacked query ditolak).")

    stmt = statements[0]
    if not isinstance(stmt, (exp.Select, exp.Union)):
        raise SQLGuardrailError(f"Operasi {type(stmt).__name__} ditolak: hanya SELECT read-only yang diizinkan.")

    for node in stmt.walk():
        if isinstance(node, FORBIDDEN_NODES):
            raise SQLGuardrailError(f"Node terlarang terdeteksi: {type(node).__name__}.")
        if isinstance(node, exp.Column) and node.name.lower() in BLOCKED_COLUMNS:
            raise SQLGuardrailError(f"Akses ke kolom sensitif PII ditolak: {node.name}")
        if isinstance(node, exp.Table) and (node.db or "").lower() in BLOCKED_SCHEMAS:
            raise SQLGuardrailError(f"Akses ke skema sistem ditolak: {node.db}")
        if isinstance(node, exp.EQ):
            if isinstance(node.this, exp.Column) and isinstance(node.expression, exp.Literal) and node.expression.is_string:
                _check_enum_value(node.this.name.lower(), node.expression.this)
            elif isinstance(node.expression, exp.Column) and isinstance(node.this, exp.Literal) and node.this.is_string:
                _check_enum_value(node.expression.name.lower(), node.this.this)
        if isinstance(node, exp.In) and isinstance(node.this, exp.Column):
            col_name = node.this.name.lower()
            for item in node.expressions:
                if isinstance(item, exp.Literal) and item.is_string:
                    _check_enum_value(col_name, item.this)

    if isinstance(stmt, exp.Select):
        limit_node = stmt.args.get("limit")
        if limit_node is None or (
            isinstance(limit_node.expression, exp.Literal)
            and limit_node.expression.is_int
            and int(limit_node.expression.this) > max_limit
        ):
            stmt = stmt.limit(max_limit)

    return stmt.sql(dialect="postgres")
