-- FinQuant Production PostgreSQL Schema (Supabase / Managed Postgres compatible)
-- NOT executed automatically on Vercel; apply via migration tool once DATABASE_URL is connected.

CREATE TABLE IF NOT EXISTS users_profiles (
    user_id UUID PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    display_name TEXT,
    plan_id TEXT NOT NULL DEFAULT 'free' CHECK (plan_id IN ('free', 'pro', 'team')),
    role TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('member', 'reviewer', 'admin')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS watchlists (
    watchlist_id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users_profiles(user_id) ON DELETE CASCADE,
    name TEXT NOT NULL DEFAULT 'Default',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_watchlists_user ON watchlists(user_id);

CREATE TABLE IF NOT EXISTS watchlist_items (
    id BIGSERIAL PRIMARY KEY,
    watchlist_id UUID NOT NULL REFERENCES watchlists(watchlist_id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    added_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (watchlist_id, symbol)
);

CREATE TABLE IF NOT EXISTS portfolios (
    portfolio_id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users_profiles(user_id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    holdings_json JSONB NOT NULL,
    cash_weight NUMERIC(6, 4) NOT NULL DEFAULT 0.0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_portfolios_user ON portfolios(user_id);

CREATE TABLE IF NOT EXISTS usage_events (
    id BIGSERIAL PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users_profiles(user_id) ON DELETE CASCADE,
    metric TEXT NOT NULL,
    units INTEGER NOT NULL DEFAULT 1 CHECK (units > 0),
    period_ym CHAR(7) NOT NULL, -- e.g. '2026-12'
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_usage_user_period ON usage_events(user_id, metric, period_ym);

CREATE TABLE IF NOT EXISTS waitlist_signups (
    id BIGSERIAL PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    name TEXT,
    role TEXT,
    consent BOOLEAN NOT NULL CHECK (consent = TRUE),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS subscriptions (
    subscription_id TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users_profiles(user_id) ON DELETE CASCADE,
    provider TEXT NOT NULL DEFAULT 'razorpay',
    plan_id TEXT NOT NULL CHECK (plan_id IN ('free', 'pro', 'team')),
    billing_cycle TEXT NOT NULL CHECK (billing_cycle IN ('monthly', 'annual')),
    status TEXT NOT NULL CHECK (status IN ('created', 'authenticated', 'active', 'pending', 'halted', 'cancelled', 'completed')),
    current_period_end TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_subscriptions_user ON subscriptions(user_id);

CREATE TABLE IF NOT EXISTS payment_events (
    event_id TEXT PRIMARY KEY, -- idempotency key from payment provider
    provider TEXT NOT NULL,
    event_type TEXT NOT NULL,
    subscription_id TEXT,
    payload_sha256 CHAR(64) NOT NULL,
    processed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
