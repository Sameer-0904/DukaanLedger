# DukaanLedger Database Design & Migrations

## Entity-Relationship Summary

All tables are scoped by `shop_id` (derived from `shops.telegram_chat_id`) to guarantee multi-tenant shop isolation.

1. **`shops`**: Maps each Telegram chat (`telegram_chat_id`, unique) to a shop record (`id`, `shop_name`, `preferred_language`, `created_at`).
2. **`customers`**: Stores shop-scoped customer profiles (`id`, `shop_id`, `customer_name`, `normalized_name`, `phone_number`, `created_at`, `updated_at`) with `UNIQUE (shop_id, normalized_name)` so honorific variants like `"Ramesh bhai"` resolve consistently while distinct full names (`"Rakesh Patel"`, `"Kiran Patel"`) stay separate and trigger clarification when queried ambiguously.
3. **`transactions`**: Append-only financial ledger (`id`, `shop_id`, `customer_id`, `transaction_type`, `amount`, `description`, `items` JSONB, `transaction_date`, `status`, `created_at`, `created_by`, `source`, `idempotency_key`).
   - Supported `transaction_type`: `credit_sale`, `cash_sale`, `payment`, `settlement`, `adjustment`.
   - `amount` is strictly positive (`CHECK (amount > 0)`).
   - `status` is `active`, `corrected`, or `reversed`.
   - `UNIQUE (shop_id, idempotency_key)` prevents duplicate writes on retries.
4. **`pending_confirmations`**: Durable confirmation gate (`id`, `shop_id`, `telegram_chat_id`, `proposed_action`, `extracted_data` JSONB, `status`, `expires_at`, `created_at`). Status transitions (`pending` -> `confirmed` / `cancelled` / `expired`) are executed atomically.
5. **`audit_logs`**: Append-only audit trail (`id`, `shop_id`, `transaction_id`, `action`, `previous_data`, `new_data`, `performed_at`, `performed_by`). Financial rows are never silently overwritten or deleted.
6. **`processed_updates` & `conversation_states`**: Tracks claimed Telegram `update_id` values for idempotency and persists per-chat workflow context across restarts.

## Deterministic Balance Formula

```text
Outstanding balance =
    SUM(credit_sale where status = 'active')
  - SUM(payment where status = 'active')
  - SUM(settlement where status = 'active')
  + SUM(debit adjustment where status = 'active')
```

`cash_sale` entries are recorded for daily/monthly sales reporting and never increase customer outstanding balance.

## Applying Migrations to Supabase PostgreSQL

1. Create a new project in the Supabase free tier.
2. Open **SQL Editor** in your Supabase dashboard (or connect via `psql` using your PostgreSQL connection string).
3. Run [001_initial_schema.sql](file:///c:/Users/HP/OneDrive/Desktop/DukaanLedger/app/database/migrations/001_initial_schema.sql).
4. Set `DATABASE_URL` in `.env` using the async driver scheme `postgresql+asyncpg://...`.

## Security & RLS

Row Level Security (RLS) is enabled on all tenant tables in `001_initial_schema.sql`, with shop-isolation policies checking `current_setting('app.current_shop_id', true)`. Server-side queries also filter explicitly by `shop_id`. Never expose `SUPABASE_SERVICE_ROLE_KEY` or database credentials to any client.
