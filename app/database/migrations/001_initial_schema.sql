-- =============================================================================
-- DukaanLedger Initial PostgreSQL / Supabase Migration (001_initial_schema.sql)
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. Shops
CREATE TABLE IF NOT EXISTS shops (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    shop_name VARCHAR(200) NOT NULL,
    telegram_chat_id VARCHAR(64) NOT NULL UNIQUE,
    preferred_language VARCHAR(32) NOT NULL DEFAULT 'mixed',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_shops_telegram_chat_id ON shops (telegram_chat_id);

-- 2. Customers
CREATE TABLE IF NOT EXISTS customers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    shop_id UUID NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    customer_name VARCHAR(150) NOT NULL,
    normalized_name VARCHAR(150) NOT NULL,
    phone_number VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_customers_shop_normalized_name UNIQUE (shop_id, normalized_name)
);

CREATE INDEX IF NOT EXISTS ix_customers_shop_id ON customers (shop_id);
CREATE INDEX IF NOT EXISTS ix_customers_shop_name ON customers (shop_id, normalized_name);

CREATE OR REPLACE FUNCTION set_updated_at_timestamp()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_customers_updated_at ON customers;
CREATE TRIGGER trg_customers_updated_at
BEFORE UPDATE ON customers
FOR EACH ROW
EXECUTE FUNCTION set_updated_at_timestamp();

-- 3. Transactions (immutable append-only history; corrections/reversals update status + audit)
CREATE TABLE IF NOT EXISTS transactions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    shop_id UUID NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    customer_id UUID REFERENCES customers(id) ON DELETE RESTRICT,
    transaction_type VARCHAR(32) NOT NULL
        CHECK (transaction_type IN ('credit_sale', 'cash_sale', 'payment', 'settlement', 'adjustment')),
    amount NUMERIC(14, 2) NOT NULL CHECK (amount > 0),
    description TEXT,
    items JSONB,
    transaction_date TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    status VARCHAR(32) NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'corrected', 'reversed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_by VARCHAR(100) NOT NULL,
    source VARCHAR(32) NOT NULL DEFAULT 'telegram',
    idempotency_key VARCHAR(128),
    CONSTRAINT uq_transactions_shop_idempotency UNIQUE (shop_id, idempotency_key)
);

CREATE INDEX IF NOT EXISTS ix_transactions_shop_id ON transactions (shop_id);
CREATE INDEX IF NOT EXISTS ix_transactions_customer_id ON transactions (customer_id);
CREATE INDEX IF NOT EXISTS ix_transactions_shop_customer_status
    ON transactions (shop_id, customer_id, status);
CREATE INDEX IF NOT EXISTS ix_transactions_shop_date
    ON transactions (shop_id, transaction_date);

-- 4. Pending Confirmations
CREATE TABLE IF NOT EXISTS pending_confirmations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    shop_id UUID NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    telegram_chat_id VARCHAR(64) NOT NULL,
    proposed_action VARCHAR(64) NOT NULL,
    extracted_data JSONB NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'confirmed', 'cancelled', 'expired')),
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_pending_confirmations_shop_chat_status
    ON pending_confirmations (shop_id, telegram_chat_id, status);

-- 5. Audit Logs
CREATE TABLE IF NOT EXISTS audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    shop_id UUID NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    transaction_id UUID NOT NULL REFERENCES transactions(id) ON DELETE RESTRICT,
    action VARCHAR(32) NOT NULL,
    previous_data JSONB,
    new_data JSONB,
    performed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    performed_by VARCHAR(100) NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_audit_logs_shop_tx ON audit_logs (shop_id, transaction_id);

-- 6. Idempotent Telegram Updates & Persistent Conversation State
CREATE TABLE IF NOT EXISTS processed_updates (
    update_id VARCHAR(64) PRIMARY KEY,
    telegram_chat_id VARCHAR(64) NOT NULL,
    processed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_processed_updates_chat_id ON processed_updates (telegram_chat_id);

CREATE TABLE IF NOT EXISTS conversation_states (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    shop_id UUID NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    telegram_chat_id VARCHAR(64) NOT NULL,
    state_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_conversation_states_shop_chat UNIQUE (shop_id, telegram_chat_id)
);

-- =============================================================================
-- Row Level Security (RLS)
-- Server connections should scope every query by shop_id AND use RLS policies
-- when connecting with non-bypass roles (e.g. `SET LOCAL app.current_shop_id`).
-- =============================================================================
ALTER TABLE shops ENABLE ROW LEVEL SECURITY;
ALTER TABLE customers ENABLE ROW LEVEL SECURITY;
ALTER TABLE transactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE pending_confirmations ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE processed_updates ENABLE ROW LEVEL SECURITY;
ALTER TABLE conversation_states ENABLE ROW LEVEL SECURITY;

-- Isolation policies based on PostgreSQL session setting `app.current_shop_id`
DROP POLICY IF EXISTS shop_isolation_customers ON customers;
CREATE POLICY shop_isolation_customers ON customers
    USING (shop_id::text = current_setting('app.current_shop_id', true));

DROP POLICY IF EXISTS shop_isolation_transactions ON transactions;
CREATE POLICY shop_isolation_transactions ON transactions
    USING (shop_id::text = current_setting('app.current_shop_id', true));

DROP POLICY IF EXISTS shop_isolation_pending_confirmations ON pending_confirmations;
CREATE POLICY shop_isolation_pending_confirmations ON pending_confirmations
    USING (shop_id::text = current_setting('app.current_shop_id', true));

DROP POLICY IF EXISTS shop_isolation_audit_logs ON audit_logs;
CREATE POLICY shop_isolation_audit_logs ON audit_logs
    USING (shop_id::text = current_setting('app.current_shop_id', true));

DROP POLICY IF EXISTS shop_isolation_conversation_states ON conversation_states;
CREATE POLICY shop_isolation_conversation_states ON conversation_states
    USING (shop_id::text = current_setting('app.current_shop_id', true));
