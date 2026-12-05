CREATE TABLE IF NOT EXISTS regions (
    region_id SERIAL PRIMARY KEY,
    region_code VARCHAR(16) UNIQUE NOT NULL,
    region_name VARCHAR(64) NOT NULL,
    province_group VARCHAR(128) NOT NULL
);

CREATE TABLE IF NOT EXISTS customers (
    customer_id VARCHAR(20) PRIMARY KEY,
    region_id INT NOT NULL REFERENCES regions(region_id),
    segment VARCHAR(20) NOT NULL,
    package_name VARCHAR(64) NOT NULL,
    bandwidth_mbps INT NOT NULL,
    monthly_fee_idr NUMERIC(12, 2) NOT NULL,
    tenure_months INT NOT NULL,
    status VARCHAR(16) NOT NULL,
    phone_number VARCHAR(24) NOT NULL,
    nik_hash VARCHAR(64) NOT NULL
);

CREATE TABLE IF NOT EXISTS service_tickets (
    ticket_id VARCHAR(24) PRIMARY KEY,
    customer_id VARCHAR(20) NOT NULL REFERENCES customers(customer_id),
    region_id INT NOT NULL REFERENCES regions(region_id),
    issue_category VARCHAR(32) NOT NULL,
    severity VARCHAR(16) NOT NULL,
    created_at TIMESTAMP NOT NULL,
    resolved_at TIMESTAMP,
    mttr_hours NUMERIC(8, 2),
    sla_target_hours NUMERIC(8, 2) NOT NULL,
    sla_status VARCHAR(16) NOT NULL
);

CREATE TABLE IF NOT EXISTS monthly_billing (
    billing_id SERIAL PRIMARY KEY,
    customer_id VARCHAR(20) NOT NULL REFERENCES customers(customer_id),
    billing_month DATE NOT NULL,
    billed_amount_idr NUMERIC(12, 2) NOT NULL,
    payment_status VARCHAR(16) NOT NULL,
    paid_at TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_tickets_region ON service_tickets(region_id);
CREATE INDEX IF NOT EXISTS idx_tickets_sla ON service_tickets(sla_status);
CREATE INDEX IF NOT EXISTS idx_customers_segment ON customers(segment);

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'telco_readonly') THEN
        CREATE ROLE telco_readonly LOGIN PASSWORD 'telco_ro_pass';
    END IF;
END
$$;

GRANT CONNECT ON DATABASE telco_ops TO telco_readonly;
GRANT USAGE ON SCHEMA public TO telco_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO telco_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO telco_readonly;
ALTER ROLE telco_readonly SET statement_timeout = '5000';
